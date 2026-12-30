from dataclasses import dataclass, field
from uuid import UUID, uuid4

from .guidance import route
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
    context: str = ""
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
    examples: list[str] = field(default_factory=list)
    words: list[str] = field(default_factory=list)
    fit_checks: set[str] = field(default_factory=set)
    pending_feeling: Feeling | None = None
    route: str = ""
    prior_aggression: bool = False
    frame: str = "express"
    attempts: list[str] = field(default_factory=list)
    asked: set[str] = field(default_factory=set)
    approved_code: str = ""
    approved_praise: str = ""


@dataclass
class Position:
    state: str = "02"
    phase: str = "main"
    mode: str = "none"
    reflection: str = ""
    emphasize_help: bool = False
    question: str = ""
    # Keeping the input with its question lets a regulation break suspend
    # the whole safety check, even if a second check occurs during play.
    pending_safety: tuple["Position", str] | None = None


@dataclass
class Play:
    origin: str
    return_point: Position | None = None
    method: str = ""
    option: str = ""
    checked: bool = False
    large_count: int = 0
    preference: str = ""


@dataclass
class WordGame:
    mode: str
    round_index: int = 0
    mistakes: int = 0
    feedback: str = ""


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
    guided: bool = False
    game: WordGame | None = None

    def express(self):
        facts = self.episode.facts
        if facts.safety != "none":
            self.go("27A")
        elif self.guided and facts.with_other:
            route(self)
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
