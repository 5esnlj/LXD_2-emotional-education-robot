import json

from scripts.replay import replay


def test_journey(client, settings):
    assert replay(client) == "saved"
    records = json.loads(settings.store_path.read_text(encoding="utf-8"))["records"]
    assert len(records) == 1
    assert records[0]["summary"] == "마음과 바라는 점을 말하는 연습을 했다."
