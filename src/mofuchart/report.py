"""Quality measurements and human-readable sidecar reports."""

from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from .analysis.models import Analysis
from .difficulty import peak_count
from .export.heartbeat import write_json
from .generate.models import Event
from .validate import Validation


def chart_metrics(events: list[Event], analysis: Analysis, stars: float) -> dict:
    times = [event.time for event in events for _ in event.buttons]
    inputs = times + [event.time for event in events if event.kind == "DoubleNote"]
    patterns = defaultdict(set)
    repeats = 0
    for event in events:
        signature = (event.phase, event.buttons)
        repeats += signature in patterns[event.motif]
        patterns[event.motif].add(signature)
    return {
        "notes": len(times), "hit_times": len(events), "inputs": len(inputs),
        "average_nps": round(len(times) / analysis.duration, 3), "peak_nps": peak_count(times, 1000),
        "peak_inputs_per_second": peak_count(inputs, 1000), "peak_half_second_inputs": peak_count(inputs, 500),
        "stars": stars, "holds": sum(event.end_time is not None or event.hold for event in events),
        "doubles": sum(len(event.buttons) > 1 or event.kind == "DoubleNote" for event in events),
        "slides": sum(event.buttons[0] in (4, 5) for event in events),
        "beat_alignment": round(sum(event.error <= 0.045 for event in events) / max(1, len(events)), 3),
        "vocal_alignment": round(sum(event.vocal >= 0.25 for event in events) / max(1, len(events)), 3),
        "pattern_repetition": round(repeats / max(1, len(events)), 3),
    }


def write_report(
    folder: Path, analysis: Analysis, charts: dict[str, list[Event]], song: dict,
    validation: Validation, style: str, seed: int,
) -> None:
    metrics = {
        name: chart_metrics(events, analysis, song["charts"][name]["stars"])
        for name, events in charts.items()
    }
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
    write_json(folder / "quality.json", report)
    lines = [
        f"# {song['title']}", "",
        f"{analysis.duration:.2f} s · {analysis.timing.bpm:g} BPM · {report['meter']} · {analysis.separation}",
        f"Style {style}, seed {seed}. Preview starts at {song['preview_start'] / 1000:.2f} s.", "",
        "| Difficulty | Notes | Avg NPS | Peak NPS | Stars | Holds | Doubles | Slides | Onset alignment | Vocal proxy | Repeated |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, m in metrics.items():
        lines.append(
            f"| {name.title()} | {m['notes']} | {m['average_nps']:.2f} | {m['peak_nps']} | {m['stars']:g} | "
            f"{m['holds']} | {m['doubles']} | {m['slides']} | {m['beat_alignment']:.0%} | "
            f"{m['vocal_alignment']:.0%} | {m['pattern_repetition']:.0%} |"
        )
    lines.extend([
        "", "Onset alignment is the share of selected attacks within 45 ms of a charted grid point.",
        "Vocal alignment uses harmonic-band and pitch evidence. Repetition measures reused rhythmic and button positions.",
        "", "## Validation", "", "Passed." if validation.valid else "Failed.",
    ])
    lines.extend(f"- {message}" for message in validation.errors + validation.warnings)
    lines.extend(["", "## Structure", ""])
    for section in analysis.sections:
        lines.append(f"- {section.start:.2f}–{section.end:.2f} s · {section.label} · cluster {section.cluster}")
    (folder / "quality.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
