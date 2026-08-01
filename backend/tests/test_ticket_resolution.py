import hashlib
import hmac
import time

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.agent import (
    MockSupportAgent,
    NvidiaGlmSupportAgent,
    _model_unavailable_resolution,
    build_agent,
)
from app.api import invalid_input
from app.config import Settings
from app.integrations import (
    ticket_from_email,
    ticket_from_slack,
    ticket_from_zendesk,
    verify_signature,
    verify_slack_request,
)
from app.rag import InMemoryKnowledgeBase
from app.schemas import Language, ResolutionStatus, TicketRequest
from app.services import SupportService


@pytest.fixture
def service() -> SupportService:
    return SupportService(Settings(provider_mode="mock"), MockSupportAgent())


@pytest.mark.asyncio
async def test_resolves_french_delivery_ticket(service: SupportService) -> None:
    resolution = await service.resolve(
        TicketRequest(subject="Ou est ma commande ?", message="Bonjour, je cherche le suivi de livraison.")
    )
    assert resolution.language == Language.FRENCH
    assert resolution.status == ResolutionStatus.AUTO_RESOLVED
    assert resolution.confidence >= 0.78
    assert resolution.citations
    assert "search_knowledge_base" in resolution.actions_taken


@pytest.mark.asyncio
async def test_escalates_unknown_request(service: SupportService) -> None:
    resolution = await service.resolve(
        TicketRequest(subject="Legal request", message="Please provide the signed audit agreement.")
    )
    assert resolution.status == ResolutionStatus.NEEDS_HUMAN
    assert "create_human_escalation" in resolution.actions_taken


@pytest.mark.asyncio
async def test_overview_aggregates_completed_cases(service: SupportService) -> None:
    await service.resolve(TicketRequest(subject="Where is my order?", message="I need delivery tracking."))
    await service.resolve(TicketRequest(subject="Legal request", message="Please provide the signed agreement."))

    overview = await service.metrics_overview()

    assert overview.tickets_processed == 2
    assert overview.auto_resolved == 1
    assert overview.human_review == 1
    assert overview.language_breakdown == {"en": 2}
    recent = await service.recent_tickets()
    assert len(recent) == 2
    assert recent[0].subject == "Legal request"


def test_selects_nvidia_glm_adapter_and_marks_the_free_endpoint_as_zero_cost() -> None:
    settings = Settings(provider_mode="nvidia", nvidia_api_key="test-key")

    assert isinstance(build_agent(settings), NvidiaGlmSupportAgent)
    assert settings.effective_token_costs == (0.0, 0.0)
    assert settings.nvidia_enable_thinking is False
    assert settings.nvidia_request_timeout_seconds == 35


def test_nvidia_outage_routes_a_grounded_case_to_human_review() -> None:
    citation = InMemoryKnowledgeBase().search("Where is my order?", Language.ENGLISH)[0]

    answer = _model_unavailable_resolution(Language.ENGLISH, [citation])

    assert answer.needs_human is True
    assert answer.confidence == 0
    assert citation.title in answer.answer


def test_delivery_queries_prioritize_the_matching_policy_in_both_languages() -> None:
    knowledge_base = InMemoryKnowledgeBase()

    english = knowledge_base.search("Where is my order tracking link?", Language.ENGLISH)
    french = knowledge_base.search("Où est le suivi de ma commande ?", Language.FRENCH)

    assert english[0].title == "Shipping and delivery"
    assert french[0].title == "Livraison et suivi"


def test_signed_webhook_adapters_convert_external_cases_to_tickets() -> None:
    body = b'{"ticket":{"id":42,"subject":"Refund request","description":"I need help"}}'
    signature = hmac.new(b"zendesk-secret", body, hashlib.sha256).hexdigest()

    verify_signature("zendesk-secret", body, signature)
    with pytest.raises(HTTPException, match="Invalid webhook signature"):
        verify_signature("zendesk-secret", body, "forged")

    slack_ticket = ticket_from_slack(
        {"event_id": "evt_1", "text": "Need delivery help", "channel": "C123", "user": "U123"}
    )
    zendesk_ticket = ticket_from_zendesk(
        {"ticket": {"id": 42, "subject": "Refund request", "description": "I need help"}}
    )
    email_ticket = ticket_from_email(
        {"message_id": "message_1", "subject": "Account access", "text": "Reset help", "from": "a@example.com"}
    )

    assert (slack_ticket.channel.value, slack_ticket.ticket_id) == ("slack", "slack_evt_1")
    assert (zendesk_ticket.channel.value, zendesk_ticket.ticket_id) == ("zendesk", "zendesk_42")
    assert (email_ticket.channel.value, email_ticket.ticket_id) == ("email", "email_message_1")


@pytest.mark.asyncio
async def test_slack_signature_verification_accepts_current_request() -> None:
    body = b'{"type":"url_verification"}'
    timestamp = str(int(time.time()))
    signature = "v0=" + hmac.new(
        b"slack-secret", f"v0:{timestamp}:".encode() + body, hashlib.sha256
    ).hexdigest()

    async def receive() -> dict[str, object]:
        return {"type": "http.request", "body": body, "more_body": False}

    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/webhooks/slack",
            "headers": [
                (b"x-slack-request-timestamp", timestamp.encode()),
                (b"x-slack-signature", signature.encode()),
            ],
        },
        receive=receive,
    )

    assert await verify_slack_request(request, Settings(slack_signing_secret="slack-secret")) == body


@pytest.mark.asyncio
async def test_value_errors_are_returned_as_safe_client_responses() -> None:
    request = Request({"type": "http", "method": "POST", "path": "/api/v1/tickets/resolve"})

    response = await invalid_input(request, ValueError("Ticket payload could not be processed."))

    assert response.status_code == 400
    assert response.body == b'{"detail":"Ticket payload could not be processed."}'
