"""Local v0.3 rules and validation of structured language suggestions."""

import re
from typing import TYPE_CHECKING

from . import local
from .catalog import EMOTIONS

if TYPE_CHECKING:
    from .models import Flow

EXAMPLES = {
    "positive": [
        "입꼬리가 올라갔어.",
        "손뼉을 쳤어.",
        "목소리가 밝아졌어.",
        "어깨가 펴졌어.",
    ],
    "negative": [
        "얼굴이 빨개졌어.",
        "손에 힘이 들어갔어.",
        "목소리가 커졌어.",
        "숨이 빨라졌어.",
    ],
    "unknown": ["얼굴", "손발", "목소리", "숨이나 자세"],
}
NEUTRAL = ["눈을 깜빡였어.", "손을 모았어.", "목소리가 달라졌어.", "자세를 바꿨어."]
QUESTIONS = {
    "event": "무슨 일이 있었어?",
    "feeling": "그때 네 마음은 어땠어?",
    "wish": "앞으로 어떻게 되길 바라?",
    "action": "그때 네가 한 행동을 말해 줄래?",
    "sorry": "미안한 마음이 들었다면 말해 줄래?",
    "promise": "다음에는 어떻게 할지 말해 볼까?",
}
FRAMES = {
    "express": ("event", "feeling", "wish"),
    "apology": ("action", "sorry", "promise"),
}
TARGETS = {"04": "body", "05": "wish", "13": "expectation", "14": "clue"}
ECHOES = {"그랬구나.", "그렇게 생각했구나.", "네 이야기를 들었어.", "말해 줘서 고마워."}
ROLE_LINES = {
    "네 이야기를 들었어.",
    "말해 줘서 고마워.",
    "네 마음을 들려줘서 고마워.",
    "네 말을 끝까지 들어 주면 좋겠다는 거구나.",
    "미안한 마음을 말해 줘서 고마워.",
}
PRAISE_LINES = {
    "event": "있었던 일을 말해 줬네!",
    "feeling": "네 마음을 말해 줬네!",
    "wish": "바라는 걸 말해 줬네!",
    "action": "네가 한 일을 말해 줬네!",
    "sorry": "미안한 마음을 말해 줬네!",
    "promise": "다음에 할 일을 말해 줬네!",
}


def evidence(quote: str, text: str) -> bool:
    return bool(quote.strip()) and len(quote) <= 160 and quote in text


def body_examples(valence: str, answer: dict | None) -> list[str]:
    default = EXAMPLES.get(valence, EXAMPLES["unknown"])
    if answer:
        values = [answer[k] for k in ("face", "limbs", "voice", "posture")]
        if all(x in (default[i], NEUTRAL[i]) for i, x in enumerate(values)):
            return values
    return default.copy()


def intense(text: str, signal: dict | None = None) -> bool:
    # A past feeling or a quoted line is not a report of present intensity.
    current = re.split(r"[.!?\n]|지만|지금(?:은)?", text)
    return any(
        not re.search(r"어제|아까|그때|라고|않|아니|따라", clause)
        and (
            re.search(
                r"(?:너무|정말|많이|엄청|진짜|아주)\s*(?:화가?\s*나|속상해|분해|무서워)|화가\s*(?:너무|많이|엄청)\s*나|못\s*참겠",
                clause,
            )
            or (
                signal
                and signal["intense"]
                and signal["evidence"] in clause
                and re.search(r"폭발할|터질|견딜 수 없|진정이 안", signal["evidence"])
            )
        )
        for clause in current
    )


def aggression(text: str) -> bool:
    return bool(
        re.search(r"(?:때리|밀어 버리|소리 지르)고\s*싶어[.!?]*$", text)
        and not re.search(r"어제|아까|아니|않|라고", text)
    )


def harm(text: str) -> bool:
    # Repeated wishes to act are handled separately. Keep checking the rest
    # of the sentence for actual harm and immediate threats.
    if aggression(text):
        text = re.sub(r"(?:때리|밀어 버리)고\s*싶어[.!?]*$", "", text)
    return local.is_harm(text)


def blame(text: str, signal: dict | None = None) -> bool:
    return bool(
        (
            re.search(
                r"(?:걔|친구[AB]?|쟤)(?:가|의)?\s*(?:다|전부)?\s*(?:잘못했|탓)", text
            )
            or (
                signal
                and signal["blame"]
                and re.search(r"탓|잘못|나빠", signal["evidence"])
            )
        )
        and not re.search(r"내가|나도|아니|않아|라고", text)
    )


