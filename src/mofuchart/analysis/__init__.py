"""Run and cache analysis independently of charting preferences."""

import hashlib
import json
import os
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

import librosa
import numpy as np

from mofuchart.audio import SAMPLE_RATE, decode, integrated_loudness

from .features import HOP, STEP, melody_features, normalize, onset_evidence, silence_regions
from .models import Analysis
from .separation import available, separate
from .structure import section_structure
from .timing import estimate_timing, override_timing
from .vocals import vocal_stem_features

VERSION = "v9"


def cache_directory() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "mofuchart"


def cache_entries() -> list[Path]:
    return sorted(cache_directory().glob("v*-*.json"))


def extract(path: Path, digest: str, backend: str) -> Analysis:
    samples = decode(path)
    duration = len(samples) / SAMPLE_RATE
    spectrum = librosa.stft(samples, n_fft=1024, hop_length=HOP)
    harmonic, percussive = librosa.decompose.hpss(spectrum, margin=(1.3, 1.2))
    rms = librosa.feature.rms(y=samples, frame_length=1024, hop_length=HOP)[0]
    stems = {}
    if backend == "demucs" and np.max(rms) >= 1e-5:
        try:
            waveforms = separate(path, len(samples))
            stems = {name: librosa.stft(wave, n_fft=1024, hop_length=HOP) for name, wave in waveforms.items()}
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Demucs unavailable ({exc}). Using HPSS.", file=sys.stderr)
    mix_onsets, pulse, bass, refined, _ = onset_evidence(
        spectrum, abs(harmonic), abs(percussive), samples, {}
    )
    onsets, stem_onsets = mix_onsets, {}
    if stems:
        onsets, _, _, _, stem_onsets = onset_evidence(
            spectrum, abs(harmonic), abs(percussive), samples, stems
        )
    silence = silence_regions(rms, duration)
    intensity = np.minimum(1, normalize(rms, 90))
    if np.max(rms) < 1e-5:
        pitch, vocal = [None] * len(rms), np.zeros(len(rms))
    else:
        pitch, vocal = melody_features(stems.get("vocals", harmonic), spectrum, len(rms))
    melody_pitch, brightness, vocal_stem_activity, vocal_stem_onsets = [], [], [], []
    if stems:
        vocal_stem_activity, vocal_stem_onsets = vocal_stem_features(
            waveforms["vocals"], stems, pitch, stem_onsets["vocals"],
        )
        instrumental = stems["other"] + stems["bass"]
        melody_pitch, _ = melody_features(instrumental, spectrum, len(rms))
        power = np.abs(stems["other"])
        high = power[70:].sum(axis=0) / np.maximum(1e-8, power.sum(axis=0))
        brightness = np.round(high, 4).tolist()
        stem_onsets["vocals"] = [
            [time, strength] for time, strength in stem_onsets["vocals"]
            if np.max(vocal[round(time / STEP):round(time / STEP) + round(.12 / STEP)], initial=0) >= .10
        ]
    for start, end in silence:
        vocal[round(start / STEP):round(end / STEP)] = 0
    weights = {}
    # Keep the editor beat grid stable when the user switches separation backends.
    for onset in mix_onsets:
        weights[onset.time] = max(
            weights.get(onset.time, 0), onset.confidence * (onset.bass + 0.4 * onset.percussion)
        )
    timing = estimate_timing(pulse, bass, refined, STEP, duration, np.array([weights[t] for t in refined]))
    sections = section_structure(abs(harmonic), intensity, vocal, timing, duration, HOP)
    return Analysis(
        digest, duration, integrated_loudness(path), timing, onsets, sections, silence, STEP,
        np.round(intensity, 4).tolist(), pitch, np.round(vocal, 4).tolist(),
        "Demucs htdemucs (CPU)" if stems else "HPSS", stem_onsets, melody_pitch, brightness,
        vocal_stem_activity, vocal_stem_onsets,
    )


def analyze(
    path: Path, *, bpm: float | None = None, offset_ms: float | None = None, cached: bool = True,
    separation: str = "hpss",
) -> Analysis:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    backend = ("demucs" if available() else "hpss") if separation == "auto" else separation
    if backend == "demucs" and not available():
        print("Demucs is unavailable. Using HPSS. Install the optional backend with uv sync --extra demucs.",
              file=sys.stderr)
        backend = "hpss"
    cache = cache_directory() / f"{VERSION}-{backend}-{digest}.json"
    analysis = None
    if cached and cache.is_file():
        try:
            analysis = Analysis.from_dict(json.loads(cache.read_text()))
        except (KeyError, TypeError, ValueError):
            pass
    if analysis is None:
        analysis = extract(path, digest, backend)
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
