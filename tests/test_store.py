import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.adapters.store import SUMMARY, Store
from app.domain.catalog import load


def test_create_and_save_once(tmp_path):
    path = tmp_path / "data" / "store.json"
    store = Store(path)
    assert store.available()
    assert json.loads(path.read_bytes()) == load("fixtures/store.empty.json")
    episode = uuid4()
    assert store.save(episode, "별이의 원문") == "skipped"
    assert store.save(episode, "express") == "saved"
    first = path.read_bytes()
    assert store.save(episode, "help") == "saved"
    assert first == path.read_bytes()
    (entry,) = json.loads(first)["records"]
    assert entry.keys() == {"episodeId", "completedAt", "summary"}
    assert UUID(entry["episodeId"]) == episode
    assert datetime.fromisoformat(entry["completedAt"]).tzinfo == UTC
    assert entry["summary"] == SUMMARY["express"]


def test_existing_data_and_concurrent_updates(tmp_path):
    path = tmp_path / "store.json"
    example = load("fixtures/store.example.json")
    path.write_text(json.dumps(example), encoding="utf-8")
    stores = [Store(path), Store(path)]
    assert all(store.available() for store in stores)
    ids = [uuid4() for _ in range(8)]
    with ThreadPoolExecutor(4) as pool:
        jobs = [
            pool.submit(store.save, episode, "help")
            for episode in ids
            for store in stores
        ]
        assert all(job.result() == "saved" for job in jobs)
    assert Store(path).available()
    records = json.loads(path.read_bytes())["records"]
    assert records[0] == example["records"][0]
    assert len(records) == 9
    assert {UUID(item["episodeId"]) for item in records[1:]} == set(ids)


_RECORD = load("fixtures/store.example.json")["records"][0]


@pytest.mark.parametrize(
    "bad",
    [
        b"{",
        b"\xff",
        b'{"schemaVersion":1,"schemaVersion":1,"records":[]}',
        {},
        {"schemaVersion": 2, "records": []},
        {"schemaVersion": True, "records": []},
        {"schemaVersion": 1, "records": [], "extra": True},
        {"schemaVersion": 1, "records": {}},
        {"schemaVersion": 1, "records": [_RECORD, _RECORD]},
        {"schemaVersion": 1, "records": [_RECORD | {"nickname": "별이"}]},
        {"schemaVersion": 1, "records": [_RECORD | {"episodeId": "not-an-id"}]},
        {"schemaVersion": 1, "records": [_RECORD | {"summary": "아이 말"}]},
        {
            "schemaVersion": 1,
            "records": [_RECORD | {"completedAt": "2025-01-01T00:00:00+09:00"}],
        },
        {
            "schemaVersion": 1,
            "records": [_RECORD | {"completedAt": "2025-02-30T00:00:00Z"}],
        },
    ],
)
def test_malformed_store_never_overwritten(tmp_path, bad):
    path = tmp_path / "store.json"
    before = bad if isinstance(bad, bytes) else json.dumps(bad).encode()
    path.write_bytes(before)
    store = Store(path)
    assert not store.available()
    assert store.save(uuid4(), "observe") == "failed"
    assert path.read_bytes() == before
    path.write_text(json.dumps(load("fixtures/store.empty.json")), encoding="utf-8")
    assert store.available()
    path.unlink()
    assert not store.available()
    assert not path.exists()


@pytest.mark.parametrize("operation", ["replace", "fsync"])
def test_write_failure_preserves_file(tmp_path, monkeypatch, operation):
    path = tmp_path / "store.json"
    store = Store(path)
    assert store.available()
    before = path.read_bytes()

    def fail(*args):
        raise OSError("fault injection")

    with monkeypatch.context() as patch:
        patch.setattr(os, operation, fail)
        assert store.save(uuid4(), "help") == "failed"
    assert path.read_bytes() == before
    assert list(tmp_path.iterdir()) == [path]
    assert store.available()
    assert store.save(uuid4(), "observe") == "saved"
