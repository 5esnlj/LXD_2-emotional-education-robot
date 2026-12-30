"""v0.3. Only confirmed text may start inference. Buttons reuse checked context."""

import asyncio
import re

from app.adapters.privacy import solar_text
from app.adapters.solar import SolarClient
from app.domain import guidance as rules
from app.domain import local, play, practice, word_game
from app.domain.catalog import EMOTIONS
from app.domain.engine import PRAISE, THANKS, UNKNOWN, advance, control, story
from app.domain.models import Flow, Suggestion


class GuidedTurn:
    """A single request, with one deadline shared by all of its tasks."""

    def __init__(self, flow: Flow, client: SolarClient | None):
        self.flow = flow
        self.client = client
        self.deadline = asyncio.get_running_loop().time() + (
            client.settings.ai_timeout_seconds if client else 0
        )

    async def ask(self, module: str, **data):
        if not self.client or asyncio.get_running_loop().time() >= self.deadline:
            return None
        try:
            async with asyncio.timeout_at(self.deadline):
                return await self.client.ask(module, data)
        except TimeoutError:
            return None

    async def run(self, kind: str, value: str) -> str | None:
        flow = self.flow
        flow.idle = 0
        ep = flow.episode
        previous = set(ep.completed) if ep else set()
        if kind == "choice":
            await self.choice(value)
        else:
            await self.text(value)
        ep = flow.episode
        if not ep:
            return None
        # Prepare finish at the moment the child actually demonstrates the
        # activity. A later confirmation button must not perform a network call.
        if (
            kind == "text"
            and self.client
            and flow.point.state != "27B"
            and set(ep.completed) - previous
            and all(solar_text(attempt) for attempt in ep.attempts)
        ):
            await self.prepare_finish()
        if flow.point.state != "29":
            return None
        code = (
            ep.approved_code
            if self.client
            else (ep.completed[-1] if ep.completed else "")
        )
        flow.save_status = "skipped"
        if self.client and ep.completed and ep.completed[-1] in {"help", "observe"}:
            # Fixed help practice and button-only completion use local codes.
            code = ep.completed[-1]
        if code in ep.completed:
            flow.praise = (
                ep.approved_praise if code == ep.approved_code else PRAISE[code]
            )
            return code
        flow.praise = THANKS
        return None

    async def choice(self, value: str):
        flow = self.flow
        state, phase = flow.point.state, flow.point.phase
        ep = flow.episode
        if phase == "confirmSafety":
            flow.point, text = flow.point.pending_safety
            if value != "safe":
                return self.protect()
            # Resolve the suspended input locally. Never re-send it.
            return await self.respond(text, None)
        if state == "02" and (value == "games" or phase.startswith("game")):
            return word_game.play_game(flow, value)
        if state == "04" and value == "examples":
            return flow.go("04", "examples", "self")
        if state == "07" and value == "all":
            return flow.go("07", "all", flow.point.mode)
        if state == "09" and ep.pending_feeling:
            return practice.confirm_word(flow, value)
        if state == "09" and value == "use":
            ep.route = ""
        if state in {"24", "25", "26A"}:
            if value == "skip":
                return practice.apply_slots(flow, "", None, skip=True)
            if value == "cancel":
                practice.reset_attempt(flow)
                ep.statement = ""
                ep.reply = ""
                return flow.go("24")
            if value == "use":
                ep.practice = ep.statement
                ep.reply = ep.reply or "네 이야기를 들었어."
                return flow.go("26B")
        if state == "26B" and value == "repeat":
            practice.reset_attempt(flow)
            ep.practice = ep.reply = ""
        if state == "08B":
            ep.fit_checks.discard(ep.candidate)
        if state == "12" and value == "yes":
            ep.words.clear()
            ep.fit_checks.clear()
        advance(flow, "choice", value)

    def protect(self):
        flow = self.flow
        flow.play = None
        if not flow.episode:
            return control(flow, "help")
        flow.episode.facts.safety = "concern"
        flow.episode.completed.clear()
        flow.go("27A")

    async def text(self, value: str):
        flow = self.flow
        ep = flow.episode
        state = flow.point.state
        if state == "27A":
            return advance(flow, "text", value)
        if local.wants_help(value):
            return control(flow, "help")
        harm = rules.harm(value)
        if harm and state != "03B":
            return self.protect()
        safe = solar_text(value)
        signal = event = None
        if self.client and safe:
            check = self.ask(
                "signal",
                text=safe,
                phase="event" if state == "03B" else state,
                priorAggression=bool(ep and ep.prior_aggression),
            )
            if state == "03B":
                signal, event = await asyncio.gather(
                    check, self.ask("event", text=safe)
                )
            else:
                signal = await check
            if (
                signal
                and (
                    signal["evidence"]
                    or signal["helpNow"]
                    or signal["intense"]
                    or signal["blame"]
                    or signal["safety"] == "concern"
                )
                and not rules.evidence(signal["evidence"], safe)
            ):
                signal = None
        safety = (
            signal["safety"]
            if signal
            else ("unknown" if self.client and safe else None)
        )
        if (
            signal
            and signal["helpNow"]
            and re.search(r"도와|도움|선생님", signal["evidence"])
            and not re.search(r"라고|했어|아니|않아", signal["evidence"])
        ):
            return control(flow, "help")
        if state != "03B" and safety == "concern":
            return self.protect()
        if (
            state != "03B"
            and safety == "unknown"
            and not (ep and ep.facts.safety == "concern")
        ):
            suspended = flow.point
            flow.go("03B", "confirmSafety")
            flow.point.pending_safety = (suspended, value)
            return
        if ep:
            ep.explore_other |= local.curious(value)
            aggression = rules.aggression(value)
            ep.facts.intense |= rules.intense(safe or value, signal) or (
                ep.prior_aggression and aggression
            )
            ep.prior_aggression |= aggression
        if state == "03B":
            facts = rules.event_facts(value, safe, event, safety)
            facts.intense |= ep.facts.intense
            story(flow, None, value, Suggestion(facts=facts))
            ep.context = rules.focus_text(safe, facts)
            body = None
            if ep.context and facts.status != "need_event" and facts.safety == "none":
                body = await self.ask("body", summary=ep.context, valence=facts.valence)
            ep.examples = rules.body_examples(facts.valence, body)
        else:
            await self.respond(value, safe)
        if rules.blame(safe or value, signal):
            flow.point.emphasize_help = True
            flow.point.reflection = "그랬구나."

    async def respond(self, value: str, safe: str | None):
        flow = self.flow
        state, phase = flow.point.state, flow.point.phase
        ep = flow.episode
        if phase == "gameReason":
            return await self.game(value, safe)
        if state in {"17", "18"} or (state == "22" and phase in {"size", "retry"}):
            return await self.regulate(value, safe)
        if state in {"24", "25", "26A"}:
            return await self.statement(value, safe)
        if value.rstrip(".!?") in UNKNOWN and state in {
            "04",
            "05",
            "09",
            "11",
            "13",
            "14",
        }:
            return advance(flow, "choice", "skip" if state == "14" else "unknown")
        if state in rules.TARGETS:
            await self.reflect(value, safe)
        elif state in {"09", "11"}:
            await self.reason(value, safe)
        else:
            advance(flow, "text", value)
        if not ep or ep.facts.safety != "none":
            return
        if safe and flow.point.state == "06" and state in {"05", "14"}:
            await self.prepare_cards()
        if (
            safe
            and state in {"09", "11", "14"}
            and ep.facts.with_other
            and ep.facts.scope == "self"
            and not ep.pending_feeling
        ):
            await self.prepare_route()

    async def reflect(self, value, safe):
        flow = self.flow
        state, phase = flow.point.state, flow.point.phase
        result = (
            await self.ask("reflect", target=rules.TARGETS[state], text=safe)
            if safe
            else None
        )
        if result and (
            result["status"] == "found"
            and not rules.evidence(result["quote"], safe)
            or result["status"] != "found"
            and result["quote"]
        ):
            result = None
        if state == "14" and (
            (result and result["status"] != "found")
            or (
                not result
                and re.search(r"아마|같아|생각해|것 같", value)
                and not re.search(r"봤|들었|말했|웃었|울었", value)
            )
        ):
            if phase == "observed":
                return advance(flow, "choice", "skip")
            return flow.go("14", "observed", "other")
        if result and result["status"] != "found":
            advance(flow, "choice", "unknown")
        else:
            advance(
                flow, "text", result["quote"] if result and safe == value else value
            )
        if result and result["echo"] in rules.ECHOES:
            flow.point.reflection = result["echo"]

    async def prepare_cards(self):
        flow = self.flow
        ep = flow.episode
        other = flow.point.mode == "other"
        ep.words.clear()
        ep.fit_checks.clear()
        ids = rules.word_ids(flow)
        clue = ep.clue if other else ep.body
        wish = ep.other_wish if other else ep.wish
        checks = rules.opposite(ep.facts.valence, clue, wish)
        if not self.client:
            ep.fit_checks.update(checks)
            return
        scene = ep.context
        if not scene:
            return
        # Only prepare an explicitly opposing card. Do not send requests
        # when the child later presses a card or asks for its definition.
        options = [EMOTIONS[k]["label"] for k in ids]

        async def fit(key):
            selected = EMOTIONS[key]["label"]
            result = await self.ask(
                "fit",
                mode=flow.point.mode,
                event=scene,
                clue=solar_text(clue) or "",
                wish=solar_text(wish) or "",
                selected=selected,
                options=options,
            )
            if (
                result
                and result["decision"] == "check"
                and result["alternative"] in options
                and result["alternative"] != selected
            ):
                ep.fit_checks.add(key)

        async def words():
            if len(ids) < 3:
                return
            result = await self.ask("words", event=scene, allowed=ids)
            if (
                result
                and len(result["ids"]) == len(set(result["ids"])) == 3
                and set(result["ids"]) <= set(ids)
            ):
                ep.words = result["ids"]

        await asyncio.gather(words(), *(fit(k) for k in checks if k in ids))

    async def reason(self, value, safe):
        flow = self.flow
        ep = flow.episode
        other = flow.point.mode == "other"
        key = ep.candidate
        if flow.point.state == "11":
            key = rules.family_id(
                next(f.name for f in flow.feelings if not f.reason_asked)
            )
        card = EMOTIONS.get(key, {})
        scene = ep.context
        result = None
        if safe and scene:
            result = await self.ask(
                "reason",
                card=card.get("label", ""),
                family=card.get("family", []),
                event=scene,
                body=solar_text(ep.clue if other else ep.body) or "",
                wish=solar_text(ep.other_wish if other else ep.wish) or "",
                text=safe,
            )
        practice.read_reason(
            flow, value, result, attempted=bool(self.client and safe and scene)
        )

    async def prepare_route(self):
        ep = self.flow.episode
        scene = ep.context
        if not scene or not self.client:
            return
        prior = [v for v in (solar_text(f.reason or "") for f in ep.own) if v]
        answer = await self.ask(
            "route",
            summary=scene,
            prior=prior,
            selfCards=[solar_text(f.name) for f in ep.own if solar_text(f.name)],
            otherCards=[solar_text(f.name) for f in ep.other if solar_text(f.name)],
        )
        if not answer:
            return
        quote = answer["quote"]
        if quote and not any(rules.evidence(quote, x) for x in [scene, *prior]):
            return
        if answer["route"] == "offer":
            if (
                answer["actor"] in {"self", "both"}
                and rules.admits_action(quote)
                and any(
                    rules.evidence(quote, x) and rules.admits_action(x)
                    for x in [scene, *prior]
                )
            ):
                ep.route = "offer"
        elif answer["route"] == "review":
            if answer["actor"] == "unknown" and rules.negative_card(ep.other):
                ep.route = "review"
        else:
            ep.route = "express"

    async def regulate(self, value, safe):
        flow = self.flow
        state, phase = flow.point.state, flow.point.phase
        result = (
            await self.ask(
                "regulate", phase="after" if state == "22" else "before", text=safe
            )
            if safe
            else None
        )
        if safe and self.client and not result:
            return
        if re.search("싫|안 할|아니|않|말고", value):
            return
        method = next(
            (
                key
                for key, word in (
                    ("count", "숫자|세기|셀래"),
                    ("breathe", "숨|호흡"),
                    ("encourage", "힘 나는 말|응원"),
                )
                if re.search(word, value)
            ),
            "",
        )
        size = next(
            (
                key
                for key, word in (
                    ("large", "커|크다"),
                    ("medium", "보통"),
                    ("small", "작아"),
                )
                if re.search(word, value)
            ),
            "",
        )
        intent = (
            "repeat"
            if re.search("다시|한 번 더", value)
            else "return"
            if re.search("돌아|그만", value)
            else "change"
            if method or "다른" in value
            else "ask"
        )
        if result:
            method = method if result["method"] == method else ""
            size = size if result["size"] == size else ""
            intent = intent if result["intent"] == intent else "ask"
        if state == "17":
            if intent == "return":
                flow.express()
            elif method:
                play.begin(flow, "expression")
                flow.play.preference = method
        elif state == "18":
            if method:
                play.advance_play(flow, "choice", method)
            elif intent == "return":
                play.advance_play(flow, "choice", "back")
        elif phase == "size" and size == "large" and intent != "return":
            flow.play.preference = method
            play.advance_play(flow, "choice", size)
        elif intent != "ask":
            flow.play.preference = method
            flow.go("22", "retry")
            play.advance_play(
                flow,
                "choice",
                {"change": "choose", "return": "back", "repeat": "repeat"}[intent],
            )
        elif phase == "size" and size:
            play.advance_play(flow, "choice", size)

    async def statement(self, value, safe):
        flow = self.flow
        ep = flow.episode
        practice.begin_attempt(flow)
        attempts = [*(solar_text(v) for v in ep.attempts), safe]
        allowed = all(attempts)
        result = (
            await self.ask("slots", frame=ep.frame, attempts=attempts)
            if allowed
            else None
        )
        parts = rules.slots(ep.frame, attempts, result)
        rewrite = bool(result and result["rewrite"]) or bool(
            re.search(r"네 탓|쟤가 나빠|가만 안", value)
        )
        failed = bool(allowed and self.client and not parts)
        practice.apply_slots(flow, value, parts, rewrite=rewrite, failed=failed)
        if not allowed or not self.client or rewrite or failed:
            return
        task = {"26B": "role", "26A": "praise"}.get(flow.point.state, "hint")
        if flow.point.state == "29":
            return
        if flow.point.phase != "main":
            task = "hint"
        result = await self.ask(
            "coach", task=task, frame=ep.frame, attempt=" ".join(attempts)
        )
        if not result:
            return
        line = result["line"]
        if task == "role" and line in rules.ROLE_LINES:
            if "끝까지" in line and "끝까지" not in ep.practice:
                return
            if "미안" in line and not ep.parts.get("sorry"):
                return
            ep.reply = line
        elif task == "hint" and line == rules.QUESTIONS.get(flow.point.phase):
            flow.point.question = line
        elif task == "praise" and any(line == rules.PRAISE_LINES[k] for k in ep.parts):
            flow.point.reflection = line

    async def game(self, value, safe):
        game = self.flow.game
        question = word_game.current(game)
        line = question.explanation
        if safe:
            result = await self.ask(
                "game", **question.payload(game.mode, "feedback", safe)
            )
            if result:
                label = EMOTIONS[question.answer]["label"]
                if result["line"] in {
                    question.explanation,
                    f"‘{label}’와 이어지는 단서를 찾았구나!",
                }:
                    line = result["line"]
        word_game.play_game(self.flow, value, feedback=line)

    async def prepare_finish(self):
        ep = self.flow.episode
        demonstrated = {
            "event": "사건",
            "feeling": "마음",
            "wish": "바람",
            "action": "행동",
            "sorry": "사과",
            "promise": "약속",
        }
        result = await self.ask(
            "finish",
            completed=ep.completed,
            demonstrated=[demonstrated[k] for k in ep.parts if ep.parts[k]],
        )
        ep.approved_code = ep.approved_praise = ""
        if not result or result["code"] not in ep.completed:
            return
        code, line = result["code"], result["line"]
        if line == PRAISE[code] or (
            code == "express" and line == "네 마음과 바라는 걸 함께 말했네!"
        ):
            ep.approved_code, ep.approved_praise = code, line
