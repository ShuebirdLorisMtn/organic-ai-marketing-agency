
import json
from io import BytesIO
from urllib.request import Request

import pytest

from organic_ai_marketing_agency.gemini_development_model import (
    GeminiDevelopmentModel,
    GeminiDevelopmentModelError,
)


def make_model():
    return GeminiDevelopmentModel(
        api_key="test-key",
        allow_code_sharing=True,
    )


def test_code_sharing_must_be_explicitly_enabled():
    with pytest.raises(GeminiDevelopmentModelError):
        GeminiDevelopmentModel(api_key="test-key")


def test_api_key_is_required():
    with pytest.raises(GeminiDevelopmentModelError):
        GeminiDevelopmentModel(
            api_key="",
            allow_code_sharing=True,
        )


def test_invalid_model_name_is_rejected():
    with pytest.raises(GeminiDevelopmentModelError):
        GeminiDevelopmentModel(
            api_key="test-key",
            model="../invalid",
            allow_code_sharing=True,
        )


def test_generate_returns_gemini_text(monkeypatch):
    response_data = {
        "candidates": [
            {
                "finishReason": "STOP",
                "content": {
                    "parts": [
                        {"text": '{"task_id":"test-001",'},
                        {"text": '"changes":[]}'},
                    ]
                },
            }
        ]
    }

    captured = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return BytesIO(json.dumps(response_data).encode("utf-8"))

    monkeypatch.setattr(
        "organic_ai_marketing_agency.gemini_development_model.urlopen",
        fake_urlopen,
    )

    result = make_model().generate("Create a safe code proposal.")

    assert result == '{"task_id":"test-001","changes":[]}'
    assert captured["timeout"] == 90

    request = captured["request"]
    assert isinstance(request, Request)
    assert request.get_header("X-goog-api-key") == "test-key"
    assert "test-key" not in request.full_url


def test_generate_rejects_empty_prompt():
    with pytest.raises(GeminiDevelopmentModelError):
        make_model().generate(" ")


def test_generate_rejects_incomplete_response(monkeypatch):
    response_data = {
        "candidates": [
            {
                "finishReason": "MAX_TOKENS",
                "content": {"parts": [{"text": "{}"}]},
            }
        ]
    }

    monkeypatch.setattr(
        "organic_ai_marketing_agency.gemini_development_model.urlopen",
        lambda request, timeout: BytesIO(
            json.dumps(response_data).encode("utf-8")
        ),
    )

    with pytest.raises(GeminiDevelopmentModelError):
        make_model().generate("Return JSON.")


def test_generate_rejects_missing_candidates(monkeypatch):
    monkeypatch.setattr(
        "organic_ai_marketing_agency.gemini_development_model.urlopen",
        lambda request, timeout: BytesIO(b'{"candidates":[]}'),
    )

    with pytest.raises(GeminiDevelopmentModelError):
        make_model().generate("Return JSON.")
