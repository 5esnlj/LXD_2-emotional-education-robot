from dataclasses import dataclass

from . import guidance, word_game
from .catalog import EMOTIONS, INPUTS, STATES
from .models import Flow
from .play import PLAY_LABELS, play_prompt

LABELS = {
    "journey": "마음 여정",
    "regulate": "마음 조절 놀이",
    "guide": "사용 방법",
    "games": "마음말 게임",
    "finish": "마치기",
    "next": "다음",
    "example": "말하기 어려워",
    "yes": "맞아",
    "retry": "다시 말할래",
    "hot": "얼굴이 뜨거웠어",
    "tears": "눈물이 났어",
    "fist": "주먹을 꽉 쥐었어",
    "unknown": "잘 모르겠어",
    "more": "더 보기",
    "free": "내 말로 표현할래",
    "no": "달라",
    "use": "그대로 쓸래",
    "done": "다 했어",
    "skip": "넘어갈래",
    "small": "작아요",
    "medium": "보통이에요",
    "large": "커요",
    "repeat": "한 번 더",
    "new": "다른 이야기",
    "explore_other": "친구 마음도 궁금해",
    **{k: v["label"] for k, v in EMOTIONS.items()},
}

OVERRIDES = {
    "10": {"more": "더 있어", "done": "이 마음이면 돼"},
    "12": {"yes": "생각해 볼래", "no": "내 마음을 전할래"},
    "23": {"yes": "있어", "no": "없어"},
    "26B": {"done": "마칠래"},
}


@dataclass
class Prompt:
    caption: str
    choices: dict[str, str]
    text: bool
    controls: list[str]

    def permits(self, kind, value):
        if kind == "text":
            return self.text
        return value in (self.controls if kind == "control" else self.choices)


FACTS = {
    "safety": (
        "다치거나 위험한 일이 있었어?",
        {"concern": "있었어", "safe": "없었어", "unsure": "잘 모르겠어"},
    ),
    "scope": (
        "그때 너도 같이 있었어?",
        {"self": "내가 겪었어", "observer": "보기만 했어"},
    ),
    "actors": (
        "그때 다른 사람도 있었어?",
        {"alone": "혼자였어", "with_other": "함께 있었어"},
    ),
    "actor": ("누구의 마음을 생각해 볼까?", {"actor_1": "친구A", "actor_2": "친구B"}),
    "place": (
        "어디에서 있었던 일이야?",
        {"school": "학교", "outside": "학교 밖", "unsure": "잘 모르겠어"},
    ),
}
SUPPLEMENTS = {
    "event": "어떤 일이 있었을 때였어?",
    "feeling": "그때 네 마음은 어땠어?",
    "wish": "다음엔 어떻게 해 주면 좋겠어?",
    "action": "네가 한 일은 뭐였어?",
    "sorry": "미안한 마음을 어떻게 말해 볼까?",
    "promise": "다음에는 어떻게 해 볼래?",
}
OTHER = {
    "06": "그때 {상대}는 어떤 마음이었을까?",
    "07": "{상대}의 마음과 가까운 말은 뭘까?",
    "08B": "이 마음이었을 것 같아?",
    "09": "‘{상대}는 …했을 것 같아’로 말해 볼까?",
    "10": "다른 마음도 있었을까?",
}
OVERRIDES.update(
    {
        "14": {"unseen": "못 봤지만 생각해 볼래", "skip": "넘어갈래"},
        "17": {"play": "놀이할래", "continue": "바로 말할래"},
        "25": {"cancel": "사과 대신 내 마음을 말할래"},
        "27A": {"use": "선생님, 도와주세요.", "help": "지금 도움이 필요해"},
        "28": {"yes": "응", "no": "지금은 안 할래"},
        "30": {"resume": "이어서 할래"},
    }
)


