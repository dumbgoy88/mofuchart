"""Find section boundaries and recurrences on the audio's bar grid."""

from collections import Counter

import librosa
import numpy as np

from mofuchart.audio import SAMPLE_RATE

from .models import Section, TimingMap


def section_structure(harmonic, intensity, vocal, timing: TimingMap, duration, hop) -> list[Section]:
    step = hop / SAMPLE_RATE
    bars = np.array([0., *(time for time in timing.downbeats if .3 < time < duration - .6), duration])
    chroma = librosa.feature.chroma_stft(S=harmonic ** 2, sr=SAMPLE_RATE, hop_length=hop, tuning=0)
    frequencies = librosa.fft_frequencies(sr=SAMPLE_RATE, n_fft=2 * (len(harmonic) - 1))
    edges = np.searchsorted(frequencies, [120, 250, 500, 1000, 2000, 4000, 8000])
    bands = np.array([np.mean(band ** 2, axis=0) for band in np.split(harmonic, edges)])
    vectors, colors, levels, voices = [], [], [], []
    for start, end in zip(bars, bars[1:]):
        a = min(len(intensity) - 1, round(start / step))
        b = max(a + 1, min(len(intensity), round(end / step)))
        levels.append(np.mean(intensity[a:b]))
        voices.append(np.mean(vocal[a:b] >= .16))
        color = np.log(np.maximum(1e-8, bands[:, a:b].mean(axis=1)))
        colors.append(color - color.mean())
        frames = chroma[:, a:b]
        vector = np.concatenate([part.mean(axis=1) for part in np.array_split(frames, min(4, b - a), axis=1)])
        vector = np.resize(vector, 48)
        vector = np.maximum(0, vector - vector.mean() * .8)
        vectors.append(vector / max(1e-8, np.linalg.norm(vector)))

    matrix = np.asarray(vectors)
    levels, voices = np.array(levels), np.array(voices)
    colors = np.asarray(colors)
    color_distance = np.linalg.norm(colors[:, None] - colors[None, :], axis=2) / np.sqrt(colors.shape[1])
    harmonic_similarity = np.clip(matrix @ matrix.T, 0, 1)
    similarity = (
        .78 * harmonic_similarity
        + .22 * np.exp(-.5 * (color_distance / 1.1) ** 2)
        - .24 * abs(voices[:, None] - voices[None, :])
    )
    count = len(levels)
    if count == 1:
        return [Section(0., duration, "verse", 0, float(levels[0]))]
    # Reward both a timbral/vocal change and sustained recurrence. One matching bar
    # is common in looping pop accompaniment and cannot define a section by itself.
    novelty = np.zeros(count + 1)
    recurring = np.zeros(count)
    for i in range(1, count):
        left, right = slice(max(0, i - 3), i), slice(i, min(count, i + 3))
        novelty[i] = (
            .55 * abs(voices[left].mean() - voices[right].mean())
            + .45 * abs(levels[left].mean() - levels[right].mean())
            + .20 * np.linalg.norm(matrix[left].mean(axis=0) - matrix[right].mean(axis=0))
        )
    for lag in range(8, count - 3):
        diagonal = np.diag(harmonic_similarity, k=lag)
        windows = np.lib.stride_tricks.sliding_window_view(diagonal, 6).mean(axis=1) if len(diagonal) >= 6 else []
        for i, value in enumerate(windows):
            if value >= .69:
                recurring[i:i + 6] = np.maximum(recurring[i:i + 6], value)
                recurring[i + lag:i + lag + 6] = np.maximum(recurring[i + lag:i + lag + 6], value)
    novelty[1:count] += .36 * abs(np.diff(recurring))
    minimum = min(6, count)
    scores = np.full(count + 1, -np.inf)
    scores[0] = 0
    previous = [0] * (count + 1)
    for end in range(minimum, count + 1):
        for start in range(max(0, end - 16), end - minimum + 1):
            length = end - start
            cost = scores[start] + novelty[start] - .21 - .010 * min(abs(length - 8), abs(length - 12), abs(length - 16))
            if cost > scores[end]:
                scores[end], previous[end] = cost, start
    ranges = []
    end = count
    while end:
        start = previous[end]
        ranges.append((start, end))
        end = start
    ranges.reverse()

    clusters = []
    members = {}
    for i, (start, end) in enumerate(ranges):
        matches = []
        for cluster, occurrences in members.items():
            scores = []
            for a, b in occurrences:
                length = min(b - a, end - start)
                if length < 6 or abs((b - a) - (end - start)) > 4:
                    break
                score = similarity[a + np.arange(length), start + np.arange(length)].mean()
                if score < .69:
                    break
                scores.append(score)
            if len(scores) == len(occurrences):
                matches.append((np.mean(scores), cluster))
        cluster = max(matches)[1] if matches else i
        clusters.append(cluster)
        members.setdefault(cluster, []).append((start, end))
    frequency = Counter(clusters)
    energy = np.array([levels[a:b].mean() for a, b in ranges])
    choir = {c for c, n in frequency.items() if n > 1 and np.mean(energy[np.array(clusters) == c]) >= np.median(energy)}
    if not choir and len(ranges) > 2:
        choir = {clusters[int(np.argmax(np.where(np.arange(len(ranges)) == 0, -1, energy)))]}
    sections = []
    for i, ((a, b), cluster) in enumerate(zip(ranges, clusters)):
        if i == 0 and len(ranges) > 1:
            label = "intro"
        elif i == len(ranges) - 1 and cluster not in choir and len(ranges) > 1:
            label = "outro"
        elif cluster in choir:
            label = "chorus"
        elif voices[a:b].mean() < .21:
            label = "interlude"
        elif i + 1 < len(ranges) and clusters[i + 1] in choir:
            label = "pre-chorus"
        elif any(s.label == "chorus" for s in sections) and frequency[cluster] == 1:
            label = "bridge"
        else:
            label = "verse"
        sections.append(Section(float(bars[a]), float(bars[b]), label, cluster, float(energy[i])))
    return sections
