"""Google Gemini media-generation adapter.

Uses the current Gemini Interactions API for image/video generation. Provider
calls are deliberately isolated here so the application can add another
provider without coupling business workflows to vendor request formats.
"""
from __future__ import annotations

import base64
import os
from typing import Any

import httpx

API_ROOT = "https://generativelanguage.googleapis.com/v1beta"
IMAGE_MODEL_DEFAULT = "gemini-3.1-flash-image"
VIDEO_MODEL_DEFAULT = "gemini-omni-1.2-flash"


class MediaProviderError(RuntimeError):
    """Raised when a media provider is unavailable or rejects a request."""


def _api_key() -> str:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise MediaProviderError("GEMINI_API_KEY is not configured.")
    return key


def _request(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        response = httpx.request(
            method,
            f"{API_ROOT}{path}",
            headers={"x-goog-api-key": _api_key(), "Content-Type": "application/json"},
            json=payload,
            timeout=180.0,
        )
    except httpx.HTTPError as exc:
        raise MediaProviderError(f"Gemini media request failed: {exc}") from exc
    if response.is_error:
        try:
            detail = response.json().get("error", {}).get("message", response.text)
        except ValueError:
            detail = response.text
        raise MediaProviderError(f"Gemini media API ({response.status_code}): {detail}")
    try:
        return response.json()
    except ValueError as exc:
        raise MediaProviderError("Gemini returned an invalid response.") from exc


def generate_image(prompt: str, aspect_ratio: str = "1:1", image_size: str = "1K") -> dict[str, Any]:
    """Generate one image and return its MIME type and base64 payload."""
    model = os.getenv("GEMINI_IMAGE_MODEL", IMAGE_MODEL_DEFAULT).strip()
    result = _request("POST", "/interactions", {
        "model": model,
        "input": [{"type": "text", "text": prompt}],
        "response_format": {
            "type": "image", "mime_type": "image/png",
            "aspect_ratio": aspect_ratio, "image_size": image_size,
        },
        "store": False,
        "stream": False,
    })
    for step in result.get("steps", []):
        for item in step.get("content", []):
            if item.get("type") == "image" and item.get("data"):
                return {
                    "provider": "google_gemini",
                    "model": model,
                    "mime_type": item.get("mime_type", "image/png"),
                    "data": item["data"],
                }
    raise MediaProviderError("Gemini completed without returning an image.")


def generate_video(
    prompt: str,
    aspect_ratio: str = "9:16",
    duration: str = "6s",
    resolution: str = "720p",
    reference_image: str | None = None,
    reference_mime_type: str = "image/jpeg",
) -> dict[str, Any]:
    """Generate a short video; optional reference_image is base64 encoded."""
    model = os.getenv("GEMINI_VIDEO_MODEL", VIDEO_MODEL_DEFAULT).strip()
    inputs: list[dict[str, Any]] = []
    if reference_image:
        inputs.append({
            "type": "image",
            "mime_type": reference_mime_type,
            "data": reference_image,
        })
    inputs.append({"type": "text", "text": prompt})
    result = _request("POST", "/interactions", {
        "model": model,
        "input": inputs,
        "response_format": {
            "type": "video",
            "duration": duration,
            "resolution": resolution,
            "aspect_ratio": aspect_ratio,
        },
        "store": False,
        "stream": False,
    })
    for step in result.get("steps", []):
        for item in step.get("content", []):
            if item.get("type") == "video":
                if item.get("data"):
                    return {
                        "provider": "google_gemini",
                        "model": model,
                        "mime_type": item.get("mime_type", "video/mp4"),
                        "data": item["data"],
                    }
                if item.get("uri"):
                    return {
                        "provider": "google_gemini",
                        "model": model,
                        "mime_type": item.get("mime_type", "video/mp4"),
                        "uri": item["uri"],
                    }
    raise MediaProviderError("Gemini completed without returning a video.")


def decode_media_data(data: str) -> bytes:
    """Strictly decode provider base64 output before writing an asset."""
    try:
        return base64.b64decode(data, validate=True)
    except (ValueError, TypeError) as exc:
        raise MediaProviderError("The media provider returned invalid base64 data.") from exc