def guided_prompt(flow: Flow, caption: str):
    """Only v0.3 differences. All other questions use the common catalogue."""
    state, phase, mode = flow.point.state, flow.point.phase, flow.point.mode
    ep = flow.episode
    if state == "02" and phase.startswith("game"):
        return word_game.game_prompt(flow)
    if state == "03B":
        if phase == "confirmSafety":
            return *FACTS["safety"], False
        if phase == "need_event":
            return (
                "어떤 일이 있었는지 조금 더 말해 줄래?",
                {"example": "말하기 어려워"},
                True,
            )
        if phase == "scope":
            return "그 일은 누구에게 있었어?", FACTS["scope"][1], False
    if state == "04":
        if phase == "examples":
            return (
                "이 중에 떠오르는 게 있어? "
                + " / ".join(x.rstrip(".") for x in ep.examples),
                {"unknown": "잘 모르겠어"},
                True,
            )
        return caption, {"examples": "예시 보기", "unknown": "잘 모르겠어"}, True
    if state in {"06", "07"}:
        ids = guidance.word_ids(flow)
        if state == "06":
            return (
                caption,
                {
                    **{k: LABELS[k] for k in ids[:3]},
                    "more": "더 보기",
                    "free": "내 말로 표현할래",
                },
                False,
            )
        suggested = [k for k in ids if k in ep.words]
        shown = suggested if len(suggested) == 3 and phase != "all" else ids
        options = {key: LABELS[key] for key in shown}
        if len(shown) < len(ids):
            options["all"] = "모두 보기"
        return (
            caption,
            options | {"free": "내 말로 표현할래", "unknown": "잘 모르겠어"},
            False,
        )
    if state == "08B" and ep.candidate in ep.fit_checks:
        label = LABELS[ep.candidate]
        question = (
            "친구도 그런 마음이었을 것 같아?"
            if mode == "other"
            else f"그렇게 느낄 수도 있어. ‘{label}’를 그대로 둘까, 다른 말을 골라 볼까?"
        )
        return (
            question,
            {"yes": "그대로 둘래", "no": "다시 고를래", "free": "내 말로 표현할래"},
            False,
        )
    if state == "09" and ep.pending_feeling:
        return (
            flow.point.question,
            {"use": LABELS[ep.candidate], "change": ep.pending_feeling.name[:80]},
            False,
        )
    if state == "14" and phase == "observed":
        return "직접 본 표정이나 들은 말이 있었어?", {"skip": "넘어갈래"}, True
    if state == "17":
        return caption, {"play": "놀이할래", "continue": "바로 말할래"}, True
    if state == "18" or (state == "22" and phase in ("retry", "size")):
        question, choices, _ = play_prompt(flow)
        if state == "18":
            first = flow.play.preference or "breathe"
            choices = [first, *[k for k in choices if k != first]]
        if flow.play.preference and phase == "retry":
            question = f"‘{PLAY_LABELS[flow.play.preference]}’ 놀이를 골라 볼까?"
        return question, {k: PLAY_LABELS[k] for k in choices}, True
    if state == "23" and phase == "review":
        return (
            "그때 네가 친구에게 한 행동이 있었어?",
            {"yes": "있었어", "no": "없었어", "skip": "잘 모르겠어"},
            False,
        )
    if state in {"24", "25", "26A"}:
        choices = {"cancel": "사과 대신 내 마음을 말할래"} if state == "25" else {}
        if phase != "main":
            return (
                flow.point.question or guidance.QUESTIONS[phase],
                {"skip": "넘어갈래", **choices},
                True,
            )
        if state == "26A":
            choices = {"use": "그대로 쓸래"} if ep.statement else {}
        return caption, choices, True


