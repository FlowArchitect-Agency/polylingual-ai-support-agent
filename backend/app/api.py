import json
import logging
import secrets
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from time import monotonic

from fastapi import FastAPI, Header, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.responses import JSONResponse, Response

from app.agent import build_agent
from app.config import get_settings
from app.db import initialize_database
from app.integrations import (
    ticket_from_email,
    ticket_from_slack,
    ticket_from_zendesk,
    verify_signature,
    verify_slack_request,
)
from app.repository import PgVectorSupportRepository
from app.schemas import (
    KnowledgeDocumentRequest,
    MetricsOverview,
    RecentTicket,
    TicketRequest,
    TicketResolution,
)
from app.services import SupportService

logger = logging.getLogger(__name__)
settings = get_settings()
service = SupportService(
    settings=settings, agent=build_agent(settings), repository=PgVectorSupportRepository()
)
TICKETS_TOTAL = Counter("polylingual_tickets_total", "Tickets processed", ["language", "status"])
RESOLUTION_LATENCY = Histogram("polylingual_resolution_latency_seconds", "Ticket resolution latency")
TICKET_COST = Counter("polylingual_llm_estimated_cost_usd_total", "Estimated LLM spend in USD")
PUBLIC_REQUESTS: dict[str, deque[float]] = defaultdict(deque)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await initialize_database()
    await service.seed_demo_knowledge()
    logger.info("PolyLingual API started", extra={"provider_mode": settings.provider_mode})
    yield


app = FastAPI(
    title="PolyLingual AI Support Agent API",
    version="1.0.0",
    description="Bilingual, confidence-gated customer support automation with RAG.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Webhook-Signature", "X-Email-Signature"],
)


@app.middleware("http")
async def protect_public_demo(request: Request, call_next):
    """Accept public demo traffic only through CloudFront and cap anonymous usage."""
    if request.url.path.startswith("/api/") and settings.cloudfront_origin_secret:
        supplied_secret = request.headers.get("x-polylingual-origin", "")
        if not secrets.compare_digest(supplied_secret, settings.cloudfront_origin_secret):
            return JSONResponse({"detail": "CloudFront origin verification failed."}, status_code=403)
    if settings.public_demo_mode and request.url.path == "/api/v1/tickets/resolve":
        client = request.client.host if request.client else "unknown"
        now = monotonic()
        window = PUBLIC_REQUESTS[client]
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= settings.public_demo_rate_limit:
            return JSONResponse(
                {"detail": "Demo request limit reached. Please try again in a minute."},
                status_code=429,
                headers={"Retry-After": "60"},
            )
        window.append(now)
    return await call_next(request)


async def resolve_and_measure(ticket: TicketRequest) -> TicketResolution:
    with RESOLUTION_LATENCY.time():
        resolution = await service.resolve(ticket)
    TICKETS_TOTAL.labels(resolution.language.value, resolution.status.value).inc()
    TICKET_COST.inc(resolution.cost.estimated_usd)
    return resolution


@app.get("/healthz", tags=["operations"])
async def healthcheck() -> dict[str, str]:
    return {"status": "ok", "provider_mode": settings.provider_mode}


@app.get("/metrics", tags=["operations"], include_in_schema=False)
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/api/v1/tickets/resolve", response_model=TicketResolution, tags=["tickets"])
async def resolve_ticket(ticket: TicketRequest) -> TicketResolution:
    return await resolve_and_measure(ticket)


@app.post("/api/v1/knowledge/documents", status_code=status.HTTP_201_CREATED, tags=["knowledge"])
async def add_knowledge_document(document: KnowledgeDocumentRequest) -> dict[str, str]:
    await service.add_document(document)
    return {"status": "indexed", "title": document.title}


@app.get("/api/v1/metrics/overview", response_model=MetricsOverview, tags=["operations"])
async def metrics_overview() -> MetricsOverview:
    return await service.metrics_overview()


@app.get("/api/v1/tickets/recent", response_model=list[RecentTicket], tags=["tickets"])
async def recent_tickets(limit: int = Query(default=8, ge=1, le=25)) -> list[RecentTicket]:
    return await service.recent_tickets(limit=limit)


@app.post("/api/v1/webhooks/slack", tags=["connectors"])
async def slack_webhook(request: Request) -> JSONResponse:
    raw_body = await verify_slack_request(request, settings)
    payload = json.loads(raw_body)
    if payload.get("type") == "url_verification":
        return JSONResponse({"challenge": payload["challenge"]})
    event = payload.get("event", {})
    if event.get("type") != "message" or event.get("bot_id"):
        return JSONResponse({"status": "ignored"})
    resolution = await resolve_and_measure(ticket_from_slack({**event, "event_id": payload.get("event_id")}))
    return JSONResponse({"status": resolution.status.value, "resolution": resolution.model_dump(mode="json")})


@app.post("/api/v1/webhooks/zendesk", tags=["connectors"])
async def zendesk_webhook(
    request: Request, x_webhook_signature: str | None = Header(default=None)
) -> JSONResponse:
    body = await request.body()
    verify_signature(settings.zendesk_webhook_secret, body, x_webhook_signature)
    resolution = await resolve_and_measure(ticket_from_zendesk(json.loads(body)))
    return JSONResponse({"status": resolution.status.value, "resolution": resolution.model_dump(mode="json")})


@app.post("/api/v1/webhooks/email", tags=["connectors"])
async def email_webhook(
    request: Request, x_email_signature: str | None = Header(default=None)
) -> JSONResponse:
    body = await request.body()
    verify_signature(settings.email_webhook_secret, body, x_email_signature)
    resolution = await resolve_and_measure(ticket_from_email(json.loads(body)))
    return JSONResponse({"status": resolution.status.value, "resolution": resolution.model_dump(mode="json")})


@app.exception_handler(ValueError)
async def invalid_input(_: Request, error: ValueError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(error)})
