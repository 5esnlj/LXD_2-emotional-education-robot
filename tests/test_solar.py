"""Synthetic examples only. No provider credentials or external network required."""

import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr

from app.adapters.solar import PROMPTS, SolarClient


def solar_settings(settings):
    return settings.model_copy(
        update={
            "ai_mode": "solar",
            "ai_base_url": "https://demo.invalid/v1",
            "ai_model": "test-solar",
            "upstage_api_key": SecretStr("synthetic"),
        }
    )


def response(result):
    content = result if isinstance(result, str) else json.dumps(result)
    return httpx.Response(
        200,
        json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]},
    )


@pytest.mark.parametrize("task", PROMPTS)
def test_prompt_wire_format(settings, task):
    spec = PROMPTS[task]
    output = spec["outputExample"]
    replies = iter([output, output | {"next": "29"}, {}, "invalid"])

    def answer(request):
        assert request.url == "https://api.upstage.ai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer synthetic"
        body = json.loads(request.content)
        system, user = body["messages"]
        assert system == {"role": "system", "content": spec["system"]}
        assert user["role"] == "user"
        assert json.loads(user["content"]) == spec["inputExample"]
        assert body["response_format"] == spec["response_format"]
        assert body["model"] == "solar-pro-4"
        assert body["stream"] is False
        assert body["reasoning_effort"] == "none"
        return response(next(replies))

    client = SolarClient.configured(solar_settings(settings))
    client.transport = httpx.MockTransport(answer)
    for expected in (output, None, None, None):
        assert asyncio.run(client.ask(task, spec["inputExample"])) == expected


@pytest.mark.parametrize(
    "bad",
    [
        '{"line":"ok","line":"아니야"}',
        '{"line":"\\ud800"}',
        '{"line":true}',
        "가" * 33000,
        "[]",
    ],
)
def test_bad_response_envelope(settings, bad):
    client = SolarClient.configured(solar_settings(settings))
    client.transport = httpx.MockTransport(lambda _: response(bad))
    assert asyncio.run(client.ask("coach", PROMPTS["coach"]["inputExample"])) is None


@pytest.mark.parametrize("finish_reason", [None, "length", "content_filter"])
def test_no_partial_completions(settings, finish_reason):
    client = SolarClient.configured(solar_settings(settings))
    payload = response({"line": "네 이야기를 들었어."}).json()
    choice = payload["choices"][0]
    if finish_reason:
        choice["finish_reason"] = finish_reason
    else:
        del choice["finish_reason"]
    client.transport = httpx.MockTransport(lambda _: httpx.Response(200, json=payload))
    assert asyncio.run(client.ask("coach", PROMPTS["coach"]["inputExample"])) is None


def test_low_reasoning_is_limited_to_event_and_route(settings):
    settings.upstage_reasoning_effort = "low"
    client = SolarClient.configured(solar_settings(settings))

    def answer(request):
        data = json.loads(request.content)
        name = data["response_format"]["json_schema"]["name"]
        assert data["reasoning_effort"] == (
            "low" if name in {"event", "route"} else "none"
        )
        return response(PROMPTS[name]["outputExample"])

    client.transport = httpx.MockTransport(answer)
    for name, spec in PROMPTS.items():
        assert (
            asyncio.run(client.ask(name, spec["inputExample"])) == spec["outputExample"]
        )
