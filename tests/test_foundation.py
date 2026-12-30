import yaml
from fastapi.testclient import TestClient

from app.config import ROOT, Settings
from app.domain.catalog import EMOTIONS, INPUTS, STATES
from app.main import create_app


def test_health(tmp_path):
    with TestClient(
        create_app(Settings(store_path=tmp_path / "store.json", ai_mode="local"))
    ) as client:
        result = client.get("/api/v1/health")
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        assert result.json() == {"status": "ok"}


def test_screen_contract():
    spec = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
    ids = spec["components"]["schemas"]["View"]["properties"]["stateId"]["enum"]
    assert len(STATES) == 35
    assert set(ids) == STATES.keys() == INPUTS.keys()
    assert STATES["01"]["key"] == "START"
    for state in ("06", "07"):
        assert EMOTIONS.keys() <= set(INPUTS[state]["choices"])


def test_openapi_published(client):
    spec = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
    spec["servers"] = [{"url": "/api/v1"}]
    assert client.get("/openapi.json").json() == spec


def test_errors_and_demo(client):
    assert "두리" in client.get("/").text
    assert client.get("/demo/client.js").status_code == 200
    for status, response in [
        (
            422,
            client.post(
                "/api/v1/sessions",
                content=b"\xff",
                headers={"content-type": "application/json"},
            ),
        ),
        (405, client.get("/api/v1/sessions")),
        (404, client.get("/api/v1/missing")),
    ]:
        assert response.status_code == status
        assert response.json().keys() == {"code", "message"}
        assert response.headers["cache-control"] == "no-store"


def test_wire_uuids(client):
    url = "/api/v1/sessions"
    sid = client.post(url, json={"nickname": "별이"}).json()["sessionId"]
    assert client.get(url + "/" + sid.replace("-", "")).status_code == 422
    response = client.post(
        url + "/" + sid + "/events",
        json={
            "type": "choice",
            "value": "journey",
            "eventId": sid.replace("-", ""),
            "revision": 0,
        },
    )
    assert response.status_code == 422
