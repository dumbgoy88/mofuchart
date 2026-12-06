"""Aggregate playfield layout measures over the local official Mega Mix+ corpus.

Usage: uv run --locked python tools/official_layout_stats.py [CORPUS_DIR] [--json OUT]

CORPUS_DIR holds the local-only extraction (corpus.py, analyze.py and cpk/,
default ~/.cache/mofuchart-research/official). Only per-difficulty aggregates
are printed or written; per-song note data never leaves the cache.
pv_610 is excluded on request (not a reference chart).
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mofuchart.playfield import Onset, layout_metrics  # noqa: E402

EXCLUDED = {"pv_610"}
OFFICIAL_TO_PH = (0, 3, 2, 1)
DIFFS = ("easy", "normal", "hard", "extreme", "ex_extreme")


def load(corpus: Path, only=None):
    sys.path.insert(0, str(corpus))
    import analyze  # type: ignore  # local-only corpus tooling

    charts, _ = analyze.official()
    for c in charts:
        if c.pv in EXCLUDED or (only and (c.pv, c.difficulty) != only):
            continue
        t, pos, face, hold, slide, chains, combos, chord, mirrored, lens, cont = analyze.events(c)
        if len(t) < 20:
            continue
        _, _, _, beats, _, _, _ = analyze.timings(c, t)
        action = c.target[~cont]
        split = np.flatnonzero(np.diff(action[:, 0]) > .002) + 1
        groups = np.split(np.arange(len(action)), split)
        onsets = []
        for g, b, f, h, s, tt in zip(groups, beats, face, hold, slide, t):
            points = [tuple(p) for p in action[g][:, 4:6] / 250]
            # Official bit order △○×□ to Project Heartbeat faces (△ □ × ○ = 0-3).
            faces = tuple(sorted(OFFICIAL_TO_PH[i] for i in range(4) if f & (1 << i)))
            onsets.append(Onset(float(tt), float(b), points, faces, slide=bool(s), hold=bool(h),
                                flight=float(action[g[0], 2])))
        yield c, onsets


def main():
    argv = sys.argv[1:]
    out_path = None
    if "--json" in argv:
        i = argv.index("--json")
        out_path = Path(argv[i + 1])
        del argv[i:i + 2]
    args = argv
    corpus = Path(args[0]) if args else Path.home() / ".cache/mofuchart-research/official"
    rows = defaultdict(list)
    for chart, onsets in load(corpus):
        m = layout_metrics(onsets)
        if m:
            m["bpm"] = chart.bpm
            rows[chart.difficulty].append(m)
    summary = {}
    for diff in DIFFS:
        ms = rows[diff]
        out = {"charts": len(ms)}
        keys = [k for k, v in ms[0].items() if isinstance(v, (int, float)) and k != "bpm"]
        for k in keys:
            values = [m[k] for m in ms if m.get(k) is not None]
            if values:
                out[k] = {q: round(float(np.percentile(values, p)), 4) for q, p in (("p10", 10), ("p50", 50), ("p90", 90))}
        for k in ("quarter", "half", "one", "two"):
            values = [m["spacing_ratio"][k] for m in ms if k in m["spacing_ratio"]]
            if values:
                out[f"spacing_ratio_{k}"] = round(float(np.median(values)), 3)
        for field in ("orientation", "step_vocabulary", "boundary_turns"):
            pooled = defaultdict(int)
            for m in ms:
                for k, v in m[field].items():
                    pooled[k] += v
            total = max(1, sum(pooled.values()))
            out[field + "_share"] = {k: round(v / total, 4) for k, v in pooled.items()}
        bins = defaultdict(lambda: [0, 0])
        for m in ms:
            for k, (c, t) in m["face_change_by_gap"].items():
                bins[k][0] += c
                bins[k][1] += t
        out["face_change_by_gap"] = {k: round(c / max(1, t), 4) for k, (c, t) in bins.items()}
        # Pooled shares weight every onset equally (complements chart medians).
        n = sum(m["onsets"] for m in ms)
        out["pooled"] = {k: round(sum(m[k] * m["onsets"] for m in ms) / n, 4)
                         for k in ("sixteenth_gaps", "chords", "slides", "holds", "crowded")}
        summary[diff] = out
    text = json.dumps(summary, indent=1, ensure_ascii=False)
    if out_path:
        out_path.write_text(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
