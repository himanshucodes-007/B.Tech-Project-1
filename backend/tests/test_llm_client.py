import asyncio
import httpx
import pytest

from app.core.config import get_settings
from app.services.extraction.llm_client import LLMClient, LLMUnavailableError


def test_gemini_missing_key_raises_unavailable(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    try:
        client = LLMClient()
        with pytest.raises(LLMUnavailableError):
            asyncio.run(
                client.complete_text(system_prompt="sys", user_prompt="hello")
            )
    finally:
        get_settings.cache_clear()


def test_gemini_uses_header_key_and_json_mime_type(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    captured: dict = {}

    class FakeResponse:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "internal thought", "thought": True},
                                {"text": '{"metadata": {"patient_name": "Asha"}, "items": []}'},
                            ]
                        }
                    }
                ]
            }

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["headers"] = headers or {}
            captured["json"] = json or {}
            return FakeResponse()

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    try:
        client = LLMClient()
        result = asyncio.run(
            client.complete_json(system_prompt="Extract JSON", user_prompt="Sample page")
        )
        assert result["metadata"]["patient_name"] == "Asha"
        assert "key=" not in captured["url"]
        assert captured["url"].endswith("/models/gemini-3.5-flash-lite:generateContent")
        assert captured["headers"].get("x-goog-api-key") == "test-fake-gemini-key"
        assert captured["json"]["generationConfig"]["responseMimeType"] == "application/json"
    finally:
        get_settings.cache_clear()
