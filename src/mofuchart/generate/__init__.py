"""Build an onset hierarchy, then arrange each tier independently."""

from dataclasses import replace
from random import Random

from mofuchart.analysis.models import Analysis
from mofuchart.difficulty import DIFFICULTIES, estimate_stars, star_prediction
from mofuchart.profiles import Profile

from .buttons import assign_buttons
from .models import Event
from .rhythm import candidates, select_rhythm


def generate_charts(analysis: Analysis, names, profile: Profile, seed: int) -> dict[str, list[Event]]:
    from mofuchart.layout import place

    if not names:
        return {}
    highest_rank = max(DIFFICULTIES[name].rank for name in names)
    pool = candidates(analysis, profile, Random(f"{seed}:attacks"))
    anchors, result = [], {}
    for name, difficulty in DIFFICULTIES.items():
        density = difficulty.target_nps * profile.density
        if difficulty.rank == 4:
            density = max(density, len(anchors) / analysis.duration + .06 * profile.density)
        best = None
        target_star = difficulty.star_anchor + max(-.30, min(.30, .85 * (profile.density - 1)))
        for _ in range(4):
            selected = select_rhythm(analysis, difficulty, profile, pool, anchors, density)
            events = [replace(event) for event in selected]
            if not events:
                best = (0., selected, events)
                break
            assign_buttons(events, analysis, difficulty, profile, Random(f"{seed}:{name}:buttons"))
            prediction = star_prediction(events, analysis.duration)
            distance = abs(prediction - target_star)
            if best is None or distance < best[0]:
                best = (distance, selected, events)
            # Preserve a user's explicit sparse chart control. Otherwise tune
            # onset budget against the fitted rating, without relabeling stars.
            if (abs(estimate_stars(events, analysis.duration, difficulty) - difficulty.star_anchor) <= .5
                    or profile.density < .55):
                break
            # Aim inside the nearest rating boundary. This avoids erasing the
            # density distinction between a chart and its arcade alternate.
            rating_goal = min(target_star + .31, max(target_star - .38, prediction))
            next_density = max(.60 * difficulty.target_nps, min(1.42 * difficulty.target_nps,
                               density + .80 * (rating_goal - prediction) / 1.35))
            if abs(next_density - density) < .035:
                break
            density = next_density
        _, anchors, events = best
        if name in names:
            place(events, Random(f"{seed}:{name}:layout"), profile.complexity, difficulty.rank)
            result[name] = events
        if difficulty.rank >= highest_rank:
            break
    return {name: result[name] for name in names}


def generate_chart(analysis: Analysis, name: str, profile: Profile, seed: int) -> list[Event]:
    return generate_charts(analysis, [name], profile, seed)[name]
