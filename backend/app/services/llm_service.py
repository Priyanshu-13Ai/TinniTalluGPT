"""LLM service abstraction — all Groq calls go through here."""

from __future__ import annotations
import json
import logging
from typing import AsyncIterator, Optional

from groq import AsyncGroq
from groq.types.chat import ChatCompletion

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class LLMService:
    """Clean abstraction over the Groq API.

    Primary model: `GROQ_MODEL`
    Fast utility model: `GROQ_FAST_MODEL`
    """

    def __init__(self) -> None:
        if not settings.groq_api_key:
            raise ValueError("GROQ_API_KEY is not configured. Please set it in your .env file.")
        self._client = AsyncGroq(
            api_key=settings.groq_api_key,
            timeout=settings.groq_timeout_seconds,
            max_retries=2,
        )

    async def complete(
        self,
        messages: list[dict],
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: Optional[dict] = None,
        model: str | None = None,
    ) -> str:
        """Non-streaming completion. Returns full response text."""
        kwargs: dict = {
            "model": model or settings.groq_model,
            "messages": messages,
            "temperature": temperature if temperature is not None else settings.groq_temperature,
            "max_tokens": max_tokens if max_tokens is not None else settings.groq_max_tokens,
        }
        if response_format:
            kwargs["response_format"] = response_format

        try:
            response: ChatCompletion = await self._client.chat.completions.create(**kwargs)
            return response.choices[0].message.content or ""
        except Exception as exc:
            logger.error("Groq completion error: %s", exc)
            raise

    async def stream(
        self,
        messages: list[dict],
        temperature: float | None = None,
        max_tokens: int | None = None,
        model: str | None = None,
    ) -> AsyncIterator[str]:
        """Streaming completion. Yields text chunks."""
        try:
            stream = await self._client.chat.completions.create(
                model=model or settings.groq_model,
                messages=messages,
                temperature=temperature if temperature is not None else settings.groq_temperature,
                max_tokens=max_tokens if max_tokens is not None else settings.groq_max_tokens,
                stream=True,
            )
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except Exception as exc:
            logger.error("Groq stream error: %s", exc)
            raise

    async def detect_intent(self, message: str, has_documents: bool, recent_intents: list[str]) -> str:
        """Classify user intent using the fast Groq model."""
        from app.prompts.templates import INTENT_DETECTION_PROMPT
        prompt = INTENT_DETECTION_PROMPT.format(
            message=message,
            has_documents=has_documents,
            recent_intents=", ".join(recent_intents[-3:]) if recent_intents else "none",
        )
        try:
            result = await self.complete(
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=20,
                model=settings.groq_fast_model,
            )
            intent = result.strip().upper()
            valid_intents = {
                "GENERAL_CHAT", "PDF_QA", "PDF_SUMMARY", "PDF_EXTRACTION",
                "EMAIL_DRAFT", "EMAIL_REWRITE", "APPLICATION_GENERATION",
                "COVER_LETTER", "JOB_DESCRIPTION_ANALYSIS", "TEXT_REWRITE",
                "TEXT_SUMMARY", "SMALL_TASK", "UNKNOWN",
            }
            return intent if intent in valid_intents else "UNKNOWN"
        except Exception:
            return "UNKNOWN"

    async def complete_json(self, messages: list[dict], max_tokens: int = 2048) -> dict:
        """Complete and parse JSON response with one retry on failure."""
        raw = await self.complete(messages, max_tokens=max_tokens)
        try:
            cleaned = raw.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0]
            return json.loads(cleaned)
        except json.JSONDecodeError:
            logger.warning("JSON parse failed, retrying with correction prompt")
            correction_messages = messages + [
                {"role": "assistant", "content": raw},
                {"role": "user", "content": "Your response was not valid JSON. Please return ONLY a valid JSON object."},
            ]
            raw2 = await self.complete(correction_messages, max_tokens=max_tokens)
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
