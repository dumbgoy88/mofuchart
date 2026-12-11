"""Describe missing and crowded bars using audio and the generator's candidate pool."""

from collections import Counter
from dataclasses import asdict, dataclass, field

import numpy as np

from mofuchart.analysis.levels import LEVEL_STEP
from .metrics import bar_indices, windows


@dataclass
class Bar:
    start: float
    end: float
    section: str
    vocal_share: float
    syllables: int = 0
    sustained_syllables: int = 0
    stem_levels_db: dict = field(default_factory=dict)
    energetic_stems: list = field(default_factory=list)
    stem_attacks: dict = field(default_factory=dict)
    official: int = 0
    ours: int = 0
    candidates: dict = field(default_factory=dict)
    selected: dict = field(default_factory=dict)


def describe_audio(analysis, levels, edges):
    voice = np.asarray(analysis.vocal_stem_activity)
    frames = np.arange(len(voice)) * analysis.feature_step
    level_arrays = {name: np.asarray(values) for name, values in levels.items()}
    reference = {name: max(1e-6, np.percentile(values, 90)) for name, values in level_arrays.items()}
    loudest = max(reference.values())
    syllables = analysis.syllables or ()
    bars = []
    for start, end in zip(edges[:-1].tolist(), edges[1:].tolist()):
        segment = voice[(frames >= start) & (frames < end)]
        center = (start + end) / 2
        section = next((s.label for s in analysis.sections if s.start <= center < s.end), "unlabeled")
        bar = Bar(float(start), float(end), section, float(np.mean(segment)) if len(segment) else 0.)
        for name, values in level_arrays.items():
            block = values[max(0, round(start / LEVEL_STEP)):round(end / LEVEL_STEP)]
            rms = np.sqrt(np.mean(block ** 2)) if len(block) else 0.
            bar.stem_levels_db[name] = round(float(20 * np.log10(max(1e-6, rms) / reference[name])), 1)
            if rms >= max(.10 * reference[name], .032 * loudest):
                bar.energetic_stems.append(name)
        bar.syllables = sum(start <= s.time < end for s in syllables)
        bar.sustained_syllables = sum(
            s.sustain >= .25 and min(end, s.time + s.sustain) - max(start, s.time) >= .20
            for s in syllables
        )
        bar.stem_attacks = {
            name: sum(start <= time < end for time, _ in attacks)
            for name, attacks in {**analysis.stem_onsets, "vocals": analysis.vocal_stem_onsets}.items()
        }
        bars.append(bar)
    return bars


def event_sources(events, edges):
    summaries = [Counter() for _ in range(len(edges) - 1)]
    indexes = bar_indices([event.time / 1000 for event in events], edges)
    for i, event in zip(indexes, events):
        source = "accompaniment fill" if event.instrumental_fill else event.source
        summaries[i][source] += 1
    return [dict(summary) for summary in summaries]


def failure_patterns(bars, index):
    bar = bars[index]
    labels = []
    if bar.official >= 3 and bar.ours <= 1:
        if bar.vocal_share >= .35:
            if bar.sustained_syllables and bar.syllables <= 2:
                return [("hole", "sustained voice, ≤2 syllables")]
            if sum(bar.candidates.values()) >= 3:
                return [("hole", "voice active, ≥3 candidate slots")]
            return [("hole", "voice active, <3 candidate slots")]
        before = next((back for back in (1, 2)
                       if index >= back and bars[index - back].vocal_share >= .35), 3)
        after = next((ahead for ahead in (1, 2)
                      if index + ahead < len(bars) and bars[index + ahead].vocal_share >= .35), 3)
        if before + after <= 3:
            return [("hole", "gap of ≤2 bars between vocal bars")]
        if any(stem != "vocals" for stem in bar.energetic_stems):
            return [("hole", "low voice with energetic accompaniment")]
        return [("hole", "low voice and low stem energy")]

    if bar.official == 0 and bar.ours >= 3:
        neighbors = bars[max(0, index - 1):index] + bars[index + 1:index + 2]
        if any(other.official == 0 for other in neighbors):
            labels.append(("missing rest", "multi-bar official rest"))
        else:
            labels.append(("missing rest", "single empty official bar"))

    if bar.ours >= max(2 * bar.official, 4):
        if bar.syllables >= 4 and bar.syllables / (bar.end - bar.start) >= 3:
            labels.append(("burst", "fast syllable run"))
        elif bar.vocal_share >= .35:
            labels.append(("burst", "voice active, slower syllables"))
        else:
            labels.append(("burst", "low voice"))
    return labels


def pause_gaps(times):
    return [(start, end) for start, end in zip(times[:-1], times[1:]) if end - start >= 1 - 1e-10]


def flow_contributions(official, generated, duration, edges):
    """Locate generated-only pauses and positive excess of normalized window jumps."""
    theirs = pause_gaps(official)
    alone = [float((start + end) / 2) for start, end in pause_gaps(generated)
             if sum(max(0., min(end, b) - max(start, a)) for a, b in theirs) < (end - start) / 2]
    pauses = Counter(bar_indices(alone, edges))
    jumps = []
    for notes in (official, generated):
        counts = windows(notes, duration)
        mean = counts.mean() if len(counts) else 0.
        changes = abs(np.diff(counts))
        jumps.append(changes / mean / max(1, len(changes)) if mean else changes.astype(float))
    excess = np.maximum(0., jumps[1] - jumps[0])
    by_bar = np.bincount(bar_indices(np.arange(1, len(excess) + 1), edges), weights=excess,
                         minlength=len(edges) - 1)
    return pauses, by_bar


def find_failures(audio_bars, official_counts, generated_counts, pool, generated_events, official_times, duration):
    edges = np.array([bar.start for bar in audio_bars] + [audio_bars[-1].end])
    generated_times = np.asarray(sorted({event.time / 1000 for event in generated_events}))
    candidate_counts = event_sources(pool, edges)
    selected_counts = event_sources(generated_events, edges)
    bars = []
    for i, bar in enumerate(audio_bars):
        bars.append(Bar(**{**vars(bar), "official": int(official_counts[i]), "ours": int(generated_counts[i]),
                           "candidates": candidate_counts[i], "selected": selected_counts[i]}))
    pauses, jumps = flow_contributions(official_times, generated_times, duration, edges)
    failures = []
    summary = {}
    for index, bar in enumerate(bars):
        labels = failure_patterns(bars, index)
        # Missing rests also qualifying as bursts count once in the ranking.
        difference = bar.ours - bar.official
        if labels:
            kind, pattern = labels[0]
        else:
            kind = "unflagged"
            pattern = {-1: "fewer actions", 0: "equal action count", 1: "more actions"}[np.sign(difference)]
        counts = summary.setdefault(f"{kind} · {pattern}", Counter())
        error = abs(difference)
        counts.update(pauses=pauses[index], positive_jump=float(jumps[index]), bars=1, action_error=error)
        if labels:
            failures.extend({"kind": kind, "pattern": pattern, "bar": index, "action_error": error}
                            for kind, pattern in labels)
    return failures, [asdict(bar) for bar in bars], summary
