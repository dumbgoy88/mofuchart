"""Encode MMFE-style split Vorbis and elementary AVC."""

import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from ..analysis import cached_stereo_vocals
from ..audio import ffmpeg
from .ph_reader import Song, audio_offset_filter

AUDIO_RATE = 48_000
VIDEO_RATE = "30000/1001"


def write_audio(song: Song, path: Path) -> None:
    raw = ffmpeg([
        "-loglevel", "error", "-i", str(song.audio.resolve()), "-map", "0:a:0",
        "-ac", "2", "-ar", str(AUDIO_RATE), "-f", "f32le", "pipe:1",
    ]).stdout
    mix = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
    voice = resample_poly(cached_stereo_vocals(song.audio), 160, 147, axis=0)  # Demucs uses 44.1 kHz.
    quad = np.zeros((len(mix), 4), dtype="<f4")
    length = min(len(mix), len(voice))
    quad[:length, 2:] = voice[:length]
    quad[:, :2] = mix - quad[:, 2:]
    quad /= max(1.0, np.max(np.abs(quad)), np.max(np.abs(mix)))
    with tempfile.TemporaryDirectory(prefix="mofuchart-quad-", dir=path.parent) as scratch:
        pcm = Path(scratch) / "quad.f32"
        quad.tofile(pcm)
        ffmpeg([
            "-loglevel", "error", "-f", "f32le", "-ar", str(AUDIO_RATE), "-channel_layout", "quad",
            "-i", str(pcm), *audio_offset_filter(song.audio_offset_ms),
            "-c:a", "libvorbis", "-q:a", "6", str(path),
        ])


def write_video(song: Song, path: Path) -> None:
    if song.video is None:
        inputs = ["-f", "lavfi", "-i", f"color=size=640x352:rate={VIDEO_RATE}"]
        filters = []
    else:
        inputs = ["-i", str(song.video.resolve())]
        filters = [
            "setpts=PTS-STARTPTS",
            "scale=w='trunc(min(640,352*dar)/2)*2':h='trunc(min(352,640/dar)/2)*2'",
            "setsar=1", "pad=640:352:(ow-iw)/2:(oh-ih)/2", f"fps={VIDEO_RATE}",
        ]
        offset = song.video_offset_ms / 1000
        if offset > 0:
            filters.append(f"tpad=start_duration={offset:.3f}")
        elif offset < 0:
            filters.extend((f"trim=start={-offset:.3f}", "setpts=PTS-STARTPTS"))
        filters.append("tpad=stop_mode=clone:stop=-1")

    ffmpeg([
        "-loglevel", "error", *inputs, "-map", "0:v:0",
        *(["-vf", ",".join(filters)] if filters else []),
        "-t", f"{song.duration:.6f}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-profile:v", "main", "-level:v", "3.0", "-g", "15", "-bf", "2", "-refs", "3",
        "-b:v", "3500k", "-maxrate", "5000k", "-bufsize", "5000k",
        "-x264-params", "aud=1:repeat-headers=1:pic-struct=1", "-f", "h264", str(path),
    ])
    if not path.stat().st_size:
        raise ValueError("DIVA f video is empty after applying the source offset")
    # MMFE's AVC streams end with a bare Annex-B end-of-sequence NAL.
    with path.open("ab") as stream:
        stream.write(bytes.fromhex("000000010a"))
