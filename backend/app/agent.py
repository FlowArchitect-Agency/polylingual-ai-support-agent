import logging
import os
from typing import Any, Protocol
from uuid import uuid4

from openai import APIError

from app.config import Settings
from app.schemas import AgentAnswer, Citation, Language, TicketRequest

logger = logging.getLogger(__name__)


class SupportAgent(Protocol):
    async def answer(
        self, ticket: TicketRequest, language: Language, citations: list[Citation]
    ) -> tuple[AgentAnswer, int, int, list[str]]: ...


class MockSupportAgent:
    """Safe deterministic fallback that makes the repository demoable without API keys."""

    async def answer(
        self, ticket: TicketRequest, language: Language, citations: list[Citation]
    ) -> tuple[AgentAnswer, int, int, list[str]]:
        if not citations or citations[0].score < 0.18:
            response = (
                "Je n'ai pas assez d'informations fiables pour repondre. Un agent va examiner votre demande."
                if language == Language.FRENCH
                else "I do not have enough reliable information to answer this. A support specialist will review it."
            )
            return (
                AgentAnswer(
                    answer=response,
                    summary="Insufficient grounded context",
                    confidence=0.35,
                    needs_human=True,
                ),
                0,
                0,
                ["search_knowledge_base", "create_human_escalation"],
            )

        article = citations[0]
        lead = "Bonjour," if language == Language.FRENCH else "Hello,"
        signoff = "Dites-nous si vous avez besoin d'aide supplementaire." if language == Language.FRENCH else "Let us know if you need anything else."
        answer = f"{lead}\n\n{article.excerpt}\n\n{signoff}"
        confidence = min(0.94, round(0.68 + article.score * 0.30, 2))
        return (
            AgentAnswer(
                answer=answer,
                summary=article.title,
                confidence=confidence,
                needs_human=False,
            ),
            140,
            90,
            ["search_knowledge_base"],
        )


def _configure_langsmith(settings: Settings) -> None:
    if not settings.langsmith_tracing:
        return
    os.environ.setdefault("LANGSMITH_TRACING", "true")
    os.environ.setdefault("LANGSMITH_PROJECT", settings.langsmith_project)
    if settings.langsmith_api_key:
        os.environ.setdefault("LANGSMITH_API_KEY", settings.langsmith_api_key)


async def _answer_with_retrieval_tool(
    *,
    llm: Any,
    ticket: TicketRequest,
    language: Language,
    citations: list[Citation],
    tool_choice: str,
    trace_provider: str,
) -> tuple[AgentAnswer, int, int, list[str]]:
    """Run the same auditable retrieval flow for every hosted model provider."""
    from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
    from langchain_core.tools import tool

    context = "\n\n".join(
        f"[{citation.title} | {citation.language.value} | relevance {citation.score}] {citation.excerpt}"
        for citation in citations
    )
    locale = "French" if language == Language.FRENCH else "English"
    system = (
        "You are PolyLingual Support, a careful customer-support agent. "
        f"Reply only in {locale}. Ground every factual statement in the supplied knowledge-base context. "
        "If the context cannot answer the request, set needs_human=true and do not guess. "
        "Do not claim to have performed refunds, cancellations, or account changes."
    )
    messages = [
        SystemMessage(content=system),
        HumanMessage(content=f"Ticket subject: {ticket.subject}\nTicket: {ticket.message}"),
    ]

    @tool
    def search_knowledge_base(query: str) -> str:
        """Retrieve policy and product information relevant to a customer-support question."""
        return context or "No relevant knowledge-base article was found."

    # Retrieval is explicitly required before generation so every answer has an
    # inspectable evidence step in LangSmith and in the returned ticket trace.
    tool_response = await llm.bind_tools(
        [search_knowledge_base], tool_choice=tool_choice
    ).ainvoke(messages)
    tool_messages = [
        ToolMessage(
            content=search_knowledge_base.invoke(call["args"]),
            tool_call_id=call["id"],
        )
        for call in tool_response.tool_calls
        if call["name"] == "search_knowledge_base"
    ]
    structured_response = await llm.with_structured_output(
        AgentAnswer, include_raw=True
    ).ainvoke(messages + [tool_response, *tool_messages])
    answer = structured_response["parsed"]
    raw_response = structured_response["raw"]
    usage = getattr(raw_response, "usage_metadata", {}) or {}
    return (
        answer,
        int(usage.get("input_tokens", 0)),
        int(usage.get("output_tokens", 0)),
        ["search_knowledge_base", f"{trace_provider}_trace:{uuid4().hex[:12]}"],
    )


