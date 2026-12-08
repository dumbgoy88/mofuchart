"""Schedule chart targets on the Project DIVA script clock."""

from bisect import bisect_right
from itertools import groupby

from .ph_reader import Chart, Note, Song, Tempo


def target_schedule(song: Song, chart: Chart) -> tuple[int, list[tuple[int, int, list[tuple[int, Note]]]]]:
    """Return the music start and (spawn, flight, indexed chord) groups in milliseconds."""
    base = Tempo(0, song.bpm)
    tempo_times = [tempo.time for tempo in song.tempos]
    groups = []
    for hit, group in groupby(enumerate(chart.notes), key=lambda item: item[1].time):
        members = list(group)
        tempo_index = bisect_right(tempo_times, hit) - 1
        tempo = song.tempos[tempo_index] if tempo_index >= 0 else base
        manual = [note.flight_ms for _, note in members if note.flight_ms is not None]
        groups.append((hit, min(manual, default=tempo.flight_ms), members))

    music = max(0, groups[0][1] - groups[0][0]) if groups else 0
    previous = -1
    scheduled = []
    for hit, preferred, members in groups:
        # Keep consecutive spawn groups distinct when a flight change would reverse their order.
        spawn = max(previous + 1, hit + music - preferred)
        scheduled.append((spawn, hit + music - spawn, members))
        previous = spawn
    return music, scheduled
