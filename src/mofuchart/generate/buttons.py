"""Translate pitch into phrase-level button patterns and accent inputs."""

from bisect import insort
from math import log2
from random import Random

from mofuchart.analysis.models import Analysis
from mofuchart.difficulty import Difficulty, peak_count
from mofuchart.profiles import Profile

from .models import Event

BUTTONS = (0, 3, 2, 1)


def assign_buttons(events: list[Event], analysis: Analysis, difficulty: Difficulty, profile: Profile, rng: Random):
    motif_buttons = {}
    button = 0
    past_pitch = None
    bar = None
    note_times = [event.time for event in events]
    for index, event in enumerate(events):
        frame = analysis.frame(event.time / 1000 + 0.046)
        pitch = analysis.pitch[frame]
        easy_count = min(4, 2 + difficulty.rank)
        motif_phase = event.motif, event.phase
        if motif_phase in motif_buttons and rng.random() < 0.92:
            button = motif_buttons[motif_phase]
        elif bar != event.bar_start:
            button = (button + rng.choice((-1, 0, 1))) % easy_count
        elif pitch and past_pitch:
            interval = 12 * log2(pitch / past_pitch)
            if abs(interval) >= 0.8:
                stride = 2 if abs(interval) > 5 and rng.random() < (0.22 * difficulty.rank * profile.complexity) else 1
                button = (button + (stride if interval > 0 else -stride)) % easy_count
        elif event.strength > 0.68 and event.subdivision == 0 and rng.random() < 0.15 * difficulty.rank:
            button = (button + 1) % easy_count
        motif_buttons.setdefault(motif_phase, button)
        event.buttons = (BUTTONS[button],)
        past_pitch = pitch
        bar = event.bar_start

        following = events[index + 1].time if index + 1 < len(events) else round(analysis.duration * 1000)
        gap = following - event.time
        if pitch and event.vocal > 0.23 and gap >= 390 and rng.random() < 0.46 * profile.holds:
            end = min(following - 105, event.time + 850)
            stable_end = event.time
            for time in range(event.time + 90, end + 1, 30):
                next_pitch = analysis.pitch[analysis.frame(time / 1000)]
                if not next_pitch or abs(log2(next_pitch / pitch)) > 0.12 or analysis.is_silent(time / 1000):
                    break
                stable_end = time
            if stable_end - event.time >= 240:
                if profile.arcade_holds:
                    event.hold = True
                else:
                    event.kind = "SustainNote"
                    event.end_time = stable_end
                continue
        if difficulty.rank >= 3 and event.strength >= 0.66 and event.phase % 12 == 0:
            if rng.random() < 0.11 * profile.slides and gap >= difficulty.min_gap_ms + 25:
                event.buttons = (rng.choice((4, 5)),)
                continue
        if difficulty.rank < 2 or event.strength < 0.60 or event.phase % 12:
            continue
        probability = (0, 0, .10, .20, .30)[difficulty.rank]
        if rng.random() >= probability * profile.multi_notes:
            continue
        local = [time for time in note_times if abs(time - event.time) < 1000] + [event.time]
        if peak_count(local, 1000) > difficulty.peak or peak_count(local, 500) > difficulty.burst:
            continue
        if difficulty.rank == 2 and not profile.arcade_holds:
            event.kind = "DoubleNote"
        else:
            event.buttons += (BUTTONS[(button + rng.choice((1, -1))) % len(BUTTONS)],)
        insort(note_times, event.time)
