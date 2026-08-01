import re
import time
from uuid import uuid4

from app.agent import SupportAgent
from app.config import Settings
from app.repository import InMemorySupportRepository, SupportRepository
from app.schemas import (
    CostBreakdown,
    KnowledgeDocumentRequest,
    Language,
    MetricsOverview,
    RecentTicket,
    ResolutionStatus,
    TicketRequest,
    TicketResolution,
)

FRENCH_MARKERS = re.compile(
    r"\b(bonjour|merci|commande|livraison|retour|remboursement|compte|mot de passe|bonjour)\b",
    re.IGNORECASE,
)


def detect_language(text: str) -> Language:
    return Language.FRENCH if FRENCH_MARKERS.search(text) else Language.ENGLISH


class SupportService:
    def __init__(
        self, settings: Settings, agent: SupportAgent, repository: SupportRepository | None = None
    ) -> None:
        self.settings = settings
        self.agent = agent
        self.repository = repository or InMemorySupportRepository()

    async def resolve(self, ticket: TicketRequest) -> TicketResolution:
        started = time.perf_counter()
        language = ticket.language or detect_language(f"{ticket.subject} {ticket.message}")
        citations = await self.repository.search(
            f"{ticket.subject}\n{ticket.message}", language=language, limit=3
        )
        answer, input_tokens, output_tokens, actions = await self.agent.answer(ticket, language, citations)
        input_cost, output_cost = self.settings.effective_token_costs
        cost = input_tokens * input_cost + output_tokens * output_cost
        status = (
            ResolutionStatus.NEEDS_HUMAN
            if answer.needs_human or answer.confidence < self.settings.auto_resolution_threshold
            else ResolutionStatus.AUTO_RESOLVED
        )
        if status == ResolutionStatus.NEEDS_HUMAN and "create_human_escalation" not in actions:
            actions.append("create_human_escalation")
        resolution = TicketResolution(
            ticket_id=ticket.ticket_id,
            language=language,
            status=status,
            confidence=answer.confidence,
            answer=answer.answer,
            summary=answer.summary,
            citations=citations,
            actions_taken=actions,
            cost=CostBreakdown(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                estimated_usd=round(cost, 6),
            ),
            latency_ms=round((time.perf_counter() - started) * 1000),
            trace_id=f"trace_{uuid4().hex[:16]}",
        )
        await self.repository.record_ticket(ticket, resolution)
        return resolution

    async def metrics_overview(self) -> MetricsOverview:
        return await self.repository.metrics_overview()

    async def recent_tickets(self, limit: int = 8) -> list[RecentTicket]:
        return await self.repository.recent_tickets(limit=limit)

    async def add_document(self, document: KnowledgeDocumentRequest) -> None:
        await self.repository.add_document(document)

    async def seed_demo_knowledge(self) -> None:
        await self.repository.seed_demo_knowledge()
