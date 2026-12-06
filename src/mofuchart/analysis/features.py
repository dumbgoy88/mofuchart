"""Extract independent attack evidence and a harmonic melody proxy."""

import librosa
import numpy as np
from scipy.ndimage import maximum_filter1d, median_filter, uniform_filter1d
from scipy.signal import find_peaks

from mofuchart.audio import SAMPLE_RATE

from .models import Onset, Section, TimingMap

HOP = 128
STEP = HOP / SAMPLE_RATE


def normalize(values: np.ndarray, percentile: int = 95) -> np.ndarray:
    # Use positive samples to avoid inflating the strength of sparse transients.
    positive = values[values > 1e-7]
    scale = np.percentile(positive, percentile) if positive.size else 1
    return np.clip(values / scale, 0, 1.5)


def flux(spectrum: np.ndarray) -> np.ndarray:
    compressed = np.log1p(spectrum * 10)
    return np.maximum(0, np.diff(compressed, prepend=compressed[:, :1], axis=1)).mean(axis=0)


def onset_evidence(dft, harmonic, percussive, samples, stems):
    power = abs(dft)
    bins = librosa.fft_frequencies(sr=SAMPLE_RATE, n_fft=2 * (power.shape[0] - 1))
    bass = normalize(flux(percussive[bins < 220]))
    vocal = normalize(flux(harmonic[(bins >= 220) & (bins < 3500)]))
    melody = normalize(flux(harmonic[bins >= 90]))
    attack = normalize(flux(percussive))
    spectral = normalize(flux(power))
    phase = np.angle(dft)
    expected = 2 * phase[:, 1:-1] - phase[:, :-2]
    complex_error = np.abs(dft[:, 2:] - power[:, 1:-1] * np.exp(1j * expected))
    complex_rise = normalize(np.r_[0, 0, np.mean(
        complex_error * (power[:, 2:] >= power[:, 1:-1]), axis=0
    )])
    hfc = normalize(np.maximum(0, np.diff((power ** 2).T @ bins, prepend=0)))
    confidence = 0.30 * spectral + 0.19 * attack + 0.20 * vocal + 0.13 * bass
    confidence += 0.10 * complex_rise + 0.08 * hfc
    pulse = 0.52 * attack + 0.23 * bass + 0.25 * spectral
    stem_attacks = {}
    if stems:
        stem_flux = {name: normalize(flux(abs(data))) for name, data in stems.items()}
        for name, scores in stem_flux.items():
            peaks = find_peaks(scores, distance=round(0.060 / STEP), prominence=0.19, height=0.27)[0]
            stem_attacks[name] = [[float(p * STEP), float(min(1, scores[p]))] for p in peaks]
        vocal = 0.82 * stem_flux["vocals"] + 0.18 * vocal
        attack = 0.75 * stem_flux["drums"] + 0.25 * attack
        bass = 0.75 * stem_flux["bass"] + 0.25 * bass
        melody = 0.70 * stem_flux["other"] + 0.30 * melody
        confidence = 0.55 * confidence + 0.45 * np.maximum.reduce([vocal, attack, bass, melody])
    # Centered spectra anticipate attacks. Fine envelope rises improve the phase at clicks.
    energy = uniform_filter1d(samples ** 2, size=round(SAMPLE_RATE * 0.002))
    rise = np.maximum(0, np.diff(np.sqrt(np.maximum(0, energy)), prepend=0))
    onsets = []
    refined = []
    for index in find_peaks(confidence, distance=round(0.046 / STEP), prominence=0.09, height=0.14)[0]:
        center = index * HOP
        low = max(0, center - round(0.017 * SAMPLE_RATE))
        high = min(len(rise), center + round(0.026 * SAMPLE_RATE))
        if high <= low:
            continue
        attack_sample = low + np.argmax(rise[low:high])
        time = float(attack_sample / SAMPLE_RATE)
        refined.append(time)
        onsets.append(Onset(
            time, float(min(1, confidence[index])),
            float(min(1, vocal[index])), float(min(1, attack[index])),
            float(min(1, melody[index])), float(min(1, bass[index])),
        ))
    return sorted(onsets, key=lambda onset: onset.time), pulse, bass, np.unique(refined), stem_attacks


