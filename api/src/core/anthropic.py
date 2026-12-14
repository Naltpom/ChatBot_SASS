from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

# Timeouts historiques : la boucle tool-use du widget tourne sur 60s, les
# outils config-time du dashboard (arbre/insights) sur 120s. Le défaut couvre
# le cas single-shot ; ai_service passera 60 explicitement.
DEFAULT_TIMEOUT = 120.0


@dataclass
class AnthropicResult:
    content: list[dict] = field(default_factory=list)
    stop_reason: Optional[str] = None
    tokens_in: int = 0
    tokens_out: int = 0
    raw: dict = field(default_factory=dict)

    @property
    def text(self) -> str:
        """Texte concaténé des blocs `type=text` — équivalent strict de
        `"".join(b.get("text", "") for b in data.get("content", []))`."""
        return "".join(b.get("text", "") for b in self.content)


async def call_messages(
    *,
    api_key: str,
    model: str,
    system: str,
    messages: list[dict],
    max_tokens: int,
    tools: Optional[list[dict]] = None,
    temperature: Optional[float] = None,
    timeout: float = DEFAULT_TIMEOUT,
    client: Optional[httpx.AsyncClient] = None,
) -> AnthropicResult:
    payload: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": messages,
    }
    if temperature is not None:
        payload["temperature"] = temperature
    if tools:
        payload["tools"] = tools

    headers = {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
    }

    if client is not None:
        resp = await client.post(ANTHROPIC_URL, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
    else:
        async with httpx.AsyncClient(timeout=timeout) as ephemeral:
            resp = await ephemeral.post(ANTHROPIC_URL, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

    usage = data.get("usage", {})
    return AnthropicResult(
        content=data.get("content", []),
        stop_reason=data.get("stop_reason"),
        tokens_in=usage.get("input_tokens", 0),
        tokens_out=usage.get("output_tokens", 0),
        raw=data,
    )
