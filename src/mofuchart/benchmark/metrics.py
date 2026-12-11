"""Compare chart action onsets on a common audio timeline."""

from collections import Counter

import numpy as np

MATCH_SECONDS = .050


def onset_f1(expected, actual, tolerance=MATCH_SECONDS):
    """Maximum-cardinality one-to-one matching for ordered timestamps."""
    i = j = matches = 0
    while i < len(expected) and j < len(actual):
        difference = expected[i] - actual[j]
        if abs(difference) <= tolerance + 1e-10:
            matches += 1
            i += 1
            j += 1
        elif difference < 0:
            i += 1
        else:
            j += 1
    total = len(expected) + len(actual)
    return 2 * matches / total if total else 1.


def beat_positions(times, beats):
    """Interpolate in the beat map, extending the end intervals if needed."""
    times, beats = np.asarray(times), np.asarray(beats)
    left = (np.searchsorted(beats, times, side="right") - 1).clip(0, len(beats) - 2)
    return left + (times - beats[left]) / (beats[left + 1] - beats[left])


def sixteenth_slots(times, beats):
    return np.unique(np.rint(4 * beat_positions(times, beats)).astype(int))


def nearest_errors(times, anchors):
    """Signed note-minus-attack residuals, with ties assigned to the earlier attack."""
    times, anchors = np.asarray(times), np.asarray(anchors)
    if not len(anchors):
        return np.full(len(times), np.inf)
    right = np.searchsorted(anchors, times).clip(0, len(anchors) - 1)
    left = (right - 1).clip(0)
    return np.where(abs(times - anchors[left]) <= abs(times - anchors[right]),
                    times - anchors[left], times - anchors[right])


def residual_summary(errors):
    errors = np.asarray(errors)
    errors = errors[np.isfinite(errors)]
    if not len(errors):
        return None
    return {
        "count": len(errors), "median_ms": float(np.median(abs(errors)) * 1000),
        "p90_ms": float(np.percentile(abs(errors), 90) * 1000),
        "signed_median_ms": float(np.median(errors) * 1000),
        "within_20ms": float(np.mean(abs(errors) <= .020 + 1e-10)),
    }


def bar_edges(duration, timing):
    beats = np.asarray(timing.beats)
    downbeats = np.asarray(timing.downbeats)
    if not len(downbeats):
        downbeats = beats[::timing.meter]
    before, after = timing.segments[0], timing.segments[-1]
    bar_start, bar_end = timing.meter * 60 / before.bpm, timing.meter * 60 / after.bpm
    leading = np.arange(downbeats[0] - bar_start, -bar_start, -bar_start)[::-1]
    trailing = np.arange(downbeats[-1] + bar_end, duration, bar_end)
    edges = np.r_[leading, downbeats, trailing]
    return np.r_[0., edges[(edges > .002) & (edges < duration - .002)], duration]


def bar_indices(times, edges):
    # Allow millisecond-rounded generated notes at a downbeat to land in its bar.
    return (np.searchsorted(edges, np.asarray(times) + .002, side="right") - 1).clip(0, len(edges) - 2)


def windows(times, duration):
    # Use the same full 1-second windows for both charts, including intro/outro.
    size = int(duration)
    indexes = np.floor(np.asarray(times)).astype(int)
    return np.bincount(indexes[(indexes >= 0) & (indexes < size)], minlength=size)


IOI_LABELS = ("<1/4", "1/4", "1/3", "1/2", "2/3", "3/4", "1", "4/3", "3/2", "5/3", "2+", "other")
IOI_TARGETS = ((.25, "1/4"), (1/3, "1/3"), (.5, "1/2"), (2/3, "2/3"), (.75, "3/4"),
               (1., "1"), (4/3, "4/3"), (1.5, "3/2"), (5/3, "5/3"))


def ioi_histogram(gaps):
    counts = dict.fromkeys(IOI_LABELS, 0)
    for gap in gaps:
        target, label = min(IOI_TARGETS, key=lambda item: abs(item[0] - gap))
        if abs(gap - target) > .04:
            label = "<1/4" if gap < .25 else "2+" if gap >= 1.96 else "other"
        counts[label] += 1
    return counts


