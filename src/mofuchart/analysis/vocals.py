"""Measure vocal presence and reject attacks likely to be separation bleed."""

from dataclasses import replace

import librosa
import numpy as np
from scipy.ndimage import maximum_filter1d, uniform_filter1d

from .features import HOP, STEP, flux
from .models import Analysis


def vocal_presence(rms: np.ndarray) -> np.ndarray:
    """Gate smoothed RMS relative to the vocal stem's own robust level."""
    envelope = uniform_filter1d(rms, size=round(.075 / STEP))
    reference = max(1e-6, float(np.percentile(envelope, 90)))
    above = envelope >= .12 * reference
    below = envelope < .075 * reference
    frames = np.arange(len(rms))
    return (np.maximum.accumulate(np.where(above, frames, -1))
            > np.maximum.accumulate(np.where(below, frames, -1)))


def clean_vocal_attacks(onsets, rms, presence, pitched, vocal_flux, drum_flux):
    """Keep syllables with local energy, and reject unpitched drum leakage."""
    attack_level = maximum_filter1d(rms, size=2 * round(.055 / STEP) + 1)
    local_level = maximum_filter1d(attack_level, size=2 * round(.50 / STEP) + 1)
    drum_peak = maximum_filter1d(drum_flux, size=2 * round(.023 / STEP) + 1)
    result = []
    for time, strength in onsets:
        frame = round(time / STEP)
        after = slice(frame, frame + round(.10 / STEP))
        if not presence[after].any() or attack_level[frame] < .12 * local_level[frame]:
            continue
        if not pitched[after].any() and drum_peak[frame] > 3 * vocal_flux[frame]:
            continue
        result.append([time, strength])
    return result


def vocal_stem_features(waveform, spectra, pitch, onsets):
    rms = librosa.feature.rms(y=waveform, frame_length=1024, hop_length=HOP)[0]
    presence = vocal_presence(rms)
    attacks = clean_vocal_attacks(
        onsets, rms, presence, np.asarray(pitch, dtype=float) > 0,
        flux(abs(spectra["vocals"])), flux(abs(spectra["drums"])),
    )
    return presence.astype(int).tolist(), attacks


def for_note_source(analysis: Analysis, note_source: str) -> Analysis:
    """Use the chosen vocal measurements without mutating cached analysis."""
    if note_source == "auto":
        return analysis
    if note_source != "vocals":
        raise ValueError(f"Unknown note source {note_source!r}")
    if not analysis.vocal_stem_activity:
        raise ValueError("Vocal note sourcing requires Demucs stems. Use --separation demucs with the demucs extra.")
    return replace(
        analysis, vocal_activity=analysis.vocal_stem_activity,
        stem_onsets={**analysis.stem_onsets, "vocals": (
            analysis.vocal_stem_onsets if analysis.syllables is None
            else [[part.time, part.confidence] for part in analysis.syllables]
        )},
    )
