"""Serialize little-endian Project DIVA f scripts for the Vita."""

import struct
from collections import defaultdict

from .diva_f_profile import target_type
from .dsc_timing import target_schedule
from .ph_reader import Chart, Note, Song

VERSION = 0x12020220
END, TIME, MIKU_DISP, TARGET, CHANGE_FIELD, MUSIC_PLAY, BAR_TIME_SET, PV_END = 0, 1, 4, 6, 14, 25, 28, 32
TARGET_FLYING_TIME, PV_BRANCH_MODE, MOVIE_PLAY, MOVIE_DISP = 58, 65, 67, 68


def _target(note: Note, flight: int, hold_length: int = -1, release: int = -1) -> tuple[int, ...]:
    return (
        TARGET, target_type(note), hold_length, release,
        round(note.x * 250), round(note.y * 240_000 / 1080),
        round(((note.angle + 270) % 360 - 180) * 1000), round(note.frequency),
        round(note.distance * 250), round(note.amplitude), flight, 3,
    )


def write_dsc(song: Song, chart: Chart) -> bytes:
    music, groups = target_schedule(song, chart)
    end = music + round(song.duration * 1000)
    if end * 100 >= 2**31:
        raise ValueError("Song or lead-in exceeds the DIVA f timestamp range")

    commands = defaultdict(list)
    rounded_bpm = round(song.bpm)
    commands[0].extend((PV_BRANCH_MODE, 0, MIKU_DISP, 0, 0, CHANGE_FIELD, 1, BAR_TIME_SET, rounded_bpm, 3))
    commands[music].extend((MOVIE_DISP, 1, MOVIE_PLAY, 1, MUSIC_PLAY))
    active_flight = 240_000 // rounded_bpm
    for spawn, flight, members in groups:
        if flight != active_flight:
            commands[spawn].extend((TARGET_FLYING_TIME, flight))
            active_flight = flight
        for _, note in members:
            length = note.end_time - note.time if note.end_time is not None else None
            if length is None:
                commands[spawn].extend(_target(note, flight))
            else:
                commands[spawn].extend(_target(note, flight, length * 100))
                commands[spawn + length].extend(_target(note, flight, release=1))

    commands[end].extend((PV_END, END))
    words = [VERSION]
    for time, events in sorted(commands.items()):
        words.extend((TIME, time * 100))
        words.extend(events)
    try:
        return struct.pack(f"<{len(words)}i", *words)
    except struct.error as exc:
        raise ValueError(f"{chart.name}: a target value exceeds the DIVA f integer range") from exc