def melody_features(harmonic_dft, dft, count):
    signal = librosa.istft(harmonic_dft, hop_length=HOP)
    low_rate = SAMPLE_RATE // 2
    downsampled = librosa.resample(signal, orig_sr=SAMPLE_RATE, target_sr=low_rate)
    step = 256
    if len(downsampled) < 1024:
        downsampled = np.pad(downsampled, (0, 1024 - len(downsampled)))
    pitch, _, voice_probability = librosa.pyin(
        downsampled, fmin=librosa.note_to_hz("E2"), fmax=librosa.note_to_hz("C7"),
        sr=low_rate, frame_length=1024, hop_length=step,
    )
    frame = np.minimum(np.rint(np.arange(count) * STEP * low_rate / step).astype(int), len(pitch) - 1)
    mel = pitch[frame]
    bins = librosa.fft_frequencies(sr=SAMPLE_RATE, n_fft=2*(dft.shape[0]-1))
    vocal_energy = (abs(harmonic_dft[(bins >= 220) & (bins < 3500)]) ** 2).sum(axis=0)
    total = (abs(dft) ** 2).sum(axis=0)
    share = np.sqrt(vocal_energy / np.maximum(total, 1e-8))
    register = np.where(np.isfinite(mel) & (mel > 135) & (mel < 1100), 1, 0.42)
    activity = median_filter(np.clip(share * (0.38 + 0.62 * voice_probability[frame]) * register, 0, 1), size=19)
    return [round(float(hz), 2) if np.isfinite(hz) else None for hz in mel], activity


def silence_regions(rms: np.ndarray, duration: float) -> list[list[float]]:
    threshold = max(float(np.max(rms)) * 0.013, 0.000015)
    active = maximum_filter1d(rms, size=5) >= threshold
    edges = np.flatnonzero(np.diff(np.r_[True, active, True]))
    return [[start * STEP, min(duration, end * STEP)] for start, end in zip(edges[::2], edges[1::2])
            if (end - start) * STEP >= 0.14 and start * STEP < duration]


def section_structure(
    harmonic: np.ndarray, intensity: np.ndarray, vocal: np.ndarray, timing: TimingMap, duration: float,
) -> list[Section]:
    chroma = librosa.feature.chroma_stft(S=harmonic ** 2, sr=SAMPLE_RATE, hop_length=HOP, tuning=0)
    first_bar = next((i for i, time in enumerate(timing.downbeats) if time >= 0), 0)
    bars = [0.0, *(time for time in timing.downbeats[first_bar + 2::2] if 0 < time < duration - 1.0), duration]
    vectors, levels, voices = [], [], []
    for start, end in zip(bars, bars[1:]):
        a, b = round(start / STEP), min(len(intensity), max(round(start / STEP) + 1, round(end / STEP)))
        levels.append(float(np.mean(intensity[a:b])))
        voices.append(float(np.mean(vocal[a:b])))
        frames = chroma[:, a:b]
        parts = [np.mean(part, axis=1) for part in np.array_split(frames, min(4, frames.shape[1]), axis=1)]
        parts += [parts[-1]] * (4 - len(parts))
        vector = np.concatenate(parts)
        vector = np.maximum(0, vector - np.mean(vector) * 0.65)
        vectors.append(vector / max(1e-8, np.linalg.norm(vector)))
    matrix = np.asarray(vectors)
    similarity = matrix @ matrix.T
    clusters = []
    for i, row in enumerate(similarity):
        matches = [
            (row[j], clusters[j]) for j in range(i - 1)
            if row[j] > 0.89 and abs(levels[j] - levels[i]) < 0.25
            and (i == 0 or j == 0 or similarity[i-1, j-1] > 0.76)
        ]
        clusters.append(max(matches)[1] if matches else i)

    novelty = np.r_[1, 1 - np.diag(similarity, k=1)]
    choir_level = float(np.quantile(levels, 0.63))
    quiet_level = min(0.35, float(np.quantile(levels, 0.25)))
    sparse_vocal = min(0.23, float(np.quantile(voices, 0.25)))
    sections = []
    for i, cluster in enumerate(clusters):
        if clusters.count(cluster) > 1 and np.mean([levels[j] for j, c in enumerate(clusters) if c == cluster]) >= choir_level:
            label = "chorus"
        elif len(clusters) > 2 and i == 0:
            label = "intro"
        elif len(clusters) > 2 and i == len(clusters) - 1:
            label = "outro"
        elif levels[i] < quiet_level or (voices[i] < sparse_vocal and novelty[i] > 0.15):
            label = "break"
        else:
            label = "verse"
        if sections and sections[-1].label == label and sections[-1].cluster == cluster and novelty[i] < 0.12:
            sections[-1].end = bars[i + 1]
        else:
            sections.append(Section(bars[i], bars[i + 1], label, cluster, levels[i]))
    return sections
