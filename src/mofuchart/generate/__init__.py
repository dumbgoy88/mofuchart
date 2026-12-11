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
from .planner import DEFAULT_PLANNER, SlotPlanner
from .rhythm import candidates, select_rhythm


# Accepted regression predictions per tier, centered on what the official
# regression gives official charts of the tier (tier medians about 2.9 / 4.2
# / 5.6 / 7.7 / 8.3), so a generated Hard is no harder than a typical
# official Hard.
# Extreme and Extra Extreme sit half a star below the official tier medians
# (7.7 / 8.3): playtests found 8-star generated Extremes "way too hard".
STAR_WINDOWS = ((2.5, 3.1), (3.95, 4.45), (5.35, 5.85), (6.95, 7.45), (7.55, 8.05))


def star_window(rank, density):
    low, high = STAR_WINDOWS[rank]
    shift = max(-.30, min(.30, .85 * (density - 1)))
    return low + shift, high + shift


def tune_beta(arrange, rate, low, high, density, *, refine=None):
    """Try bounded beta steps and retain the arrangement closest to the band."""
    floor, ceiling = -8., 8.
    beta = max(floor, min(ceiling, 3 * (density - 1)))
    best = None
    for _ in range(11):
        selected, events = arrange(beta)
        prediction = rate(events)
        distance = max(0., low - prediction, prediction - high)
        opportunity = refine(selected) if refine is not None else 0.
        rank = (distance, opportunity)
        if best is None or rank < best[0]:
            best = (rank, selected, events)
        if (distance == 0 and opportunity == 0) or density < .55:
            break
        if prediction <= high:
            floor = beta
        else:
            ceiling = beta
        next_beta = (floor + ceiling) / 2
        if abs(next_beta - beta) < .0125:
            break
        beta = next_beta
    return best[1:]


def generate_charts(analysis: Analysis, names, profile: Profile, seed: int, *,
                    planner=DEFAULT_PLANNER, slot_planner=None) -> dict[str, list[Event]]:
    from mofuchart.layout import place

    if not names:
        return {}
    if planner == "slots":
        prepared = slot_planner if slot_planner is not None else SlotPlanner(analysis, {})
        return generate_slots(analysis, names, profile, seed, prepared)
    if planner != "legacy":
        raise ValueError(f"Unknown rhythm planner {planner!r}")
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
        low, high = star_window(difficulty.rank, profile.density)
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


# A sung line is one voice: playtests found vocal-led Extremes "way too many
# multis and slides". Keep a few for accents and sweeps, not the official rate.
VOCAL_MECHANICS = dict(multi_notes=.35, slides=.4)


def generate_slots(analysis, names, profile, seed, planner):
    if profile.note_source == "vocals" and analysis.syllables:
        profile = replace(profile, **{knob: getattr(profile, knob) * scale for knob, scale in VOCAL_MECHANICS.items()})
    anchors, result = [], {}
    highest_rank = max(DIFFICULTIES[name].rank for name in names)
    for name, difficulty in DIFFICULTIES.items():
        plan = planner.prepare(name, anchors, profile.note_source)
        arrangements = {}

        def arrange(beta):
            slots = plan.choose(beta)
            key = slots.tobytes()
            if key in arrangements:
                return arrangements[key]
            selected = list(planner.events(slots))
            events = [replace(event) for event in selected]
            assign_buttons(events, analysis, difficulty, profile, Random(f"{seed}:{name}:buttons"))
            arrangements[key] = selected, events
            return selected, events

        low, high = star_window(difficulty.rank, profile.density)
        refine = None
        if difficulty.rank == 4 and anchors:
            extreme = {event.time for event in anchors}
            lower_retention = planner.models[name].lower_retention

            def refine(selected):
                shared = sum(event.time in extreme for event in selected) / len(extreme)
                return max(0., lower_retention - shared)

        anchors, events = tune_beta(arrange, lambda notes: star_prediction(notes, analysis.duration),
                                    low, high, profile.density, refine=refine)
        if name in names:
            result[name] = place_slots(events, name, difficulty.rank, profile, seed)
        if difficulty.rank >= highest_rank:
            break
    return {name: result[name] for name in names}


def place_slots(events, name, rank, profile, seed):
    from mofuchart.evaluate import playability
    from mofuchart.layout import place
    from mofuchart.playfield import crowding, onsets_from_events

    best = None
    for attempt in range(8):
        placed = [replace(event) for event in events]
        layout_seed = f"{seed}:{name}:layout" if not attempt else f"{seed}:{name}:layout:{attempt}"
        place(placed, Random(layout_seed), profile.complexity, rank,
              straight=name == "hard" and profile.note_source == "vocals")
        flags = playability(placed, rank)
        crowded = crowding(onsets_from_events(placed))[1]
        score = (flags["target_overlaps"], crowded, flags["chain_target_overlaps"], flags["approach_conflicts"])
        if best is None or score < best[0]:
            best = score, placed
        if not any(score[:3]):
            break
    return best[1]


def generate_chart(analysis: Analysis, name: str, profile: Profile, seed: int, **options) -> list[Event]:
    return generate_charts(analysis, [name], profile, seed, **options)[name]
