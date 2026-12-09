"""LLM service abstraction — powered by LangChain ChatGroq."""

from __future__ import annotations
import json
import logging
from typing import AsyncIterator, Literal, Optional, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.config import get_settings
from app.prompts.templates import INTENT_DETECTION_PROMPT_TEMPLATE

logger = logging.getLogger(__name__)

VALID_INTENTS = {
    "GENERAL_CHAT", "PDF_QA", "PDF_SUMMARY", "PDF_EXTRACTION",
    "EMAIL_DRAFT", "EMAIL_REWRITE", "APPLICATION_GENERATION",
    "COVER_LETTER", "JOB_DESCRIPTION_ANALYSIS", "TEXT_REWRITE",
    "TEXT_SUMMARY", "SMALL_TASK", "UNKNOWN",
}


class IntentClassification(BaseModel):
    intent: Literal[
        "GENERAL_CHAT", "PDF_QA", "PDF_SUMMARY", "PDF_EXTRACTION",
        "EMAIL_DRAFT", "EMAIL_REWRITE", "APPLICATION_GENERATION",
        "COVER_LETTER", "JOB_DESCRIPTION_ANALYSIS", "TEXT_REWRITE",
        "TEXT_SUMMARY", "SMALL_TASK", "UNKNOWN",
    ] = Field(description="The single best matching intent category.")


def to_langchain_messages(messages: Sequence[dict | BaseMessage]) -> list[BaseMessage]:
    """Convert OpenAI-style {role, content} dicts into LangChain BaseMessage objects."""
    converted: list[BaseMessage] = []
    for msg in messages:
        if isinstance(msg, BaseMessage):
            converted.append(msg)
            continue
        role = (msg.get("role") or "user").lower()
        content = msg.get("content") or ""
        if role == "system":
            converted.append(SystemMessage(content=content))
        elif role == "assistant":
            converted.append(AIMessage(content=content))
        else:
            converted.append(HumanMessage(content=content))
    return converted


class LLMService:
    """Clean LangChain ChatGroq abstraction.

    Primary model: `GROQ_MODEL`
    Fast utility model: `GROQ_FAST_MODEL`
    """

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.groq_api_key:
            raise ValueError("GROQ_API_KEY is not configured. Please set it in your .env file.")
        self._api_key = settings.groq_api_key
        self._default_model = settings.groq_model
        self._fast_model = settings.groq_fast_model
        self._default_temperature = settings.groq_temperature
        self._default_max_tokens = settings.groq_max_tokens
        self._timeout = settings.groq_timeout_seconds

    def get_chat_model(
        self,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ):
        """Build a configured LangChain ChatGroq instance."""
        from langchain_groq import ChatGroq

        return ChatGroq(
            api_key=self._api_key,
            model=model or self._default_model,
            temperature=temperature if temperature is not None else self._default_temperature,
            max_tokens=max_tokens if max_tokens is not None else self._default_max_tokens,
            timeout=self._timeout,
            max_retries=2,
        )

    async def complete(
        self,
        messages: Sequence[dict | BaseMessage],
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: Optional[dict] = None,
        model: str | None = None,
    ) -> str:
        """Non-streaming completion via ChatGroq.ainvoke(). Returns full response text."""
        lc_messages = to_langchain_messages(messages)
        llm = self.get_chat_model(model=model, temperature=temperature, max_tokens=max_tokens)
        if response_format:
            llm = llm.bind(response_format=response_format)

        try:
            response = await llm.ainvoke(lc_messages)
            content = response.content
            if isinstance(content, list):
                return "".join(str(part.get("text", part)) if isinstance(part, dict) else str(part) for part in content)
            return str(content or "")
        except Exception as exc:
            logger.error("LangChain ChatGroq completion error: %s", exc)
            raise

    async def stream(
        self,
        messages: Sequence[dict | BaseMessage],
        temperature: float | None = None,
        max_tokens: int | None = None,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        """Streaming completion via ChatGroq.astream(). Yields text chunks incrementally."""
        lc_messages = to_langchain_messages(messages)
        llm = self.get_chat_model(model=model, temperature=temperature, max_tokens=max_tokens)
        try:
            async for chunk in llm.astream(lc_messages):
                text = chunk.content
                if isinstance(text, list):
                    text = "".join(str(part.get("text", part)) if isinstance(part, dict) else str(part) for part in text)
                if text:
                    yield str(text)
        except Exception as exc:
            logger.error("LangChain ChatGroq stream error: %s", exc)
            raise

    async def detect_intent(self, message: str, has_documents: bool, recent_intents: list[str]) -> str:
        """Classify user intent using LangChain ChatPromptTemplate + fast ChatGroq model."""
        prompt_value = await INTENT_DETECTION_PROMPT_TEMPLATE.ainvoke({
            "message": message,
            "has_documents": has_documents,
            "recent_intents": ", ".join(recent_intents[-3:]) if recent_intents else "none",
        })
        fast_llm = self.get_chat_model(model=self._fast_model, temperature=0.0, max_tokens=64)

        # Primary: structured Pydantic parsing
        try:
            structured_llm = fast_llm.with_structured_output(IntentClassification)
            parsed: IntentClassification = await structured_llm.ainvoke(prompt_value.to_messages())
            if parsed and parsed.intent in VALID_INTENTS:
                return parsed.intent
        except Exception as structured_exc:
            logger.debug("Structured intent detection fallback triggered: %s", structured_exc)

        # Fallback: plain text classification
        try:
            res = await fast_llm.ainvoke(prompt_value.to_messages())
            intent = str(res.content or "").strip().upper()
            for valid in VALID_INTENTS:
                if valid in intent:
                    return valid if intent not in VALID_INTENTS else intent
            return intent if intent in VALID_INTENTS else "UNKNOWN"
        except Exception as exc:
            logger.warning("Intent detection failed: %s", exc)
            return "UNKNOWN"

    async def complete_json(self, messages: Sequence[dict | BaseMessage], max_tokens: int = 2048) -> dict:
        """Complete and parse JSON response with one correction retry on failure."""
        raw = await self.complete(messages, max_tokens=max_tokens)
        try:
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0]
            return json.loads(cleaned)
        except json.JSONDecodeError:
            logger.warning("JSON parse failed, retrying with correction prompt")
            lc_messages = to_langchain_messages(messages) + [
                AIMessage(content=raw),
                HumanMessage(content="Your response was not valid JSON. Please return ONLY a valid JSON object."),
            ]
            raw2 = await self.complete(lc_messages, max_tokens=max_tokens)
            cleaned2 = raw2.strip()
            if cleaned2.startswith("```"):
                cleaned2 = cleaned2.split("\n", 1)[1].rsplit("```", 1)[0]
            return json.loads(cleaned2)


_llm_service: LLMService | None = None


def get_llm_service() -> LLMService:
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service
