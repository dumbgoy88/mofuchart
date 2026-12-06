"""Write audio alignment, corpus comparisons, and validation sidecars."""

from dataclasses import asdict
from pathlib import Path

from .analysis.models import Analysis
from .difficulty import peak_count
from .evaluate import evaluate_chart, onset_metrics
from .export.heartbeat import write_json
from .generate.models import Event
from .validate import Validation


def chart_metrics(events: list[Event], analysis: Analysis, stars: float) -> dict:
    notes = [event.time for event in events for _ in event.buttons]
    inputs = notes + [event.time for event in events if event.kind == "DoubleNote"]
    return {
        "notes": len(notes), "hit_times": len(events), "inputs": len(inputs),
        "average_nps": round(len(events) / analysis.duration, 3),
        "peak_nps": peak_count([e.time for e in events], 1000),
        "peak_inputs_per_second": peak_count(inputs, 1000), "peak_half_second_inputs": peak_count(inputs, 500),
        "stars": stars, "holds": sum(event.hold or event.end_time is not None for event in events),
        "doubles": sum(event.kind == "DoubleNote" for event in events),
        "chords": sum(len(event.buttons) > 1 for event in events),
        "slides": sum(event.buttons[0] in (4, 5) for event in events),
        "chains": sum(bool(event.chain) for event in events),
        **onset_metrics(events, analysis),
    }


def percent(value):
    return "—" if value is None else f"{value:.1%}"


def write_report(
    folder: Path, analysis: Analysis, charts: dict[str, list[Event]], song: dict,
    validation: Validation, style: str, seed: int, *, candidates=None,
) -> None:
    metrics = {}
    for name, events in charts.items():
        result = evaluate_chart(events, analysis.duration, name, analysis.sections)
        metrics[name] = {**chart_metrics(events, analysis, song["charts"][name]["stars"]), "evaluation": result}
    report = {
        "title": song["title"], "duration": analysis.duration, "audio_hash": analysis.audio_hash,
        "loudness_lufs": analysis.loudness, "style": style, "seed": seed, "separation": analysis.separation,
        "bpm": analysis.timing.bpm, "meter": f"{analysis.timing.meter}/4",
        "tempo_segments": [asdict(segment) for segment in analysis.timing.segments],
        "beat_tracking_confidence": analysis.timing.confidence,
        "silence": analysis.silence, "sections": [asdict(section) for section in analysis.sections],
        "preview_start_ms": song["preview_start"], "charts": metrics,
        "validation": {"valid": validation.valid, **asdict(validation)},
    }
    if candidates:
        report["extreme_candidates"] = candidates
    write_json(folder / "quality.json", report)
    lines = [
        f"# {song['title']}", "",
        f"{analysis.duration:.2f} s · {analysis.timing.bpm:g} BPM · {report['meter']} · {analysis.separation}",
        f"Style {style}, seed {seed}. Preview starts at {song['preview_start'] / 1000:.2f} s.", "",
        "| Difficulty | Onsets | Avg NPS | 4 s peak NPS | Stars | Holds | Chords | Slides (chains) | Raw alignment | Vocal alignment | Vocal coverage | Officialness |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, m in metrics.items():
        result = m["evaluation"]
        peak = result["metrics"].get("peak_nps_4s", {}).get("value", 0)
        lines.append(
            f"| {name.title()} | {m['hit_times']} | {m['average_nps']:.2f} | {peak:g} | {m['stars']:g} | "
            f"{m['holds']} | {m['chords']} | {m['slides']} ({m['chains']}) | {percent(m['raw_onset_alignment'])} | "
            f"{percent(m['vocal_alignment'])} | {percent(m['vocal_coverage'])} | {result['officialness']:.1f} |"
        )
    lines.extend([
        "", "Onset alignment checks unquantized detections within ±50 ms. Vocal alignment is measured "
        "among notes in vocal-active regions. Vocal coverage is the share of detected vocal attacks "
        "in active regions with a charted onset within ±50 ms. Vocal-stem measures require Demucs.",
        "Officialness summarizes distance to the Mega Mix+ corpus priors and sampled playability checks on a 0–100 scale.",
    ])
    if candidates:
        lines.extend([
            "", "## Extreme candidates", "",
            "| Style | Pick score | Officialness | Stars | Avg NPS | Median raw error | Raw alignment | Vocal alignment | Vocal coverage | Reused shapes | Target / path / chain overlaps |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for profile, candidate in sorted(candidates.items(), key=lambda item: -item[1]["selection_score"]):
            label = f"**{profile}**" if candidate["selected"] else profile
            evaluation = candidate["evaluation"]
            checks = evaluation["playability"]
            summary = evaluation["measurements"]
            reuse = f"{summary['repeat_shapes']}/{summary['repeat_matches']}" if "repeat_matches" in summary else "—"
            overlaps = " / ".join(str(checks.get(k, 0)) for k in
                                  ("target_overlaps", "approach_conflicts", "chain_target_overlaps"))
            error = candidate["raw_onset_median_error_ms"]
            error_label = f"{error:g} ms" if error is not None else "—"
            lines.append(
                f"| {label} | {candidate['selection_score']:.1f} | {evaluation['officialness']:.1f} | "
                f"{candidate['stars']:g} | {candidate['average_nps']:.2f} | {error_label} | "
                f"{percent(candidate['raw_onset_alignment'])} | {percent(candidate['vocal_alignment'])} | "
                f"{percent(candidate['vocal_coverage'])} | {reuse} | {overlaps} |"
            )
    lines.extend(["", "## Validation", "", "Passed." if validation.valid else "Failed."])
    lines.extend(f"- {message}" for message in validation.errors + validation.warnings)
    lines.extend(["", "## Structure", ""])
    for section in analysis.sections:
        lines.append(f"- {section.start:.2f}–{section.end:.2f} s · {section.label} · cluster {section.cluster}")
    (folder / "quality.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
