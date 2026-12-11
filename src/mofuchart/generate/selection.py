"""Compare profile arrangements while keeping the winning rhythm ladder intact."""

from dataclasses import replace

from mofuchart.analysis.vocals import for_note_source
from mofuchart.difficulty import DIFFICULTIES, estimate_stars, star_prediction
from mofuchart.evaluate import evaluate_chart
from mofuchart.profiles import PROFILES
from mofuchart.report import chart_metrics

from . import generate_charts, star_window
from .planner import DEFAULT_PLANNER, SlotPlanner

CANDIDATE_STYLES = ("balanced", "classic-diva", "arcade", "vocal-focus", "melody-focus",
                    "percussion-focus", "denpa-chaos", "technical")


def select_arrangement(analysis, names, seed, weights, style, *, note_source="auto",
                       planner=DEFAULT_PLANNER, levels=None, guide=None):
    weights = {**weights, "note_source": note_source}
    if guide is not None and guide.taps:
        planner = "slots"  # Tap guides constrain the slot planner's cells.
    prepared = SlotPlanner(analysis, levels or {}, guide) if planner == "slots" else None
    options = dict(planner=planner, slot_planner=prepared)
    if style != "auto":
        return (
            generate_charts(analysis, names, replace(PROFILES[style], **weights), seed, **options), style, {}, {},
        )
    if "extreme" not in names or analysis.duration < 24:
        charts = generate_charts(analysis, names, replace(PROFILES["balanced"], **weights), seed, **options)
        return charts, "balanced", {}, {}
    comparison, bundles, priorities = {}, {}, {}
    source_analysis = analysis if prepared else for_note_source(analysis, note_source)
    if prepared:
        from mofuchart.export.heartbeat import chart_data
        from mofuchart.validate import Validation, inspect_chart

    for candidate in CANDIDATE_STYLES:
        profile = replace(PROFILES[candidate], **weights)
        charts = generate_charts(analysis, names, profile, seed, **options)
        extreme = charts["extreme"]
        rating = estimate_stars(extreme, analysis.duration, DIFFICULTIES["extreme"])
        metrics = chart_metrics(extreme, source_analysis, rating)
        evaluation = evaluate_chart(extreme, analysis.duration, "extreme", analysis.sections)
        # Compare the full ladder, with emphasis on the Extreme candidate.
        # Audio alignment breaks close style matches, informed by the real stems.
        ladder = {name: evaluation if name == "extreme" else
                  evaluate_chart(events, analysis.duration, name, analysis.sections)
                  for name, events in charts.items()}
        overall = [result["officialness"] for result in ladder.values()]
        score = (.58 * evaluation["officialness"] + .20 * sum(overall) / len(overall)
                 + 9 * (metrics["vocal_alignment"] or 1 - (metrics["ghost_fraction"] or 0))
                 + 5 * (metrics["vocal_coverage"] or 0)
                 + 8 * (1 - (metrics["ghost_fraction"] or 0))
                 - 4 * max(0, 8 - rating, rating - 9))
        comparison[candidate] = {
            **metrics, "evaluation": evaluation, "selection_score": round(score, 4), "selected": False,
            "file": f"candidates/extreme_{candidate}.json",
        }
        bundles[candidate] = charts
        if prepared:
            validation = Validation()
            crowded = sum(bool(result["measurements"].get("playfield", {}).get("crowded"))
                          for result in ladder.values())
            hazards = sum(sum(result["playability"].values()) for result in ladder.values())
            hits = 0
            for name, events in charts.items():
                inspect_chart(chart_data(events), analysis.duration, name, validation)
                low, high = star_window(DIFFICULTIES[name].rank, profile.density)
                hits += low <= star_prediction(events, analysis.duration) <= high
            priorities[candidate] = (-len(validation.errors), -crowded, hits, -hazards, score)
        else:
            priorities[candidate] = (score,)
    chosen = max(comparison, key=priorities.__getitem__)
    comparison[chosen]["selected"] = True
    return bundles[chosen], chosen, comparison, {name: b["extreme"] for name, b in bundles.items()}
