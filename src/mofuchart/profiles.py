from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    vocal_emphasis: float = 1.0
    instrumental_emphasis: float = 1.0
    percussion: float = 0.8
    density: float = 1.0
    holds: float = 1.0
    slides: float = 0.5
    multi_notes: float = 1.0
    complexity: float = 1.0
    arcade_holds: bool = False


PROFILES = {
    "balanced": Profile(),
    "classic-diva": Profile(1.30, 0.86, 0.70, 0.95, 1.15, 0.15, 1.1, 0.90),
    "arcade": Profile(1.05, 1.10, 1.05, 1.05, 1.05, 1.5, 1.35, 1.05, True),
    "vocal-focus": Profile(1.75, 0.72, 0.50, 0.95, 1.45, 0.20, 0.75, 0.90),
    "melody-focus": Profile(1.15, 1.55, 0.48, 1.04, 1.25, 0.50, 0.80, 1.1),
    "percussion-focus": Profile(0.68, 0.73, 1.85, 1.08, 0.42, 0.65, 1.15, 1.1),
    "denpa-chaos": Profile(1.10, 1.3, 1.2, 1.16, 0.60, 1.2, 1.25, 1.75),
    "technical": Profile(1.05, 1.4, 1.15, 1.08, 0.95, 0.9, 1.45, 1.48),
}
KNOBS = ("vocal_emphasis", "instrumental_emphasis", "density", "holds", "slides", "multi_notes", "complexity")
