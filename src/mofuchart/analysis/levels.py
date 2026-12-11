"""Independently versioned 50 ms waveform RMS measurements."""

import numpy as np

from mofuchart.audio import SAMPLE_RATE

LEVEL_VERSION = "v1"
LEVEL_SAMPLES = SAMPLE_RATE // 20
LEVEL_STEP = LEVEL_SAMPLES / SAMPLE_RATE


def stem_levels(waveforms):
    levels = {}
    for name, wave in waveforms.items():
        padded = np.pad(wave, (0, -len(wave) % LEVEL_SAMPLES))
        blocks = padded.reshape(-1, LEVEL_SAMPLES)
        levels[name] = np.sqrt(np.mean(blocks ** 2, axis=1)).round(6).tolist()
    return levels


def analyze_with_levels(path, **options):
    from . import analyze, cache_directory, read_json, write_json
    from .separation import separate

    levels = {}

    def collect(waveforms):
        levels.update(stem_levels(waveforms))

    analysis = analyze(path, observe_stems=collect, **options)
    if analysis.stem_onsets:
        cache = cache_directory() / f"{LEVEL_VERSION}-stem-levels-{analysis.audio_hash}.json"
        if not levels:
            levels = read_json(cache)
            if levels is not None:
                return analysis, levels
            levels = stem_levels(separate(path, round(analysis.duration * SAMPLE_RATE)))
        write_json(cache, levels)
    return analysis, levels
