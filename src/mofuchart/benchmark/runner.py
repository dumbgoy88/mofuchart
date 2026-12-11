"""Run the two normal chart-generation modes over the local benchmark."""

import os
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from random import Random
from time import monotonic

import numpy as np

from mofuchart.analysis import write_json
from mofuchart.analysis.transcript import resolve_model
from mofuchart.analysis.vocals import for_note_source
from mofuchart.difficulty import DIFFICULTIES, star_prediction
from mofuchart.evaluate import playability
from mofuchart.export.heartbeat import chart_data
from mofuchart.export.megamix import game_directory
from mofuchart.generate import star_window
from mofuchart.generate.planner import DEFAULT_PLANNER, PLANNERS
from mofuchart.generate.rhythm import candidates
from mofuchart.generate.selection import select_arrangement
from mofuchart.playfield import crowding, onsets_from_events
from mofuchart.profiles import PROFILES
from mofuchart.validate import Validation, inspect_chart

from .alignment import alignment_errors, alignment_summary, choose_timing
from .audio import measure
from .corpus import ROOT, action_onsets, corpus, extract_audio
from .diagnostics import describe_audio, find_failures
from .grid import grid_audit
from .metrics import bar_edges, compare, follow_sources

MODES = ("auto", "vocals")
ALIGNMENT_TIER = "hard"


def add_parser(commands):
    parser = commands.add_parser("benchmark", help="Compare charts against a local official Mega Mix+ sample")
    parser.add_argument("--game-dir", type=Path, help="Read official audio and charts from this installation")
    parser.add_argument("--split", choices=("dev", "holdout", "all"), default="dev")
    parser.add_argument("--songs", help="Comma-separated PV IDs within the selected split")
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--style", choices=("auto", *PROFILES), default="auto")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--planner", choices=PLANNERS, default=DEFAULT_PLANNER)
    parser.add_argument("--audio-grid-only", action="store_true", help="Use the audio grid for both planners")
    parser.add_argument("--vocal-model", default="small", help="Whisper size or model path (default: small)")
    parser.add_argument("--prepare-only", action="store_true", help="Extract audio and warm analysis caches")


def song_subset(value):
    if value is None:
        return None
    try:
        return {int(part.strip().removeprefix("pv_")) for part in value.split(",")}
    except ValueError as exc:
        raise ValueError("--songs expects comma-separated PV IDs") from exc


def prepare_environment(root):
    # Keep corpus-specific analysis in the research cache and retain model
    # locations from the user's regular environment.
    original = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    os.environ.setdefault("TORCH_HOME", str(original / "torch"))
    os.environ.setdefault("HF_HOME", str(original / "huggingface"))
    os.environ["XDG_CACHE_HOME"] = str(root / "analysis-cache")


def prepare(song, root, model):
    started = monotonic()
    analysis, levels = measure(extract_audio(song, root), root, model)
    if analysis.syllables is None or analysis.vocal_timing is None:
        raise ValueError("Vocal analysis did not produce syllable measurements")
    return analysis, levels, monotonic() - started


