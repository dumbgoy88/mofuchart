"""Read the official Steam corpus without modifying the installation."""

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from mofuchart.analysis import write_cache
from mofuchart.export.ft_dsc import read_chart
from mofuchart.export.megamix_cpk import Member
from mofuchart.export.megamix_to_f import _asset, _chart_refs, _official

ROOT = Path.home() / ".cache" / "mofuchart-research"
EXCLUDED = 610

# Fixed before scoring. Includes ballads, rock, electronic pop, dance, jazz,
# folk, a low-vocal track, duets, rapid vocals and 200+ BPM arrangements.
SPLITS = {
    "dev": (1, 10, 24, 42, 44, 46, 54, 58, 66, 86, 88, 101, 213, 215, 226, 234,
            266, 415, 616, 618),
    "holdout": (29, 43, 81, 94, 102, 208, 262, 279, 429, 737),
}


@dataclass(frozen=True)
class Reference:
    stars: float
    member: Member


@dataclass(frozen=True)
class Song:
    pv_id: int
    title: str
    bpm: float
    split: str
    audio: Member
    charts: dict[str, Reference]

    @property
    def key(self) -> str:
        return f"pv_{self.pv_id:03}"


def corpus(game: Path, split: str, subset: set[int] | None = None) -> list[Song]:
    entries, files = _official(game)
    planned = {pv_id: group for group, ids in SPLITS.items() for pv_id in ids
               if split in ("all", group)}
    if subset is not None:
        unknown = subset - planned.keys()
        if unknown:
            raise ValueError(f"PV IDs outside the selected benchmark split: {sorted(unknown)}")
        planned = {pv_id: group for pv_id, group in planned.items() if pv_id in subset}
    songs = []
    audio_members = set()
    for pv_id, group in planned.items():
        if pv_id == EXCLUDED:
            raise ValueError(f"PV {EXCLUDED} is excluded from the benchmark")
        fields = entries[pv_id]
        bpm = float(fields["bpm"])
        if not math.isfinite(bpm) or not 20 <= bpm <= 400:
            raise ValueError(f"Invalid benchmark tempo for PV {pv_id}")
        audio = _asset(files, fields.get("song_file_name", f"rom/sound/song/pv_{pv_id:03}.ogg"))
        if audio in audio_members:
            raise ValueError(f"PV {pv_id} shares audio with another benchmark song")
        audio_members.add(audio)
        refs = {tier: Reference(stars, _asset(files, filename))
                for tier, (stars, filename, _) in _chart_refs(fields).items()}
        songs.append(Song(pv_id, fields["song_name"], bpm, group, audio, refs))
    return songs


def extract_audio(song: Song, root: Path) -> Path:
    path = root / "official" / "audio" / (song.key + ".ogg")
    if not path.is_file():
        data = song.audio.read()
        if not data.startswith(b"OggS"):
            raise ValueError(f"{song.key} audio is not an Ogg stream")
        write_cache(path, lambda stream: stream.write(data))
    return path


def training_corpus(game: Path) -> list[Song]:
    """Return the fixed benchmark and eligible additional archive recordings."""
    songs = corpus(game, "all")
    entries, files = _official(game)
    seen = {song.audio for song in songs}
    fixed = {song.pv_id for song in songs}
    for pv_id, fields in sorted(entries.items()):
        if pv_id == EXCLUDED or pv_id in fixed:
            continue
        try:
            bpm = float(fields.get("bpm", "nan"))
            if not 20 <= bpm <= 400:
                continue
            audio = _asset(files, fields.get("song_file_name", f"rom/sound/song/pv_{pv_id:03}.ogg"))
            refs = {tier: Reference(stars, _asset(files, filename))
                    for tier, (stars, filename, _) in _chart_refs(fields).items()}
        except ValueError:
            continue
        if audio in seen or "hard" not in refs or "extreme" not in refs:
            continue
        seen.add(audio)
        songs.append(Song(pv_id, fields["song_name"], bpm, "train", audio, refs))
    return songs


def action_onsets(reference: Reference, tier: str) -> np.ndarray:
    decoded = read_chart(reference.member.read(), tier, reference.stars)
    return playable_times(decoded.hit_ticks, decoded.chart.notes)


def playable_times(hit_ticks, notes) -> np.ndarray:
    """Count simultaneous presses once and omit same-direction chain links.

    Follow the earlier official corpus heuristic (one third of a beat using
    flight as a four-beat proxy), with separate tracking for each direction.
    """
    onsets = []
    previous_chain = {}
    for tick, note in zip(hit_ticks, notes, strict=True):
        if note.button in (6, 7):
            previous = previous_chain.get(note.button)
            previous_chain[note.button] = (tick, note.flight_ms)
            if previous is not None:
                flight_ticks = 100 * max(previous[1], note.flight_ms)
                threshold = min(28_000, max(12_000, flight_ticks / 12)) + 300
                if 200 < tick - previous[0] <= threshold:
                    continue
        if not onsets or tick - onsets[-1] > 200:
            onsets.append(tick)
    return np.asarray(onsets) / 100_000
