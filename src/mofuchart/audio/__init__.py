"""Decode local audio without relying on container support in libsndfile."""

import re
import subprocess
from pathlib import Path

import numpy as np

SAMPLE_RATE = 22050


def ffmpeg(args: list[str]) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", *args], capture_output=True
        )
    except FileNotFoundError as exc:
        raise ValueError("ffmpeg is required on PATH") from exc
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip())
    return result


def decode(path: Path) -> np.ndarray:
    result = ffmpeg([
        "-loglevel", "error", "-i", str(path.resolve()), "-map", "0:a:0",
        "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "f32le", "pipe:1",
    ])
    samples = np.frombuffer(result.stdout, dtype="<f4")
    if not len(samples) or not np.all(np.isfinite(samples)):
        raise ValueError("Audio contains no usable samples")
    return samples


def integrated_loudness(path: Path) -> float | None:
    result = ffmpeg([
        "-i", str(path.resolve()), "-map", "0:a:0", "-af", "ebur128=framelog=verbose",
        "-f", "null", "-",
    ])
    measured = re.findall(rb"I:\s*(-?\d+(?:\.\d+)?)\s+LUFS", result.stderr)
    if measured and float(measured[-1]) > -70:
        return float(measured[-1])
    return None


def write_ogg(source: Path, dest: Path, *, filters: tuple[str, ...] | list[str] = ()) -> None:
    ffmpeg([
        "-loglevel", "error", "-i", str(source.resolve()), "-map", "0:a:0",
        "-map_metadata", "-1", *filters, "-c:a", "libvorbis", "-q:a", "6", "-y", str(dest),
    ])
