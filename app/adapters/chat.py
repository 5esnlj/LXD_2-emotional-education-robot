"""Shared, bounded chat/completions transport. Never log requests or responses."""

import asyncio
import json
from urllib.parse import urlsplit

import httpx

from app.config import Settings


def _unique(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj):
        raise ValueError("Duplicate field")
    return obj


class ChatClient:
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ):
        self.settings = settings
        self.transport = transport

    @classmethod
    def configured(cls, settings: Settings):
        if (
            settings.ai_mode != "remote"
            or not settings.ai_model.strip()
            or not settings.ai_api_key.get_secret_value().strip()
        ):
            return None
        try:
            url = urlsplit(settings.ai_base_url)
            if (
                url.scheme == "https"
                and url.hostname
                and not url.username
                and not url.password
                and not url.query
                and not url.fragment
            ):
                return cls(settings)
        except ValueError:
            pass
        return None

    async def complete(
        self,
        system: str,
        data: dict,
        response_format: dict,
        *,
        effort: str | None = None,
    ) -> dict | None:
        config = self.settings
        body = {
            "model": config.ai_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
            "response_format": response_format,
            "max_tokens": 400,
        }
        if effort is not None:
            body.update(reasoning_effort=effort, stream=False)
        try:
            async with asyncio.timeout(config.ai_timeout_seconds):
                async with (
                    httpx.AsyncClient(
                        transport=self.transport, timeout=config.ai_timeout_seconds
                    ) as client,
                    client.stream(
                        "POST",
                        config.ai_base_url.rstrip("/") + "/chat/completions",
                        headers={
                            "Authorization": "Bearer "
                            + config.ai_api_key.get_secret_value()
                        },
                        json=body,
                    ) as response,
                ):
                    response.raise_for_status()
                    raw = bytearray()
                    async for block in response.aiter_bytes():
                        if len(raw) + len(block) > 32768:
                            return None
                        raw.extend(block)
                choice = json.loads(raw, object_pairs_hook=_unique)["choices"][0]
                if choice.get("finish_reason") != "stop" and (
                    effort is not None or choice.get("finish_reason") is not None
                ):
                    return None
                message = choice["message"]
                content = message["content"]
                if (
                    message.get("refusal")
                    or not isinstance(content, str)
                    or len(content) > 1000
                ):
                    return None
                obj = json.loads(content, object_pairs_hook=_unique)
                if isinstance(obj, dict):
                    # Reject escaped lone surrogates before using any returned string.
                    json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
                    return obj
        except (
            httpx.HTTPError,
            httpx.InvalidURL,
            TimeoutError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            RecursionError,
        ):
            return None
        return None
