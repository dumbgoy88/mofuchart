from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    vocal_emphasis: float = 1.0
    instrumental_emphasis: float = 1.0
    percussion: float = 0.8
    density: float = 1.0
    holds: float = 1.0
    slides: float = 1.0
    multi_notes: float = 1.0
    complexity: float = 1.0
    arcade_holds: bool = True
    note_source: str = "auto"


PROFILES = {
    "balanced": Profile(),
    "classic-diva": Profile(1.27, .89, .72, .97, 1.10, .72, .92, .86),
    "arcade": Profile(1.02, 1.12, 1.06, 1.01, 1.10, 1.18, 1.15, 1.04),
    "vocal-focus": Profile(1.65, .74, .48, .99, 1.12, .79, .86, .90),
    "melody-focus": Profile(1.04, 1.58, .51, 1.00, 1.07, 1.12, .92, 1.03),
    "percussion-focus": Profile(.72, .76, 1.62, 1.03, .84, .90, 1.15, 1.08),
    "denpa-chaos": Profile(1.20, 1.18, 1.03, 1.06, .86, 1.14, 1.16, 1.32),
    "technical": Profile(1.05, 1.25, 1.07, 1.04, .91, 1.06, 1.24, 1.20),
    "console": Profile(arcade_holds=False, slides=0),
}
KNOBS = ("vocal_emphasis", "instrumental_emphasis", "density", "holds", "slides", "multi_notes", "complexity")
NOTE_SOURCES = ("auto", "vocals")
