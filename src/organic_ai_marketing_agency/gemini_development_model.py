
"""Google Gemini adapter for the controlled development worker.

Uses the standard library only. The API key is read from the environment.
Code sharing with Google must be explicitly enabled.
"""

from __future__ import annotations

import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_MODEL = "gemini-3.8-flash"
MAX_RESPONSE_BYTES = 5_000_000


class GeminiDevelopmentModelError(RuntimeError):
    """Raised when Gemini cannot safely provide a response."""


class GeminiDevelopmentModel:
    """Implement the DevelopmentModel interface using Gemini."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: int = 90,
        allow_code_sharing: bool | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self.model = model or os.getenv("GEMINI_MODEL", DEFAULT_MODEL)

        if allow_code_sharing is None:
            allow_code_sharing = (
                os.getenv("GEMINI_ALLOW_CODE_TO_GOOGLE", "").lower()
                == "true"
            )

        if not allow_code_sharing:
            raise GeminiDevelopmentModelError(
                "Code sharing is disabled. Explicit approval is required."
            )

        if not self.api_key:
            raise GeminiDevelopmentModelError(
                "GEMINI_API_KEY is not configured."
            )

        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", self.model):
            raise GeminiDevelopmentModelError(
                "The configured Gemini model name is invalid."
            )

        if not 1 <= timeout_seconds <= 300:
            raise ValueError("Timeout must be between 1 and 300 seconds.")

        self.timeout_seconds = timeout_seconds

    def generate(self, prompt: str) -> str:
        """Send one stateless generation request and return its text."""

        if not isinstance(prompt, str) or not prompt.strip():
            raise GeminiDevelopmentModelError(
                "A non-empty prompt is required."
            )

        url = (
            "https://generativelanguage.googleapis.com/v1beta/"
            f"models/{self.model}:generateContent"
        )

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "responseMimeType": "application/json",
                "temperature": 0.1,
                "maxOutputTokens": 16384,
            },
        }

        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urlopen(
                request,
                timeout=self.timeout_seconds,
            ) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)

        except HTTPError as exc:
            raise GeminiDevelopmentModelError(
                f"Gemini API returned HTTP {exc.code}."
            ) from None
        except (URLError, TimeoutError, OSError):
            raise GeminiDevelopmentModelError(
                "Gemini API request failed or timed out."
            ) from None

        if len(raw) > MAX_RESPONSE_BYTES:
            raise GeminiDevelopmentModelError(
                "Gemini response exceeded the permitted size."
            )

        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise GeminiDevelopmentModelError(
                "Gemini returned an invalid API response."
            ) from None

        candidates = data.get("candidates", [])
        if not candidates:
            raise GeminiDevelopmentModelError(
                "Gemini returned no response candidates."
            )

        candidate = candidates[0]
        finish_reason = candidate.get("finishReason")

        if finish_reason not in (None, "STOP"):
            raise GeminiDevelopmentModelError(
                f"Gemini did not complete the response: {finish_reason}."
            )

        parts = candidate.get("content", {}).get("parts", [])
        text_parts = [
            part["text"]
            for part in parts
            if isinstance(part, dict)
            and isinstance(part.get("text"), str)
        ]

        result = "".join(text_parts)

        if not result.strip():
            raise GeminiDevelopmentModelError(
                "Gemini returned no usable text."
            )

        return result
