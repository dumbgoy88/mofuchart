"""Write audio alignment, corpus comparisons, and validation sidecars."""

from dataclasses import asdict
from pathlib import Path

from .analysis.models import Analysis
from .analysis.vocals import for_note_source
from .difficulty import peak_count
from .evaluate import evaluate_chart, onset_metrics
from .export.heartbeat import write_json
from .generate.models import Event
from .listen import listen_grid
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


def playfield_row(name, m):
    field = m["evaluation"]["measurements"].get("playfield", {})
    nearest = field.get("crowd_min_px_p5")
    return (
        f"| {name.title()} | {percent(field.get('sixteenth_gaps'))} | {percent(field.get('crowded'))} | "
        f"{'—' if nearest is None else f'{nearest:.0f} px'} | {percent(field.get('reversals'))} | "
        f"{percent(field.get('monotonic_phrases'))} | {percent(field.get('phrase_face_change_within'))} / "
        f"{percent(field.get('phrase_face_change_across'))} | {percent(m.get('sung_instrument_share'))} | "
        f"{percent(m.get('drum_capture'))} | {percent(m.get('peak_capture'))} |"
    )


def percent(value):
    return "—" if value is None else f"{value:.1%}"


def milliseconds(value):
    return "—" if value is None else f"{value:g} ms"


def reuse(summary):
    if not summary.get("section_repeat_phrases"):
        return "—"
    return f"{summary['section_repeat_shapes']}/{summary['section_repeat_phrases']}"


