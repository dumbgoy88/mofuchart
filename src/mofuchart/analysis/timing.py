"""Estimate pulse, bar phase and piecewise tempo from percussive evidence."""

from dataclasses import replace

import librosa
import numpy as np
from scipy.ndimage import median_filter
from scipy.signal import correlate, find_peaks

from .models import Analysis, TempoSegment, TimingMap


def periodicity(pulse: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    pulse = pulse - np.median(pulse)
    size = len(pulse)
    if size < 3 or not np.any(pulse):
        return np.array([60 / 120 / step]), np.zeros(1)
    low, high = round(60 / 220 / step), min(size - 2, round(60 / 55 / step))
    ac = correlate(pulse, pulse, method="fft")[size - 1:]
    candidates = find_peaks(ac)[0]
    lags = candidates[(candidates >= low) & (candidates <= high)]
    if not len(lags):
        return np.array([60 / 120 / step]), np.zeros(1)
    correction = 0.5 * (ac[lags - 1] - ac[lags + 1]) / (
        ac[lags - 1] - 2 * ac[lags] + ac[lags + 1] - 1e-12
    )
    return lags + correction, ac[lags] / max(ac[0], 1e-12)


def bar_phase(accents: np.ndarray, beats: np.ndarray, step: float) -> tuple[int, int]:
    if len(beats) < 12:
        return 4, 0
    weighted = np.maximum.reduce([
        accents[np.clip(np.rint(beats / step).astype(int) + shift, 0, len(accents) - 1)]
        for shift in range(-2, 3)
    ])
    candidates = []
    for meter in (4, 3):
        levels = np.asarray([np.mean(weighted[i::meter]) for i in range(meter)])
        phase = int(np.argmax(levels))
        contrast = (levels[phase] - np.mean(levels)) / (np.std(weighted) + 1e-6)
        candidates.append((contrast - (0.16 if meter == 3 else 0), meter, phase))
    _, meter, phase = max(candidates, key=lambda candidate: candidate[0])
    return meter, phase


def steady_pulse(
    transients: np.ndarray, weights: np.ndarray, bpm: float, duration: float,
) -> tuple[float, float] | None:
    """Lock to one exact tempo only if the phase persists across the recording."""
    if len(transients) < 12 or not np.any(weights):
        return None
    phases = np.arange(-0.02 * bpm, 0.02 * bpm + 0.0125, 0.025) + bpm
    wave = np.exp((2j * np.pi / 60) * phases[:, None] * transients)
    totals = wave @ weights
    best = int(np.argmax(abs(totals)))
    reference = np.angle(totals[best])
    if abs(totals[best]) / sum(weights) < 0.065:
        return None
    bins = np.minimum(7, (transients * 8 / duration).astype(int))
    angles = np.array([np.angle(wave[best, bins == i] @ weights[bins == i]) for i in range(8)])
    if np.count_nonzero(np.cos(angles - reference) >= 0.85) < 7:
        return None
    locked = float(phases[best])
    period = 60 / locked
    # When syncopation competes with the main pulse, anchor to an actual attack
    # rather than the circular mean between the two rhythms.
    center = reference * period / (2 * np.pi)
    options = center + np.linspace(-0.26, 0.26, 105) * period
    error = (transients[None, :] - options[:, None] + period / 2) % period - period / 2
    support = np.exp(-0.5 * (error / 0.023) ** 2) @ (weights * (weights + 0.15))
    anchor = float(options[np.argmax(support)])
    indexes = np.rint((transients - anchor) / period)
    matched = abs(transients - anchor - indexes * period) < 0.026
    if np.count_nonzero(matched) >= 8 and np.ptp(transients[matched]) > duration * 0.75:
        observed, beat_numbers, support = transients[matched], indexes[matched], weights[matched]
        period, anchor = np.polyfit(beat_numbers, observed, 1, w=support)
        locked = float(60 / period)
        clean_bpm = round(locked * 2) / 2
        clean_period = 60 / clean_bpm
        offsets = observed - beat_numbers * clean_period
        clean_anchor = float(np.average(offsets, weights=support ** 2))
        fit_error = np.sqrt(np.average((observed - anchor - beat_numbers * period) ** 2, weights=support ** 2))
        clean_error = np.sqrt(np.average((offsets - clean_anchor) ** 2, weights=support ** 2))
        drift = abs(clean_period - period) * np.ptp(beat_numbers)
        if drift <= .010 and clean_error <= fit_error + .001:
            locked, anchor = clean_bpm, clean_anchor
    return locked, anchor


def estimate_timing(
    pulse: np.ndarray, accents: np.ndarray, transients: np.ndarray, step: float, duration: float,
    weights: np.ndarray,
) -> TimingMap:
    lags, strength = periodicity(pulse, step)
    bpms = 60 / (lags * step)
    prior = np.exp(-0.5 * (np.log2(bpms / 125) / 0.8) ** 2)
    global_bpm = float(bpms[np.argmax(strength * prior)])
    if not len(transients) or duration < 2:
        beats = np.arange(0, duration + 0.5, 0.5)
        return TimingMap(120, beats.tolist(), beats[::4].tolist(), [TempoSegment(0, 120)], 4, 0)

    # Autocorrelation can favor cross-rhythms (e.g. a three-eighth-note
    # repeat). Check the next strong pulse candidates for phase coherence
    # before interpreting a failed lock as changes of tempo.
    ranked = np.argsort(strength * prior)[::-1]
    lock = None
    for index in ranked[:5]:
        if index != ranked[0] and strength[index] < .65 * strength[ranked[0]]:
            continue
        lock = steady_pulse(transients, weights, float(bpms[index]), duration)
        if lock:
            break
    if lock:
        bpm, anchor = lock
        period = 60 / bpm
        first = anchor + np.floor(-anchor / period) * period
        beats = np.arange(first, duration + period, period)
        meter, phase = bar_phase(accents, beats, step)
        downbeats = beats[phase::meter]
        downbeats = np.r_[downbeats[0] - meter * period, downbeats] if downbeats[0] > 0 else downbeats
        residual = abs((transients - anchor + period / 2) % period - period / 2)
        confidence = float(np.average(residual < 0.04, weights=weights))
        return TimingMap(
            round(bpm, 3), beats.tolist(), downbeats.tolist(),
            [TempoSegment(float(downbeats[0]), round(bpm, 3))], meter, confidence,
        )

    window = round(10 / step)
    stride = round(2 / step)
    centers = np.unique(np.r_[0, np.arange(stride, len(pulse), stride), len(pulse) - 1])
    local_bpms = []
    for center in centers:
        values = pulse[max(0, center - window // 2):center + window // 2]
        local_lags, local_strength = periodicity(values, step)
        options = 60 / (local_lags * step)
        continuity = np.exp(-0.5 * (np.log2(options / global_bpm) / 0.42) ** 2)
        local_bpms.append(options[np.argmax(local_strength * continuity)] if (
            np.max(local_strength) >= 0.13
        ) else global_bpm)
    continuous_bpm = np.interp(
        np.arange(len(pulse)), centers, median_filter(local_bpms, size=3, mode="nearest")
    )
    _, frames = librosa.beat.beat_track(
        onset_envelope=pulse, sr=round(128 / step), hop_length=128,
        bpm=continuous_bpm, tightness=90, trim=False,
    )
    rough = frames * step
    if len(rough) < 3:
        rough = np.arange(transients[0], duration, 60 / global_bpm)

    # Match beat-tracker positions to refined attacks, then reject isolated tempo excursions.
    nearest = np.searchsorted(transients, rough).clip(0, len(transients) - 1)
    previous = np.maximum(0, nearest - 1)
    nearest = np.where(
        abs(transients[previous] - rough) < abs(transients[nearest] - rough), previous, nearest
    )
    close = abs(transients[nearest] - rough) <= 0.055
    observed = np.where(close, transients[nearest], rough)
    if len(observed) < 3:
        observed = np.arange(0, duration + 60 / global_bpm, 60 / global_bpm)
        close = np.zeros(len(observed), dtype=bool)

    intervals = np.diff(observed)
    smooth = median_filter(intervals, size=5, mode="nearest")
    cuts = [0]
    for i in range(4, len(intervals) - 3):
        if i - cuts[-1] < 8:
            continue
        before, after = np.median(intervals[i-4:i]), np.median(intervals[i:i+4])
        baseline = np.median(smooth[cuts[-1]:i])
        if min(before, after) > 0 and abs(np.log(after / before)) > 0.065 and (
            abs(np.log(after / max(baseline, 0.01))) > 0.075
        ):
            if np.std(intervals[i:i+4]) < 0.12 * after:
                cuts.append(i)
    cuts.append(len(observed))
    segments = []
    fitted = []
    for start, end in zip(cuts, cuts[1:]):
        indexes = np.arange(start, end)
        window_beats = observed[start:end]
        spacing = np.median(np.diff(window_beats)) if len(window_beats) > 1 else 60 / global_bpm
        if spacing <= 0 or not 45 <= 60 / spacing <= 250:
            spacing = 60 / global_bpm
        intercept = np.median(window_beats - indexes * spacing)
        fit = abs(window_beats - (intercept + indexes * spacing)) < 0.065
        has_fit = np.count_nonzero(fit) >= max(3, len(indexes) * 0.6)
        if has_fit:
            spacing, intercept = np.polyfit(indexes[fit], window_beats[fit], 1)
            observed[start:end] = intercept + indexes * spacing
        bpm = round(float(60 / spacing), 3)
        segments.append(TempoSegment(float(observed[start]), bpm))
        fitted.append(has_fit)

    # The DP tracker can anticipate a transition. Keep beats from the old
    # lattice until the last nearby transient that clearly belongs to it.
    for i in range(1, len(segments)):
        old, new = segments[i - 1:i + 1]
        if not fitted[i - 1] or not fitted[i] or abs(new.bpm / old.bpm - 1) < 0.065:
            continue
        old_period, new_period = 60 / old.bpm, 60 / new.bpm
        nearby = transients[abs(transients - new.start) < 1.65]
        old_error = abs((nearby - old.start + old_period / 2) % old_period - old_period / 2)
        new_error = abs((nearby - new.start + new_period / 2) % new_period - new_period / 2)
        last_old = nearby[(old_error < 0.018) & (new_error > 0.065)]
        first_new = nearby[(new_error < 0.018) & (old_error > 0.065)]
        if not len(last_old) or not len(first_new) or last_old[-1] >= first_new[0]:
            continue
        lower = max(old.start, min(new.start, last_old[-1]) - old_period)
        upper = min(observed[-1], first_new[0] + new_period)
        boundary = new.start + np.ceil((last_old[-1] + old_period * 0.55 - new.start) / new_period) * new_period
        past = old.start + np.ceil((lower - old.start) / old_period) * old_period
        observed = np.r_[
            observed[observed < lower - 1e-5],
            np.arange(past, boundary - old_period * 0.40, old_period),
            np.arange(boundary, upper - 1e-5, new_period),
            observed[observed >= upper - 1e-5],
        ]
        new.start = float(boundary)

    first_period = 60 / segments[0].bpm
    last_period = 60 / segments[-1].bpm
    leading = np.arange(observed[0] - first_period, -first_period, -first_period)[::-1]
    trailing = np.arange(observed[-1] + last_period, duration + last_period, last_period)
    beats = np.unique(np.r_[leading, observed, trailing])
    meter, phase = bar_phase(accents, beats, step)
    downbeats = beats[phase::meter]
    if len(downbeats):
        first = downbeats[0]
        while first - meter * first_period > -meter * first_period:
            first -= meter * first_period
        segments[0].start = float(first)
    dominant = segments[int(np.argmax(np.diff(cuts)))].bpm
    return TimingMap(dominant, beats.tolist(), downbeats.tolist(), segments, meter, float(np.mean(close)))


def override_timing(analysis: Analysis, bpm: float | None, offset_ms: float | None) -> Analysis:
    if bpm is None and offset_ms is None:
        return analysis
    timing = analysis.timing
    if bpm is not None and not 20 <= bpm <= 400:
        raise ValueError("BPM must be between 20 and 400")
    phase = timing.segments[0].start if offset_ms is None else offset_ms / 1000
    if not np.isfinite(phase) or phase >= analysis.duration:
        raise ValueError("Offset must be finite and precede the end of the audio")
    if bpm is None:
        delta = phase - timing.segments[0].start
        beats = np.asarray(timing.beats) + delta
        downbeats = np.asarray(timing.downbeats) + delta
        segments = [TempoSegment(part.start + delta, part.bpm) for part in timing.segments]
    else:
        period = 60 / bpm
        first_bar = int(np.floor(-phase / (period * timing.meter)))
        end_beat = int(np.ceil((analysis.duration - phase) / period))
        indexes = np.arange(first_bar * timing.meter, end_beat + 1)
        beats = phase + indexes * period
        downbeats = beats[indexes % timing.meter == 0]
        segments = [TempoSegment(phase, bpm)]
    if bpm is None:
        period = 60 / segments[0].bpm
        last_period = 60 / segments[-1].bpm
        beats = np.r_[
            np.arange(beats[0] - period, -period, -period)[::-1], beats,
            np.arange(beats[-1] + last_period, analysis.duration + last_period, last_period),
        ]
        bar = period * timing.meter
        downbeats = np.r_[np.arange(downbeats[0] - bar, -bar, -bar)[::-1], downbeats]
    return replace(analysis, timing=TimingMap(
        bpm or timing.bpm, beats.tolist(), downbeats.tolist(), segments, timing.meter, 1.0,
    ))
