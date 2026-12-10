import json
import re
import httpx

from app.core.config import get_settings


class LLMUnavailableError(RuntimeError):
    """Raised when configured LLM provider is unreachable or disabled."""


class LLMClient:
    """Configurable LLM client supporting Ollama, OpenAI-compatible, Gemini, and mock modes."""

    def __init__(self) -> None:
        self.settings = get_settings()

    async def complete_json(self, *, system_prompt: str, user_prompt: str, timeout: float = 45.0) -> dict:
        provider = self.settings.llm_provider.lower().strip()
        if provider == "mock":
            raise LLMUnavailableError("LLM_PROVIDER is set to mock.")

        if provider in {"ollama", "openai"}:
            return await self._call_openai_compatible(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                timeout=timeout,
            )
        if provider == "gemini":
            return await self._call_gemini(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                timeout=timeout,
            )
        raise LLMUnavailableError(f"Unsupported LLM_PROVIDER: {provider}")

    async def complete_text(self, *, system_prompt: str, user_prompt: str, timeout: float = 45.0) -> str:
        provider = self.settings.llm_provider.lower().strip()
        if provider == "mock":
            raise LLMUnavailableError("LLM_PROVIDER is set to mock.")
        if provider in {"ollama", "openai"}:
            base = self.settings.llm_base_url.rstrip("/")
            headers = {"Content-Type": "application/json"}
            if self.settings.llm_api_key:
                headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"
            payload = {
                "model": self.settings.llm_model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.1,
            }
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(f"{base}/chat/completions", headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.json()
            return data["choices"][0]["message"]["content"]
        if provider == "gemini":
            return await self._call_gemini_raw(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                timeout=timeout,
            )
        raise LLMUnavailableError(f"Unsupported LLM_PROVIDER: {provider}")

    async def _call_openai_compatible(self, *, system_prompt: str, user_prompt: str, timeout: float) -> dict:
        base = self.settings.llm_base_url.rstrip("/")
        headers = {"Content-Type": "application/json"}
        if self.settings.llm_api_key:
            headers["Authorization"] = f"Bearer {self.settings.llm_api_key}"
        payload = {
            "model": self.settings.llm_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
        }
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(f"{base}/chat/completions", headers=headers, json=payload)
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
        except Exception as exc:
            raise LLMUnavailableError(f"LLM request failed: {exc}") from exc

        return _extract_json_object(content)

    async def _call_gemini_raw(self, *, system_prompt: str, user_prompt: str, timeout: float) -> str:
        api_key = self.settings.llm_api_key
        if not api_key:
            raise LLMUnavailableError("LLM_API_KEY is required for Gemini provider.")
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.llm_model}:generateContent?key={api_key}"
        )
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                data = resp.json()
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as exc:
            raise LLMUnavailableError(f"Gemini request failed: {exc}") from exc

    async def _call_gemini(self, *, system_prompt: str, user_prompt: str, timeout: float) -> dict:
        raw = await self._call_gemini_raw(
            system_prompt=system_prompt, user_prompt=user_prompt, timeout=timeout
        )
        return _extract_json_object(raw)


def _extract_json_object(raw: str) -> dict:
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        return json.loads(cleaned[start : end + 1])
    raise ValueError("LLM did not return a valid JSON object.")