def write_report(
    folder: Path, analysis: Analysis, charts: dict[str, list[Event]], song: dict,
    validation: Validation, style: str, seed: int, *, candidates=None, note_source="auto", planner="legacy",
) -> None:
    if planner == "legacy":
        analysis = for_note_source(analysis, note_source)
    metrics = {}
    for name, events in charts.items():
        result = evaluate_chart(events, analysis.duration, name, analysis.sections)
        metrics[name] = {**chart_metrics(events, analysis, song["charts"][name]["stars"]), "evaluation": result}
    report = {
        "title": song["title"], "duration": analysis.duration, "audio_hash": analysis.audio_hash,
        "loudness_lufs": analysis.loudness, "style": style, "seed": seed, "separation": analysis.separation,
        "note_source": note_source,
        "planner": planner,
        "vocal_timing": analysis.vocal_timing,
        "vocal_language": analysis.vocal_language,
        "detected_syllables": len(analysis.syllables) if analysis.syllables is not None else None,
        "detected_word_starts": sum(part.word_start for part in analysis.syllables or ()),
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
    # Listening proxy: one text grid per difficulty, bar by bar, beside the stems.
    (folder / "listen").mkdir(exist_ok=True)
    for name, events in charts.items():
        (folder / "listen" / f"{name.replace(' ', '_')}.txt").write_text(
            listen_grid(events, analysis), encoding="utf-8")
    lines = [
        f"# {song['title']}", "",
        f"{analysis.duration:.2f} s · {analysis.timing.bpm:g} BPM · {report['meter']} · {analysis.separation}",
        f"Style {style}, {planner} planner, note source {note_source}, seed {seed}. Preview starts at {song['preview_start'] / 1000:.2f} s.", "",
        "| Difficulty | Onsets | Avg NPS | 4 s peak NPS | Stars (regression) | Holds | Chords | Slides (chains) | Stem error | Ghost notes | Vocal-sourced share | Instrumental fill share | Vocal alignment | Vocal coverage | Repeat shapes | Officialness |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, m in metrics.items():
        result = m["evaluation"]
        peak = result["metrics"].get("peak_nps_4s", {}).get("value", 0)
        summary = result["measurements"]
        lines.append(
            f"| {name.title()} | {m['hit_times']} | {m['average_nps']:.2f} | {peak:g} | "
            f"{m['stars']:g} ({summary['star_prediction']:.2f}) | {m['holds']} | {m['chords']} | "
            f"{m['slides']} ({m['chains']}) | {milliseconds(m['source_error_median_ms'])} | "
            f"{percent(m['ghost_fraction'])} | {percent(m['vocal_sourced_share'])} | "
            f"{percent(m['instrumental_fill_share'])} | {percent(m['vocal_alignment'])} | {percent(m['vocal_coverage'])} | "
            f"{reuse(summary)} | {result['officialness']:.1f} |"
        )
    if analysis.syllables is not None:
        lines.extend([
            "", f"Vocal timing used {analysis.vocal_timing} and found {len(analysis.syllables)} syllables.", "",
            "| Difficulty | Syllable recall | Note-on-syllable precision | Word-start recall |",
            "| --- | ---: | ---: | ---: |",
            *[f"| {name.title()} | {percent(m['syllable_recall'])} | "
              f"{percent(m['note_on_syllable_precision'])} | {percent(m['word_start_recall'])} |"
              for name, m in metrics.items()],
            "", "These measurements use a ±50 ms window around estimated syllables. "
            "Precision counts instrumental fills in its denominator.",
        ])
    lines.extend([
        "", "Stem error is the median distance from each note to the nearest raw attack of the stem that "
        "motivated it (vocals, drums, bass, other, mix, or a voiced pitch step). In vocal mode the "
        "vocal reference is the estimated syllable timing. Ghost notes have no "
        "attack of that stem within ±50 ms. Vocal-sourced share counts notes attributed to the vocal stem "
        "and within ±50 ms of one of its attacks. Legato pitch changes are reported separately as pitch evidence. "
        "Instrumental fill share counts notes placed by vocal mode in extended gaps. "
        "Vocal alignment is measured among notes in vocal-active "
        "regions. Vocal coverage is the share of detected vocal attacks in active regions with a charted "
        "onset within ±50 ms. Vocal-stem measures require Demucs. Repeat shapes counts phrases in later "
        "occurrences of a section cluster whose formation matches the first occurrence up to "
        "translation, scale, rotation and reflection.",
        "", "| Difficulty | Notes in silence | Voice gating errors | Intro/outro voice notes | Ghosts (any stem) | Repeat phrases: exact / related buttons | Repeat button relation agreement |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        *[
            f"| {name.title()} | {m['notes_in_silence']} | {m['voice_gating_errors']} | "
            f"{m['intro_outro_voice_notes']} | {percent(m['ghost_any_stem_fraction'])} | "
            f"{m['evaluation']['measurements']['section_repeat_exact_buttons']} / "
            f"{m['evaluation']['measurements']['section_repeat_related_buttons']} | "
            f"{percent(m['evaluation']['measurements']['section_repeat_relation_agreement'])} |"
            for name, m in metrics.items()
        ],
        "",
        "| Difficulty | 16th gaps | Crowded on screen | Nearest crowd p5 | Path reversals | Monotonic phrases | Face changes in / across phrases | Sung notes from instruments | Drum-only hits charted | Top 10% mix peaks charted |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *[playfield_row(name, m) for name, m in metrics.items()],
        "Crowded counts onsets with a later target on screen at the same time, at least one beat later "
        "and under 100 px away (official median chart 0% on Easy to Hard, 0.6% on Extreme). Official Hard "
        "changes face inside a phrase 3.9% of the time and across phrase boundaries 49% "
        "(docs/research/mm_official_layout.md). The last three columns measure whether the chart "
        "follows the voice or every percussive transient.",
        "",
        "Officialness summarizes distance to the Mega Mix+ corpus priors and sampled playability checks on a 0–100 scale.",
    ])
    if candidates:
        lines.extend([
            "", "## Extreme candidates", "",
            "| Style | Pick score | Officialness | Stars | Avg NPS | Stem error | Ghost notes | Vocal alignment | Vocal coverage | Repeat shapes | Target / path / chain overlaps |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for profile, candidate in sorted(candidates.items(), key=lambda item: -item[1]["selection_score"]):
            label = f"**{profile}**" if candidate["selected"] else profile
            evaluation = candidate["evaluation"]
            checks = evaluation["playability"]
            overlaps = " / ".join(str(checks.get(k, 0)) for k in
                                  ("target_overlaps", "approach_conflicts", "chain_target_overlaps"))
            lines.append(
                f"| {label} | {candidate['selection_score']:.1f} | {evaluation['officialness']:.1f} | "
                f"{candidate['stars']:g} | {candidate['average_nps']:.2f} | "
                f"{milliseconds(candidate['source_error_median_ms'])} | {percent(candidate['ghost_fraction'])} | "
                f"{percent(candidate['vocal_alignment'])} | {percent(candidate['vocal_coverage'])} | "
                f"{reuse(evaluation['measurements'])} | {overlaps} |"
            )
    lines.extend(["", "## Validation", "", "Passed." if validation.valid else "Failed."])
    lines.extend(f"- {message}" for message in validation.errors + validation.warnings)
    lines.extend(["", "## Structure", ""])
    for section in analysis.sections:
        lines.append(f"- {section.start:.2f}–{section.end:.2f} s · {section.label} · cluster {section.cluster}")
    (folder / "quality.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
