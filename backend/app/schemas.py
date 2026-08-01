from datetime import UTC, datetime
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field


class Language(str, Enum):
    ENGLISH = "en"
    FRENCH = "fr"


class TicketChannel(str, Enum):
    WEB = "web"
    SLACK = "slack"
    ZENDESK = "zendesk"
    EMAIL = "email"


class ResolutionStatus(str, Enum):
    AUTO_RESOLVED = "auto_resolved"
    NEEDS_HUMAN = "needs_human"


class TicketRequest(BaseModel):
    ticket_id: str = Field(default_factory=lambda: f"ticket_{uuid4().hex[:12]}")
    subject: str = Field(min_length=3, max_length=180)
    message: str = Field(min_length=3, max_length=5000)
    language: Language | None = None
    channel: TicketChannel = TicketChannel.WEB
    customer_email: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class KnowledgeDocumentRequest(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=20, max_length=20_000)
    language: Language
    source_url: str | None = None


class Citation(BaseModel):
    title: str
    excerpt: str
    score: float = Field(ge=0, le=1)
    language: Language


class CostBreakdown(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_usd: float = Field(ge=0)


class TicketResolution(BaseModel):
    ticket_id: str
    language: Language
    status: ResolutionStatus
    confidence: float = Field(ge=0, le=1)
    answer: str
    summary: str
    citations: list[Citation]
    actions_taken: list[str]
    cost: CostBreakdown
    latency_ms: int = Field(ge=0)
    trace_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class MetricsOverview(BaseModel):
    tickets_processed: int
    auto_resolved: int
    human_review: int
    auto_resolution_rate: float
    average_confidence: float
    average_latency_ms: int
    total_estimated_cost_usd: float
    language_breakdown: dict[str, int]


class RecentTicket(BaseModel):
    ticket_id: str
    channel: TicketChannel
    language: Language
    subject: str
    status: ResolutionStatus
    confidence: float = Field(ge=0, le=1)
    summary: str
    latency_ms: int = Field(ge=0)
    created_at: datetime


class AgentAnswer(BaseModel):
    answer: str
    summary: str
    confidence: float = Field(ge=0, le=1)
    needs_human: bool
