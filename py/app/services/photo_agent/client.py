"""Chat Completions tool-call adapter. No SDK, arbitrary HTTP tool, or shell access."""

from __future__ import annotations

import json
import asyncio
import os
from typing import Any
from urllib.parse import urlsplit
import httpx


class AgentModelError(RuntimeError):
    def __init__(self, message: str, code: str = "model_unavailable"):
        super().__init__(message)
        self.code = code


class ToolCallClient:
    def __init__(self, *, endpoint: tuple[str, str, str] | None = None) -> None:
        explicit_url = os.getenv("PHOTO_AGENT_API_URL", "").strip()
        inherited_url = os.getenv("ARK_CHAT_API_URL", "").strip()
        if not inherited_url:
            inherited_url = (
                os.getenv("ARK_API_URL", "").strip().replace("/responses", "/chat/completions")
            )
        self.url = explicit_url or inherited_url
        # A new destination must have its own explicitly configured credential.
        self.key = os.getenv("PHOTO_AGENT_API_KEY", "").strip()
        if not explicit_url:
            self.key = self.key or os.getenv("ARK_API_KEY", "").strip()
        self.model = (
            os.getenv("PHOTO_AGENT_MODEL", "").strip() or os.getenv("ARK_MODEL", "").strip()
        )
        if endpoint is not None:
            self.url, self.key, self.model = (part.strip() for part in endpoint)
        parsed = urlsplit(self.url)
        if (
            not self.key
            or not self.model
            or not parsed.hostname
            or parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise AgentModelError(
                "agent model configuration missing or invalid", "model_configuration"
            )

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        *,
        json_output: bool = False,
        max_output_tokens: int = 1200,
    ) -> dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max(100, min(2400, max_output_tokens)),
            "stream": False,
        }
        if tools:
            payload.update(tools=tools, tool_choice="auto")
        if json_output:
            payload["response_format"] = {"type": "json_object"}
        if urlsplit(self.url).hostname == "api.deepseek.com":
            # This business loop needs bounded output, not extended reasoning.
            # Keep the vendor extension away from other compatible providers.
            payload["thinking"] = {"type": "disabled"}
        try:
            async with asyncio.timeout(25), httpx.AsyncClient(
                timeout=20.0, trust_env=False, follow_redirects=False
            ) as client:
                async with client.stream(
                    "POST",
                    self.url,
                    headers={"Authorization": f"Bearer {self.key}"},
                    json=payload,
                ) as response:
                    if response.status_code == 429:
                        raise AgentModelError("agent model rate limited", "model_rate_limited")
                    response.raise_for_status()
                    parts = []
                    size = 0
                    async for part in response.aiter_bytes():
                        size += len(part)
                        if size > 256_000:
                            raise AgentModelError("agent response too large")
                        parts.append(part)
            body = json.loads(b"".join(parts))
            message = body["choices"][0]["message"]
            if not isinstance(message, dict):
                raise ValueError("invalid assistant message")
            # Some compatible reasoning models require this field to be echoed
            # with tool-call history. It is never included in public traces.
            return {
                k: message[k]
                for k in ("role", "content", "tool_calls", "reasoning_content")
                if k in message
            }
        except AgentModelError:
            raise
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise AgentModelError("agent model unavailable or response invalid") from exc
