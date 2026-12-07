"""Build an onset hierarchy, then arrange each tier independently."""

from dataclasses import replace
from random import Random

from mofuchart.analysis.models import Analysis
from mofuchart.analysis.vocals import for_note_source
from mofuchart.difficulty import DIFFICULTIES, star_prediction
from mofuchart.priors import NPS_P90, PRIORS
from mofuchart.profiles import Profile

from .buttons import assign_buttons
from .models import Event
from .rhythm import candidates, select_rhythm


# Accepted regression predictions per tier, centered on what the official
# regression gives official charts of the tier (tier medians about 2.9 / 4.2
# / 5.6 / 7.7 / 8.3), so a generated Hard is no harder than a typical
# official Hard.
STAR_WINDOWS = ((2.5, 3.1), (3.95, 4.45), (5.35, 5.85), (7.45, 7.95), (8.05, 8.55))


def generate_charts(analysis: Analysis, names, profile: Profile, seed: int) -> dict[str, list[Event]]:
    from mofuchart.layout import place

    if not names:
        return {}
    analysis = for_note_source(analysis, profile.note_source)
    measured_vocals = profile.note_source == "vocals" and analysis.syllables is not None
    highest_rank = max(DIFFICULTIES[name].rank for name in names)
    pool = candidates(analysis, profile, Random(f"{seed}:attacks"))
    anchors, result, ladder = [], {}, {}
    for name, difficulty in DIFFICULTIES.items():
        density = difficulty.target_nps * profile.density
        if difficulty.rank == 4:
            # Official Extra Extreme keeps Extreme's rhythmic backbone at about
            # +0.10 NPS and differs mainly in mechanics. Build it as a sibling
            # of Extreme on Hard's anchors instead of a forced superset.
            anchors = ladder[2]
            density = max(density, len(ladder[3]) / analysis.duration + .10 * profile.density)
        best = None
        # The official regression rates tier-median official charts at about
        # 2.9 / 4.2 / 5.6 / 7.7 / 8.3 stars. Aim near the middle of each tier's
        # band without pushing density far past the official median, which
        # would only add sixteenths once phrase rests are enforced.
        low, high = STAR_WINDOWS[difficulty.rank]
        shift = max(-.30, min(.30, .85 * (profile.density - 1)))
        low, high = low + shift, high + shift
        target_star = (low + high) / 2
        # Tune the onset budget toward the middle of the tier's star band with
        # the official regression, but stay inside the corpus density band.
        # Extra Extreme gets its extra difficulty from mechanics, not density.
        prior_nps = PRIORS[difficulty.rank].nps
        ceiling = (prior_nps + .55 * (NPS_P90[difficulty.rank] - prior_nps)) * max(1., profile.density)
        if difficulty.rank == 4:
            ceiling = len(ladder[3]) / analysis.duration + .15 * profile.density
        if measured_vocals and difficulty.rank >= 3 and profile.density >= 1:
            density = ceiling
        floor = .60 * difficulty.target_nps
        for _ in range(4):
            selected = select_rhythm(analysis, difficulty, profile, pool, anchors, density)
            events = [replace(event) for event in selected]
            if not events:
                best = (0., selected, events)
                break
            assign_buttons(events, analysis, difficulty, profile, Random(f"{seed}:{name}:buttons"))
            prediction = star_prediction(events, analysis.duration)
            distance = max(0., low - prediction, prediction - high)
            if best is None or distance < best[0]:
                best = (distance, selected, events)
            # Preserve a user's explicit sparse chart control.
            if not distance or profile.density < .55:
                break
            next_density = max(floor, min(ceiling, density + .80 * (target_star - prediction) / 1.35))
            if abs(next_density - density) < .035:
                break
            density = next_density
        _, anchors, events = best
        ladder[difficulty.rank] = anchors
        if name in names:
            place(events, Random(f"{seed}:{name}:layout"), profile.complexity, difficulty.rank,
                  straight=name == "hard" and profile.note_source == "vocals")
            result[name] = events
        if difficulty.rank >= highest_rank:
            break
    return {name: result[name] for name in names}


def generate_chart(analysis: Analysis, name: str, profile: Profile, seed: int) -> list[Event]:
    return generate_charts(analysis, [name], profile, seed)[name]