def flow(times, duration, beats):
    gaps = np.diff(times)
    counts = windows(times, duration)
    mean = counts.mean() if len(counts) else 0.
    return {
        "onsets": len(times),
        "pauses_per_min": float(np.count_nonzero(gaps >= 1 - 1e-10) * 60 / duration),
        "jump": float(np.mean(abs(np.diff(counts))) / mean) if len(counts) > 1 and mean else 0.,
        "empty_share": float(np.mean(counts == 0)) if len(counts) else None,
        "longest_gap": float(np.max(gaps, initial=0)),
        "ioi": ioi_histogram(np.diff(beat_positions(times, beats))),
    }


def rest_intervals(times, duration, beats, meter):
    boundaries = np.r_[0., times, duration]
    lengths = np.diff(beat_positions(boundaries, beats))
    return [(float(start), float(end)) for start, end, length
            in zip(boundaries[:-1], boundaries[1:], lengths) if length >= meter - .015]


def rest_agreement(expected, actual):
    """Overlap between disjoint, ordered rest intervals, weighted by seconds."""
    total_expected = sum(end - start for start, end in expected)
    total_actual = sum(end - start for start, end in actual)
    overlap = 0.
    i = j = 0
    while i < len(expected) and j < len(actual):
        start1, end1 = expected[i]
        start2, end2 = actual[j]
        overlap += max(0., min(end1, end2) - max(start1, start2))
        if end1 < end2:
            i += 1
        else:
            j += 1
    union = total_expected + total_actual - overlap
    return {"official_s": total_expected, "ours_s": total_actual, "overlap_s": overlap,
            "iou": overlap / union if union else None}


def compare(expected, actual, duration, timing, edges):
    expected_counts, actual_counts = [
        np.bincount(bar_indices(times, edges), minlength=len(edges) - 1)
        for times in (expected, actual)
    ]
    errors = actual_counts - expected_counts
    beats = timing.beats
    correlation = (float(np.corrcoef(expected_counts, actual_counts)[0, 1])
                   if np.std(expected_counts) and np.std(actual_counts) else None)
    return {
        "f1": onset_f1(expected, actual),
        "grid_f1": onset_f1(sixteenth_slots(expected, beats), sixteenth_slots(actual, beats), 0),
        "bar_mae": float(np.mean(abs(errors))),
        "bar_bias": float(np.mean(errors)),
        "bar_correlation": correlation,
        "official": flow(expected, duration, beats),
        "ours": flow(actual, duration, beats),
        "rests": rest_agreement(*(rest_intervals(times, duration, beats, timing.meter)
                                  for times in (expected, actual))),
    }, expected_counts, actual_counts


def follow_sources(times, analysis):
    """Assign each action to the closest stem attack in ±50 ms."""
    stems = {"vocal": [row[0] for row in analysis.vocal_stem_onsets],
             "melody/other": sorted(row[0] for stem in ("other", "bass")
                                    for row in analysis.stem_onsets[stem]),
             "drums": [row[0] for row in analysis.stem_onsets["drums"]]}
    distances = np.array([abs(nearest_errors(times, anchors)) for anchors in stems.values()])
    best = np.argmin(distances, axis=0)
    supported = distances <= MATCH_SECONDS + 1e-10
    counts = Counter({name: int(np.count_nonzero((best == index) & supported[index]))
                      for index, name in enumerate(stems)})
    counts["none"] = int(np.count_nonzero(~supported.any(axis=0)))
    counts["multiple"] = int(np.count_nonzero(supported.sum(axis=0) > 1))
    for index, (name, anchors) in enumerate(stems.items()):
        counts[f"{name} within 20 ms"] = int(np.count_nonzero(distances[index] <= .020 + 1e-10))
        control = nearest_errors(times + .125, anchors)
        counts[f"{name} control within 20 ms"] = int(np.count_nonzero(abs(control) <= .020 + 1e-10))
    return dict(counts)
