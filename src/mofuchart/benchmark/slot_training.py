"""Fit and evaluate aggregate slot parameters on official-fitted grids."""

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from time import monotonic

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from mofuchart.analysis import VERSION, write_cache
from mofuchart.difficulty import DIFFICULTIES
from mofuchart.generate.planner import MAX_LOG_ODDS, TemplatePlan
from mofuchart.generate.slot_features import CELL, FEATURE_NAMES, NO_SYLLABLES, TICKS, design, feature_columns, grid_from_beats


@dataclass
class TrainingRow:
    split: str
    matrix: np.ndarray
    labels: dict[str, np.ndarray]
    period: float
    duration: float


def training_row(song, actions, phase, analysis, levels):
    period = 60 / song.bpm
    times = np.unique(np.concatenate(list(actions.values())))
    beats = (times - phase) / period
    nearest = np.rint(beats).astype(int)
    on_beat = abs(beats - nearest) < .04
    parity = np.argmax([np.count_nonzero(on_beat & (nearest % 2 == index)) for index in range(2)])
    start = (phase + parity * period) % (2 * period)
    cells = int((analysis.duration - start) / (2 * period))
    grid = grid_from_beats(start + period * np.arange(2 * cells + 1))
    labels = {}
    for name, times in actions.items():
        indices = np.rint((times - start) * TICKS / period).astype(int)
        onsets = np.zeros(len(grid.times), dtype=bool)
        onsets[indices[(indices >= 0) & (indices < len(onsets))]] = True
        labels[name] = onsets
    return TrainingRow(song.split, design(feature_columns(grid, analysis, levels)), labels, period, analysis.duration)


def fit_logistic(matrix, labels):
    """Fit the prototype's L2-regularized log likelihood (lambda = 1)."""
    scale = np.maximum(np.sqrt(np.einsum("ij,ij->j", matrix, matrix) / len(labels)), .01)
    x = matrix / scale

    def objective(weights):
        logits = x @ weights
        coefficients = weights / scale
        loss = np.sum(np.logaddexp(0, logits) - labels * logits) + .5 * (coefficients @ coefficients)
        grad = x.T @ (expit(logits) - labels) + coefficients / scale
        return loss, grad

    result = minimize(objective, np.zeros(x.shape[1]), method="L-BFGS-B", jac=True,
                      options={"maxiter": 400, "ftol": 1e-11, "gtol": 1e-5})
    if not result.success:
        raise RuntimeError(f"Slot model did not converge: {result.message}")
    return result.x / scale


def calibration(logits, labels):
    probabilities = expit(logits)
    bins = np.minimum(9, (probabilities * 10).astype(int))
    error = 0.
    for index in range(10):
        use = bins == index
        error += abs(probabilities[use].sum() - labels[use].sum())
    return {
        "slots": len(labels),
        "observed": round(float(labels.mean()), 6),
        "predicted": round(float(probabilities.mean()), 6),
        "brier": round(float(np.mean((probabilities - labels) ** 2)), 6),
        "log_loss": round(float(np.mean(np.logaddexp(0, logits) - labels * logits)), 6),
        "ece_10": round(float(error / len(labels)), 6),
    }


def vocabulary(labels):
    patterns = Counter(tuple(map(int, np.flatnonzero(cell))) for cell in labels.reshape(-1, CELL))
    total = sum(patterns.values())
    count = 0
    templates = []
    for slots, occurrences in sorted(patterns.items(), key=lambda item: (-item[1], item[0])):
        templates.append({"slots": slots, "frequency": occurrences})
        count += occurrences
        if count / total >= .985:
            break
    return total, templates


def official_nesting(rows):
    result = {}
    names = tuple(DIFFICULTIES)
    for lower, upper in zip(names, names[1:]):
        pairs = [(row.labels[lower], row.labels[upper]) for row in rows if {lower, upper} <= row.labels.keys()]
        total = sum(np.count_nonzero(a) for a, _ in pairs)
        if total:
            result[upper] = round(sum(np.count_nonzero(a & b) for a, b in pairs) / total, 6)
    return result


