"""Keep side effects outside the rule engine."""

import asyncio

from app.adapters.language import ChatLanguage
from app.domain.engine import THANKS, advance
from app.domain.models import Flow


class Turn:
    def __init__(self, language: ChatLanguage | None):
        self.language = language

    async def __call__(self, flow: Flow, kind: str, value: str) -> str | None:
        language = self.language
        loop = asyncio.get_running_loop()
        deadline = loop.time() + (
            language.settings.ai_timeout_seconds if language else 0
        )
        suggestion = None
        if language:
            suggestion = await language.suggest(flow, kind, value)

        advance(flow, kind, value, suggestion)
        if flow.point.state != "29" or not flow.episode or not flow.episode.completed:
            return None
        if not language:
            return flow.episode.completed[-1]
        try:
            async with asyncio.timeout_at(deadline):
                summary = await language.summarize(flow.episode.completed)
        except TimeoutError:
            summary = None
        if summary:
            flow.praise = summary.praise
            return summary.code
        flow.praise = THANKS
        return None
