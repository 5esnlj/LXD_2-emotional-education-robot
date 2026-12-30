"""One-process session manager. Only the commit section takes the file lock."""

import asyncio
from contextlib import asynccontextmanager, suppress
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from time import monotonic
from uuid import UUID, uuid4

from app.adapters.language import ChatLanguage
from app.adapters.solar import SolarClient
from app.adapters.store import Store
from app.api import Event, View
from app.config import Settings
from app.domain.catalog import STATES
from app.domain.engine import advance
from app.domain.local import wants_help
from app.domain.models import Flow
from app.domain.prompts import prompt
from app.errors import Problem
from app.services.turn import Turn


@dataclass
class Session:
    flow: Flow
    deadline: float
    expires: datetime
    id: UUID = field(default_factory=uuid4)
    revision: int = 0
    generation: int = 0
    last_id: UUID | None = None
    fingerprint: bytes | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    pending: asyncio.Task | None = None

    def invalidate(self):
        self.generation += 1
        if self.pending is not None:
            self.pending.cancel()
            self.pending = None

    def view(self) -> View:
        point = self.flow.point
        screen = STATES[point.state]
        question = prompt(self.flow)
        return View(
            sessionId=self.id,
            revision=self.revision,
            stateId=point.state,
            phase=point.phase,
            mode=point.mode,
            caption=question.caption,
            choices=[{"id": k, "label": v} for k, v in question.choices.items()],
            face=screen["face"],
            acceptsText=question.text,
            emphasizeHelp=point.emphasize_help,
            controls=question.controls,
            waitSec=screen["waitSec"],
            expiresAt=self.expires,
            saveStatus=self.flow.save_status if point.state == "29" else "none",
        )


class Sessions:
    def __init__(self, settings: Settings, clock=monotonic):
        self.items: dict[UUID, Session] = {}
        self.ttl = settings.session_ttl_seconds
        self.clock = clock
        self.store = Store(settings.store_path)
        self.mode = settings.ai_mode
        self.process = Turn(
            ChatLanguage.configured(settings), SolarClient.configured(settings)
        )

    @asynccontextmanager
    async def lifespan(self, app):
        await asyncio.to_thread(self.store.available)
        cleaner = asyncio.create_task(self.cleanup())
        try:
            yield
        finally:
            cleaner.cancel()
            with suppress(asyncio.CancelledError):
                await cleaner
            for session in self.items.values():
                session.invalidate()
            self.items.clear()

    async def cleanup(self):
        while True:
            await asyncio.sleep(1)
            self.sweep()

    def sweep(self):
        now = self.clock()
        for session in list(self.items.values()):
            if not session.lock.locked() and now >= session.deadline:
                self.drop(session)

    def drop(self, session):
        self.items.pop(session.id, None)
        session.invalidate()
        session.flow = Flow("")
        session.fingerprint = session.last_id = None

    def check(self, session):
        if self.items.get(session.id) is not session:
            raise Problem("SESSION_GONE")
        if self.clock() >= session.deadline:
            self.drop(session)
            raise Problem("SESSION_GONE")

    def find(self, sid):
        session = self.items.get(sid)
        if session is None:
            raise Problem("SESSION_GONE")
        return session

    def touch(self, session):
        session.deadline = self.clock() + self.ttl
        session.expires = datetime.now(UTC) + timedelta(seconds=self.ttl)

    async def start(self, nickname, version="0.2"):
        if not await asyncio.to_thread(self.store.available):
            raise Problem("STORE_UNAVAILABLE")
        session = Session(
            Flow(
                nickname,
                guided=self.mode == "solar"
                or (version == "0.3" and self.mode != "remote"),
            ),
            self.clock() + self.ttl,
            datetime.now(UTC) + timedelta(seconds=self.ttl),
        )
        self.items[session.id] = session
        return session.view()

    async def current(self, sid):
        session = self.find(sid)
        async with session.lock:
            self.check(session)
            return session.view()

    async def activity(self, sid):
        session = self.find(sid)
        async with session.lock:
            self.check(session)
            self.touch(session)

    async def discard(self, sid):
        session = self.items.get(sid)
        if session:
            async with session.lock:
                self.drop(session)

    async def submit(self, sid: UUID, event: Event):
        session = self.find(sid)
        digest = sha256(event.model_dump_json().encode()).digest()
        direct_help = (
            event.type == "text"
            and session.flow.point.state != "27A"
            and wants_help(event.value)
        )
        interrupt = direct_help or (
            event.type == "control" and event.value in ("pause", "help")
        )
        if session.lock.locked() and not interrupt:
            raise Problem("BUSY")
        async with session.lock:
            self.check(session)
            if session.last_id == event.eventId:
                if session.fingerprint != digest:
                    raise Problem("REUSED_ID")
                return session.view()
            if event.revision != session.revision:
                raise Problem("STALE")
            if session.pending is not None and not interrupt:
                raise Problem("BUSY")
            if not prompt(session.flow).permits(event.type, event.value):
                raise Problem("INVALID_EVENT")
            if event.type == "choice" and event.value == "finish":
                self.drop(session)
                return None

            session.invalidate()
            generation = session.generation
            flow = deepcopy(session.flow)
            if event.type == "control" or direct_help:
                advance(flow, event.type, event.value)
                return self.commit(session, flow, event, digest)
            task = asyncio.create_task(
                self.process(flow, event.type, event.value.strip())
            )
            session.pending = task

        # No lock during inference. Even a provider ignoring cancellation cannot commit late.
        try:
            try:
                code = await task
            except asyncio.CancelledError:
                self.check(session)
                if session.generation != generation:
                    raise Problem("STALE") from None
                raise
            async with session.lock:
                self.check(session)
                if (
                    generation != session.generation
                    or session.revision != event.revision
                ):
                    raise Problem("STALE")
                if flow.point.state == "29" and flow.episode:
                    if code and code in flow.episode.completed:
                        flow.save_status = await asyncio.to_thread(
                            self.store.save, flow.episode.id, code
                        )
                    flow.episode = None
                    flow.play = flow.pause_point = None
                return self.commit(session, flow, event, digest)
        finally:
            if session.pending is task:
                session.pending = None

    def commit(self, session, flow, event, digest):
        if event.type != "control" or event.value != "idle":
            self.touch(session)
        session.flow = flow
        session.revision += 1
        session.last_id = event.eventId
        session.fingerprint = digest
        return session.view()
