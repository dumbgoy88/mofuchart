"""Serialize little-endian Project DIVA f scripts for the Vita."""

import struct
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import groupby

from .diva_f_profile import STAR, target_type
from .dsc_timing import target_schedule
from .ph_reader import Chart, Note, Song

VERSION = 0x12020220
END, TIME, MIKU_DISP, TARGET, CHANGE_FIELD, MUSIC_PLAY, BAR_TIME_SET, PV_END = 0, 1, 4, 6, 14, 25, 28, 32
TARGET_FLYING_TIME, PV_BRANCH_MODE, MOVIE_PLAY, MOVIE_DISP = 58, 65, 67, 68
# Stock f runs of seven or more stars are spaced 96-140 ms apart; denser runs (PH chain
# pieces at 1/32 notes) can't be swiped one by one.
MIN_STAR_GAP_MS = 90
# Across every stock f script only three stars sit within 200 ms after one face button and
# 300 ms before the next; inside a button stream the thumb can't reach the stick and back.
WEDGED_STAR_LEAD_MS, WEDGED_STAR_EXIT_MS = 200, 300


def _target(note: Note, flight: int, hold_length: int = -1, release: int = -1,
            kind: int | None = None) -> tuple[int, ...]:
    return (
        TARGET, target_type(note) if kind is None else kind, hold_length, release,
        round(note.x * 250), round(note.y * 250),
        round(((note.angle + 270) % 360 - 180) * 1000), round(note.frequency),
        round(note.distance * 250), round(note.amplitude), flight, 3,
    )


def _fold_chords(members) -> list[tuple[Note, int]]:
    """DIVA f draws no chords: two targets due together never appear on screen.

    Each chord becomes one target that f can show. A held member keeps its hold, a star
    stays a star, and otherwise the first face button becomes its double (button + arrow).
    """
    folded = []
    for _, chord in groupby((note for _, note in members), key=lambda note: note.time):
        chord = list(chord)
        kinds = [target_type(note) for note in chord]
        if len(chord) == 1:
            folded.append((chord[0], kinds[0]))
            continue
        held = [i for i, note in enumerate(chord) if note.end_time is not None]
        star = [i for i, kind in enumerate(kinds) if kind == STAR]
        keep = (held or star or [0])[0]
        kind = kinds[keep]
        folded.append((chord[keep], kind + 4 if kind < 4 else kind))
    return folded


def _thin_star_runs(notes: tuple[Note, ...]) -> tuple[Note, ...]:
    """Thin star runs denser than f's stock charts, keeping every 2nd, 4th, ... star.

    A run is consecutive lone stars less than MIN_STAR_GAP_MS apart. Keeping a power-of-two
    stride from the first star leaves the run evenly spaced on the same rhythmic grid.
    """
    per_time = Counter(note.time for note in notes)

    def lone_star(note):
        return per_time[note.time] == 1 and target_type(note) == STAR

    kept, run = [], []

    def flush():
        if len(run) > 1:
            gap = (run[-1].time - run[0].time) / (len(run) - 1)
            stride = 1
            while stride * gap < MIN_STAR_GAP_MS:
                stride *= 2
            kept.extend(run[::stride])
        else:
            kept.extend(run)
        run.clear()

    for note in notes:
        if lone_star(note) and run and note.time - run[-1].time < MIN_STAR_GAP_MS:
            run.append(note)
            continue
        flush()
        if lone_star(note):
            run.append(note)
        else:
            kept.append(note)
    flush()
    return tuple(kept)


def _face_wedged_stars(targets: list[tuple[Note, int]]) -> list[tuple[Note, int]]:
    """Turn a lone star caught inside a fast face-button stream into the button before it."""
    result = list(targets)
    for i in range(1, len(targets) - 1):
        (before, before_kind), (note, kind), (after, after_kind) = targets[i - 1:i + 2]
        if (kind == STAR and STAR not in (before_kind, after_kind) and before.end_time is None
                and note.time - before.time <= WEDGED_STAR_LEAD_MS
                and after.time - note.time <= WEDGED_STAR_EXIT_MS):
            result[i] = (note, before_kind)
    return result


def write_dsc(song: Song, chart: Chart, *, stock_pv: bool = False) -> bytes:
    chart = replace(chart, notes=_thin_star_runs(chart.notes))
    music, groups = target_schedule(song, chart)
    lead = max(0, -min((event.tick + music * 100 for event in chart.pv_commands), default=0))
    music_tick = music * 100 + lead
    pv_end = chart.pv_end_tick if chart.pv_end_tick is not None else round(song.duration * 1000) * 100
    end = music_tick + pv_end
    last_pv = max((music_tick + event.tick for event in chart.pv_commands), default=end)
    if max(end, last_pv) >= 2**31:
        raise ValueError("Song or lead-in exceeds the DIVA f timestamp range")

    commands = defaultdict(list)
    rounded_bpm = round(song.bpm)
    commands[0].extend((PV_BRANCH_MODE, 0))
    if not stock_pv:
        commands[0].extend((MIKU_DISP, 0, 0, CHANGE_FIELD, 1))
    commands[0].extend((BAR_TIME_SET, rounded_bpm, 3))
    if not stock_pv:
        commands[music_tick].extend((MOVIE_DISP, 1, MOVIE_PLAY, 1))
    commands[music_tick].append(MUSIC_PLAY)
    for tick, events in groupby(chart.pv_commands, key=lambda event: music_tick + event.tick):
        branch = 0
        for event in events:
            if event.branch != branch:
                branch = event.branch
                commands[tick].extend((PV_BRANCH_MODE, branch))
            commands[tick].extend((event.opcode, *event.args))
        if branch:
            commands[tick].extend((PV_BRANCH_MODE, 0))
    active_flight = 240_000 // rounded_bpm
    folded = [_fold_chords(members) for _, _, members in groups]
    singles = _face_wedged_stars([targets[0] for targets in folded])  # chords fold to one target
    for (spawn, flight, _), (note, kind) in zip(groups, singles):
        tick = spawn * 100 + lead
        if flight != active_flight:
            commands[tick].extend((TARGET_FLYING_TIME, flight))
            active_flight = flight
        if note.end_time is None:
            commands[tick].extend(_target(note, flight, kind=kind))
        else:
            length = note.end_time - note.time
            commands[tick].extend(_target(note, flight, length * 100, kind=kind))
            commands[tick + length * 100].extend(_target(note, flight, release=1, kind=kind))

    commands[end].append(PV_END)
    commands[max(commands)].append(END)
    words = [VERSION]
    for time, events in sorted(commands.items()):
        words.extend((TIME, time))
        words.extend(events)
    try:
        return struct.pack(f"<{len(words)}i", *words)
    except struct.error as exc:
        raise ValueError(f"{chart.name}: a target value exceeds the DIVA f integer range") from exc