def reference_grid_metrics(rows, name, weights, columns, patterns):
    """Compare the research DP at the official count, before game constraints."""
    from .metrics import flow, rest_agreement, rest_intervals

    measurements = []
    for row in rows:
        labels = row.labels[name]
        if not labels.any():
            continue
        odds = np.clip(row.matrix[:, columns] @ weights, -MAX_LOG_ODDS, MAX_LOG_ODDS)
        slots = np.arange(len(labels)) * row.period / TICKS
        planner = TemplatePlan(slots, odds, np.ones(len(labels), dtype=bool), patterns, 0., [], expected=expit(odds))
        low, high = -12., 12.
        for _ in range(15):
            beta = (low + high) / 2
            chosen = planner.choose(beta)
            if len(chosen) < labels.sum():
                low = beta
            else:
                high = beta
        chosen = planner.choose((low + high) / 2)
        beats = np.arange(len(slots) // TICKS + 1) * row.period
        official, generated = slots[labels], slots[chosen]
        observed, predicted = (flow(times, row.duration, beats) for times in (official, generated))
        rests = rest_agreement(*(rest_intervals(times, row.duration, beats, 4)
                                  for times in (official, generated)))
        measurements.append({
            "grid_f1": 2 * np.count_nonzero(labels[chosen]) / (len(official) + len(generated)),
            "nps_ratio": len(generated) / len(official),
            "pauses_per_min": predicted["pauses_per_min"], "official_pauses_per_min": observed["pauses_per_min"],
            "jump": predicted["jump"], "official_jump": observed["jump"], "rest_iou": rests["iou"],
        })
    return {key: round(median(row[key] for row in measurements if row[key] is not None), 6)
            for key in measurements[0]} if measurements else {}


def train(rows, output: Path, model, limit):
    started = monotonic()
    training = [row for row in rows if row.split != "holdout"]
    holdout = [row for row in rows if row.split == "holdout"]
    tiers = {}
    for name in DIFFICULTIES:
        dev = [row for row in training if name in row.labels]
        test = [row for row in holdout if name in row.labels]
        if not dev or not test:
            raise ValueError(f"Training and holdout measurements are both required for {name}")
        x = np.concatenate([row.matrix for row in dev])
        y = np.concatenate([row.labels[name] for row in dev])
        xx = np.concatenate([row.matrix for row in test])
        yy = np.concatenate([row.labels[name] for row in test])
        variants = {}
        metrics = {}
        planned = {}
        total, templates = vocabulary(y)
        patterns = tuple(tuple(template["slots"]) for template in templates)
        for variant, columns in (("full", slice(None)), ("no_syllables", list(NO_SYLLABLES))):
            weights = fit_logistic(x[:, columns], y)
            variants[variant] = weights.round(10).tolist()
            metrics[variant] = calibration(xx[:, columns] @ weights, yy)
            planned[variant] = reference_grid_metrics(test, name, weights, columns, patterns)
        tiers[name] = dict(coefficients=variants, template_cells=total, templates=templates,
                           training_songs=len(dev), holdout_songs=len(test), holdout_calibration=metrics,
                           holdout_reference_grid=planned)
        print(f"{name}: {len(dev)} training, {len(test)} held out, {len(templates)} templates, {metrics}", flush=True)
    data = {
        "version": 2, "feature_names": FEATURE_NAMES, "no_syllables_features": [FEATURE_NAMES[i] for i in NO_SYLLABLES],
        "date": datetime.now(timezone.utc).date().isoformat(), "analysis_version": VERSION, "whisper": Path(model).name,
        "training_songs": len(training), "holdout_songs": len(holdout), "additional_limit": limit,
        "training_splits": dict(Counter(row.split for row in training)),
        "official_nesting_train": official_nesting(training), "official_nesting_holdout": official_nesting(holdout),
        "tiers": tiers,
        "fit_seconds": round(monotonic() - started, 1),
    }
    write_cache(output, lambda stream: stream.write((json.dumps(data, indent=2, allow_nan=False) + "\n").encode()))
    print(f"Fitted and scored both variants in {data['fit_seconds']:.1f}s: {output}", flush=True)
