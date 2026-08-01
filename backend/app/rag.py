"""Retrieval layer with a deterministic local embedding for credential-free demos.

The vector is deliberately simple, stable, and transparent. In production it is
stored in pgvector and can be swapped for a managed embedding provider without
changing the API or agent contracts.
"""

import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass

from app.schemas import Citation, Language

TOKEN_PATTERN = re.compile(r"[a-zA-ZÀ-ÿ0-9']+")
EMBEDDING_DIMENSIONS = 384
STOP_WORDS = frozenset(
    {
        "a",
        "about",
        "and",
        "are",
        "au",
        "avec",
        "ce",
        "comment",
        "de",
        "des",
        "et",
        "for",
        "i",
        "in",
        "is",
        "je",
        "la",
        "le",
        "les",
        "ma",
        "mon",
        "my",
        "of",
        "on",
        "or",
        "ou",
        "pour",
        "the",
        "to",
        "un",
        "une",
        "when",
        "where",
        "will",
        "with",
        "yesterday",
    }
)


def normalized_tokens(text: str) -> set[str]:
    """Return conservative word stems for the transparent lexical RAG signal."""
    tokens: set[str] = set()
    for token in TOKEN_PATTERN.findall(text.lower()):
        normalized = "".join(
            char
            for char in unicodedata.normalize("NFKD", token)
            if not unicodedata.combining(char)
        )
        has_plural_suffix = (
            (normalized.endswith("es") and len(normalized) > 4)
            or (normalized.endswith("s") and not normalized.endswith("ss") and len(normalized) > 3)
        )
        if has_plural_suffix:
            normalized = normalized[:-1]
        if len(normalized) > 2 and normalized not in STOP_WORDS:
            tokens.add(normalized)
    return tokens


def embed(text: str, dimensions: int = EMBEDDING_DIMENSIONS) -> list[float]:
    """Hash tokens into a normalized dense vector suitable for a local RAG demo."""
    vector = [0.0] * dimensions
    for token in TOKEN_PATTERN.findall(text.lower()):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % dimensions
        sign = 1 if digest[4] % 2 else -1
        vector[index] += sign
    magnitude = math.sqrt(sum(value * value for value in vector))
    return vector if not magnitude else [value / magnitude for value in vector]


def cosine_similarity(left: list[float], right: list[float]) -> float:
    return max(0.0, min(1.0, sum(a * b for a, b in zip(left, right))))


def hybrid_relevance(
    query: str, title: str, body: str, query_embedding: list[float], document_embedding: list[float]
) -> float:
    """Combine exact business-language matches with the stable vector fallback."""
    query_tokens = normalized_tokens(query)
    document_tokens = normalized_tokens(f"{title} {body}")
    lexical_score = len(query_tokens & document_tokens) / len(query_tokens) if query_tokens else 0.0
    vector_score = cosine_similarity(query_embedding, document_embedding)
    return min(1.0, 0.72 * lexical_score + 0.28 * vector_score)


@dataclass(frozen=True)
class KnowledgeChunk:
    title: str
    body: str
    language: Language
    source_url: str | None = None


DEMO_KNOWLEDGE: tuple[KnowledgeChunk, ...] = (
    KnowledgeChunk(
        title="Shipping and delivery",
        language=Language.ENGLISH,
        body=(
            "Orders are prepared within one business day. Standard delivery in France takes "
            "two to four business days and includes a tracking link by email."
        ),
    ),
    KnowledgeChunk(
        title="Livraison et suivi",
        language=Language.FRENCH,
        body=(
            "Les commandes sont preparees sous un jour ouvre. La livraison standard en France "
            "prend deux a quatre jours ouvres et un lien de suivi est envoye par e-mail."
        ),
    ),
    KnowledgeChunk(
        title="Returns and refunds",
        language=Language.ENGLISH,
        body=(
            "Unused products can be returned within 30 days of delivery. Once the return is "
            "received, the original payment method is refunded within five business days."
        ),
    ),
    KnowledgeChunk(
        title="Retours et remboursements",
        language=Language.FRENCH,
        body=(
            "Les produits non utilises peuvent etre retournes dans les 30 jours suivant la "
            "livraison. Apres reception du retour, le remboursement est effectue sous cinq jours ouvres."
        ),
    ),
    KnowledgeChunk(
        title="Account access",
        language=Language.ENGLISH,
        body=(
            "Use the Forgot password link on the sign-in page. For security, support cannot see "
            "or reset a password manually. A reset link expires after 30 minutes."
        ),
    ),
    KnowledgeChunk(
        title="Acces au compte",
        language=Language.FRENCH,
        body=(
            "Utilisez le lien Mot de passe oublie sur la page de connexion. Pour des raisons de "
            "securite, le support ne peut pas voir ni modifier votre mot de passe. Le lien expire apres 30 minutes."
        ),
    ),
)


class InMemoryKnowledgeBase:
    """Small retrieval implementation used in tests and the no-key local demo."""

    def __init__(self, documents: tuple[KnowledgeChunk, ...] = DEMO_KNOWLEDGE) -> None:
        self._documents = list(documents)

    def add(self, document: KnowledgeChunk) -> None:
        self._documents.append(document)

    def search(self, query: str, language: Language, limit: int = 3) -> list[Citation]:
        query_vector = embed(query)
        ranked: list[tuple[float, KnowledgeChunk]] = []
        for document in self._documents:
            language_bonus = 0.12 if document.language == language else 0.0
            score = min(
                1.0,
                hybrid_relevance(
                    query, document.title, document.body, query_vector, embed(document.body)
                )
                + language_bonus,
            )
            ranked.append((score, document))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [
            Citation(
                title=document.title,
                excerpt=document.body[:220],
                score=round(score, 3),
                language=document.language,
            )
            for score, document in ranked[:limit]
            if score > 0
        ]
