from dataclasses import dataclass, field
from uuid import UUID, uuid4

from .local import Facts


@dataclass
class Feeling:
    name: str
    reason: str | None = None
    reason_asked: bool = False


@dataclass
class Episode:
    id: UUID = field(default_factory=uuid4)
    story: str = ""
    facts: Facts = field(default_factory=Facts)
    actor: str = "친구A"
    rejects: int = 0
    explore_other: bool = False
    current_feeling: str = ""
    current_reason: str = ""
    other_wish: str = ""
    clue: str = ""
    size: str = ""
    body: str = ""
    wish: str = ""
    candidate: str = ""
    own: list[Feeling] = field(default_factory=list)
    other: list[Feeling] = field(default_factory=list)
    statement: str = ""
    parts: dict[str, str | None] = field(default_factory=dict)
    supplements: list[str] = field(default_factory=list)
    practice: str = ""
    reply: str = ""
    completed: list[str] = field(default_factory=list)


@dataclass
class Position:
    state: str = "02"
    phase: str = "main"
    mode: str = "none"
    reflection: str = ""


@dataclass
class Play:
    origin: str
    return_point: Position | None = None
    method: str = ""
    option: str = ""
    checked: bool = False
    large_count: int = 0


@dataclass
class Flow:
    nickname: str
    point: Position = field(default_factory=Position)
    episode: Episode | None = None
    praise: str = ""
    save_status: str = "none"

    play: Play | None = None
    pause_point: Position | None = None
    idle: int = 0

    def express(self):
        facts = self.episode.facts
        if facts.safety != "none":
            self.go("27A")
        else:
            self.go("23" if facts.with_other else "24")

    def go(self, state: str, phase: str = "main", mode: str = "none"):
        self.point = Position(state, phase, mode)

    @property
    def feelings(self) -> list[Feeling]:
        return self.episode.other if self.point.mode == "other" else self.episode.own


@dataclass
class Suggestion:
    facts: Facts | None = None
    parts: dict[str, str | None] | None = None
    reply: str = ""
    reflection: str = ""
