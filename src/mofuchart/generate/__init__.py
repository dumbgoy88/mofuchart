from random import Random

from mofuchart.analysis.models import Analysis
from mofuchart.difficulty import DIFFICULTIES
from mofuchart.layout import place
from mofuchart.profiles import Profile

from .buttons import assign_buttons
from .models import Event
from .rhythm import select_rhythm


def generate_chart(analysis: Analysis, name: str, profile: Profile, seed: int) -> list[Event]:
    difficulty = DIFFICULTIES[name]
    rng = Random(f"{seed}:{name}")
    events = select_rhythm(analysis, difficulty, profile, rng)
    assign_buttons(events, analysis, difficulty, profile, rng)
    place(events, rng, profile.complexity)
    return events
