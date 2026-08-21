from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ModelMetrics:
    total_ms: float = 0.0
    load_ms: float = 0.0
    prompt_tokens: int = 0
    output_tokens: int = 0
    tokens_per_second: float = 0.0
    provider: str = ""
    model: str = ""
    gpu: bool = False


@dataclass
class ModelTurn:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    metrics: ModelMetrics = field(default_factory=ModelMetrics)
    raw_message: dict[str, Any] = field(default_factory=dict)


class ModelProvider(Protocol):
    provider_id: str
    model: str

    def health(self) -> dict[str, Any]: ...
    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> ModelTurn: ...
    def pull(self, progress: Callable[[dict[str, Any]], None] | None = None) -> None: ...


class ProviderError(RuntimeError):
    pass


def _request_json(url: str, payload: dict[str, Any] | None = None, timeout: float = 180.0) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ProviderError(f"Local model request failed: {exc}") from exc


class OllamaProvider:
    provider_id = "ollama"

    def __init__(self, model: str = "qwen3.5:4b", base_url: str = "http://127.0.0.1:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")

    def health(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            data = _request_json(f"{self.base_url}/api/tags", timeout=3.0)
            models = [item.get("name", "") for item in data.get("models", [])]
            installed = self.model in models or any(name.split(":")[0] == self.model.split(":")[0] for name in models)
            return {
                "available": True,
                "installed": installed,
                "models": models,
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                "provider": self.provider_id,
                "model": self.model,
            }
        except ProviderError as exc:
            return {"available": False, "installed": False, "models": [], "provider": self.provider_id, "model": self.model, "error": str(exc)}

    @staticmethod
    def _ollama_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
        if not tools:
            return None
        return [
            {
                "type": "function",
                "function": {
                    "name": item["name"],
                    "description": item["description"],
                    "parameters": item["parameters"],
                },
            }
            for item in tools
        ]

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> ModelTurn:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "keep_alive": "10m",
            "options": {"temperature": 0.15, "num_ctx": 16384, "num_predict": 384},
        }
        converted = self._ollama_tools(tools)
        if converted:
            payload["tools"] = converted
        started = time.perf_counter()
        data = _request_json(f"{self.base_url}/api/chat", payload)
        message = data.get("message") or {}
        calls = []
        for index, item in enumerate(message.get("tool_calls") or []):
            function = item.get("function") or {}
            arguments = function.get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError as exc:
                    raise ProviderError("The local model returned malformed tool arguments") from exc
            calls.append(ToolCall(str(item.get("id") or f"call-{index}"), str(function.get("name", "")), arguments))
        eval_count = int(data.get("eval_count") or 0)
        eval_duration = int(data.get("eval_duration") or 0)
        metrics = ModelMetrics(
            total_ms=(int(data.get("total_duration") or 0) / 1_000_000) or (time.perf_counter() - started) * 1000,
            load_ms=int(data.get("load_duration") or 0) / 1_000_000,
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            output_tokens=eval_count,
            tokens_per_second=(eval_count / (eval_duration / 1_000_000_000)) if eval_duration else 0.0,
            provider=self.provider_id,
            model=self.model,
            gpu=True,
        )
        return ModelTurn(str(message.get("content") or ""), calls, metrics, message)

    def pull(self, progress: Callable[[dict[str, Any]], None] | None = None) -> None:
        payload = json.dumps({"model": self.model, "stream": True}).encode("utf-8")
        request = urllib.request.Request(f"{self.base_url}/api/pull", data=payload, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=7200) as response:
                for raw in response:
                    if not raw.strip():
                        continue
                    event = json.loads(raw.decode("utf-8"))
                    if progress:
                        progress(event)
                    if event.get("error"):
                        raise ProviderError(str(event["error"]))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ProviderError(f"Model download failed: {exc}") from exc


class OpenAICompatibleProvider:
    """Adapter for a local llama-server or another local OpenAI-compatible runtime."""

    provider_id = "openai-compatible-local"

    def __init__(self, model: str, base_url: str = "http://127.0.0.1:8080/v1"):
        self.model = model
        self.base_url = base_url.rstrip("/")

    def health(self) -> dict[str, Any]:
        try:
            data = _request_json(f"{self.base_url}/models", timeout=3.0)
            return {"available": True, "installed": bool(data.get("data")), "provider": self.provider_id, "model": self.model, "models": [m.get("id") for m in data.get("data", [])]}
        except ProviderError as exc:
            return {"available": False, "installed": False, "provider": self.provider_id, "model": self.model, "error": str(exc)}

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> ModelTurn:
        payload: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": 0.2, "stream": False}
        if tools:
            payload["tools"] = [{"type": "function", "function": item} for item in tools]
        started = time.perf_counter()
        data = _request_json(f"{self.base_url}/chat/completions", payload)
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        calls = []
        for index, item in enumerate(message.get("tool_calls") or []):
            function = item.get("function") or {}
            arguments = function.get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError as exc:
                    raise ProviderError("The local provider returned malformed tool arguments") from exc
            calls.append(ToolCall(str(item.get("id") or f"call-{index}"), str(function.get("name", "")), arguments))
        usage = data.get("usage") or {}
        elapsed = time.perf_counter() - started
        output_tokens = int(usage.get("completion_tokens") or 0)
        return ModelTurn(
            str(message.get("content") or ""),
            calls,
            ModelMetrics(elapsed * 1000, prompt_tokens=int(usage.get("prompt_tokens") or 0), output_tokens=output_tokens, tokens_per_second=output_tokens / elapsed if elapsed else 0.0, provider=self.provider_id, model=self.model, gpu=True),
            message,
        )

    def pull(self, progress: Callable[[dict[str, Any]], None] | None = None) -> None:
        raise ProviderError("This provider uses models managed by its local server")


def provider_contract_snapshot(provider: ModelProvider) -> dict[str, Any]:
    return {"provider_id": provider.provider_id, "model": provider.model, "health": provider.health()}
