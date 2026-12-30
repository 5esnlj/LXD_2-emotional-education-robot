"""Structured output transport for the supplied Solar prompt catalogue."""

from jsonschema import Draft202012Validator

from app.adapters.chat import ChatClient
from app.config import Settings
from app.domain.catalog import load

PROMPTS = load("contracts/LXD2_Solar_Prompts.json")


def _validator(name: str, spec: dict):
    fmt = spec["response_format"]
    output = fmt["json_schema"]
    if fmt["type"] != "json_schema" or output["name"] != name or not output["strict"]:
        raise ValueError(f"Invalid structured output settings for {name}")
    schema = output["schema"]
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema)
    validator.validate(spec["outputExample"])
    return validator


VALIDATORS = {name: _validator(name, spec) for name, spec in PROMPTS.items()}


class SolarClient(ChatClient):
    @classmethod
    def configured(cls, settings: Settings):
        if (
            settings.ai_mode != "solar"
            or not settings.upstage_api_key.get_secret_value().strip()
        ):
            return None
        # Never send an Upstage key to the configurable generic provider.
        return cls(
            settings.model_copy(
                update={
                    "ai_model": "solar-pro-4",
                    "ai_base_url": "https://api.upstage.ai/v1",
                    "ai_api_key": settings.upstage_api_key,
                }
            )
        )

    async def ask(self, task: str, data: dict) -> dict | None:
        """Only the system prompt, schema and minimal task data go on the wire."""
        spec = PROMPTS[task]
        effort = (
            self.settings.upstage_reasoning_effort
            if task in {"event", "route"}
            else "none"
        )
        result = await self.complete(
            spec["system"], data, spec["response_format"], effort=effort
        )
        if result is None or not VALIDATORS[task].is_valid(result):
            return None
        return result
