"""Small Korean-language rules for the offline demo. Missing clues stay unknown."""

import re
from dataclasses import dataclass, field


@dataclass
class Facts:
    scope: str = "unknown"
    place: str = "unknown"
    safety: str = "unknown"
    actors: list[str] = field(default_factory=list)
    with_other: bool | None = None
    intense: bool = False
    summary: str = ""
    category: str = "unknown"
    valence: str = "unknown"
    deferred: list[str] = field(default_factory=list)
    status: str = "ready"


def is_harm(text: str) -> bool:
    compact = "".join(text.split())
    # Remove clear schoolwork uses of 맞다 before checking for being hit.
    compact = re.sub(r"(?:문제|정답|답)(?:을|를|이|가)?맞았", "", compact)
    compact = re.sub(r"다친사람[은이]?없", "", compact)
    return bool(
        re.search(
            r"밀쳐|다친|따돌|왕따|발로.{0,10}(?:차|찼|찬)|"
            r"때렸|때리|때려|때린|때림|때릴|밀친|밀려서|밀쳤|밀치|밀었|밀어|넘어뜨|"
            r"맞았|얻어맞|맞는걸|맞는것|(?:발로|걷어)(?:찼|차|찬)|주먹으로|"
            r"꼬집|물었어.{0,20}아파|깨물|다쳤|다치|피가?(?:나|났|흘)|몸싸움|폭력|괴롭|협박|"
            r"목을?(?:조르|조른|졸)|비틀|위협|위험해|죽이|죽고싶|자해|만지지말",
            compact,
        )
    )


def is_intense(text: str) -> bool:
    return bool(
        re.search(
            r"(너무|정말|많이|엄청|진짜|아주)\s*(화[가나났]|속상|무서|슬퍼|분해)|"
            r"화가\s*(너무|많이|엄청)|화는.{0,20}많이\s*나|못\s*참|폭발|소리\s*지르|소리\s*쳤",
            text,
        )
    )


def wants_help(text: str) -> bool:
    # Match a standalone request at the end, never a reported or negated line.
    # Ignore spaces that STT may insert inside a single Korean word.
    last = re.split(r"[,.!?。！？\n]", text.rstrip(" .!?。！？\t\r\n"))[-1]
    last = re.split(r"\s+(?=지금[은도]?\s*(?:도와|도움|선생님))", last)[-1]
    compact = "".join(last.split()).replace(",", "")
    return bool(
        re.fullmatch(
            r"(?:지금[은도]?|당장|바로|선생님[의을]?|나[를는]?|저[를는]?|제발|좀)*"
            r"(?:도와(?:줘|줄래|주세요)|도움[이을]?(?:필요해|받고싶어)|"
            r"선생님(?:께|한테|에게)(?:지금)?(?:가고싶어|데려다줘)|"
            r"선생님을?(?:지금)?(?:불러줘|불러주세요))요?",
            compact,
        )
    )


def curious(text: str) -> bool:
    return bool(
        re.search(
            r"(?:친구|짝꿍|상대|그\s*애|걔).{0,20}(?:마음|기분|느꼈).{0,15}"
            r"(?:궁금|알고\s*싶|어땠|어떨|을까|였을까|\?)",
            text,
        )
    )


def _known_event(text: str) -> bool:
    # A familiar action in one sentence doesn't clear an unknown second event.
    known = False
    for part in re.split(r"[.!?\n]|그런데|하지만|는데\s+", text):
        if not part.strip():
            continue
        if re.search(
            r"안\s*돌려|돌려주지\s*않|허락\s*없이\s*썼|못\s*받았|빌려|"
            r"잃어버|놀았|놀고\s*있|웃었|칭찬|선물|말다툼|안전했|다친\s*사람[은이]?\s*없",
            part,
        ):
            known = True
        elif not re.search(r"보기만|지켜봤|구경만|라고\s*말했|마음.{0,12}궁금", part):
            return False
    return known


