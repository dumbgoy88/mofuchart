"""Render charts as text grids next to the audio evidence, as a listening proxy."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from math import log2

from .analysis.models import Analysis
from .generate.models import Event

SYMBOLS = ("△", "□", "×", "○", "←", "→")
NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def note_name(frequency: float | None) -> str:
    if not frequency:
        return "—"
    midi = round(69 + 12 * log2(frequency / 440))
    return f"{NAMES[midi % 12]}{midi // 12 - 1}"


def label(event: Event) -> str:
    text = "".join(SYMBOLS[b] for b in event.buttons)
    if event.hold:
        text += " hold"
    if event.end_time is not None:
        text += f" sustain→{event.end_time / 1000:.2f}s"
    if event.chain:
        text += f" chain {event.chain_beats:g} beats"
    return text


def lyric_view(events: list[Event], analysis: Analysis) -> list[str]:
    if analysis.syllables is None:
        return []
    noted = {event.syllable_index: event for event in events if event.syllable_index is not None}
    lines = [f"Syllables · {analysis.vocal_timing} · {analysis.vocal_language or 'language unavailable'}",
             "Each syllable shows time, confidence, and assigned note (· = omitted).", ""]
    by_word = defaultdict(list)
    for i, part in enumerate(analysis.syllables):
        event = noted.get(i)
        note = f"{label(event)} {event.time - round(part.time * 1000):+d}ms" if event else "·"
        by_word[part.word].append(f"{part.text or '♪'}@{part.time:.3f}/{part.confidence:.2f} {note}")
    words = defaultdict(list)
    for i, word in enumerate(analysis.vocal_words):
        parts = "; ".join(by_word[i]) or "no clear nucleus"
        words[word.line].append(f"{word.text} [{parts}]")
    for line in words.values():
        lines.append("  ".join(line))
    if by_word[None]:
        lines.extend(by_word[None])
    return [*lines, ""]


def listen_grid(events: list[Event], analysis: Analysis, bars: range | None = None) -> str:
    """One block per bar: a 16th-slot chart lane, vocal activity, raw vocal and drum
    attacks, then one line per note with position, motivating stem and pitch.

    Bars are numbered from 1 at the first downbeat. Triplet notes are marked on
    the nearest 16th slot with a trailing "3" in the note list.
    """
    downbeats = list(analysis.timing.downbeats)
    beats = analysis.timing.beats
    meter = analysis.timing.meter
    vocal_onsets = sorted(t for t, _ in (analysis.vocal_stem_onsets if analysis.syllables is not None
                                        else analysis.stem_onsets.get("vocals", ())))
    drum_onsets = sorted(t for t, _ in analysis.stem_onsets.get("drums", ()))
    starts = [s.start for s in analysis.sections]
    times = [e.time / 1000 for e in events]
    lines = lyric_view(events, analysis)
    bars = bars or range(1, len(downbeats))
    for number in bars:
        if not 1 <= number < len(downbeats):
            continue
        start, end = downbeats[number - 1], downbeats[number]
        section = analysis.sections[max(0, bisect_right(starts, start + .003) - 1)]
        first = bisect_left(beats, start - .01)
        bar_beats = beats[first:first + meter + 1]
        if len(bar_beats) < meter + 1:
            continue
        slots = [bar_beats[b] + (bar_beats[b + 1] - bar_beats[b]) * k / 4 for b in range(meter) for k in range(4)]
        width = (bar_beats[1] - bar_beats[0]) / 8

        def lane(predicate):
            return " ".join(predicate(t) for t in slots)

        inside = [e for e, t in zip(events, times) if start - .01 <= t < end - .01]
        chart = {}
        for e in inside:
            slot = min(range(len(slots)), key=lambda k: abs(slots[k] - e.time / 1000))
            chart[slot] = SYMBOLS[e.buttons[0]] if len(e.buttons) == 1 else "‡"

        def near(onsets, t):
            i = bisect_left(onsets, t - width)
            return i < len(onsets) and onsets[i] < t + width

        lines.append(f"bar {number:>3} · {start:7.2f}s · {section.label} (cluster {section.cluster})")
        lines.append("  beat   " + " ".join(f"{b + 1}" if k == 0 else "·" for b in range(meter) for k in range(4)))
        lines.append("  chart  " + " ".join(chart.get(k, ".") for k in range(len(slots))))
        lines.append("  voice  " + lane(lambda t: "▬" if analysis.is_vocal(t) else " "))
        lines.append("  v-att  " + lane(lambda t: "v" if near(vocal_onsets, t) else "."))
        lines.append("  d-att  " + lane(lambda t: "d" if near(drum_onsets, t) else "."))
        for e in inside:
            beat = 1 + (e.time / 1000 - start) / (bar_beats[1] - bar_beats[0])
            x, y = e.positions[0] if e.positions else (0, 0)
            triplet = " 3" if e.subdivision in (1 / 3, 2 / 3) else ""
            lines.append(f"    {beat:5.2f}{triplet:2} {label(e):18} ({x:4},{y:4})  {e.source:6}  "
                         f"{note_name(e.pitch):4} {'sing' if analysis.is_vocal(e.time / 1000) else 'inst'}")
        lines.append("")
    return "\n".join(lines)
