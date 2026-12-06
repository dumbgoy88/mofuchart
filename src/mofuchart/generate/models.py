from dataclasses import dataclass, field


@dataclass
class Event:
    time: int
    subdivision: float
    bar_start: float
    motif: tuple[int, int]
    phase: int
    section: int
    strength: float
    error: float
    vocal: float
    buttons: tuple[int, ...] = (0,)
    kind: str = "Note"
    end_time: int | None = None
    hold: bool = False
    positions: list[tuple[int, int]] = field(default_factory=list)
    angles: list[float] = field(default_factory=list)
