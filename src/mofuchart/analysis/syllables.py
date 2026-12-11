"""Find acoustic syllable attacks independently of tempo and the chart grid."""

from dataclasses import dataclass, replace

import librosa
import numpy as np
from scipy.ndimage import maximum_filter1d, minimum_filter1d, uniform_filter1d
from scipy.signal import find_peaks

from .models import Syllable, VocalWord

MIN_SPACING = .055
ALIGN_EARLY = .065
ALIGN_LATE = .035


@dataclass
class Novelty:
    step: float
    score: np.ndarray
    articulation: np.ndarray
    active: np.ndarray
    voiced: np.ndarray


def measure(samples, sample_rate, pitch, pitch_step) -> Novelty:
    hop = round(.006 * sample_rate)
    step = hop / sample_rate
    fft_size = 1024
    spectrum = abs(librosa.stft(np.pad(samples, (0, max(0, fft_size - len(samples)))),
                                n_fft=fft_size, hop_length=hop))
    bins = librosa.fft_frequencies(sr=sample_rate, n_fft=fft_size)
    band = spectrum[(bins >= 300) & (bins <= 4000)]
    envelope = uniform_filter1d(np.linalg.norm(spectrum[(bins >= 90) & (bins <= 4000)], axis=0), 3)
    scale = max(1e-6, float(np.percentile(envelope, 90)))
    local_level = maximum_filter1d(envelope, size=round(.45 / step))
    active = envelope >= np.maximum(.045 * scale, .11 * local_level)

    lag = max(1, round(.024 / step))
    frames = np.arange(len(envelope))
    # Compare a short future window with the preceding dip. The maximum
    # itself can arrive a few frames into the nucleus on a gradual vowel.
    before = np.maximum(0, frames - lag)
    after = np.minimum(len(frames) - 1, frames + lag // 2)
    trough = minimum_filter1d(envelope, size=2 * lag + 1)[before]
    rise = np.clip((envelope[after] - trough) / np.maximum(.10 * scale, envelope[after]), 0, 1)
    log_band = np.log1p(band / (.009 * scale))
    flux = np.maximum(0, log_band[:, after] - log_band[:, before]).mean(axis=0)
    flux = np.clip(flux / max(.025, float(np.percentile(flux, 91))), 0, 1)

    pitch = np.asarray(pitch, dtype=float)
    hz = pitch[np.minimum(len(pitch) - 1, np.rint(frames * step / pitch_step).astype(int))]
    voiced = np.isfinite(hz) & (hz > 0) & active
    new_voice = voiced[after] & ~voiced[before]
    pitch_change = np.zeros(len(frames))
    connected = voiced[after] & voiced[before]
    pitch_change[connected] = np.clip(
        6 * abs(np.log2(hz[after[connected]] / hz[before[connected]])), 0, 1,
    )
    articulation = (.64 * rise + .36 * flux) * active[after]
    score = (.8 * articulation + .14 * new_voice + .06 * pitch_change) * active[after]
    return Novelty(step, score, articulation, active, voiced)


def best_peaks(frames: np.ndarray, scores: np.ndarray, spacing: int) -> list[int]:
    """Pick one peak per row, maximizing total evidence with monotone spacing."""
    weights = scores[0].copy()
    parents = []
    predecessors = np.searchsorted(frames, frames - spacing, side="right") - 1
    for row in scores[1:]:
        running_best = np.maximum.accumulate(weights)
        running_index = np.maximum.accumulate(np.where(weights == running_best, np.arange(len(frames)), 0))
        previous = running_index[np.maximum(0, predecessors)]
        parents.append(previous)
        weights = row + np.where(predecessors >= 0, weights[previous], -np.inf)
    j = int(np.argmax(weights))
    if not np.isfinite(weights[j]):
        return []
    picks = [int(frames[j])]
    for previous in reversed(parents):
        j = previous[j]
        picks.append(int(frames[j]))
    return picks[::-1]


def syllables_from_words(
    novelty: Novelty, words: list[VocalWord], readings: list[list[tuple[str, bool]]],
) -> list[Syllable]:
    """Fit acoustic attacks to expected nuclei within ASR's soft word spans."""
    step, score = novelty.step, novelty.score
    peak_frames = find_peaks(np.r_[0, score, 0], distance=max(1, round(.020 / step)))[0] - 1
    spacing = round(MIN_SPACING / step)
    result = []
    spans = [max(.07, (word.end - word.start) / len(reading))
             for word, reading in zip(words, readings) if reading and word.end - word.start < 1.1]
    cadence = float(np.clip(np.median(spans), .08, .24)) if spans else .15
    for index, (word, reading) in enumerate(zip(words, readings, strict=True)):
        if not reading:
            continue
        previous = result[-1].time if result else -MIN_SPACING
        next_word = words[index + 1] if index + 1 < len(words) else None
        count = len(reading)
        span = word.end - word.start
        expected_span = min(max(count * MIN_SPACING, span), count * cadence * 1.6)
        compressed = span < .065 * count
        earliest = max(previous + MIN_SPACING, word.start - (.18 if compressed else .095))
        latest = min(max(word.end + .045, word.start + expected_span), len(score) * step)
        if next_word is not None:
            latest = min(latest, max(next_word.start + .038, word.start + count * MIN_SPACING))
        lo = max(0, int(np.ceil((earliest - 1e-8) / step)))
        hi = min(len(score), int(np.ceil(latest / step)))
        if hi - lo < 1:
            continue
        anchors = word.start + np.arange(count) * expected_span / count
        peaks = peak_frames[(peak_frames >= lo) & (peak_frames < hi)]
        if compressed:
            anchors -= .075
        if span > expected_span + .17:
            # Unreliable ASR spans can absorb an entire rest before a word.
            # Keep a strong attack near the reported start when one exists.
            nearby = peaks[abs(peaks * step - word.start) <= .10]
            strong = peaks[score[peaks] >= .58]
            if len(strong) and np.max(score[nearby], initial=0.) < .55:
                anchors += max(0., strong[0] * step - word.start)
        frames = np.unique(np.r_[peaks, np.clip(np.rint(anchors / step).astype(int), lo, hi - 1),
                                 np.arange(lo, hi, max(1, spacing // 3))])
        voiced_after = maximum_filter1d(novelty.active[lo:hi], size=max(1, round(.080 / step)))
        frames = frames[voiced_after[frames - lo]]
        if not len(frames):
            continue
        distance = abs(anchors[:, None] - frames * step)
        tolerance = .105 if compressed else max(.065, min(.13, expected_span / count * .64))
        evidence = score[frames] + .09 * np.isin(frames, peaks)
        scores = evidence - .66 * (distance / tolerance) ** 1.35
        choices = best_peaks(frames, scores, spacing)
        if not choices:
            # This word is underspecified or the span is too short. Keep
            # the supported word attack so lower tiers still have an anchor.
            choices = [int(frames[np.argmax(scores[0])])]
        for syllable, (frame, (text, stressed)) in enumerate(zip(choices, reading)):
            line_start = index == 0 or words[index - 1].line != word.line
            line_end = next_word is None or next_word.line != word.line
            edge = (syllable == 0 and line_start) or (syllable == count - 1 and line_end)
            confidence = (.2 + .8 * score[frame]) * (.55 + .45 * word.confidence)
            result.append(Syllable(round(frame * step, 4), round(float(confidence), 3),
                                   index, text, syllable == 0, stressed, edge))
    return with_sustains(result, novelty)


def acoustic_syllables(novelty: Novelty) -> list[Syllable]:
    """Require a pronounced nucleus with voicing nearby when no text is known."""
    step, score = novelty.step, novelty.score
    peaks = find_peaks(np.r_[0, score, 0], distance=round(.080 / step), height=.36, prominence=.14)[0] - 1
    result = []
    for frame in peaks:
        ahead = slice(frame, frame + round(.085 / step))
        if novelty.articulation[frame] < .42 or not novelty.voiced[ahead].any():
            continue
        time = round(float(frame * step), 4)
        phrase_start = not result or time - result[-1].time >= .46
        result.append(Syllable(time, round(float(score[frame]), 3), phrase_edge=phrase_start))
    return with_sustains(result, novelty)


def with_sustains(syllables: list[Syllable], novelty: Novelty) -> list[Syllable]:
    """Measure continuous vocal support up to the next nucleus, even on a glide."""
    result = []
    step = novelty.step
    supported = uniform_filter1d(novelty.voiced.astype(float), max(1, round(.065 / step))) >= .40
    for index, syllable in enumerate(syllables):
        start = round(syllable.time / step)
        limit = min(len(supported), start + round(1.75 / step))
        if index + 1 < len(syllables):
            limit = min(limit, round(syllables[index + 1].time / step))
        tail = start + round(.10 / step)
        gaps = np.flatnonzero(~supported[tail:limit])
        end = tail + gaps[0] if len(gaps) else limit
        duration = float((end - start) * step)
        result.append(replace(syllable, sustain=round(duration, 3) if duration >= .22 else 0.))
    return result


def syllables_from_alignment(novelty: Novelty, words: list[VocalWord], readings: list[list[tuple[str, bool]]],
                             aligned: dict, fallback: list[Syllable]) -> list[Syllable]:
    """Place syllables at force-aligned letter onsets, tightened to the vocal attack.

    CTC letter onsets come in 20 ms frames and a vowel-initial word tends to
    start a frame or two late, so each onset moves to the strongest nearby
    attack, preferring one slightly earlier. Words that did not align keep
    their ASR-based syllables.
    """
    step, score = novelty.step, novelty.score
    peaks = find_peaks(np.r_[0, score, 0], distance=max(1, round(.020 / step)))[0] - 1
    peak_times = peaks * step
    result = []
    for index, (word, reading) in enumerate(zip(words, readings, strict=True)):
        if not reading:
            continue
        if index not in aligned:
            result.extend(part for part in fallback if part.word == index)
            continue
        onsets = aligned[index].parts
        next_word = words[index + 1] if index + 1 < len(words) else None
        for syllable, (time, (text, stressed)) in enumerate(zip(onsets, reading, strict=True)):
            previous = result[-1].time if result else -1.
            limit = onsets[syllable + 1] if syllable + 1 < len(onsets) else time + .1
            near = (peak_times >= max(previous + MIN_SPACING, time - ALIGN_EARLY)) & \
                   (peak_times <= min(time + ALIGN_LATE, limit - MIN_SPACING))
            if near.any():
                candidates = peaks[near]
                offset = peak_times[near] - time
                # An onset more often runs late than early.
                cost = abs(offset) / np.where(offset < 0, ALIGN_EARLY, ALIGN_LATE)
                frame = int(candidates[np.argmax(score[candidates] - .35 * cost)])
                time = frame * step
            elif time < previous + MIN_SPACING:
                continue
            frame = min(len(score) - 1, max(0, round(time / step)))
            line_start = index == 0 or words[index - 1].line != word.line
            line_end = next_word is None or next_word.line != word.line
            edge = (syllable == 0 and line_start) or (syllable == len(reading) - 1 and line_end)
            confidence = (.35 + .65 * score[frame]) * (.55 + .45 * word.confidence)
            result.append(Syllable(round(float(time), 4), round(float(confidence), 3),
                                   index, text, syllable == 0, stressed, edge))
    result.sort(key=lambda part: part.time)
    return with_sustains(result, novelty)
