from app.domain.catalog import INPUTS, STATES, load
from app.domain.engine import advance
from app.domain.models import Flow
from app.domain.prompts import prompt


def test_visit_every_screen():
    # 01 is owned by the device, before start and after 204.
    seen = {"01"}
    actions = [e["body"] for e in load("fixtures/journey.json")["events"][:-1]]
    paths = [
        actions,
        actions[:12]
        + [
            "yes",
            "unknown",
            "unseen",
            "more",
            "unknown",
            "next",
            "large",
            "play",
            "count",
            "numbers",
            "done",
            "same",
            "small",
            "yes",
            "cancel",
        ],
        [
            "regulate",
            "breathe",
            "done",
            "large",
            "choose",
            "encourage",
            "slowly",
            "stop",
            "medium",
            ("control", "pause"),
            "resume",
        ],
        [
            "journey",
            "next",
            ("text", "친구가 동생을 때린 걸 보기만 했어"),
            "yes",
            "use",
            "next",
            "yes",
            "next",
        ],
    ]
    for path in paths:
        flow = Flow("별이")
        for action in path:
            state = flow.point.state
            seen.add(state)
            screen = prompt(flow)
            assert screen.choices.keys() <= set(INPUTS[state]["choices"])
            assert not screen.text or INPUTS[state]["text"]
            if isinstance(action, dict):
                action = action["type"], action["value"]
            elif isinstance(action, str):
                action = "choice", action
            assert screen.permits(*action), (state, action)
            advance(flow, *action)
        seen.add(flow.point.state)
    assert seen == set(STATES)