def base_prompt(flow: Flow):
    state, phase, mode = flow.point.state, flow.point.phase, flow.point.mode
    ep = flow.episode
    caption = STATES[state]["caption"]
    choices = INPUTS[state]["choices"]
    text = INPUTS[state]["text"]
    labels = LABELS | OVERRIDES.get(state, {})
    if mode == "other":
        caption = OTHER.get(state, caption)
    if ep:
        caption = caption.replace("{상대}", ep.actor)
    if flow.guided:
        custom = guided_prompt(flow, caption)
        if custom:
            return custom
    if state == "02":
        text = False
        choices = [
            "journey",
            "regulate",
            *(["games"] if flow.guided else []),
            "guide",
            "finish",
        ]
        caption = caption.replace("{호칭}", flow.nickname)
        if phase == "guide":
            caption = (
                "보기를 누르거나 네 이야기를 써 줘. 힘들 땐 멈추거나 도움을 청해도 돼."
            )
    elif state == "03B":
        if phase in FACTS:
            question, options = FACTS[phase]
            return question, options, False
        choices = ["example"]
        if phase == "example":
            caption = STATES[state]["hint"]
    elif state == "03C":
        if phase == "observerOpt":
            return (
                "친구 마음을 생각해 볼까?",
                {"explore": "생각해 볼래", "skip": "넘어갈래"},
                False,
            )
        caption = caption.replace("{사건요약}", ep.facts.summary or ep.story)
        choices = ["yes", "retry"]
    elif state == "04":
        choices = ["hot", "tears", "fist", "unknown"]
    elif state in {"06", "07"}:
        used = {f.name for f in flow.feelings}
        words = (
            list(EMOTIONS)[:3]
            if state == "06"
            else [k for k in EMOTIONS if k != "sorry"]
        )
        choices = [k for k in words if EMOTIONS[k]["label"] not in used]
        choices += ["more", "free"] if state == "06" else ["free", "unknown"]
    elif state == "08A":
        caption = EMOTIONS[ep.candidate]["meaning"]
    elif state == "09":
        choices = ["use", "unknown"]
        if not ep.candidate:
            choices = ["unknown"]
        else:
            labels["use"] = "‘" + EMOTIONS[ep.candidate]["label"] + "’ 그대로 쓸래"
    elif state == "11":
        choices = ["unknown"]
        if (
            mode == "self"
            and ep.facts.safety == "none"
            and ep.facts.with_other
            and ep.facts.place == "outside"
            and not ep.explore_other
        ):
            choices += ["explore_other"]
        feeling = next(f for f in flow.feelings if not f.reason_asked)
        verb = next(
            (e["past"] for e in EMOTIONS.values() if e["label"] == feeling.name),
            "그런 마음이 들었어",
        )
        caption = caption.replace("{감정서술어}", verb)
        if mode == "other":
            caption = (
                f"‘{feeling.name}’라고 생각했구나. 어떤 모습을 보고 그렇게 생각했어?"
            )
    elif state == "15":
        caption = "우리가 생각해 본 거야. " + caption
    elif state == "17":
        text = False
    elif "18" <= state <= "22":
        caption, choices, text = play_prompt(flow)
        labels = PLAY_LABELS
    elif state in {"24", "25"}:
        choices = ["cancel"] if state == "25" else []
        if phase != "main":
            choices = ["skip", *choices]
            caption = SUPPLEMENTS[phase]
    elif state == "26A":
        choices = ["use"]
        caption = f"‘{ep.statement[:1400]}’ {caption}"
    elif state == "26B":
        caption = "친구 역할 연습 · " + ep.reply
    elif state == "28":
        if phase == "showHelp":
            caption = "이 화면을 선생님께 보여 드려도 돼. 선생님, 도와주세요."
            choices = ["next"]
        else:
            choices = ["yes", "no"]
    elif state == "29":
        caption = caption.replace("{과정칭찬}", flow.praise)
    return caption, {key: labels[key] for key in choices}, text


def prompt(flow: Flow) -> Prompt:
    state = flow.point.state
    caption, choices, text = base_prompt(flow)
    controls = [] if state == "30" else ["pause"]
    if flow.guided or state <= "27B":
        controls.append("help")
    if flow.guided or "03B" <= state <= "16" or "23" <= state <= "26B":
        controls.append("regulate")
    if STATES[state]["waitSec"]:
        controls.append("idle")
    if flow.point.question:
        caption = flow.point.question
    if flow.point.reflection and not flow.idle:
        caption = flow.point.reflection + " " + caption
    if flow.idle == 1:
        hint = STATES[state]["hint"]
        if flow.point.phase != "main" or flow.point.mode == "other":
            hint = "천천히 생각해도 괜찮아."
        if flow.guided:
            hint = "천천히 생각해도 괜찮아."
            if state == "26A" and flow.point.phase == "main":
                hint = f"아까 한 말은 ‘{flow.episode.statement[:1300]}’이야."
            elif state == "04" and flow.point.phase == "main":
                hint = "예시가 필요하면 예시 보기를 눌러 줘."
        caption += " " + hint
    elif flow.idle == 2:
        controls.append("continue")
        choices, text = {}, False
        caption = (
            "계속할까, 마음 조절 놀이를 할까?"
            if "regulate" in controls
            else "계속할까, 잠깐 멈출까?"
        )
    return Prompt(caption, choices, text, controls)