async def _answer_from_retrieved_context(
    *,
    llm: Any,
    ticket: TicketRequest,
    language: Language,
    citations: list[Citation],
    trace_provider: str,
) -> tuple[AgentAnswer, int, int, list[str]]:
    """Use one function-calling turn after the application's explicit pgvector retrieval.

    The retrieval itself is an application tool: it has already run in the service
    layer and its results are included here as immutable evidence. The model then
    returns a schema-validated resolution through OpenAI-compatible function
    calling, avoiding a second generation turn for routine support questions.
    """
    from langchain_core.messages import HumanMessage, SystemMessage

    context = "\n\n".join(
        f"[{citation.title} | {citation.language.value} | relevance {citation.score}] {citation.excerpt}"
        for citation in citations
    )
    locale = "French" if language == Language.FRENCH else "English"
    system = (
        "You are PolyLingual Support, a careful customer-support agent. "
        f"Reply only in {locale}. Ground every factual statement in the knowledge-base evidence below. "
        "If the evidence cannot answer the request, set needs_human=true and do not guess. "
        "Do not claim to have performed refunds, cancellations, or account changes.\n\n"
        f"Knowledge-base evidence:\n{context or 'No relevant knowledge-base article was found.'}"
    )
    response = await llm.with_structured_output(
        AgentAnswer, method="function_calling", include_raw=True
    ).ainvoke(
        [
            SystemMessage(content=system),
            HumanMessage(content=f"Ticket subject: {ticket.subject}\nTicket: {ticket.message}"),
        ]
    )
    answer = response["parsed"]
    if answer is None:
        raise ValueError("The model did not return a structured support resolution.")
    usage = getattr(response["raw"], "usage_metadata", {}) or {}
    return (
        answer,
        int(usage.get("input_tokens", 0)),
        int(usage.get("output_tokens", 0)),
        ["search_knowledge_base", f"{trace_provider}_trace:{uuid4().hex[:12]}"],
    )


def _model_unavailable_resolution(language: Language, citations: list[Citation]) -> AgentAnswer:
    """Return a grounded human-handoff response when an external model is unavailable."""
    source = citations[0].title if citations else None
    if language == Language.FRENCH:
        answer = (
            "Le service de reponse automatisee est temporairement indisponible. "
            "Votre dossier a ete transmis a un specialiste du support."
        )
        if source:
            answer += f" La politique pertinente identifiee est : {source}."
        summary = "Service IA indisponible — revue humaine demandee"
    else:
        answer = (
            "The automated response service is temporarily unavailable. "
            "Your case has been routed to a support specialist for review."
        )
        if source:
            answer += f" The relevant policy identified was: {source}."
        summary = "AI service unavailable — human review requested"
    return AgentAnswer(answer=answer, summary=summary, confidence=0.0, needs_human=True)


class ClaudeSupportAgent:
    """LangChain + Claude implementation with explicit RAG tool calling and structured output."""

    def __init__(self, settings: Settings) -> None:
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when PROVIDER_MODE=anthropic")
        self.settings = settings

    async def answer(
        self, ticket: TicketRequest, language: Language, citations: list[Citation]
    ) -> tuple[AgentAnswer, int, int, list[str]]:
        from langchain_anthropic import ChatAnthropic

        _configure_langsmith(self.settings)
        llm = ChatAnthropic(
            model=self.settings.anthropic_model,
            api_key=self.settings.anthropic_api_key,
            temperature=0,
            max_tokens=700,
        )
        return await _answer_with_retrieval_tool(
            llm=llm,
            ticket=ticket,
            language=language,
            citations=citations,
            tool_choice="any",
            trace_provider="claude",
        )


class NvidiaGlmSupportAgent:
    """NVIDIA NIM implementation for OpenAI-compatible GLM 5.2 inference."""

    def __init__(self, settings: Settings) -> None:
        if not settings.nvidia_api_key:
            raise ValueError("NVIDIA_API_KEY is required when PROVIDER_MODE=nvidia")
        self.settings = settings

    async def answer(
        self, ticket: TicketRequest, language: Language, citations: list[Citation]
    ) -> tuple[AgentAnswer, int, int, list[str]]:
        from langchain_openai import ChatOpenAI

        _configure_langsmith(self.settings)
        llm = ChatOpenAI(
            model=self.settings.nvidia_model,
            api_key=self.settings.nvidia_api_key,
            base_url=self.settings.nvidia_base_url,
            temperature=0,
            max_tokens=self.settings.nvidia_max_tokens,
            timeout=self.settings.nvidia_request_timeout_seconds,
            max_retries=0,
            extra_body={
                "stream": False,
                "chat_template_kwargs": {"enable_thinking": self.settings.nvidia_enable_thinking},
            },
        )
        try:
            return await _answer_from_retrieved_context(
                llm=llm,
                ticket=ticket,
                language=language,
                citations=citations,
                trace_provider="nvidia_glm",
            )
        except (APIError, ValueError) as error:
            # NVIDIA's prototype endpoint can occasionally queue beyond the public-demo SLA.
            # Preserve the RAG evidence and route safely instead of leaving a visitor waiting.
            logger.warning("NVIDIA support generation unavailable: %s", type(error).__name__)
            return (
                _model_unavailable_resolution(language, citations),
                0,
                0,
                ["search_knowledge_base", "nvidia_glm_unavailable"],
            )


def build_agent(settings: Settings) -> SupportAgent:
    if settings.provider_mode == "anthropic":
        return ClaudeSupportAgent(settings)
    if settings.provider_mode == "nvidia":
        return NvidiaGlmSupportAgent(settings)
    return MockSupportAgent()
