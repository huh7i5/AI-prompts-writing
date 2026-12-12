#!/usr/bin/env python3
"""Zero-dependency OpenAI-compatible streaming client with DeepSeek V3/R1 support."""

from __future__ import annotations

import http.client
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

        completed = False
        try:
            with resp:
                # Some compatible endpoints return one complete JSON message despite stream=True.
                is_json = "application/json" in (resp.headers.get("Content-Type") or "").lower()
                frames = [resp.read()] if is_json else (line[5:].strip() for line in resp if line.startswith(b"data:"))
                for frame in frames:
                    if abort_event and abort_event.is_set():
                        yield {"type": "aborted"}
                        return
                    if frame == b"[DONE]" and not is_json:
                        completed = True
                        break
                    if not frame:
                        continue
                    chunk = json.loads(frame)
                    if not isinstance(chunk, dict):
                        raise ProviderError("模型返回了无效的数据帧。", error_type="invalid_response")
                    if chunk.get("error"):
                        detail = chunk["error"]
                        message = detail.get("message") if isinstance(detail, dict) else detail
                        raise ProviderError(str(message or "模型服务报告错误。"), error_type="provider_error")
                    if isinstance(chunk.get("usage"), dict):
                        usage_seen = {
                            "prompt_tokens": int(chunk["usage"].get("prompt_tokens") or 0),
                            "completion_tokens": int(chunk["usage"].get("completion_tokens") or 0),
                        }
                    choices = chunk.get("choices")
                    if choices == [] and "usage" in chunk:
                        continue
                    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                        raise ProviderError("模型响应缺少有效的 choices。", error_type="invalid_response")
                    choice = choices[0]
                    reason = choice.get("finish_reason")
                    if reason and reason != "stop":
                        raise ProviderError(f"模型未输出完整稿件 (finish_reason={reason})。", error_type="incomplete_output")
                    if reason == "stop" or is_json:
                        completed = True
                    delta = choice.get("message" if is_json else "delta") or {}
                    if not isinstance(delta, dict):
                        raise ProviderError("模型返回的消息格式无效。", error_type="invalid_response")
                    r_txt = delta.get("reasoning_content") or delta.get("reasoning")
                    if r_txt:
                        yield {"type": "reasoning", "delta": str(r_txt)}
                    txt = delta.get("content")
                    if txt is not None and not isinstance(txt, str):
                        raise ProviderError("模型响应中的正文不是文本。", error_type="invalid_response")
                    if txt:
                        content_chars += len(txt)
                        yield {"type": "content", "delta": txt}
        except (OSError, http.client.HTTPException) as exc:
            raise ProviderError(f"读取模型响应时连接中断：{exc}", error_type="network_error") from exc
        except (ValueError, TypeError) as exc:
            raise ProviderError("模型响应格式无效，未完成本次生成。", error_type="invalid_response") from exc

        if not completed:
            raise ProviderError("模型连接提前关闭，未收到结束标记。", error_type="incomplete_output")
        if not content_chars:
            raise ProviderError("模型未返回正文。", error_type="empty_output")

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
