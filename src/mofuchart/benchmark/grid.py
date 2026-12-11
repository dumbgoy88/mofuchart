"""Audit the unmodified audio grid against locally decoded official actions."""

import numpy as np

from mofuchart.analysis.timing import comb_errors

from .metrics import nearest_errors


def lattice_errors(times, period, phases):
    return np.minimum(abs(comb_errors(times, period / 4, phases)),
                      abs(comb_errors(times, period / 3, phases)))


def official_phase(times, bpm, *, first_tie=False):
    """Test whether one PV DB tempo accounts for the reference action times."""
    period = 60 / bpm
    phases = np.arange(0, period, .001)
    errors = lattice_errors(times, period, phases[:, None])
    shares = (errors <= .012).mean(axis=1)
    best = np.flatnonzero(shares == shares.max())
    winner = best[0] if first_tie else best[np.argmin(np.median(errors[best], axis=1))]
    return float(shares[winner]), float(phases[winner])


def fit_official_phase(times, bpm):
    period = 60 / bpm
    share, phase = official_phase(times, bpm)
    windows = []
    for start in np.arange(times[0], times[-1], 20.):
        window = times[(times >= start) & (times < start + 20.)]
        if len(window) > 10:
            windows.append(float(np.mean(lattice_errors(window, period, phase) <= .012)))
    return share, min(windows, default=None)


def lattice_slots(timing):
    beats = np.asarray(timing.beats)
    fractions = np.array([0., 1 / 4, 1 / 3, 1 / 2, 2 / 3, 3 / 4])
    return np.r_[(beats[:-1, None] + np.diff(beats)[:, None] * fractions).ravel(), beats[-1]]


def grid_audit(expected, timing, official_bpm):
    official = np.unique(np.concatenate(list(expected.values())))
    times = np.unique(np.concatenate([expected[tier] for tier in ("hard", "extreme") if tier in expected]))
    official_share, worst_window = fit_official_phase(official, official_bpm)
    slots = lattice_slots(timing)
    # Prefer the smallest correction on plateaus of equally good offsets.
    offsets = np.array(sorted(range(-35, 36), key=lambda ms: (abs(ms), ms)))
    shares = np.array([np.mean(abs(nearest_errors(times - ms / 1000, slots)) <= .030 + 1e-10)
                       for ms in offsets])
    best = int(np.argmax(shares))
    return {
        "tempo_ratio": timing.bpm / official_bpm,
        "official_fit_within_12ms": official_share,
        "official_worst_20s_within_12ms": worst_window,
        "on_lattice_within_30ms": float(shares[0]),
        "on_lattice_after_offset": float(shares[best]),
        "official_offset_ms": int(offsets[best]),
    }