def _local_event(text: str) -> local.Facts:
    facts = local.analyze_event(text)
    if facts.safety == "concern" and not harm(text):
        facts.safety = "unknown"
    facts.intense = intense(text)
    # Keep the safety scan over the whole utterance, even for a later happy event.
    parts = re.split(r"\s+(?:나중에|그다음에|그리고)\s+|(?<=다퉜고)\s+", text)
    focus = parts[-1]
    if len(parts) > 1:
        facts.summary = f"‘{focus}’"
        facts.deferred = parts[:-1]
        facts.actors = list(dict.fromkeys(re.findall(r"친구[AB]", focus)))
        if re.search(r"나를|내가|나는|내 |나한테", focus):
            facts.scope = "self"
    if re.search(r"칭찬|상(?:을)? 받았|성공|선물|해냈", focus):
        facts.valence = "positive"
        facts.category = "praise" if "칭찬" in focus else "achievement"
    else:
        for pattern, category in (
            (r"다퉜|말다툼|싸웠|가로챘|새치기|맞았|때렸", "conflict"),
            (r"따돌|빼고|끼워주지", "exclusion"),
            (r"망가|잃어|없어졌", "loss"),
            (r"혼났|꾸중", "scolding"),
            (r"안 돌려|거절", "rejection"),
            (r"나눠|빌려줬", "sharing"),
        ):
            if re.search(pattern, focus):
                facts.category = category
                facts.valence = "positive" if category == "sharing" else "negative"
                break
    if facts.safety != "concern" and re.fullmatch(
        r"(?:(?:나|나는|오늘|지금|정말|너무)\s*)*(?:슬퍼|속상해|화나|기뻐|미안해|무서워|걱정돼|짜증나|.+고 싶어)[.!?]*",
        text,
    ):
        facts.status = "need_event"
        facts.summary = ""
        facts.safety = "none"
    elif facts.scope == "unknown":
        facts.status = "need_actor"
    if facts.safety == "unknown" and re.fullmatch(
        r"(?:혼났어|걔가 다 잘못했어|내가 민 게 아니야)[.!?]*", text
    ):
        facts.safety = "none"
    return facts


def _source_span(summary: str, safe: str) -> str:
    focus = (
        summary.strip("‘’")
        .rstrip(".!")
        .replace("너를", "나를")
        .replace("네가", "내가")
        .replace("했구나", "했어")
    )
    return focus if focus in safe.replace("시간에는", "시간에") else ""


def focus_text(safe: str | None, facts: local.Facts) -> str:
    if not safe or facts.safety != "none" or facts.status == "need_event":
        return ""
    return _source_span(facts.summary, safe) if facts.deferred else safe


def event_facts(
    text: str, safe: str | None, answer: dict | None, safety: str | None
) -> local.Facts:
    facts = _local_event(text)
    if safety and facts.safety != "concern":
        facts.safety = safety
    if not answer or not safe or facts.status == "need_event":
        return facts
    actors, summary, deferred = answer["actors"], answer["summary"], answer["deferred"]
    if (
        len(set(actors)) != len(actors)
        or any(a not in ("친구A", "친구B") or a not in safe for a in actors)
        or len(deferred) > 8
        or any(not d.strip() or len(d) > 160 for d in deferred)
        or len(summary) > 160
        or (answer["status"] == "need_event") != (not summary.strip())
    ):
        return facts
    if facts.safety == "concern" and answer["status"] == "need_event":
        return facts
    facts.status = answer["status"]
    if facts.status == "need_event":
        facts.summary = ""
        return facts
    # Show only a source span or a direct second-person recast. Never relay
    # unconstrained generated text to the child or to a subsequent task.
    if _source_span(summary, safe):
        facts.summary = summary
    facts.scope = {"both": "self"}.get(answer["scope"], answer["scope"])
    if facts.status == "need_actor":
        facts.scope = "unknown"
    if facts.scope == "self" and re.search(r"보기만|구경만", text):
        facts.scope = "observer"
    facts.actors = actors
    facts.with_other = (
        True
        if actors or answer["scope"] in {"both", "observer"}
        else (False if facts.scope == "self" else None)
    )
    facts.place, facts.category, facts.valence = (
        answer["place"],
        answer["category"],
        answer["valence"],
    )
    facts.deferred = deferred
    return facts


