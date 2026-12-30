from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictInt,
    field_validator,
)

router = APIRouter(prefix="/api/v1")
Control = Literal["pause", "help", "idle", "continue", "regulate"]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @field_validator("value", "nickname", check_fields=False)
    @classmethod
    def valid_unicode(cls, value):
        if isinstance(value, str):
            value.encode("utf-8")
        return value


class Start(Body):
    dialogueVersion: Literal["0.2", "0.3"] = "0.2"
    nickname: str = Field(min_length=1, max_length=16, pattern=r"\S")


def require_uuid_string(value):
    if not isinstance(value, str) or str(UUID(value)) != value.lower():
        raise ValueError("Expected hyphenated UUID")
    return value


Identifier = Annotated[UUID, BeforeValidator(require_uuid_string)]


class BaseEvent(Body):
    eventId: Identifier
    revision: StrictInt = Field(ge=0)


class TextEvent(BaseEvent):
    type: Literal["text"]
    value: str = Field(min_length=1, max_length=1000, pattern=r"\S")


class ChoiceEvent(BaseEvent):
    type: Literal["choice"]
    value: str = Field(min_length=1, max_length=64, pattern=r"\S")


class ControlEvent(BaseEvent):
    type: Literal["control"]
    value: Control


Event = Annotated[ChoiceEvent | TextEvent | ControlEvent, Field(discriminator="type")]


class Choice(Body):
    id: str
    label: str


class View(Body):
    sessionId: UUID
    revision: int
    stateId: str
    phase: str
    mode: Literal["self", "other", "none"]
    caption: str = Field(max_length=1500)
    face: str
    choices: list[Choice]
    acceptsText: bool
    emphasizeHelp: bool = False
    controls: list[Control]
    waitSec: int
    saveStatus: Literal["none", "saved", "failed", "skipped"]
    expiresAt: datetime


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.post("/sessions", status_code=201, response_model_exclude_defaults=True)
async def start(request: Request, body: Start) -> View:
    return await request.app.state.sessions.start(
        body.nickname.strip(), body.dialogueVersion
    )


@router.get("/sessions/{sessionId}", response_model_exclude_defaults=True)
async def current(request: Request, sessionId: Identifier) -> View:
    return await request.app.state.sessions.current(sessionId)


@router.post(
    "/sessions/{sessionId}/events",
    response_model=View,
    response_model_exclude_defaults=True,
)
async def submit(request: Request, sessionId: Identifier, body: Event):
    view = await request.app.state.sessions.submit(sessionId, body)
    return view if view else Response(status_code=204)


@router.post("/sessions/{sessionId}/activity", status_code=204)
async def activity(request: Request, sessionId: Identifier):
    await request.app.state.sessions.activity(sessionId)
    return Response(status_code=204)


@router.delete("/sessions/{sessionId}", status_code=204)
async def discard(request: Request, sessionId: Identifier):
    await request.app.state.sessions.discard(sessionId)
    return Response(status_code=204)
