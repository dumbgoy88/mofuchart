"""Authoring targets from the 1,054-chart Mega Mix+ Arcade corpus.

See docs/research/mm_official_stats.json and mm_official_fun.md. Rhythm
categories pool nearby subdivisions so sparse classes don't dominate fitting.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class StylePrior:
    nps: float
    peak_2s: float
    peak_4s: float
    peak_ratio: float
    finale: float
    highlight: float
    gaps: tuple[float, ...]
    gesture_p90: int
    switch: float
    faces: tuple[float, ...]
    words: tuple[float, ...]
    holds: float
    chords: float
    slides: float
    chains: float
    formations: tuple[float, ...]
    reuse: float


# Gaps: sixteenth, ternary, eighth, dotted eighth, quarter, longer rest, other.
# Faces: triangle, square, cross, circle (Project Heartbeat types 0–3).
# Words: AAAA, AABB, ABAB, other. Formations: line, arc, zigzag, other.
# Chord and slide shares sit near the median official chart (pooled shares
# are pulled up by a few mechanic-heavy charts; the median Hard chart has
# 1.3% chords and no slides). See docs/research/mm_official_layout.md.
PRIORS = (
    StylePrior(1.47, 3.5, 3, 2.32, 1.01, 1.18, (.0012, .0085, .1334, .0255, .3709, .4009, .0596), 2, .070,
               (.015,.017,.174,.794), (.953,.013,0,.034), .001,0.,.004,.001, (.728,.163,.013,.096), .870),
    StylePrior(2.01, 4.5, 3.75, 2.17, .97, 1.15, (.0065, .0177, .2576, .0469, .3838, .2277, .0598), 3, .135,
               (.070,.072,.401,.457), (.861,.047,0,.092), .012,.004,.008,.002, (.743,.123,.022,.112), .729),
    StylePrior(2.51, 5, 4.5, 2.04, .91, 1.13, (.0301, .0307, .4192, .0524, .2623, .1437, .0616), 5, .198,
               (.247,.243,.248,.262), (.720,.095,.002,.183), .048,.013,.012,.004, (.733,.139,.022,.106), .695),
    StylePrior(2.85, 6.5, 5.75, 2.25, .89, 1.09, (.0978, .0451, .4152, .0439, .2141, .1175, .0664), 6, .439,
               (.238,.255,.260,.247), (.203,.235,.078,.484), .086,.075,.030,.008, (.679,.131,.052,.138), .639),
    StylePrior(2.91, 7, 6, 2.34, .90, 1.05, (.0818, .0259, .3950, .0314, .2323, .1326, .1010), 5, .510,
               (.230,.262,.267,.241), (.112,.217,.152,.519), .079,.110,.155,.045, (.576,.171,.084,.169), .589),
)

SPACING = (48, 96, 144, 192, 419)
GAP_LABELS = ("sixteenth", "ternary", "eighth", "dotted eighth", "quarter", "long rest", "other")

# p90 average onsets per second by tier (official.chart_metrics bands).
NPS_P90 = (1.85, 2.49, 3.33, 3.82, 3.92)

# Share of official targets per 180 px row × 192 px column of the 1920 × 1080
# editor canvas, all tiers pooled (mm_official_stats.md, spatial grammar).
# Upper and lower bands carry the most targets; the PV's center band less.
HEATMAP = (
    (0., 0., 0., 0., 0., 0., 0., 0., 0., 0.),
    (0., 2.1, 2.8, 4.2, 4.3, 4.5, 4.2, 2.9, 2.0, .2),
    (.1, 1.7, 2.2, 2.8, 2.2, 2.4, 2.8, 2.2, 1.7, .2),
    (0., 1.6, 2.4, 3.2, 3.0, 3.1, 3.3, 2.5, 1.6, .2),
    (0., 2.2, 3.3, 5.0, 5.6, 5.8, 5.3, 3.6, 2.4, .3),
    (0., 0., 0., 0., 0., 0., 0., 0., 0., 0.),
)
