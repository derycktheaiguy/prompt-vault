import abc
import asyncio
import json
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
import httpx
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.models import LLMCall, ModelAssignment, Provider
from app.security import decrypt_secret
from app.services.policy import is_provider_allowed


@dataclass
class ChatResponse:
    content: str
    model: str
    provider_id: str
    provider_name: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    cost_estimate: float


@dataclass
class EmbedResponse:
    embedding: list[float]
    dimension: int
    model: str
    provider_id: str
    latency_ms: int


class LLMProvider(abc.ABC):
    """Universal Provider Layer interface (Section 10)."""

    def __init__(
        self,
        provider_id: str,
        name: str,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: int = 30,
        max_retries: int = 2,
    ) -> None:
        self.provider_id = provider_id
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key or ""
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    @abc.abstractmethod
    async def list_models(self) -> list[str]:
        raise NotImplementedError

    @abc.abstractmethod
    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> ChatResponse:
        raise NotImplementedError

    @abc.abstractmethod
    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        raise NotImplementedError

    @abc.abstractmethod
    async def embed(self, model: str, text: str) -> EmbedResponse:
        raise NotImplementedError

    @abc.abstractmethod
    async def health_check(self) -> dict[str, Any]:
        raise NotImplementedError


class OpenAICompatibleAdapter(LLMProvider):
    """
    Covers OpenAI, OpenRouter, Ollama (local /v1), LM Studio,
    NVIDIA NIM (hosted & self-hosted), DeepSeek, and Custom endpoints.
    """

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        token = self.api_key.strip() or "ollama-local"
        headers["Authorization"] = f"Bearer {token}"
        return headers

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.request(method, url, headers=self._headers(), json=json_body)
                    resp.raise_for_status()
                    return resp.json()
            except Exception as exc:
                last_err = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(0.3 * (2**attempt))
        raise RuntimeError(f"Provider '{self.name}' request failed after retries: {last_err}")

    async def list_models(self) -> list[str]:
        data = await self._request_with_retry("GET", "/models")
        items = data.get("data", []) if isinstance(data, dict) else []
        models = [str(item.get("id")) for item in items if isinstance(item, dict) and item.get("id")]
        return sorted(set(models))

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> ChatResponse:
        start = time.perf_counter()
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        data = await self._request_with_retry("POST", "/chat/completions", json_body=payload)
        latency_ms = int((time.perf_counter() - start) * 1000)

        choices = data.get("choices", [])
        content = ""
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message", {})
            content = msg.get("content", "") or ""

        usage = data.get("usage", {}) or {}
        tokens_in = int(usage.get("prompt_tokens", 0) or max(1, len(json.dumps(messages)) // 4))
        tokens_out = int(usage.get("completion_tokens", 0) or max(1, len(content) // 4))
        cost_est = round(((tokens_in * 1.5) + (tokens_out * 6.0)) / 1_000_000.0, 6)

        return ChatResponse(
            content=content,
            model=model,
            provider_id=self.provider_id,
            provider_name=self.name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            cost_estimate=cost_est,
        )

    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    chunk_str = line.removeprefix("data:").strip()
                    if chunk_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(chunk_str)
                        delta = chunk.get("choices", [{}])[0].get("delta", {})
                        token = delta.get("content")
                        if token:
                            yield token
                    except Exception:
                        continue

    async def embed(self, model: str, text: str) -> EmbedResponse:
        start = time.perf_counter()
        payload = {"model": model, "input": text}
        data = await self._request_with_retry("POST", "/embeddings", json_body=payload)
        latency_ms = int((time.perf_counter() - start) * 1000)
        arr = data.get("data", [])
        vec: list[float] = []
        if arr and isinstance(arr[0], dict):
            vec = [float(x) for x in arr[0].get("embedding", [])]
        return EmbedResponse(
            embedding=vec,
            dimension=len(vec),
            model=model,
            provider_id=self.provider_id,
            latency_ms=latency_ms,
        )

    async def health_check(self) -> dict[str, Any]:
        start = time.perf_counter()
        models = await self.list_models()
        latency_ms = int((time.perf_counter() - start) * 1000)
        return {
            "ok": True,
            "provider": self.name,
            "adapter": "openai_compatible",
            "latency_ms": latency_ms,
            "model_count": len(models),
            "models": models,
        }


class OllamaNativeAdapter(LLMProvider):
    """
    Covers Ollama Cloud (https://ollama.com/api) and native Ollama endpoints
    (/api/tags, /api/chat, /api/embed).
    """

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key.strip():
            headers["Authorization"] = f"Bearer {self.api_key.strip()}"
        return headers

    def _endpoint(self, path: str) -> str:
        # Handle base_url whether it ends with /api or not
        base = self.base_url
        if base.endswith("/api") and path.startswith("/api/"):
            path = path.removeprefix("/api")
        return f"{base}/{path.lstrip('/')}"

    async def _request_with_retry(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = self._endpoint(path)
        last_err: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.request(method, url, headers=self._headers(), json=json_body)
                    resp.raise_for_status()
                    return resp.json()
            except Exception as exc:
                last_err = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(0.3 * (2**attempt))
        raise RuntimeError(f"Ollama provider '{self.name}' request failed: {last_err}")

    async def list_models(self) -> list[str]:
        data = await self._request_with_retry("GET", "/api/tags")
        items = data.get("models", []) if isinstance(data, dict) else []
        models = [str(item.get("name") or item.get("model")) for item in items if isinstance(item, dict) and (item.get("name") or item.get("model"))]
        return sorted(set(models))

    async def chat(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> ChatResponse:
        start = time.perf_counter()
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if json_mode:
            payload["format"] = "json"

        data = await self._request_with_retry("POST", "/api/chat", json_body=payload)
        latency_ms = int((time.perf_counter() - start) * 1000)

        msg = data.get("message", {}) if isinstance(data, dict) else {}
        content = msg.get("content", "") or ""
        tokens_in = int(data.get("prompt_eval_count", 0) or max(1, len(json.dumps(messages)) // 4))
        tokens_out = int(data.get("eval_count", 0) or max(1, len(content) // 4))

        return ChatResponse(
            content=content,
            model=model,
            provider_id=self.provider_id,
            provider_name=self.name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            latency_ms=latency_ms,
            cost_estimate=0.0,
        )

    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncGenerator[str, None]:
        url = self._endpoint("/api/chat")
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature},
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                        token = chunk.get("message", {}).get("content")
                        if token:
                            yield token
                        if chunk.get("done"):
                            break
                    except Exception:
                        continue

    async def embed(self, model: str, text: str) -> EmbedResponse:
        start = time.perf_counter()
        payload = {"model": model, "input": text}
        data = await self._request_with_retry("POST", "/api/embed", json_body=payload)
        latency_ms = int((time.perf_counter() - start) * 1000)
        embeddings = data.get("embeddings") or []
        vec: list[float] = []
        if embeddings and isinstance(embeddings[0], list):
            vec = [float(x) for x in embeddings[0]]
        elif isinstance(data.get("embedding"), list):
            vec = [float(x) for x in data["embedding"]]
        return EmbedResponse(
            embedding=vec,
            dimension=len(vec),
            model=model,
            provider_id=self.provider_id,
            latency_ms=latency_ms,
        )

    async def health_check(self) -> dict[str, Any]:
        start = time.perf_counter()
        models = await self.list_models()
        latency_ms = int((time.perf_counter() - start) * 1000)
        return {
            "ok": True,
            "provider": self.name,
            "adapter": "ollama_native",
            "latency_ms": latency_ms,
            "model_count": len(models),
            "models": models,
        }


def build_adapter(provider: Provider) -> LLMProvider:
    api_key = decrypt_secret(provider.api_key_encrypted) if provider.api_key_encrypted else ""
    if provider.type == "ollama_native":
        return OllamaNativeAdapter(
            provider_id=provider.id,
            name=provider.name,
            base_url=provider.base_url,
            api_key=api_key,
            timeout_seconds=provider.timeout_seconds,
            max_retries=provider.max_retries,
        )
    return OpenAICompatibleAdapter(
        provider_id=provider.id,
        name=provider.name,
        base_url=provider.base_url,
        api_key=api_key,
        timeout_seconds=provider.timeout_seconds,
        max_retries=provider.max_retries,
    )


def check_daily_spend_cap(db: Session, provider: Provider) -> tuple[bool, float]:
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    spent = (
        db.query(func.coalesce(func.sum(LLMCall.cost_estimate), 0.0))
        .filter(
            LLMCall.provider_id == provider.id,
            LLMCall.created_at >= today_start,
        )
        .scalar()
    )
    spent_float = float(spent or 0.0)
    if provider.daily_cap_usd > 0 and spent_float >= provider.daily_cap_usd:
        return False, spent_float
    return True, spent_float


async def execute_task_chat_with_fallback(
    db: Session,
    task: str,
    messages: list[dict[str, str]],
    temperature: float = 0.2,
    json_mode: bool = False,
    actor: str = "system",
) -> ChatResponse:
    """
    Executes an LLM chat call for `task` ('filing', 'building', 'improving')
    using the ordered fallback chain in `model_assignments`.
    Enforces Local Only Mode, active Provider Policy, and daily spend caps.
    """
    assignments = (
        db.query(ModelAssignment)
        .filter(ModelAssignment.task == task)
        .order_by(ModelAssignment.fallback_order.asc())
        .all()
    )

    candidates: list[tuple[Provider, str]] = []
    for a in assignments:
        prov = db.query(Provider).filter(Provider.id == a.provider_id).first()
        if prov:
            candidates.append((prov, a.model_id))

    # If no explicit assignment exists yet, try any enabled allowed provider with cached models
    if not candidates:
        for prov in db.query(Provider).filter(Provider.enabled.is_(True)).all():
            if prov.cached_models:
                candidates.append((prov, prov.cached_models[0]))

    errors: list[str] = []
    for prov, model_id in candidates:
        allowed, reason = is_provider_allowed(db, prov, log_blocked=True, actor=actor)
        if not allowed:
            errors.append(reason)
            continue
        under_cap, spent = check_daily_spend_cap(db, prov)
        if not under_cap:
            errors.append(f"Provider '{prov.name}' reached daily spend cap (${spent:.2f} / ${prov.daily_cap_usd:.2f}).")
            continue

        adapter = build_adapter(prov)
        try:
            resp = await adapter.chat(
                model=model_id,
                messages=messages,
                temperature=temperature,
                json_mode=json_mode,
            )
            db.add(
                LLMCall(
                    provider_id=prov.id,
                    model_id=model_id,
                    task=task,
                    tokens_in=resp.tokens_in,
                    tokens_out=resp.tokens_out,
                    latency_ms=resp.latency_ms,
                    cost_estimate=resp.cost_estimate,
                    status="success",
                )
            )
            db.commit()
            return resp
        except Exception as exc:
            db.add(
                LLMCall(
                    provider_id=prov.id,
                    model_id=model_id,
                    task=task,
                    tokens_in=0,
                    tokens_out=0,
                    latency_ms=0,
                    cost_estimate=0.0,
                    status="error",
                    error_message=str(exc),
                )
            )
            db.commit()
            errors.append(f"{prov.name} ({model_id}): {exc}")

    raise RuntimeError(
        "No allowed or reachable LLM provider succeeded for task "
        f"'{task}'. Details: {'; '.join(errors) if errors else 'No providers configured'}"
    )
