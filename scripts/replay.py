"""Run the supplied, fictitious journey against a local FastAPI server."""

import argparse
import json

import httpx

from app.config import ROOT


def replay(client):
    journey = json.loads((ROOT / "fixtures/journey.json").read_text(encoding="utf-8"))
    response = client.post("/api/v1/sessions", json=journey["start"])
    assert response.status_code == 201
    view = response.json()
    assert view["stateId"] == journey["initialState"] and view["revision"] == 0
    url = "/api/v1/sessions/" + view["sessionId"]
    for step in journey["events"]:
        assert view["stateId"] == step["fromState"]
        response = client.post(url + "/events", json=step["body"])
        assert response.status_code == step["expectedStatus"], step["fromState"]
        if response.status_code == 204:
            assert not response.content and step["expectedState"] is None
        else:
            view = response.json()
            assert view["stateId"] == step["expectedState"], step["fromState"]
            assert view["revision"] == step["body"]["revision"] + 1
    assert view["stateId"] == "29"
    assert client.get(url).status_code == 404
    return view["saveStatus"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    with httpx.Client(
        base_url=f"http://127.0.0.1:{parser.parse_args().port}", trust_env=False
    ) as client:
        print("02 → 29 → 204, saveStatus =", replay(client))
