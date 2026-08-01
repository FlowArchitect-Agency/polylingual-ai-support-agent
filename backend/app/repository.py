"""Storage implementations for the support workflow.

The in-memory repository keeps tests and the code walkthrough fast. The FastAPI
application uses the PostgreSQL implementation, where semantic ranking is done
by pgvector's cosine-distance operator.
"""

from typing import Protocol

from sqlalchemy import Float, Integer, func, select

from app.db import SessionLocal
from app.models import KnowledgeChunkRecord, TicketRecord
from app.rag import DEMO_KNOWLEDGE, InMemoryKnowledgeBase, KnowledgeChunk, embed, hybrid_relevance
from app.schemas import (
    Citation,
    KnowledgeDocumentRequest,
    Language,
    MetricsOverview,
    RecentTicket,
    ResolutionStatus,
    TicketRequest,
    TicketResolution,
)


class SupportRepository(Protocol):
    async def search(self, query: str, language: Language, limit: int = 3) -> list[Citation]: ...
    async def add_document(self, document: KnowledgeDocumentRequest) -> None: ...
    async def record_ticket(self, ticket: TicketRequest, resolution: TicketResolution) -> None: ...
    async def metrics_overview(self) -> MetricsOverview: ...
    async def recent_tickets(self, limit: int = 8) -> list[RecentTicket]: ...
    async def seed_demo_knowledge(self) -> None: ...


class InMemorySupportRepository:
    def __init__(self) -> None:
        self.knowledge_base = InMemoryKnowledgeBase()
        self.tickets: list[tuple[TicketRequest, TicketResolution]] = []

    async def search(self, query: str, language: Language, limit: int = 3) -> list[Citation]:
        return self.knowledge_base.search(query, language, limit)

    async def add_document(self, document: KnowledgeDocumentRequest) -> None:
        self.knowledge_base.add(
            KnowledgeChunk(document.title, document.body, document.language, document.source_url)
        )

    async def record_ticket(self, ticket: TicketRequest, resolution: TicketResolution) -> None:
        self.tickets.append((ticket, resolution))

    async def metrics_overview(self) -> MetricsOverview:
        total = len(self.tickets)
        resolutions = [resolution for _, resolution in self.tickets]
        auto_resolved = sum(
            resolution.status == ResolutionStatus.AUTO_RESOLVED for resolution in resolutions
        )
        language_breakdown: dict[str, int] = {}
        for resolution in resolutions:
            language_breakdown[resolution.language.value] = (
                language_breakdown.get(resolution.language.value, 0) + 1
            )
        return MetricsOverview(
            tickets_processed=total,
            auto_resolved=auto_resolved,
            human_review=total - auto_resolved,
            auto_resolution_rate=round(auto_resolved / total, 3) if total else 0,
            average_confidence=round(sum(item.confidence for item in resolutions) / total, 3)
            if total
            else 0,
            average_latency_ms=round(sum(item.latency_ms for item in resolutions) / total)
            if total
            else 0,
            total_estimated_cost_usd=round(
                sum(item.cost.estimated_usd for item in resolutions), 6
            ),
            language_breakdown=language_breakdown,
        )

    async def recent_tickets(self, limit: int = 8) -> list[RecentTicket]:
        return [
            RecentTicket(
                ticket_id=resolution.ticket_id,
                channel=ticket.channel,
                language=resolution.language,
                subject=ticket.subject,
                status=resolution.status,
                confidence=resolution.confidence,
                summary=resolution.summary,
                latency_ms=resolution.latency_ms,
                created_at=resolution.created_at,
            )
            for ticket, resolution in reversed(self.tickets[-limit:])
        ]

    async def seed_demo_knowledge(self) -> None:
        return None


