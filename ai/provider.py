"""Modular AI provider abstraction with Google Gemini default implementation."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

from config import AIConfig


class AIProviderError(Exception):
    """Raised when an AI provider fails, times out, or hits quota limits."""

    def __init__(self, message: str, *, is_rate_limit: bool = False) -> None:
        super().__init__(message)
        self.is_rate_limit = is_rate_limit


class BaseAIProvider(ABC):
    """Abstract interface allowing AI backends (Gemini, OpenAI, etc.) to be swapped cleanly."""

    provider_name: str = "base"

    @abstractmethod
    async def generate_reply(
        self,
        *,
        system_prompt: str,
        messages: List[Dict[str, str]],
    ) -> str:
        """Generate an assistant reply from system instructions and chat turns."""


class GeminiProvider(BaseAIProvider):
    """Google Gemini provider backed by the official google-genai async SDK."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: Optional[str],
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._client = None

    def _get_client(self):
        if not self._api_key:
            raise AIProviderError("AI_API_KEY is not configured.")
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    async def generate_reply(
        self,
        *,
        system_prompt: str,
        messages: List[Dict[str, str]],
    ) -> str:
        client = self._get_client()
        from google.genai import types

        formatted_turns = []
        for turn in messages:
            role_label = "User" if turn.get("role") == "user" else "Assistant"
            formatted_turns.append(f"{role_label}: {turn.get('content', '')}")
        prompt_payload = "\n".join(formatted_turns)

        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(
                    model=self.model,
                    contents=prompt_payload,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.6,
                        max_output_tokens=450,
                    ),
                ),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise AIProviderError("Gemini API request timed out.") from exc
        except Exception as exc:
            err_text = str(exc)
            is_rl = "429" in err_text or "quota" in err_text.lower() or "resource_exhausted" in err_text.lower()
            raise AIProviderError(
                "Gemini API rate/quota limit reached." if is_rl else f"Gemini API error: {type(exc).__name__}",
                is_rate_limit=is_rl,
            ) from exc

        text = (getattr(response, "text", None) or "").strip()
        if not text:
            raise AIProviderError("Gemini returned an empty response.")
        return text


class OpenAIProvider(BaseAIProvider):
    """Optional OpenAI-compatible provider adapter (used only when AI_PROVIDER=openai)."""

    provider_name = "openai"

    def __init__(
        self,
        *,
        api_key: Optional[str],
        model: str = "gpt-4o-mini",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._client = None

    async def generate_reply(
        self,
        *,
        system_prompt: str,
        messages: List[Dict[str, str]],
    ) -> str:
        if not self._api_key:
            raise AIProviderError("AI_API_KEY is not configured for OpenAI provider.")
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise AIProviderError("The 'openai' package is not installed in this environment.") from exc

        if self._client is None:
            self._client = AsyncOpenAI(api_key=self._api_key, timeout=self.timeout_seconds)

        payload = [{"role": "system", "content": system_prompt}, *messages]
        try:
            completion = await self._client.chat.completions.create(
                model=self.model,
                messages=payload,  # type: ignore[arg-type]
                max_tokens=450,
                temperature=0.6,
            )
        except Exception as exc:
            err_text = str(exc)
            is_rl = "429" in err_text or "rate" in err_text.lower()
            raise AIProviderError(f"OpenAI API error: {type(exc).__name__}", is_rate_limit=is_rl) from exc

        text = (completion.choices[0].message.content or "").strip()
        if not text:
            raise AIProviderError("OpenAI returned an empty response.")
        return text


def create_ai_provider(ai_config: AIConfig) -> BaseAIProvider:
    """Factory creating the configured AI provider."""
    provider_key = ai_config.provider.strip().lower()
    if provider_key == "openai":
        return OpenAIProvider(api_key=ai_config.api_key, model=ai_config.model)
    return GeminiProvider(api_key=ai_config.api_key, model=ai_config.model)

