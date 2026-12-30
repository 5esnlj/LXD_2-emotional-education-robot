"""State transitions. Caller validates inputs against the current prompt first."""

from app.errors import Problem

from . import guidance, local, play
from .catalog import EMOTIONS
from .models import Episode, Feeling, Flow, Suggestion
from .prompts import LABELS

PRAISE = {
    "express": "마음이랑 바라는 걸 함께 말했네!",
    "observe": "친구의 마음을 생각해 보았네!",
    "apology": "미안한 마음을 표현해 보았네!",
    "help": "도움을 청하는 연습을 했네!",
}
THANKS = "오늘 이야기해 줘서 고마워."
UNKNOWN = {"잘 모르겠어", "모르겠어", "몰라"}


def next_fact(flow: Flow):
    facts = flow.episode.facts
    if facts.safety == "unknown":
        flow.go("03B", "safety")
    elif facts.status == "need_event" and facts.safety == "none":
        flow.go("03B", "need_event")
    elif facts.scope == "unknown":
        flow.go("03B", "scope")
    elif facts.safety == "none":
        if facts.with_other is None:
            flow.go("03B", "actors")
        elif len(facts.actors) > 1:
            flow.go("03B", "actor")
        elif facts.with_other and facts.scope == "self" and facts.place == "unknown":
            flow.go("03B", "place")
        else:
            flow.go("03C")
    else:
        flow.go("03C")


def story(flow: Flow, choice: str | None, value: str, suggestion: Suggestion):
    ep = flow.episode
    phase = flow.point.phase
    facts = ep.facts
    if choice == "example":
        return flow.go("03B", "example")
    if choice is None:
        ep.story = value
        ep.facts = suggestion.facts or local.analyze_event(value)
    elif phase == "safety":
        facts.safety = "none" if choice == "safe" else "concern"
    elif phase == "scope":
        facts.scope = choice
        if choice == "observer" and not facts.actors:
            facts.with_other = True
            facts.actors = ["친구A"]
    elif phase == "actors":
        facts.with_other = choice == "with_other"
        facts.actors = ["친구A"] if facts.with_other else []
    elif phase == "actor":
        ep.actor = facts.actors[0 if choice == "actor_1" else 1]
        facts.actors = [ep.actor]
    elif phase == "place":
        facts.place = "school" if choice == "school" else "outside"
    if len(ep.facts.actors) == 1:
        ep.actor = ep.facts.actors[0]
    next_fact(flow)


def confirm(flow: Flow, choice: str):
    ep = flow.episode
    if choice == "retry":
        flow.episode = Episode(id=ep.id)
        flow.go("03B")
    elif choice == "explore":
        flow.go("13", mode="other")
    elif choice == "skip":
        flow.go("29")
    elif ep.facts.scope == "observer":
        if ep.facts.safety == "none":
            flow.go("03C", "observerOpt")
        else:
            flow.go("27A")
    else:
        flow.go("04", mode="self")


def reasons(flow: Flow):
    ep = flow.episode
    if any(not f.reason_asked for f in flow.feelings):
        flow.go("11", mode=flow.point.mode)
    elif flow.point.mode == "other":
        flow.go("15", mode="other")
    elif (
        ep.facts.safety == "none"
        and ep.facts.with_other
        and (ep.facts.place == "school" or ep.explore_other)
    ):
        flow.go("12")
    else:
        flow.go("16")


def cards(flow: Flow, choice: str | None, value: str):
    ep = flow.episode
    state, mode = flow.point.state, flow.point.mode
    if state in {"06", "07"}:
        if choice == "more":
            flow.go("07", mode=mode)
        elif choice == "free":
            ep.candidate = ""
            flow.go("09", mode=mode)
        elif choice == "unknown":
            reasons(flow)
        else:
            ep.candidate = choice
            flow.go("08A", mode=mode)
    elif state == "08A":
        flow.go("08B", mode=mode)
    elif state == "08B":
        if choice != "yes":
            ep.candidate = ""
            if choice == "no":
                ep.rejects += 1
                if ep.rejects < 3:
                    return flow.go("06", mode=mode)
        flow.go("09", mode=mode)
    elif state == "09":
        if choice != "unknown":
            name = EMOTIONS[ep.candidate]["label"] if choice == "use" else value
            if any(f.name == name for f in flow.feelings):
                raise Problem("INVALID_EVENT")
            flow.feelings.append(Feeling(name))
        ep.rejects = 0
        ep.candidate = ""
        if choice == "unknown" or len(flow.feelings) == 3:
            reasons(flow)
        else:
            flow.go("10", mode=mode)
    elif state == "10":
        if choice == "more":
            flow.go("06", mode=mode)
        else:
            reasons(flow)
    elif state == "11":
        if choice == "explore_other":
            ep.explore_other = True
            return
        feeling = next(f for f in flow.feelings if not f.reason_asked)
        if not choice and value.rstrip(".!?") not in UNKNOWN:
            feeling.reason = value
        feeling.reason_asked = True
        reasons(flow)