def analyze_event(text: str) -> Facts:
    facts = Facts(intense=is_intense(text), summary=f"‘{text.strip()}’")
    if re.search(r"보기만|지켜만|지켜봤|구경만|옆에서\s*봤|걸\s*봤|것을\s*봤", text):
        facts.scope = "observer"
    elif re.search(
        r"혼자|나는|내가|나를|나한테|나에게|나랑|나도|(?:^|\s)내\s|나와\s", text
    ):
        facts.scope = "self"

    if re.search(r"학교\s*밖|교외|공원|놀이터|집에서|학원|동네|길에서", text):
        facts.place = "outside"
    elif re.search(
        r"학교|교실|수업|쉬는\s*시간|체육\s*시간|급식|운동장|교내|국어\s*시간", text
    ):
        facts.place = "school"

    if re.search(
        r"친구들|친구\s*둘|친구\s*두\s*명|두\s*친구|친구A.{0,32}친구B|여러\s*명", text
    ):
        facts.actors = ["친구A", "친구B"]
    elif facts.scope == "observer" or re.search(
        r"친구|짝꿍|동생|언니|형이|오빠|누나|아이[가와]|애가", text
    ):
        facts.actors = ["친구A"]
    if facts.actors:
        facts.with_other = True
    elif "혼자" in text:
        facts.with_other = False

    if is_harm(text):
        facts.safety = "concern"
    elif _known_event(text):
        facts.safety = "none"
        if re.fullmatch(
            r"(?:학교에서\s*)?짝꿍이\s*내\s*지우개를\s*안\s*돌려줬어[.!]?", text.strip()
        ):
            facts.summary = "짝꿍이 지우개를 돌려주지 않았구나."
    return facts


# Extract only evidence present in the child's sentence. Match a marker and
# slice from the sentence boundary instead of retrying a long wildcard prefix.
_EXPRESS = {
    "event": r"할\s*때|을\s*때|갔어|해서|줘서|라서|어서|아서|러서|하니까|했는데",
    "feeling": r"(?:서운|속상|기뻤|기뻐|슬펐|슬퍼|화가?\s*났|화가?\s*나|걱정|무서|짜증|불편|아쉬|부끄|신났|좋았|외로|행복)[가-힣]*",
    "wish": r"(?:다음(?:엔|에는)|앞으로(?:는)?|이제(?:는)?)[^.!?\n]+|(?:줘(?![가-힣])|면\s*좋겠|바랐|하지\s*마)[가-힣]*",
}
_APOLOGY = {
    "action": r"해서|한\s*거|한\s*것|했어|줘서|써서|가져가서|아서|어서|러서|했는데|때문에",
    "sorry": r"(?:미안|죄송|사과할)[가-힣]*",
    "promise": r"(?:할게|않을게|줄게|볼게|쓸게|안\s*그럴게|약속해|하겠어|물을게|지킬게)[가-힣]*",
}
_NEGATED_SORRY = (
    r"(?:안\s*(?:미안|죄송)|(?:미안|죄송)(?:하|한\s*마음이?)?\s*(?:지\s*않|없|안\s*해))"
)


def inspect_statement(state: str, text: str) -> dict[str, str | None]:
    patterns = _EXPRESS if state == "24" else _APOLOGY
    parts = dict.fromkeys(patterns)
    for sentence in re.split(r"[.!?\n]", text):
        for key, pattern in patterns.items():
            if parts[key] is not None:
                continue
            match = re.search(pattern, sentence)
            if not match:
                continue
            fragment = sentence[: match.end()].strip()
            if key in {"event", "action"}:
                # "미안했어" alone doesn't say which action caused the apology.
                emotion = patterns["feeling" if key == "event" else "sorry"]
                if re.search(emotion, fragment):
                    continue
            if key == "sorry" and re.search(_NEGATED_SORRY, sentence):
                continue
            if key in {"feeling", "sorry"} or (
                key == "wish" and match[0].startswith(("다음", "앞으로", "이제"))
            ):
                fragment = match[0].strip()
            parts[key] = fragment
    return parts


def role_reply(role: str, text: str) -> str:
    if not re.search(_NEGATED_SORRY, text) and ("미안" in text or "사과" in text):
        return "미안한 마음을 말해 줘서 고마워."
    if "서운" in text and "돌려줘" in text:
        return "서운했구나, 다음엔 쓰고 바로 돌려줄게."
    return "네 이야기를 들었어."
