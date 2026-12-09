import json
import re
from typing import Any, Dict, Tuple
import httpx
from app.config import get_settings


def _extract_json_block(raw_text: str) -> Dict[str, Any]:
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


def get_provider_status() -> Dict[str, Any]:
    settings = get_settings()
    ollama_ok = False
    try:
        resp = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=1.5)
        ollama_ok = resp.status_code == 200
    except Exception:
        ollama_ok = False

    return {
        "ollama": {"configured_url": settings.ollama_base_url, "model": settings.ollama_model, "reachable": ollama_ok},
        "google_ai_studio": {"configured": bool(settings.gemini_api_key), "model": settings.gemini_model},
        "offline_fallback": {"available": True, "cost": "$0"},
    }


def generate_structured(system_prompt: str, user_prompt: str, fallback_data: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """Tries Ollama (local $0), then Google AI Studio (free tier if key set), else deterministic structured fallback."""
    settings = get_settings()
    combined_prompt = (
        f"{system_prompt}\n\n"
        "Respond strictly with valid JSON matching the requested schema. No prose outside JSON.\n\n"
        f"{user_prompt}"
    )

    try:
        resp = httpx.post(
            f"{settings.ollama_base_url}/api/chat",
            json={
                "model": settings.ollama_model,
                "messages": [
                    {"role": "system", "content": system_prompt + " Output valid JSON only."},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "format": "json",
            },
            timeout=25.0,
        )
        if resp.status_code == 200:
            content = resp.json().get("message", {}).get("content", "")
            parsed = _extract_json_block(content)
            return parsed, f"ollama:{settings.ollama_model}"
    except Exception:
        pass

    if settings.gemini_api_key:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
            resp = httpx.post(
                url,
                params={"key": settings.gemini_api_key},
                json={
                    "contents": [{"parts": [{"text": combined_prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=25.0,
            )
            if resp.status_code == 200:
                candidates = resp.json().get("candidates", [])
                if candidates:
                    text = candidates[0]["content"]["parts"][0]["text"]
                    parsed = _extract_json_block(text)
                    return parsed, f"gemini:{settings.gemini_model}"
        except Exception:
            pass

    return fallback_data, "offline_fallback"
