"""Validated connector adapters. Keep provider credentials and signing secrets in the runtime env."""

import hashlib
import hmac
import time
from typing import Any

from fastapi import HTTPException, Request, status

from app.config import Settings
from app.schemas import TicketChannel, TicketRequest


def verify_signature(secret: str, body: bytes, signature: str | None) -> None:
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature")


async def verify_slack_request(request: Request, settings: Settings) -> bytes:
    body = await request.body()
    timestamp = request.headers.get("x-slack-request-timestamp", "")
    signature = request.headers.get("x-slack-signature", "")
    try:
        if abs(time.time() - int(timestamp)) > 60 * 5:
            raise ValueError
    except ValueError as error:
        raise HTTPException(status_code=401, detail="Stale Slack request") from error
    base = f"v0:{timestamp}:".encode() + body
    expected = "v0=" + hmac.new(
        settings.slack_signing_secret.encode(), base, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="Invalid Slack signature")
    return body


def ticket_from_slack(event: dict[str, Any]) -> TicketRequest:
    return TicketRequest(
        ticket_id=f"slack_{event.get('event_id', event.get('ts', 'unknown'))}",
        subject="Slack support request",
        message=str(event.get("text", "")),
        channel=TicketChannel.SLACK,
        metadata={"channel_id": str(event.get("channel", "")), "user_id": str(event.get("user", ""))},
    )


def ticket_from_zendesk(payload: dict[str, Any]) -> TicketRequest:
    ticket = payload.get("ticket", payload)
    return TicketRequest(
        ticket_id=f"zendesk_{ticket.get('id', 'unknown')}",
        subject=str(ticket.get("subject", "Zendesk support request")),
        message=str(ticket.get("description", ticket.get("comment", ""))),
        channel=TicketChannel.ZENDESK,
        customer_email=ticket.get("requester", {}).get("email"),
    )


def ticket_from_email(payload: dict[str, Any]) -> TicketRequest:
    return TicketRequest(
        ticket_id=f"email_{payload.get('message_id', 'unknown')}",
        subject=str(payload.get("subject", "Email support request")),
        message=str(payload.get("text", payload.get("body", ""))),
        channel=TicketChannel.EMAIL,
        customer_email=payload.get("from"),
    )

