"""Run and cache analysis independently of charting preferences."""

import hashlib
import json
import os
import sys
import tempfile
from contextlib import nullcontext
from dataclasses import asdict
from pathlib import Path

import librosa
import numpy as np

from mofuchart.audio import SAMPLE_RATE, decode, integrated_loudness

from .features import HOP, STEP, melody_features, normalize, onset_evidence, silence_regions
from .models import Analysis
from .separation import available, separate, stereo_vocals
from .structure import section_structure
from .timing import estimate_timing, override_timing
from .vocals import vocal_stem_features

VERSION = "v11"
STEREO_VOCAL_CACHE_VERSION = "v1-stereo-voice-htdemucs"


def cache_directory() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "mofuchart"


def cache_entries() -> list[Path]:
    return sorted(path for pattern in ("v*-*.json", "v*-voice-*.npy")
                  for path in cache_directory().glob(pattern))


def extract(path: Path, digest: str, backend: str, *, receive_voice=None, receive_stereo=None,
            observe_stems=None, pitch_scope=nullcontext) -> Analysis:
    samples = decode(path)
    duration = len(samples) / SAMPLE_RATE
    spectrum = librosa.stft(samples, n_fft=1024, hop_length=HOP)
    harmonic, percussive = librosa.decompose.hpss(spectrum, margin=(1.3, 1.2))
    rms = librosa.feature.rms(y=samples, frame_length=1024, hop_length=HOP)[0]
    stems = {}
    if backend == "demucs" and np.max(rms) >= 1e-5:
        try:
            options = {"receive_stereo": receive_stereo} if receive_stereo is not None else {}
            waveforms = separate(path, len(samples), **options)
            stems = {name: librosa.stft(wave, n_fft=1024, hop_length=HOP) for name, wave in waveforms.items()}
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Demucs unavailable ({exc}). Using HPSS.", file=sys.stderr)
    mix_onsets, pulse, bass, refined, _ = onset_evidence(
        spectrum, abs(harmonic), abs(percussive), samples, {}
    )
    onsets, stem_onsets = mix_onsets, {}
    if stems:
        if receive_voice is not None:
            receive_voice(waveforms["vocals"])
        if observe_stems is not None:
            observe_stems(waveforms)
        onsets, _, _, _, stem_onsets = onset_evidence(
            spectrum, abs(harmonic), abs(percussive), samples, stems
        )
    silence = silence_regions(rms, duration)
    intensity = np.minimum(1, normalize(rms, 90))
    melody_pitch, brightness, vocal_stem_activity, vocal_stem_onsets = [], [], [], []
    with pitch_scope():
        if np.max(rms) < 1e-5:
            pitch, vocal = [None] * len(rms), np.zeros(len(rms))
        else:
            pitch, vocal = melody_features(stems.get("vocals", harmonic), spectrum, len(rms))
        if stems:
            instrumental = stems["other"] + stems["bass"]
            melody_pitch, _ = melody_features(instrumental, spectrum, len(rms))
    if stems:
        vocal_stem_activity, vocal_stem_onsets = vocal_stem_features(
            waveforms["vocals"], stems, pitch, stem_onsets["vocals"],
        )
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
    for onset in mix_onsets:
        weights[onset.time] = max(
            weights.get(onset.time, 0), onset.confidence * (onset.bass + 0.4 * onset.percussion)
        )
    timing = estimate_timing(
        pulse, bass, refined, STEP, duration, np.array([weights[t] for t in refined]),
        stem_onsets=stem_onsets,
    )
    sections = section_structure(abs(harmonic), intensity, vocal, timing, duration, HOP)
    return Analysis(
        digest, duration, integrated_loudness(path), timing, onsets, sections, silence, STEP,
        np.round(intensity, 4).tolist(), pitch, np.round(vocal, 4).tolist(),
        "Demucs htdemucs (CPU)" if stems else "HPSS", stem_onsets, melody_pitch, brightness,
        vocal_stem_activity, vocal_stem_onsets,
    )


def read_json(cache: Path):
    try:
        return json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_cache(cache: Path, write) -> None:
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=cache.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            write(stream)
            stream.close()
            temp.replace(cache)
        finally:
            temp.unlink(missing_ok=True)


def write_json(cache: Path, data) -> None:
    write_cache(cache, lambda stream: stream.write(
        json.dumps(data, allow_nan=False, separators=(",", ":")).encode("utf-8")
    ))


def _stereo_voice_path(digest: str) -> Path:
    return cache_directory() / f"{STEREO_VOCAL_CACHE_VERSION}-{digest}.npy"


def cached_stereo_vocals(path: Path) -> np.ndarray:
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    cache = _stereo_voice_path(digest)
    try:
        with cache.open("rb") as stream:
            data = np.load(stream, allow_pickle=False)
        if (isinstance(data, np.ndarray) and data.dtype == np.float32 and data.ndim == 2
                and data.shape[1] == 2 and len(data) and np.isfinite(data).all()):
            return data
    except (OSError, ValueError, EOFError):
        pass
    data = stereo_vocals(path)
    write_cache(cache, lambda stream: np.save(stream, data, allow_pickle=False))
    return data


def analyze(
    path: Path, *, bpm: float | None = None, offset_ms: float | None = None, cached: bool = True,
    separation: str = "hpss", vocals: bool = False, lyrics: Path | None = None,
    vocal_model: str | None = None, vocal_language: str | None = None,
    observe_stems=None, pitch_scope=None, optional_vocals=False,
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
    if cached and (data := read_json(cache)) is not None:
        try:
            analysis = Analysis.from_dict(data)
        except (KeyError, TypeError, ValueError):
            pass
    voice_cache = cache_directory() / f"{VERSION}-voice-{digest}.npy"
    voice = None

    def receive_voice(samples):
        nonlocal voice
        voice = samples
        if cached:
            write_cache(voice_cache, lambda stream: np.save(stream, samples, allow_pickle=False))

    def receive_stereo(samples):
        write_cache(_stereo_voice_path(digest), lambda stream: np.save(stream, samples, allow_pickle=False))

    if vocals and backend != "demucs" and not optional_vocals:
        raise ValueError("Vocal note sourcing requires Demucs stems. Install the demucs extra.")
    lyric_text = lyrics.read_text(encoding="utf-8-sig") if lyrics is not None else ""
    if vocals and lyrics is not None and not lyric_text.strip():
        raise ValueError("The lyrics file is empty.")
    if analysis is None:
        options = {"receive_voice": receive_voice} if backend == "demucs" and (cached or vocals) else {}
        if backend == "demucs" and cached:
            options["receive_stereo"] = receive_stereo
        if observe_stems is not None:
            options["observe_stems"] = observe_stems
        if pitch_scope is not None:
            options["pitch_scope"] = pitch_scope
        analysis = extract(path, digest, backend, **options)
        if cached and (backend != "demucs" or voice is not None):
            write_json(cache, asdict(analysis))
    if vocals and (analysis.vocal_stem_activity or not optional_vocals):
        from .transcript import add_syllables

        def get_voice():
            if voice is not None:
                return voice
            if cached:
                try:
                    return np.load(voice_cache, allow_pickle=False)
                except (OSError, ValueError):
                    pass
            samples = separate(path, round(analysis.duration * SAMPLE_RATE))["vocals"]
            receive_voice(samples)
            return samples

        analysis = add_syllables(analysis, get_voice, cached, lyric_text, vocal_model, vocal_language)
    return override_timing(analysis, bpm, offset_ms)
