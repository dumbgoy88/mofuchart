"""Estimate pulse, bar phase and piecewise tempo from percussive evidence."""

from dataclasses import dataclass, replace

import numpy as np
from scipy.ndimage import gaussian_filter1d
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


@dataclass(frozen=True)
class PulseFit:
    bpm: float
    phase: float
    support: float

    @property
    def beat(self) -> float:
        return 60 / self.bpm


ONSET_WEIGHTS = {"drums": 1., "bass": .6, "other": .5, "vocals": .3}
COMB_WIDTH = .012
PHASE_BINS = 256


def comb_errors(times, period, phase):
    phase_distance = (times - phase) / period
    return (phase_distance - np.rint(phase_distance)) * period


def comb_hits(times, period, phase):
    return np.exp(-.5 * (comb_errors(times, period, phase) / COMB_WIDTH) ** 2)


def fit_eighth_phases(times, weights, bpms):
    """Fold into phase histograms and convolve all offsets at once."""
    phases = []
    harmonics = np.arange(PHASE_BINS // 2 + 1)
    # Bound temporary arrays independently of the number of tempo candidates.
    for rates in np.array_split(bpms, max(1, (len(bpms) + 31) // 32)):
        cycles = rates[:, None] * times / 30
        positions = (cycles % 1) * PHASE_BINS
        bins = positions.astype(int)
        fraction = positions - bins
        rows = np.arange(len(rates))[:, None] * PHASE_BINS
        left = np.bincount((rows + bins).ravel(), (weights * (1 - fraction)).ravel(),
                           minlength=len(rates) * PHASE_BINS)
        right = np.bincount((rows + (bins + 1) % PHASE_BINS).ravel(), (weights * fraction).ravel(),
                            minlength=len(rates) * PHASE_BINS)
        histogram = (left + right).reshape(-1, PHASE_BINS)
        kernel = np.exp(-.5 * (2 * np.pi * COMB_WIDTH * rates[:, None] / 30 * harmonics) ** 2)
        density = np.fft.irfft(np.fft.rfft(histogram) * kernel)
        phases.extend(np.argmax(density, axis=1) * (30 / PHASE_BINS) / rates)
    return np.asarray(phases)


def candidate_bpms(base):
    candidates = set()
    for ratio in (1, 2, .5, 1.5, 2 / 3, 4 / 3, .75, 3, 1 / 3):
        rate = base * ratio
        while rate < 75:
            rate *= 2
        while rate > 230:
            rate /= 2
        for octave in (.5, 1, 2):
            if 75 <= rate * octave <= 230:
                candidates.add(round(rate * octave, 2))
    return sorted(candidates)


def tracked_bpm(pulse, step):
    lags, strength = periodicity(pulse, step)
    bpms = 60 / (lags * step)
    prior = np.exp(-.5 * (np.log2(bpms / 125) / .8) ** 2)
    return float(bpms[np.argmax(strength * prior)])


def refine_eighths(times, weights, bpm, phase):
    """Refine beyond the tempo search step and snap only within a drift budget."""
    period = 30 / bpm
    numbers = np.rint((times - phase) / period)
    for _ in range(3):
        errors = times - (phase + numbers * period)
        support = weights * np.exp(-.5 * (errors / COMB_WIDTH) ** 2)
        center = np.average(numbers, weights=support)
        shifted = numbers - center
        variance = support @ shifted**2
        if variance <= 0:
            break
        correction = (support * errors) @ shifted / variance
        period += correction
        phase += np.average(errors, weights=support) - correction * center

    bpm = 30 / period
    rounded = round(bpm * 2) / 2
    drift = abs(30 / rounded - period) * np.ptp(numbers)
    if drift <= .010:
        phase += (period - 30 / rounded) * np.average(numbers, weights=support)
        bpm = rounded
    bpm = round(float(bpm), 3)
    return bpm, phase % (30 / bpm)


def fit_pulse(times, weights, base, stems, extra_base=None):
    candidates = set(candidate_bpms(base))
    if extra_base is not None:
        candidates.update(candidate_bpms(extra_base))
    rates = (np.array(sorted(candidates))[:, None] * np.linspace(.985, 1.015, 31)).ravel()
    phases = fit_eighth_phases(times, weights, rates)
    beats = 60 / rates[:, None]
    eighth = comb_hits(times, beats / 2, phases[:, None]) @ weights / weights.sum()
    # An eighth-grid fit has two equivalent beat phases. Score both.
    phases_on_beat = (phases[:, None] + beats * np.array([0, .5]))[:, :, None]
    quarters = comb_hits(times, beats[:, None, :], phases_on_beat) @ weights / weights.sum()
    triplets = comb_hits(times, beats[:, None, :] / 3, phases_on_beat) @ weights / weights.sum()
    scores = eighth[:, None] + .5 * quarters - .25 * np.maximum(0, triplets - eighth[:, None])
    # Resolve close octave ties using the established pulse, with a soft
    # penalty at the extremes of the playable beat range.
    scores = scores.max(axis=1) - .12 * np.maximum.reduce([
        np.log2(100 / rates), np.log2(rates / 200), np.zeros_like(rates),
    ]) - .035 * abs(np.log2(rates / base))
    best = rates[np.argmax(scores)]

    fine = best * np.linspace(.997, 1.003, 121)
    fine_phases = fit_eighth_phases(times, weights, fine)
    fine_scores = comb_hits(times, 30 / fine[:, None], fine_phases[:, None]) @ weights
    index = int(np.argmax(fine_scores))
    bpm, phase = refine_eighths(times, weights, fine[index], fine_phases[index])
    beat = 60 / bpm
    options = phase + np.arange(24) * beat / 24
    scores = comb_hits(times, beat / 2, options[:, None]) @ weights / weights.sum()
    for name, scale in (("drums", 1.), ("bass", .5)):
        attacks, strengths = stems[name]
        if strengths.sum() > 0:
            scores += scale * (comb_hits(attacks, beat, options[:, None]) @ strengths / strengths.sum())
    if not any(stems[name][1].size for name in ("drums", "bass")):
        scores += .5 * (comb_hits(times, beat, options[:, None]) @ weights / weights.sum())
    phase = float(options[np.argmax(scores)] % beat)
    support = float(comb_hits(times, beat / 2, phase) @ weights / weights.sum())
    return PulseFit(bpm, phase, support)


def timing_evidence(transients, weights, stem_onsets):
    stems = {}
    times, strengths = [], []
    for name, scale in ONSET_WEIGHTS.items():
        attacks = np.asarray(stem_onsets.get(name, ())).reshape(-1, 2)
        stems[name] = attacks.T
        times.extend(attacks[:, 0])
        strengths.extend(scale * attacks[:, 1])
    if not any(strengths):
        return transients, weights, stems
    order = np.argsort(times)
    return np.asarray(times)[order], np.asarray(strengths)[order], stems


def tempo_regions(pulse, step, times, weights, stems, duration, base, stem_base=None):
    def window_fit(start, end, baseline=None):
        index = slice(*np.searchsorted(times, [start, end]))
        local_stems = {name: (t[(t >= start) & (t < end)], w[(t >= start) & (t < end)])
                       for name, (t, w) in stems.items()}
        local_base = tracked_bpm(pulse[round(start / step):round(end / step)], step)
        return fit_pulse(times[index] - start, weights[index], local_base, {
            name: (t - start, w) for name, (t, w) in local_stems.items()
        }, extra_base=baseline)

    def absolute_fit(start, end, baseline=None):
        fit = window_fit(start, end, baseline)
        return replace(fit, phase=(fit.phase + start) % fit.beat)

    def split(start, end, fit):
        length = end - start
        if length < 20:
            return [(start, fit)]
        t0, t1 = np.searchsorted(times, [start, end])
        t, w = times[t0:t1], weights[t0:t1]
        width = min(20., length / 2)
        windows = [(a, a + width) for a in np.linspace(start, end - width,
                   max(3, int(np.ceil(2 * (length - width) / width)) + 1))]
        current = comb_hits(t, fit.beat / 2, fit.phase)
        window_indexes = [np.searchsorted(t, [a, b]) for a, b in windows]
        support = np.array([current[i:j] @ w[i:j] / w[i:j].sum() if w[i:j].sum() else np.nan
                            for i, j in window_indexes])
        if np.all(np.isnan(support)):
            return [(start, fit)]
        # Refit windows that have either weak absolute support or a substantial
        # deficit relative to the coherent portion of the track.
        threshold = max(2.5 * COMB_WIDTH / (fit.beat / 2) + .14,
                        np.nanpercentile(support, 75) - .13)
        minimum_length = min(10., length / 3)
        midpoints = (t[:-1] + t[1:]) / 2
        valid = (midpoints >= start + minimum_length) & (midpoints <= end - minimum_length)
        if not np.any(valid):
            return [(start, fit)]
        trials = []
        for (a, b), (i, j), score in zip(windows, window_indexes, support):
            if j - i < 12 or w[i:j].sum() <= 0 or score >= threshold:
                continue
            alt = absolute_fit(a, b, fit.bpm)
            # Treat a local half/double reading as the same pulse.
            if same_rate(alt, fit) or alt.support < score + .13:
                continue
            improvement = np.cumsum(w * (comb_hits(t, alt.beat / 2, alt.phase) - current))
            for gains in (improvement, improvement[-1] - improvement):
                cut = int(np.argmax(np.where(valid, gains[:-1], -np.inf)))
                if gains[cut] > .035 * w.sum():
                    trials.append((float(gains[cut]), float(midpoints[cut]), alt.bpm))
        for _, boundary, alternative in sorted(trials, reverse=True)[:3]:
            left = absolute_fit(start, boundary, alternative)
            right = absolute_fit(boundary, end, alternative)
            if same_rate(left, right):
                continue
            before = t < boundary
            fitted = np.where(before, comb_hits(t, left.beat / 2, left.phase),
                              comb_hits(t, right.beat / 2, right.phase))
            if (fitted - current) @ w < .065 * w.sum():
                continue
            # Refine the transition using the two fitted grids and cut in
            # the gap between the last old attack and the first new attack.
            advantage = comb_hits(t, left.beat / 2, left.phase) - comb_hits(t, right.beat / 2, right.phase)
            nearby = valid & (abs(midpoints - boundary) <= 3.)
            proposed = np.argmax(np.where(nearby, np.cumsum(w * advantage)[:-1], -np.inf))
            return split(start, midpoints[proposed], left) + split(midpoints[proposed], end, right)
        return [(start, fit)]

    return split(0., duration, fit_pulse(times, weights, base, stems, stem_base))


def same_rate(left, right):
    ratio = left.bpm / right.bpm
    return any(abs(ratio / factor - 1) < .015 for factor in (.5, 1., 2.))


def build_timing(regions, accents, step, duration):
    beats = []
    segments = []
    ends = [start for start, _ in regions[1:]] + [duration]
    for (start, fit), end in zip(regions, ends, strict=True):
        first = fit.phase + np.ceil((start - fit.phase) / fit.beat) * fit.beat
        if not segments:
            first -= fit.beat
        # Avoid adding an almost coincident beat across a tempo boundary.
        elif first - beats[-1][-1] < .45 * min(fit.beat, 60 / segments[-1].bpm):
            beats[-1] = beats[-1][:-1]
        segments.append(TempoSegment(float(first), fit.bpm))
        stop = end if end < duration else end + fit.beat
        beats.append(np.arange(first, stop, fit.beat))
    beats = np.concatenate(beats)
    meter, phase = bar_phase(accents, beats, step)
    downbeats = beats[phase::meter]
    if downbeats[0] > 0:
        downbeats = np.r_[downbeats[0] - meter * regions[0][1].beat, downbeats]
    segments[0].start = float(downbeats[0])
    dominant = int(np.argmax(np.asarray(ends) - [start for start, _ in regions]))
    return TimingMap(segments[dominant].bpm, beats.tolist(), downbeats.tolist(), segments,
                     meter, regions[dominant][1].support)


def estimate_timing(
    pulse: np.ndarray, accents: np.ndarray, transients: np.ndarray, step: float, duration: float,
    weights: np.ndarray, *, stem_onsets: dict[str, list[list[float]]] | None = None,
) -> TimingMap:
    times, weights, stems = timing_evidence(transients, weights, stem_onsets or {})
    if not len(times) or not np.any(weights) or duration < 2:
        beats = np.arange(0, duration + .5, .5)
        return TimingMap(120, beats.tolist(), beats[::4].tolist(), [TempoSegment(0, 120)], 4, 0)

    base = tracked_bpm(pulse, step)
    if any(stems[name][1].size for name in ONSET_WEIGHTS):
        stem_pulse = np.bincount(np.rint(times / step).astype(int), weights, minlength=len(pulse))
        stem_base = tracked_bpm(gaussian_filter1d(stem_pulse, COMB_WIDTH / step), step)
    else:
        stem_base = None
    regions = tempo_regions(pulse, step, times, weights, stems, duration, base, stem_base)
    return build_timing(regions, accents, step, duration)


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