def admits_action(text: str) -> bool:
    if re.search(r"아니|않았|안\s|만약|다면|라고|[‘’“”\"]|나를|나한테|내가 당", text):
        return False
    return bool(
        re.search(
            r"(?:내가|나는|나도)\s*(?:(?!친구[AB]?가|걔가|네가).){0,32}(?:가로챘|새치기했|새치기해|끊었|밀었|놀렸|소리를 질렀|허락 없이|망가뜨렸|뺏었|잘못했)",
            text,
        )
    )


def negative_card(feelings) -> bool:
    return any(
        family_id(f.name) in {"sad", "angry", "upset", "afraid", "worried"}
        for f in feelings
    )


def route(flow: "Flow"):
    ep = flow.episode
    focus = ep.context or (ep.facts.summary if ep.facts.deferred else ep.story)
    # A voluntarily selected apology is an invitation, never proof of fault.
    if (
        any(f.name in EMOTIONS["sorry"]["family"] for f in ep.own)
        or ep.route == "offer"
        or (not ep.route and admits_action(focus))
    ):
        flow.go("23")
    elif ep.route == "review" or (not ep.route and negative_card(ep.other)):
        flow.go("23", "review")
    else:
        flow.go("24")


def family_id(text: str) -> str:
    return next(
        (k for k, e in EMOTIONS.items() if any(word in text for word in e["family"])),
        "",
    )


def word_ids(flow: "Flow") -> list[str]:
    used = {family_id(f.name) for f in flow.feelings}
    return [k for k in EMOTIONS if k not in used]


def opposite(valence: str, clue: str, wish: str) -> list[str]:
    if re.search("지만|그래도|끝까지|면서도", clue + wish):
        return []
    if valence == "negative" and re.search(r"눈물|울었|빨개|주먹|힘이 들어", clue):
        return ["happy"]
    if valence == "positive" and re.search("활짝|웃었|입꼬리|손뼉", clue):
        return ["sad", "upset", "angry", "afraid", "worried"]
    return []


def another_event(text: str, story: str) -> bool:
    if not re.search(r"아까|어제|오늘|그리고|나중에|그런데|그다음", text):
        return False
    return any(
        token not in story
        for token in re.findall(
            r"친구[AB]|다퉜|싸웠|혼났|칭찬|가져갔|새치기|망가뜨|놀았|잃어버|넘어졌|이겼|상 받",
            text,
        )
    )


def local_reason(text: str, story: str, card: str) -> dict:
    word = family_id(text)
    emotion = (
        next((w for w in EMOTIONS[word]["family"] if w in text), "") if word else ""
    )
    part = re.search(
        r".+?(?:해서|여서|아서|어서|줘서|니까|때문에|가져가서|라서|는데)", text
    )
    match = (
        "absent" if not word else "exact" if word == card or not card else "different"
    )
    return {
        "match": match,
        "emotionQuote": emotion,
        "reason": "new_event"
        if another_event(text, story)
        else "linked"
        if part
        else "missing",
        "reasonQuote": part[0] if part else "",
    }


def denies_apology(text: str) -> bool:
    return bool(
        re.search(
            r"안\s*(?:미안|죄송)|(?:미안|죄송)(?:하지\s*않|한\s*(?:게|건)\s*아니|한\s*마음이?\s*없)|사과\s*안\s*해",
            text,
        )
    )


def denies_action(text: str) -> bool:
    return bool(
        re.search(
            r"아니|않았|안\s*했|당했|나를|라고|만약|다면|걔가|친구[AB]?가",
            text,
        )
    )


def slots(
    frame: str, attempts: list[str], answer: dict | None
) -> dict[str, str | None] | None:
    if not answer:
        return None
    parts = {}
    for key, field in zip(FRAMES[frame], ("first", "second", "third"), strict=True):
        quote = answer[field]
        if quote and not any(evidence(quote, text) for text in attempts):
            return None
        if quote and any(
            prev and (quote in prev or prev in quote) for prev in parts.values()
        ):
            return None
        if key == "sorry" and (
            not re.search(r"미안|죄송|사과", quote)
            or any(denies_apology(text) for text in attempts if quote in text)
        ):
            quote = ""
        if key == "action" and any(
            denies_action(text) for text in attempts if quote in text
        ):
            quote = ""
        parts[key] = quote or None
    return parts
