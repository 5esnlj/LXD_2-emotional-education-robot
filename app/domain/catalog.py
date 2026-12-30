import json

from app.config import ROOT


def load(path: str):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


_screens = load("contracts/states.json")["states"]
STATES = {screen["id"]: screen for screen in _screens}
INPUTS = load("contracts/inputs.json")
EMOTIONS = {item["id"]: item for item in load("fixtures/emotions.json")}

if len(_screens) != 35 or len(STATES) != 35 or STATES.keys() != INPUTS.keys():
    raise ValueError("Invalid screen and input catalogs")
