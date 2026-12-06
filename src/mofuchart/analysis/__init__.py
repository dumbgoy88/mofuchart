"""Run and cache analysis independently of charting preferences."""

import hashlib
import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

import librosa
import numpy as np

from mofuchart.audio import SAMPLE_RATE, decode, integrated_loudness

from .features import HOP, STEP, melody_features, normalize, onset_evidence, section_structure, silence_regions
from .models import Analysis
from .timing import estimate_timing, override_timing

VERSION = "v2"


def cache_directory() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "mofuchart"


def cache_entries() -> list[Path]:
    return sorted(cache_directory().glob("v*-*.json"))


def extract(path: Path, digest: str) -> Analysis:
    samples = decode(path)
    duration = len(samples) / SAMPLE_RATE
    spectrum = librosa.stft(samples, n_fft=1024, hop_length=HOP)
    harmonic, percussive = librosa.decompose.hpss(spectrum, margin=(1.3, 1.2))
    onsets, pulse, bass, refined = onset_evidence(spectrum, abs(harmonic), abs(percussive), samples)
    rms = librosa.feature.rms(y=samples, frame_length=1024, hop_length=HOP)[0]
    silence = silence_regions(rms, duration)
    intensity = np.minimum(1, normalize(rms, 90))
    if np.max(rms) < 1e-5:
        pitch, vocal = [None] * len(rms), np.zeros(len(rms))
    else:
        pitch, vocal = melody_features(harmonic, spectrum, len(rms))
    weights = {}
    for onset in onsets:
        weights[onset.time] = max(
            weights.get(onset.time, 0), onset.confidence * (onset.bass + 0.4 * onset.percussion)
        )
    timing = estimate_timing(pulse, bass, refined, STEP, duration, np.array([weights[t] for t in refined]))
    sections = section_structure(abs(harmonic), intensity, vocal, timing, duration)
    return Analysis(
        digest, duration, integrated_loudness(path), timing, onsets, sections, silence, STEP,
        np.round(intensity, 4).tolist(), pitch, np.round(vocal, 4).tolist(), "HPSS",
    )


def analyze(
    path: Path, *, bpm: float | None = None, offset_ms: float | None = None, cached: bool = True,
) -> Analysis:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    cache = cache_directory() / f"{VERSION}-{digest}.json"
    analysis = None
    if cached and cache.is_file():
        try:
            analysis = Analysis.from_dict(json.loads(cache.read_text()))
        except (KeyError, TypeError, ValueError):
            pass
    if analysis is None:
        analysis = extract(path, digest)
        if cached:
            cache.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache.parent, delete=False) as stream:
                path_temp = Path(stream.name)
                try:
                    json.dump(asdict(analysis), stream, allow_nan=False, separators=(",", ":"))
                    stream.close()
                    path_temp.replace(cache)
                finally:
                    path_temp.unlink(missing_ok=True)
    return override_timing(analysis, bpm, offset_ms)
