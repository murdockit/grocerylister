"""All LLM-provider-specific details are isolated here so the provider can be
swapped later without touching jobs/score.py.

Currently backed by Google Gemini (google-genai SDK), using structured JSON
output (response_mime_type="application/json" + response_schema) rather than
a forced tool call — Gemini's equivalent guarantee of parseable output.
Verify the exact model id against https://ai.google.dev/gemini-api/docs/models
at deploy time; "gemini-flash-latest" is Google's auto-updating alias for the
current GA flash-tier model (pin GEMINI_MODEL to a dated id for stability).
"""
from __future__ import annotations

import logging
import time
from typing import Protocol

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class DealScore(BaseModel):
    upc: str
    score: int
    reason: str


class LLMError(Exception):
    """Raised when the LLM call fails (including after exhausting retries)."""


class LLMClient(Protocol):
    def score_deals(self, prompt: str) -> list[DealScore]: ...


class GeminiClient:
    """Gemini implementation of LLMClient. Swap this out (and only this) to
    change providers - jobs/score.py only depends on the LLMClient protocol."""

    def __init__(self, settings: Settings | None = None, client: "genai.Client | None" = None) -> None:
        self.settings = settings or get_settings()
        self._client = client or genai.Client(api_key=self.settings.gemini_api_key)

    def score_deals(self, prompt: str, max_attempts: int = 4) -> list[DealScore]:
        """Structured-output request. Retries on 429 (free-tier rate limit)
        with exponential backoff; raises LLMError on any other failure."""
        last_exc: Exception | None = None
        for attempt in range(max_attempts):
            try:
                response = self._client.models.generate_content(
                    model=self.settings.gemini_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=list[DealScore],
                    ),
                )
            except errors.APIError as exc:
                last_exc = exc
                if exc.code == 429 and attempt < max_attempts - 1:
                    delay = 2 ** attempt
                    logger.warning(
                        "Gemini rate limited (attempt %d/%d); retrying in %ds",
                        attempt + 1, max_attempts, delay,
                    )
                    time.sleep(delay)
                    continue
                raise LLMError(f"Gemini API error {exc.code}: {exc.message}") from exc

            if response.parsed is None:
                raise LLMError(f"Gemini returned no parseable output: {response.text!r}")
            return response.parsed

        raise LLMError(f"Gemini API failed after {max_attempts} attempts") from last_exc
