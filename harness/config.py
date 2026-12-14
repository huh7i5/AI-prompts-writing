#!/usr/bin/env python3
"""Provider presets, safe .env loader, pricing estimates, and runtime config for BYOK Harness."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "env_key": "DEEPSEEK_API_KEY",
        "cors_friendly": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "models": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
        "env_key": "OPENAI_API_KEY",
        "cors_friendly": False,
    },
    "kimi": {
        "label": "Kimi (Moonshot)",
        "base_url": "https://api.moonshot.cn/v1",
        "default_model": "moonshot-v1-32k",
        "models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
        "env_key": "MOONSHOT_API_KEY",
        "cors_friendly": False,
    },
    "qwen": {
        "label": "Qwen (DashScope)",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus",
        "models": ["qwen-plus", "qwen-max", "qwen-turbo"],
        "env_key": "DASHSCOPE_API_KEY",
        "cors_friendly": False,
    },
    "siliconflow": {
        "label": "SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "deepseek-ai/DeepSeek-V3",
        "models": ["deepseek-ai/DeepSeek-V3", "deepseek-ai/DeepSeek-R1"],
        "env_key": "SILICONFLOW_API_KEY",
        "cors_friendly": True,
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "deepseek/deepseek-chat",
        "models": ["deepseek/deepseek-chat", "deepseek/deepseek-r1", "openai/gpt-4o-mini"],
        "env_key": "OPENROUTER_API_KEY",
        "cors_friendly": True,
    },
    "ollama": {
        "label": "Ollama (Local)",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:14b",
        "models": ["qwen2.5:14b", "deepseek-r1:14b", "llama3.1:8b"],
        "env_key": "OLLAMA_API_KEY",
        "cors_friendly": True,
    },
    "custom": {
        "label": "Custom OpenAI-Compatible",
        "base_url": "",
        "default_model": "",
        "models": [],
        "env_key": "",
        "cors_friendly": False,
    },
}

# Approximate reference pricing (USD per 1M tokens: input, output) for user cost visibility only.
MODEL_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "qwen-plus": (0.40, 1.20),
    "moonshot-v1-32k": (1.65, 1.65),
}
USD_TO_CNY = 7.25


def is_reasoner_model(model: str) -> bool:
    low = (model or "").strip().lower()
    return any(tok in low for tok in ("reasoner", "deepseek-r1", "/r1", "o1-", "o3-"))


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> dict[str, Any]:
    low = (model or "").strip().lower()
    in_rate, out_rate = (0.30, 1.20)
    matched = False
    for key, rates in MODEL_PRICING_USD_PER_1M.items():
        if key in low:
            in_rate, out_rate = rates
            matched = True
            break
    if "ollama" in low or ":" in low:
        in_rate, out_rate = (0.0, 0.0)
        matched = True
    usd = (prompt_tokens / 1_000_000.0) * in_rate + (completion_tokens / 1_000_000.0) * out_rate
    return {
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "total_tokens": int(prompt_tokens + completion_tokens),
        "est_cost_usd": round(usd, 6),
        "est_cost_cny": round(usd * USD_TO_CNY, 5),
        "pricing_note": "reference estimate" if matched else "fallback estimate",
    }


def load_dotenv_safe(env_path: Path | None = None) -> dict[str, str]:
    """Read key=value pairs from .env without overriding existing process env vars."""
    path = env_path or (REPO_ROOT / ".env")
    loaded: dict[str, str] = {}
    if not path.exists() or not path.is_file():
        return loaded
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key:
            loaded[key] = val
            if key not in os.environ:
                os.environ[key] = val
    return loaded


@dataclass
class ProviderConfig:
    provider: str = "deepseek"
    base_url: str = "https://api.deepseek.com/v1"
    api_key: str = ""
    model: str = "deepseek-chat"
    tool_model: str = ""
    temperature: float = 0.3
    max_tokens: int = 3072
    timeout_sec: int = 120
    extra_headers: dict[str, str] = field(default_factory=dict)

    def resolved_tool_model(self) -> str:
        if self.tool_model.strip():
            return self.tool_model.strip()
        if self.provider == "deepseek" and is_reasoner_model(self.model):
            return "deepseek-chat"
        return self.model

    @classmethod
    def from_payload(cls, data: dict[str, Any] | None = None) -> "ProviderConfig":
        payload = data or {}
        provider = str(payload.get("provider") or "deepseek").strip().lower()
        preset = PROVIDER_PRESETS.get(provider, PROVIDER_PRESETS["custom"])

        base_url = str(payload.get("base_url") or preset.get("base_url") or "").strip().rstrip("/")
        model = str(payload.get("model") or preset.get("default_model") or "").strip()
        tool_model = str(payload.get("tool_model") or "").strip()

        api_key = str(payload.get("api_key") or "").strip()
        # Never reuse another provider's credential or send a preset key to an edited endpoint.
        if not api_key and preset.get("env_key") and base_url == preset.get("base_url"):
            api_key = os.environ.get(preset["env_key"], "").strip()
        if provider == "ollama" and not api_key:
            api_key = "ollama-local"

        try:
            temp = float(payload.get("temperature", 0.3))
        except (TypeError, ValueError):
            temp = 0.3
        temp = max(0.0, min(1.5, temp))

        try:
            max_tok = int(payload.get("max_tokens", 3072))
        except (TypeError, ValueError):
            max_tok = 3072
        max_tok = max(256, min(16384, max_tok))

        try:
            timeout = int(payload.get("timeout_sec", 120))
        except (TypeError, ValueError):
            timeout = 120
        timeout = max(10, min(300, timeout))

        return cls(
            provider=provider,
            base_url=base_url,
            api_key=api_key,
            model=model,
            tool_model=tool_model,
            temperature=temp,
            max_tokens=max_tok,
            timeout_sec=timeout,
        )
