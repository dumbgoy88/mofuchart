"""Train aggregate slot parameters from a read-only Mega Mix+ installation."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import partial
from hashlib import file_digest
from pathlib import Path
from time import monotonic

import numpy as np

from mofuchart.analysis import VERSION, cache_directory
from mofuchart.analysis.levels import LEVEL_VERSION
from mofuchart.analysis.transcript import SYLLABLE_VERSION, resolve_model, syllable_cache_key
from mofuchart.benchmark.corpus import ROOT, action_onsets, training_corpus
from mofuchart.benchmark.grid import official_phase
from mofuchart.benchmark.runner import prepare, prepare_environment
from mofuchart.export.megamix import game_directory


def fitted_songs(game, limit):
    additional = 0
    for song in training_corpus(game):
        if song.split == "train" and additional >= limit:
            break
        try:
            actions = {tier: action_onsets(ref, tier) for tier, ref in song.charts.items()}
            actions = {tier: times for tier, times in actions.items() if len(times)}
            fit, phase = official_phase(np.unique(np.concatenate(list(actions.values()))), song.bpm, first_tie=True)
        except ValueError as error:
            print(f"{song.key}: {error}", flush=True)
            continue
        if fit >= .95:
            additional += song.split == "train"
            yield song, actions, phase


def prepare_row(row, model, prepare_only):
    song, actions, phase = row
    measured, levels, elapsed = prepare(song, ROOT, model)
    if prepare_only:
        return None, elapsed
    from mofuchart.benchmark.slot_training import training_row
    return training_row(song, actions, phase, measured, levels), elapsed


def is_warm(song, model):
    audio = ROOT / "official" / "audio" / (song.key + ".ogg")
    if not audio.is_file():
        return False
    with audio.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    key = syllable_cache_key(model, None, "")
    cache = cache_directory()
    return (cache / f"{VERSION}-demucs-{digest}.json").is_file() and (
        cache / f"{SYLLABLE_VERSION}-syllables-{digest}-{key}.json").is_file() and (
        ROOT / "official" / "stem-levels" / f"{LEVEL_VERSION}-{digest}.json").is_file()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-dir", type=Path)
    parser.add_argument("--additional", type=int, default=100)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--cached-only", action="store_true", help="Stage a fit while the larger corpus warms")
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parents[1] / "src/mofuchart/models/slot_model.json")
    args = parser.parse_args()
    game = game_directory(args.game_dir)
    if game is None:
        parser.error("Mega Mix+ installation not found")
    if ROOT.resolve().is_relative_to(game) or args.output.resolve().is_relative_to(game):
        parser.error("The research cache and output must be outside the game installation")
    if args.additional < 0 or args.jobs < 1:
        parser.error("Expected nonnegative --additional and positive --jobs")
    prepare_environment(ROOT)
    model = resolve_model("small")
    if model is None:
        parser.error("Whisper small requires the lyrics extra")
    started = monotonic()
    rows = list(fitted_songs(game, args.additional))
    if args.cached_only:
        rows = [row for row in rows if is_warm(row[0], model)]
    results = {}
    failures = 0
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        worker = partial(prepare_row, model=model, prepare_only=args.prepare_only)
        jobs = {pool.submit(worker, row): row[0] for row in rows}
        for index, job in enumerate(as_completed(jobs), 1):
            song = jobs[job]
            try:
                data, elapsed = job.result()
                results[song.pv_id] = data
                print(f"{index}/{len(rows)} {song.key}: {elapsed:.1f}s", flush=True)
            except Exception as error:
                failures += 1
                print(f"{index}/{len(rows)} {song.key}: {type(error).__name__}: {error}", flush=True)
    print(f"Prepared {len(results)}/{len(rows)} fitted recordings in {monotonic() - started:.1f}s", flush=True)
    if not args.prepare_only and not failures and results:
        from mofuchart.benchmark.slot_training import train
        train([results[row[0].pv_id] for row in rows if row[0].pv_id in results], args.output,
              model, args.additional)
    return int(bool(failures or not results))


if __name__ == "__main__":
    raise SystemExit(main())
