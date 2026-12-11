"""Collect benchmark-only stem levels alongside the normal analysis cache."""

from contextlib import contextmanager
from fcntl import LOCK_EX, flock
from hashlib import file_digest
from pathlib import Path

from mofuchart.analysis import VERSION, analyze, cache_directory, read_json, write_json
from mofuchart.analysis.levels import LEVEL_VERSION, stem_levels
from mofuchart.analysis.separation import separate
from mofuchart.audio import SAMPLE_RATE

@contextmanager
def exclusive(path):
    with path.open("a") as lock:
        flock(lock, LOCK_EX)
        yield


def measure(path: Path, root: Path, model: str | None):
    with path.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    levels_path = root / "official" / "stem-levels" / f"{LEVEL_VERSION}-{digest}.json"

    def save(waveforms):
        write_json(levels_path, stem_levels(waveforms))

    levels = read_json(levels_path)
    analysis_path = cache_directory() / f"{VERSION}-demucs-{digest}.json"
    if levels is None or not analysis_path.is_file():
        # Separate songs concurrently, but serialize the high-memory pYIN
        # stage. Per-audio locks also protect two simultaneous benchmark runs.
        levels_path.parent.mkdir(parents=True, exist_ok=True)
        with exclusive(levels_path.with_suffix(".lock")):
            base = analyze(path, separation="demucs", observe_stems=save,
                           pitch_scope=lambda: exclusive(levels_path.parent / ".pitch.lock"))
            levels = read_json(levels_path)
            if levels is None and base.separation.startswith("Demucs"):
                # A preexisting analysis cache can predate this sidecar.
                save(separate(path, round(base.duration * SAMPLE_RATE)))
                levels = read_json(levels_path)
    analysis = analyze(path, separation="demucs", vocals=True, vocal_model=model)
    if not analysis.stem_onsets or not analysis.separation.startswith("Demucs"):
        raise ValueError(f"Demucs stem measurements unavailable for {path.name}")
    if levels is None:
        raise ValueError(f"Stem levels were not saved for {path.name}")
    return analysis, levels
