"""Per-attempt evidence, expression scaffolding and feeling confirmation."""

from app.errors import Problem

from . import guidance, local
from .catalog import EMOTIONS
from .engine import UNKNOWN, reasons
from .models import Feeling, Flow


def choose_feeling(flow: Flow, feeling: Feeling):
    ep = flow.episode
    if any(f.name == feeling.name for f in flow.feelings):
        raise Problem("INVALID_EVENT")
    flow.feelings.append(feeling)
    # A route prepared for an earlier selection cannot decide the new one.
    ep.route = ""
    ep.rejects = 0
    ep.candidate = ""
    ep.pending_feeling = None
    if len(flow.feelings) == 3:
        reasons(flow)
    else:
        flow.go("10", mode=flow.point.mode)


def read_reason(
    flow: Flow, value: str, result: dict | None, *, attempted: bool = False
):
    ep = flow.episode
    candidate = ep.candidate
    if flow.point.state == "11":
        feeling = next(f for f in flow.feelings if not f.reason_asked)
        candidate = guidance.family_id(feeling.name)
    if result:
        emotion, reason = result["emotionQuote"], result["reasonQuote"]
        if (
            (emotion and not guidance.evidence(emotion, value))
            or (reason and not guidance.evidence(reason, value))
            or (result["match"] == "absent") != (not emotion)
            or (result["reason"] == "missing") != (not reason)
            or (
                candidate
                and result["match"] in {"exact", "same_family"}
                and guidance.family_id(emotion) not in {"", candidate}
            )
        ):
            result = None
    if not result:
        result = guidance.local_reason(value, ep.story, candidate)
        if attempted and candidate:
            result["match"] = "absent"
            result["emotionQuote"] = ""
    emotion, reason = result["emotionQuote"], result["reasonQuote"]
    is_new = result["reason"] == "new_event" and guidance.another_event(value, ep.story)
    if is_new:
        ep.facts.deferred.append(value)
        reason = ""
    if flow.point.state == "11":
        feeling.reason = None if is_new else reason or (value if not emotion else None)
        feeling.reason_asked = True
        reasons(flow)
    else:
        if not emotion and candidate:
            name = EMOTIONS[candidate]["label"]
        else:
            name = emotion or value
        current = Feeling(name, reason or None, bool(reason) or is_new)
        if (
            candidate
            and result["match"] in {"near", "different"}
            and guidance.family_id(name) != candidate
        ):
            ep.pending_feeling = current
            flow.go("09", "confirmWord", flow.point.mode)
            flow.point.question = (
                "마음이 바뀐 걸까?"
                if result["match"] == "near"
                else "어떤 말이 지금 마음에 더 가까워?"
            )
        else:
            choose_feeling(flow, current)
    if is_new:
        flow.point.reflection = "다른 일은 잠깐 따로 둘게."


def confirm_word(flow: Flow, choice: str):
    feeling = flow.episode.pending_feeling
    if choice == "use":
        feeling.name = EMOTIONS[flow.episode.candidate]["label"]
    choose_feeling(flow, feeling)


def reset_attempt(flow: Flow):
    ep = flow.episode
    ep.attempts.clear()
    ep.asked.clear()
    ep.parts.clear()


def begin_attempt(flow: Flow):
    if flow.point.phase == "main":
        reset_attempt(flow)
        if flow.point.state != "26A":
            flow.episode.frame = "express" if flow.point.state == "24" else "apology"


def apply_slots(
    flow: Flow,
    value: str,
    parts: dict | None,
    *,
    skip: bool = False,
    rewrite: bool = False,
    failed: bool = False,
):
    ep, state, phase = flow.episode, flow.point.state, flow.point.phase
    keys = guidance.FRAMES[ep.frame]
    if not skip:
        if rewrite:
            # Do not repeat an aggressive line to the student or role-play it.
            flow.point.question = "어떤 행동이 있었는지 다시 말해 줄래?"
            flow.point.reflection = "일어난 일을 말해 보자."
            return
        ep.attempts.append(value)
        if parts is None and not failed:
            parts = local.inspect_statement(
                "24" if ep.frame == "express" else "25", value
            )
            if (
                phase in keys
                and not any(parts.values())
                and value.rstrip(".!?") not in UNKNOWN
            ) and not (
                phase in {"sorry", "action"} and ("아니" in value or "않" in value)
            ):
                parts[phase] = value
            if ep.frame == "apology":
                if guidance.denies_action(value):
                    parts["action"] = None
                if guidance.denies_apology(value):
                    parts["sorry"] = None
        if parts:
            ep.parts.update({key: part for key, part in parts.items() if part})
    missing = next((k for k in keys if not ep.parts.get(k) and k not in ep.asked), None)
    if missing:
        ep.asked.add(missing)
        flow.go(state, missing)
        return
    full = all(ep.parts.get(k) for k in keys)
    if full and ep.frame not in ep.completed:
        ep.completed.append(ep.frame)
    attempt = " ".join(ep.attempts)
    if state == "26A":
        ep.practice = attempt
        ep.reply = "네 이야기를 들었어."
        flow.go("26B")
    else:
        ep.statement = attempt
        flow.go("26A" if ep.facts.with_other else "29")