def benchmark_song(song, root, model, style, seed, prepare_only=False, planner=DEFAULT_PLANNER, audio_grid_only=False):
    measured, levels, analysis_seconds = prepare(song, root, model)
    if prepare_only:
        return None, analysis_seconds

    started = monotonic()
    analysis, tempo = choose_timing(measured, song.bpm)
    if audio_grid_only or planner == "slots":
        analysis = measured
        if tempo["overridden"]:
            tempo.update(overridden=False, status="audio grid retained", used_bpm=measured.timing.bpm)
    duration = analysis.duration
    edges = bar_edges(duration, analysis.timing)
    bars = describe_audio(analysis, levels, edges)
    expected = {tier: action_onsets(reference, tier) for tier, reference in song.charts.items()}
    for tier, times in expected.items():
        if not len(times) or times[-1] > duration + .05:
            raise ValueError(f"{tier} official hits extend beyond the audio timeline")
        expected[tier] = np.minimum(times, duration)
    errors = alignment_errors(expected[ALIGNMENT_TIER], analysis)
    audits = alignment_summary(errors)
    raw_audits = alignment_summary(alignment_errors(expected[ALIGNMENT_TIER], measured))
    sources = {tier: follow_sources(times, measured) for tier, times in expected.items()}
    result = {
        "id": song.key, "title": song.title, "split": song.split, "tempo": tempo,
        "duration_s": duration, "meter": analysis.timing.meter, "vocal_timing": analysis.vocal_timing,
        "language": analysis.vocal_language, "analysis_seconds": analysis_seconds,
        "alignment": audits, "alignment_before_override": raw_audits,
        "grid": grid_audit(expected, measured.timing, song.bpm),
        "source_counts": sources, "modes": {},
    }

    for mode in MODES:
        # Generate the complete default ladder so style selection matches the
        # CLI even when some official charts are missing.
        inputs = (replace(analysis, syllables=None, vocal_words=[], vocal_timing=None, vocal_language=None)
                  if mode == "auto" and planner == "legacy" else analysis)
        charts, chosen, _, _ = select_arrangement(
            inputs, list(DIFFICULTIES), seed, {}, style, note_source=mode, planner=planner, levels=levels)
        profile = replace(PROFILES[chosen], note_source=mode)
        pool = [event for event, _ in candidates(for_note_source(inputs, mode), profile, Random(f"{seed}:attacks"))]
        tiers = {}
        checks = {}
        previous = set()
        for tier, rules in DIFFICULTIES.items():
            events = charts[tier]
            validation = Validation()
            inspect_chart(chart_data(events), duration, tier, validation)
            low, high = star_window(rules.rank, profile.density)
            rating = star_prediction(events, duration)
            actions = {event.time for event in events}
            checks[tier] = {
                "star_prediction": float(rating), "star_window_hit": bool(low <= rating <= high),
                "validation_errors": validation.errors,
                "playability": {key: int(value) for key, value in playability(events, rules.rank).items()},
                "crowding": float(crowding(onsets_from_events(events))[1]),
                "nesting": [len(previous & actions), len(previous)],
                "vocal_share": sum(event.source in ("vocals", "pitch") for event in events) / max(1, len(events)),
            }
            previous = actions
            if tier not in expected:
                continue
            official = expected[tier]
            ours = np.asarray(sorted({event.time / 1000 for event in events}))
            metrics, their_counts, our_counts = compare(official, ours, duration, analysis.timing, edges)
            failures, bar_details, patterns = find_failures(bars, their_counts, our_counts, pool,
                                                          events, official, duration)
            tiers[tier] = {"stars": song.charts[tier].stars, "metrics": metrics, "bars": bar_details,
                           "failures": failures, "patterns": patterns}
        result["modes"][mode] = {"style": chosen, "tiers": tiers, "checks": checks}
    result["benchmark_seconds"] = monotonic() - started
    return result, analysis_seconds


def run(args):
    from .report import write_report

    if args.jobs < 1:
        raise ValueError("--jobs must be at least 1")
    game = game_directory(args.game_dir)
    if game is None:
        raise ValueError("Mega Mix+ installation not found. Supply --game-dir.")
    if ROOT.resolve().is_relative_to(game):
        raise ValueError("The research cache must be outside the game installation.")
    songs = corpus(game, args.split, song_subset(args.songs))
    if not songs:
        raise ValueError("No songs selected")
    prepare_environment(ROOT)
    model = resolve_model(args.vocal_model)
    if model is None:
        raise ValueError("The benchmark needs the lyrics extra for Whisper analysis.")
    worker = partial(benchmark_song, root=ROOT, model=model, style=args.style,
                     seed=args.seed, prepare_only=args.prepare_only, planner=args.planner,
                     audio_grid_only=args.audio_grid_only)
    started = monotonic()
    output = None
    if not args.prepare_only:
        base = ROOT / "benchmark"
        base.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output = Path(tempfile.mkdtemp(prefix=stamp + "-", dir=base))
        print(f"Local benchmark report: {output}", flush=True)
    rows, failures = {}, {}
    with ProcessPoolExecutor(max_workers=min(args.jobs, len(songs))) as pool:
        jobs = {pool.submit(worker, song): song for song in songs}
        for index, finished in enumerate(as_completed(jobs), 1):
            song = jobs[finished]
            try:
                row, elapsed = finished.result()
            except Exception as exc:
                failures[song.key] = str(exc)
                print(f"{song.key}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                continue
            if row is not None:
                rows[song.key] = row
                write_json(output / f"{song.key}.json", row)
            print(f"{index}/{len(songs)} {song.key}: {elapsed:.1f}s analysis"
                  + (f", {row['benchmark_seconds']:.1f}s comparison" if row else ""), flush=True)
    if output is not None:
        settings = {"split": args.split, "style": args.style, "seed": args.seed, "whisper": model,
                    "planner": args.planner, "audio_grid_only": args.audio_grid_only or args.planner == "slots",
                    "jobs": args.jobs, "elapsed_s": monotonic() - started}
        write_report(output, [rows[song.key] for song in songs if song.key in rows], settings, failures)
        print(output / "report.md", flush=True)
    return int(bool(failures))
