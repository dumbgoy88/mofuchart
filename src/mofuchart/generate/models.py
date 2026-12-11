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
    beat: float = 0.
    period: float = 500.
    pitch: float | None = None
    pitch_change: float = 0.
    accent: float = 0.
    gesture_start: bool = False
    chain_beats: float = 0.
    chain: list[tuple[int, int, int]] = field(default_factory=list)
    # The stem whose attack motivated this onset: vocals, drums, bass, other,
    # mix or pitch (a voiced note change without a transient).
    source: str = "mix"
    ternary: bool = False
    melodic_attack: float = 0.
    pitch_error: float | None = None  # seconds, for a measured legato attack
    instrumental_fill: bool = False
    syllable_index: int | None = None
    syllable_primary: bool = True
    # Tap guide: the player's buttons (empty = automatic) and hold length in
    # ms (-1: the player tapped it short; 0: no request).
    tapped: bool = False
    guide_buttons: tuple[int, ...] = ()
    guide_hold: int = 0
    guide_multi: int = 1
