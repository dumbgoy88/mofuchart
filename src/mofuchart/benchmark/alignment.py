"""Judge metadata tempo overrides and audit DSC hit alignment against audio."""

from dataclasses import replace

import numpy as np

from mofuchart.analysis.timing import bar_phase, override_timing

from .metrics import beat_positions, nearest_errors, residual_summary


def fixed_phase(times, weights, bpm, duration):
    """Fit a fixed pulse to audio transients, and check its phase in eight blocks."""
    period = 60 / bpm
    wave = np.exp(2j * np.pi * times / period)
    total = wave @ weights
    phase = np.angle(total) * period / (2 * np.pi)
    blocks = np.minimum(7, (times * 8 / duration).astype(int))
    block_vectors = [wave[blocks == index] @ weights[blocks == index] for index in range(8)]
    coherent_blocks = int(np.count_nonzero(
        (np.abs(block_vectors) > 0) & (np.cos(np.angle(block_vectors) - np.angle(total)) >= .85)
    ))
    phases = phase + np.linspace(-.25, .25, 81) * period
    errors = (times[None, :] - phases[:, None] + period / 2) % period - period / 2
    best = int(np.argmax(np.exp(-.5 * (errors / .023) ** 2) @ weights))
    return float(phases[best]), float(abs(total) / sum(weights)), coherent_blocks


def choose_timing(analysis, official_bpm):
    detected = analysis.timing.bpm
    ratio = detected / official_bpm
    exact = abs(ratio - 1) <= .01
    octave = any(abs(ratio / factor - 1) <= .01 for factor in (.5, 2))
    info = {"detected": detected, "official": official_bpm, "within_1pct": exact,
            "octave_equivalent": exact or octave, "status": "within 1%" if exact else "unresolved mismatch",
            "segments": len(analysis.timing.segments), "used_bpm": detected, "overridden": False}
    if exact:
        return analysis, info

    times = np.array([onset.time for onset in analysis.onsets])
    weights = np.array([onset.confidence * (onset.bass + .4 * onset.percussion)
                        for onset in analysis.onsets])
    if len(times) < 12 or not np.any(weights):
        return analysis, info

    # A DB mismatch can be a half/double interpretation, wrong DB metadata,
    # or real tempo changes. Require track-wide evidence before forcing a grid.
    phase, coherence, coherent_blocks = fixed_phase(times, weights, official_bpm, analysis.duration)
    period = 60 / official_bpm
    fixed_error = (times - phase + period / 2) % period - period / 2
    tracked_error = nearest_errors(times, analysis.timing.beats)
    fixed_score, tracked_score = [
        float(np.average(np.exp(-.5 * (errors / .035) ** 2), weights=weights))
        for errors in (fixed_error, tracked_error)
    ]
    info.update(db_coherence=coherence, db_coherent_blocks=coherent_blocks, db_support=fixed_score,
                tracked_support=tracked_score)
    if coherent_blocks < 7 or coherence < .09 or fixed_score < tracked_score + .05:
        if octave:
            info["status"] = "octave-equivalent, retained"
        return analysis, info

    first = phase + np.floor(-phase / period) * period
    beats = np.arange(first, analysis.duration + period, period)
    accents = np.zeros(len(analysis.intensity))
    for onset in analysis.onsets:
        frame = analysis.frame(onset.time)
        accents[frame] = max(accents[frame], onset.bass * onset.confidence)
    meter, downbeat = bar_phase(accents, beats, analysis.feature_step)
    source = replace(analysis, timing=replace(analysis.timing, meter=meter))
    info.update(status="audio-supported DB override", overridden=True, used_bpm=official_bpm)
    return override_timing(source, official_bpm, beats[downbeat] * 1000), info


def alignment_errors(times, analysis):
    # Use the strongest half of the detected mix attacks to avoid a dense
    # attack grid making every timestamp appear plausible.
    cutoff = np.median([onset.confidence for onset in analysis.onsets]) if analysis.onsets else 1.
    attacks = [onset.time for onset in analysis.onsets if onset.confidence >= cutoff]
    beats = np.asarray(analysis.timing.beats)
    positions = beat_positions(times, beats)
    periods = np.diff(beats)[np.floor(positions).astype(int).clip(0, len(beats) - 2)]
    return {
        "nearest strong mix attack": nearest_errors(times, attacks),
        "mix attack control (+125 ms)": nearest_errors(times + .125, attacks),
        "nearest audio 1/16 grid": (positions - np.rint(positions * 4) / 4) * periods,
        "nearest audio 1/16 or triplet grid": (
            positions - np.where(abs(positions - np.rint(positions * 4) / 4)
                                 <= abs(positions - np.rint(positions * 3) / 3),
                                 np.rint(positions * 4) / 4, np.rint(positions * 3) / 3)
        ) * periods,
    }


def alignment_summary(errors):
    return {label: residual_summary(values) for label, values in errors.items()}