class PgVectorSupportRepository:
    async def search(self, query: str, language: Language, limit: int = 3) -> list[Citation]:
        query_embedding = embed(query)
        async with SessionLocal() as session:
            # pgvector efficiently supplies candidates; a lexical signal then protects
            # exact policy terms such as tracking, refund, and password from hash-vector
            # collisions in the credential-free embedding fallback.
            statement = (
                select(KnowledgeChunkRecord)
                .order_by(
                    KnowledgeChunkRecord.language != language.value,
                    KnowledgeChunkRecord.embedding.cosine_distance(query_embedding),
                )
                .limit(50)
            )
            records = list((await session.execute(statement)).scalars())
        ranked: list[tuple[float, KnowledgeChunkRecord]] = []
        for record in records:
            language_bonus = 0.12 if record.language == language.value else 0.0
            score = min(
                1.0,
                hybrid_relevance(
                    query, record.title, record.body, query_embedding, record.embedding
                )
                + language_bonus,
            )
            ranked.append((score, record))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [
            Citation(
                title=record.title,
                excerpt=record.body[:220],
                score=round(score, 3),
                language=Language(record.language),
            )
            for score, record in ranked[:limit]
            if score > 0
        ]

    async def add_document(self, document: KnowledgeDocumentRequest) -> None:
        async with SessionLocal() as session:
            session.add(
                KnowledgeChunkRecord(
                    title=document.title,
                    body=document.body,
                    language=document.language.value,
                    source_url=document.source_url,
                    embedding=embed(document.body),
                )
            )
            await session.commit()

    async def record_ticket(self, ticket: TicketRequest, resolution: TicketResolution) -> None:
        async with SessionLocal() as session:
            session.add(
                TicketRecord(
                    ticket_id=ticket.ticket_id,
                    channel=ticket.channel.value,
                    language=resolution.language.value,
                    subject=ticket.subject,
                    message=ticket.message,
                    status=resolution.status.value,
                    confidence=resolution.confidence,
                    response=resolution.model_dump(mode="json"),
                )
            )
            await session.commit()

    async def metrics_overview(self) -> MetricsOverview:
        latency_ms = TicketRecord.response["latency_ms"].astext.cast(Integer)
        estimated_cost = TicketRecord.response["cost"]["estimated_usd"].astext.cast(Float)
        async with SessionLocal() as session:
            totals = (
                await session.execute(
                    select(
                        func.count(TicketRecord.id),
                        func.count(TicketRecord.id).filter(
                            TicketRecord.status == ResolutionStatus.AUTO_RESOLVED.value
                        ),
                        func.avg(TicketRecord.confidence),
                        func.avg(latency_ms),
                        func.coalesce(func.sum(estimated_cost), 0.0),
                    )
                )
            ).one()
            language_rows = await session.execute(
                select(TicketRecord.language, func.count(TicketRecord.id)).group_by(TicketRecord.language)
            )

        total = int(totals[0] or 0)
        auto_resolved = int(totals[1] or 0)
        return MetricsOverview(
            tickets_processed=total,
            auto_resolved=auto_resolved,
            human_review=total - auto_resolved,
            auto_resolution_rate=round(auto_resolved / total, 3) if total else 0,
            average_confidence=round(float(totals[2] or 0), 3),
            average_latency_ms=round(float(totals[3] or 0)),
            total_estimated_cost_usd=round(float(totals[4] or 0), 6),
            language_breakdown={language: int(count) for language, count in language_rows},
        )

    async def recent_tickets(self, limit: int = 8) -> list[RecentTicket]:
        async with SessionLocal() as session:
            records = list(
                (
                    await session.execute(
                        select(TicketRecord)
                        .order_by(TicketRecord.created_at.desc(), TicketRecord.id.desc())
                        .limit(limit)
                    )
                ).scalars()
            )
        return [
            RecentTicket(
                ticket_id=record.ticket_id,
                channel=record.channel,
                language=record.language,
                subject=record.subject,
                status=record.status,
                confidence=record.confidence,
                summary=str(record.response.get("summary", "Resolution recorded.")),
                latency_ms=int(record.response.get("latency_ms", 0)),
                created_at=record.created_at,
            )
            for record in records
        ]

    async def seed_demo_knowledge(self) -> None:
        async with SessionLocal() as session:
            count = await session.scalar(select(func.count()).select_from(KnowledgeChunkRecord))
            if count:
                return
            session.add_all(
                [
                    KnowledgeChunkRecord(
                        title=document.title,
                        body=document.body,
                        language=document.language.value,
                        source_url=document.source_url,
                        embedding=embed(document.body),
                    )
                    for document in DEMO_KNOWLEDGE
                ]
            )
            await session.commit()