def statement(flow: Flow, choice: str | None, value: str, suggestion: Suggestion):
    state, phase = flow.point.state, flow.point.phase
    ep = flow.episode
    if choice == "cancel":
        ep.statement = ""
        ep.parts.clear()
        ep.supplements.clear()
        return flow.go("24")
    if phase == "main":
        ep.statement = value
        ep.parts = suggestion.parts or local.inspect_statement(state, value)
        ep.supplements = [k for k, v in ep.parts.items() if not v]
    else:
        ep.supplements.pop(0)
        if choice != "skip" and value.rstrip(".!?") not in UNKNOWN:
            ep.parts[phase] = value
            ep.statement += " " + value
    if ep.supplements:
        return flow.go(state, ep.supplements[0])
    if all(ep.parts.values()):
        ep.completed.append("express" if state == "24" else "apology")
    flow.go("26A" if ep.facts.with_other else "29")


def control(flow: Flow, value: str):
    if value == "idle":
        flow.idle += 1
        if flow.idle < 3:
            return
        value = "pause"
    flow.idle = 0
    if value == "pause":
        flow.pause_point = flow.point
        flow.go("30")
    elif value == "help":
        flow.play = flow.pause_point = flow.game = None
        flow.go("28")
    elif value == "regulate" and flow.guided:
        if flow.point.state == "30":
            flow.point, flow.pause_point = flow.pause_point, None
        if flow.play:
            flow.play.preference = ""
            flow.go("18")
        else:
            play.begin(flow, "interrupt")
    elif value == "regulate":
        play.begin(flow, "interrupt")


def advance(flow: Flow, kind: str, value: str, suggestion: Suggestion | None = None):
    suggestion = suggestion or Suggestion()
    state = flow.point.state
    ep = flow.episode
    choice = value if kind == "choice" else None
    if kind == "control":
        return control(flow, value)
    flow.idle = 0
    if kind == "text" and state != "27A":
        if local.wants_help(value):
            return control(flow, "help")
        if value.rstrip(".!?") in UNKNOWN and state in {
            "04",
            "05",
            "09",
            "11",
            "13",
            "14",
        }:
            choice = "unknown"
        harm = guidance.harm(value) if flow.guided else local.is_harm(value)
        if not ep and harm:
            return control(flow, "help")
        if ep:
            if state != "03B" and harm:
                ep.facts.safety = "concern"
                ep.completed.clear()
                flow.play = None
                return flow.go("27A")
            if not flow.guided:
                ep.facts.intense |= local.is_intense(value)
            ep.explore_other |= local.curious(value)

    if choice in {"journey", "new"}:
        flow.episode = Episode()
        flow.save_status = "none"
        flow.praise = ""
        flow.go("03A")
    elif state == "02":
        if choice == "guide":
            flow.go("02", "guide")
        else:
            play.begin(flow, "home")
    elif state == "03A":
        flow.go("03B")
    elif state == "03B":
        story(flow, choice, value, suggestion)
    elif state == "03C":
        confirm(flow, choice)
    elif state == "04":
        ep.body = "" if choice == "unknown" else (LABELS[choice] if choice else value)
        flow.go("05", mode="self")
    elif state == "05":
        ep.wish = "" if choice else value
        flow.go("06", mode="self")
    elif "06" <= state <= "11":
        cards(flow, choice, value)
    elif state == "12":
        if choice == "yes":
            flow.go("13", mode="other")
        else:
            flow.go("16")
    elif state == "13":
        ep.other_wish = "" if choice else value
        flow.go("14", mode="other")
    elif state == "14":
        ep.clue = "" if choice else value
        flow.go("15" if choice == "skip" else "06", mode="other")
    elif state == "15":
        if ep.other or ep.other_wish or ep.clue:
            ep.completed.append("observe")
        flow.go("29" if ep.facts.scope == "observer" else "16")
    elif state == "16":
        ep.size = value
        if value == "large" or ep.facts.intense:
            flow.go("17")
        else:
            flow.express()
    elif state == "17":
        if choice == "play":
            play.begin(flow, "expression")
        else:
            flow.express()
    elif "18" <= state <= "22":
        play.advance_play(flow, kind, value)
    elif state == "23":
        if flow.point.phase == "review" and choice == "yes":
            flow.go("23")
        else:
            flow.go("25" if choice == "yes" else "24")
    elif state in {"24", "25"}:
        statement(flow, choice, value, suggestion)
    elif state == "26A":
        ep.practice = ep.statement if choice == "use" else value
        ep.reply = suggestion.reply or local.role_reply(ep.actor, ep.practice)
        flow.go("26B")
    elif state == "26B":
        flow.go("26A" if choice == "repeat" else "29")
    elif state == "27A":
        if choice == "help":
            return control(flow, "help")
        ep.practice = "선생님, 도와주세요." if choice == "use" else value
        ep.completed.append("help")
        flow.go("27B")
    elif state == "27B":
        flow.go("28")
    elif state == "28":
        if choice == "yes":
            flow.go("28", "showHelp")
        else:
            flow.go("29" if ep else "02")
            flow.play = None
    elif state == "30":
        flow.point = flow.pause_point
        flow.pause_point = None

    if suggestion.reflection:
        flow.point.reflection = suggestion.reflection
    if flow.point.state == "29" and state != "30" and ep:
        flow.praise = PRAISE[ep.completed[-1]] if ep.completed else THANKS
        flow.save_status = "skipped"
