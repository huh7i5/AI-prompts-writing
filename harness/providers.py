#!/usr/bin/env python3
"""Zero-dependency OpenAI-compatible streaming client with DeepSeek V3/R1 support."""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Iterator

from harness.config import ProviderConfig, is_reasoner_model


class ProviderError(RuntimeError):
    """Structured error raised on LLM provider HTTP or network failure."""

    def __init__(self, message: str, status_code: int | None = None, error_type: str = "provider_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_type = error_type


def _normalize_messages_for_model(messages: list[dict[str, str]], model: str) -> list[dict[str, str]]:
    """Ensure system prompts work cleanly even on reasoning models with stricter role rules."""
    if not is_reasoner_model(model):
        return messages
    sys_parts: list[str] = []
    out: list[dict[str, str]] = []
    for msg in messages:
        role = msg.get("role", "user")
        content = msg.get("content", "")
        if role == "system":
            if content.strip():
                sys_parts.append(content.strip())
        else:
            out.append({"role": role, "content": content})
    if sys_parts:
        prefix = "[System Instructions]\n" + "\n\n".join(sys_parts) + "\n\n[User Request]\n"
        if out and out[0]["role"] == "user":
            out[0]["content"] = prefix + out[0]["content"]
        else:
            out.insert(0, {"role": "user", "content": prefix})
    return out


class OpenAICompatClient:
    """Minimal stdlib client for /v1/chat/completions supporting SSE & DeepSeek reasoning_content."""

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    def _endpoint(self) -> str:
        base = self.config.base_url.rstrip("/")
        if not base:
            raise ProviderError("Missing API Base URL. Configure a provider preset or custom endpoint.", error_type="config_error")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def _headers(self) -> dict[str, str]:
        if not self.config.api_key:
            raise ProviderError("Missing API Key. Please provide your BYOK API key before running.", status_code=401, error_type="auth_error")
        headers = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": f"Bearer {self.config.api_key}",
            "User-Agent": "AI-prompts-writing-Harness/1.0",
        }
        if "openrouter.ai" in self.config.base_url:
            headers.setdefault("HTTP-Referer", "https://huh7i5.github.io/AI-prompts-writing/")
            headers.setdefault("X-Title", "AI-prompts-writing")
        headers.update(self.config.extra_headers)
        return headers

    def _build_body(self, messages: list[dict[str, str]], model: str, stream: bool, max_tokens: int | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": _normalize_messages_for_model(messages, model),
            "stream": stream,
            "max_tokens": max_tokens or self.config.max_tokens,
        }
        if not is_reasoner_model(model):
            body["temperature"] = self.config.temperature
        if stream:
            body["stream_options"] = {"include_usage": True}
        return body

    def _friendly_http_error(self, err: urllib.error.HTTPError) -> ProviderError:
        code = err.code
        raw = ""
        try:
            raw = err.read().decode("utf-8", errors="replace")[:500]
        except Exception:
            pass
        detail = raw
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict):
                detail = str(parsed["error"].get("message") or raw)
        except Exception:
            pass

        if code == 401:
            return ProviderError(f"API Key 认证失败 (401)：请检查密钥是否正确。{detail}", status_code=401, error_type="auth_error")
        if code == 402:
            return ProviderError(f"账户余额不足 (402)：请检查对应服务商余额。{detail}", status_code=402, error_type="quota_error")
        if code == 429:
            return ProviderError(f"触发限流或配额上限 (429)：请稍后重试。{detail}", status_code=429, error_type="rate_limit")
        return ProviderError(f"模型接口返回错误 (HTTP {code})：{detail}", status_code=code, error_type="http_error")

    def stream_chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        max_tokens: int | None = None,
        abort_event: threading.Event | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Yield normalized chunks: {'type': 'reasoning'|'content'|'usage', ...}."""
        use_model = (model or self.config.model).strip()
        if not use_model:
            raise ProviderError("Missing model name.", error_type="config_error")

        endpoint = self._endpoint()
        payload = json.dumps(self._build_body(messages, use_model, stream=True, max_tokens=max_tokens), ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(endpoint, data=payload, headers=self._headers(), method="POST")

        try:
            resp = urllib.request.urlopen(req, timeout=self.config.timeout_sec)
        except urllib.error.HTTPError as e:
            # Retry once without stream_options if provider rejects it with HTTP 400
            if e.code == 400:
                fallback_body = self._build_body(messages, use_model, stream=True, max_tokens=max_tokens)
                fallback_body.pop("stream_options", None)
                req2 = urllib.request.Request(
                    endpoint,
                    data=json.dumps(fallback_body, ensure_ascii=False).encode("utf-8"),
                    headers=self._headers(),
                    method="POST",
                )
                try:
                    resp = urllib.request.urlopen(req2, timeout=self.config.timeout_sec)
                except urllib.error.HTTPError as e2:
                    raise self._friendly_http_error(e2) from e2
                except urllib.error.URLError as ue:
                    raise ProviderError(f"网络连接失败：{ue.reason}", error_type="network_error") from ue
            else:
                raise self._friendly_http_error(e) from e
        except urllib.error.URLError as ue:
            raise ProviderError(f"无法连接到 {endpoint}：{ue.reason}", error_type="network_error") from ue

        usage_seen: dict[str, int] | None = None
        content_chars = 0
        prompt_chars = sum(len(m.get("content", "")) for m in messages)

        with resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            # Handle providers that ignore stream=True and return plain JSON
            if "application/json" in ctype and "text/event-stream" not in ctype:
                raw_json = json.loads(resp.read().decode("utf-8", errors="replace"))
                choice = (raw_json.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                if msg.get("reasoning_content"):
                    yield {"type": "reasoning", "delta": str(msg["reasoning_content"])}
                if msg.get("content"):
                    txt = str(msg["content"])
                    content_chars += len(txt)
                    yield {"type": "content", "delta": txt}
                if isinstance(raw_json.get("usage"), dict):
                    u = raw_json["usage"]
                    usage_seen = {
                        "prompt_tokens": int(u.get("prompt_tokens") or 0),
                        "completion_tokens": int(u.get("completion_tokens") or 0),
                    }
            else:
                for raw_line in resp:
                    if abort_event and abort_event.is_set():
                        yield {"type": "aborted"}
                        break
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(chunk.get("usage"), dict):
                        u = chunk["usage"]
                        usage_seen = {
                            "prompt_tokens": int(u.get("prompt_tokens") or 0),
                            "completion_tokens": int(u.get("completion_tokens") or 0),
                        }
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    r_txt = delta.get("reasoning_content") or delta.get("reasoning")
                    if r_txt:
                        yield {"type": "reasoning", "delta": str(r_txt)}
                    c_txt = delta.get("content")
                    if c_txt:
                        txt = str(c_txt)
                        content_chars += len(txt)
                        yield {"type": "content", "delta": txt}

        if not usage_seen:
            usage_seen = {
                "prompt_tokens": max(1, prompt_chars // 2),
                "completion_tokens": max(1, content_chars // 2),
            }
        yield {"type": "usage", **usage_seen}

    def chat_complete(self, messages: list[dict[str, str]], *, model: str | None = None, max_tokens: int | None = None) -> dict[str, Any]:
        content_parts: list[str] = []
        reasoning_parts: list[str] = []
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        for ev in self.stream_chat(messages, model=model, max_tokens=max_tokens):
            if ev["type"] == "content":
                content_parts.append(ev["delta"])
            elif ev["type"] == "reasoning":
                reasoning_parts.append(ev["delta"])
            elif ev["type"] == "usage":
                usage = {"prompt_tokens": ev["prompt_tokens"], "completion_tokens": ev["completion_tokens"]}
        return {
            "content": "".join(content_parts),
            "reasoning": "".join(reasoning_parts),
            "usage": usage,
        }

    def test_connection(self) -> dict[str, Any]:
        t0 = time.perf_counter()
        res = self.chat_complete(
            [{"role": "user", "content": "Reply with OK only."}],
            model=self.config.model,
            max_tokens=16,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        return {
            "ok": True,
            "provider": self.config.provider,
            "model": self.config.model,
            "latency_ms": ms,
            "sample_reply": res["content"].strip()[:40],
            "usage": res["usage"],
        }
