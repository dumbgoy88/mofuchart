"""Fit and evaluate aggregate slot parameters on official-fitted grids."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from mofuchart.analysis import VERSION, write_json
from mofuchart.difficulty import DIFFICULTIES
from mofuchart.generate.slot_features import CELL, FEATURE_NAMES, NO_SYLLABLES, TICKS, design, feature_columns, grid_from_beats


@dataclass
class TrainingRow:
    split: str
    matrix: np.ndarray
    labels: dict[str, np.ndarray]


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
    return TrainingRow(song.split, design(feature_columns(grid, analysis, levels)), labels)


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


def train(rows, output: Path, model, limit):
    started = monotonic()
    training = [row for row in rows if row.split != "holdout"]
    holdout = [row for row in rows if row.split == "holdout"]
    tiers = {}
    for name in DIFFICULTIES:
        dev = [row for row in training if name in row.labels]
        test = [row for row in holdout if name in row.labels]
        x = np.concatenate([row.matrix for row in dev])
        y = np.concatenate([row.labels[name] for row in dev])
        xx = np.concatenate([row.matrix for row in test])
        yy = np.concatenate([row.labels[name] for row in test])
        variants = {}
        metrics = {}
        for variant, columns in (("full", slice(None)), ("no_syllables", list(NO_SYLLABLES))):
            weights = fit_logistic(x[:, columns], y)
            variants[variant] = weights.round(10).tolist()
            metrics[variant] = calibration(xx[:, columns] @ weights, yy)
        total, templates = vocabulary(y)
        tiers[name] = dict(coefficients=variants, template_cells=total, templates=templates,
                           training_songs=len(dev), holdout_songs=len(test), holdout_calibration=metrics)
        print(f"{name}: {len(dev)} training, {len(test)} held out, {len(templates)} templates, {metrics}", flush=True)
    write_json(output, {
        "version": 1, "feature_names": FEATURE_NAMES, "no_syllables_features": [FEATURE_NAMES[i] for i in NO_SYLLABLES],
        "date": datetime.now(timezone.utc).date().isoformat(), "analysis_version": VERSION, "whisper": Path(model).name,
        "training_songs": len(training), "holdout_songs": len(holdout), "additional_limit": limit,
        "official_nesting_train": official_nesting(training), "official_nesting_holdout": official_nesting(holdout),
        "tiers": tiers,
    })
    print(f"Fitted both variants in {monotonic() - started:.1f}s: {output}", flush=True)
