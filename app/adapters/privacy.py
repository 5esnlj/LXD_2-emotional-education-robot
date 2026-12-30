"""Outbound vocabulary for the synthetic demo. Reject all unknown tokens."""

import re

# A deliberately small vocabulary for synthetic demos. A negative list of
# identifiers cannot reliably distinguish real names from ordinary Korean words.
_VOCABULARY = """
학교에서 교실에서 집에서 공원에서 친구A 친구A가 친구A는 친구A랑 친구A를 친구A의
친구B 친구B가 친구B는 친구B랑 친구B를 친구B의 내 내가 나는 나를 혼자 같이
오늘 어제 지우개를 연필을 안 못 돌려줬어 돌려주지 않았어 빌려줬어
지우개가 없어졌어 가지고 갔어 속상했어 놀았어 웃었어 보기만 했어 났어
얼굴이 뜨거웠어 눈물이 났어 돌려주길 바랐어 하고 싶었어 놀고
서운해 슬퍼 기뻐 화나 무서워 걱정돼 슬펐어 기뻤어 화났어 무서웠어 걱정됐어
돌려줬을 때 서운했어 다음엔 쓰고 돌려줘 네 써서 미안해 물어볼게
말을 해서 소리를 질러서 천천히 말할게 먼저 물어봐 줘
"""
WORDS = frozenset(_VOCABULARY.split())


def anonymize(text: str, *, vocabulary: frozenset[str] = WORDS) -> str | None:
    if len(text) > 240 or not re.fullmatch(r"[가-힣AB .,!?]+", text):
        return None
    text = re.sub(r"짝꿍이", "친구A가", text)
    text = re.sub(r"짝꿍|친구(?![AB])", "친구A", text)
    tokens = re.findall(r"[^ .!?,]+", text)
    if tokens and all(word in vocabulary for word in tokens):
        return text
    return None


# Additional synthetic utterances for the Solar exercises. Never use unrestricted
# text, model-generated prose, a session identifier, or a nickname as context.
_EXAMPLES = """
혼났어 아까 맞았고 나중에 상 민 게 아니야 걔가 다 졌지만 끝까지 기뻐
안 돌려줘서 새치기해서 끊어서 미안해 미안했어 죄송해 미안함 미안한 마음
친구A를 친구B를 친구A한테 친구B한테 친구A의 친구B의 했고 친구A가 밀었어
급식 시간에는 체육 시간에 시간 쉬는 다퉜고 다퉜어 칭찬했어 칭찬을 받았어
친구A와 친구B와 친구A에게 친구B에게 친구A한테 친구B한테 친구A도 친구B도
친구A랑 친구B랑 친구A에게서 친구B에게서 나한테 나도 나에게 옆에서 봤어
걸 지켜봤어 그냥 있던 일이 있었어 혼자 했는데 없어 놀았고 그리고 그때
물건을 망가뜨렸어 빌려준 돌려받지 멀쩡했으면 좋겠어 돌려받고 싶었어
돌려주면 좋겠다고 가져갔어 가져가서 연필을 내 건데 돌려주지 않아서 줘서
얼굴이 빨개졌어 손에 힘이 들어갔어 목소리가 커졌어 숨이 빨라졌어
입꼬리가 올라갔어 손뼉을 쳤어 밝아졌어 어깨가 펴졌어 주먹을 꽉 쥐었어
아마 나를 싫어하는 것 같아 같았어 나도 말했다 말했어 들었어
그냥 너무 화가 나 많이 지금 도와줘 도움이 필요해 나 좀 네 탓이야
속상해 짜증나 짜증났어 화났어 같이 놀고 싶었을 거야 웃었어 울었어
차례를 가로챘어 끊어서 끊었을 끊었어 끊었을때 끝까지 들어 차례를 지킬게
말을 말할게 기다릴게 그만할게 안 할게 미안한 안했어 네가 잘못했어
아직 마음이 커 작아 보통이야 이번엔 숫자 셀래 숨 고르기 고를래
숫자를 세고 싶어 힘 나는 말 할래 다시 한 번 더 돌아갈래 다른 놀이
기다렸는데 오지 않아 아쉬웠어 약속한 약속을 지키지 않아서
화가 폭발할 터질 견딜 수 없어 진정이 안 돼 소리 지르고 싶어 때리고
나빠 잘못이야 전부 내가 망가뜨렸어 아니었어
"""
_SOLAR_WORDS = WORDS | frozenset(_EXAMPLES.split())


def solar_text(text: str) -> str | None:
    return anonymize(text, vocabulary=_SOLAR_WORDS)
