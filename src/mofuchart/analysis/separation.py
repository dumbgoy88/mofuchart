"""Optional CPU separation. Keep the model and its runtime out of base installs."""

import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from mofuchart.audio import SAMPLE_RATE, ffmpeg

STEMS = ("vocals", "drums", "bass", "other")


def available() -> bool:
    return all(importlib.util.find_spec(name) is not None for name in ("demucs", "torch", "torchaudio"))


def separate(path: Path, sample_count: int) -> dict[str, np.ndarray]:
    if not available():
        raise ValueError("Demucs is unavailable. Install it with uv sync --extra demucs.")
    with tempfile.TemporaryDirectory(prefix="mofuchart-demucs-") as scratch:
        root = Path(scratch)
        audio = root / "input.wav"
        ffmpeg([
            "-loglevel", "error", "-i", str(path.resolve()), "-map", "0:a:0", "-ac", "2",
            "-ar", "44100", "-c:a", "pcm_f32le", str(audio),
        ])
        available_cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
        threads = str(min(8, available_cpus))
        env = dict(os.environ)
        env.setdefault("OMP_NUM_THREADS", threads)
        env.setdefault("MKL_NUM_THREADS", threads)
        args = [
            sys.executable, "-m", "demucs", "-n", "htdemucs", "-d", "cpu", "--shifts", "0",
            "--float32", "-o", str(root), str(audio),
        ]
        try:
            result = subprocess.run(args, env=env, capture_output=True, timeout=1800)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("CPU separation exceeded 30 minutes") from exc
        if result.returncode:
            text = result.stderr.decode(errors="replace").strip()
            raise ValueError(text.splitlines()[-1] if text else f"Demucs exited with code {result.returncode}")
        stems = {}
        for stem in STEMS:
            waveform, rate = sf.read(root / "htdemucs" / "input" / f"{stem}.wav", dtype="float32", always_2d=True)
            if rate != 2 * SAMPLE_RATE or not len(waveform) or not np.all(np.isfinite(waveform)):
                raise ValueError(f"Invalid {stem} stem")
            mono = waveform.mean(axis=1)
            resampled = resample_poly(mono, 1, 2)
            stems[stem] = np.pad(resampled, (0, max(0, sample_count - len(resampled))))[:sample_count]
        return stems
