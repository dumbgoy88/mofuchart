# Project Heartbeat Workshop corpus priors

The local Workshop directory contains **130 songs, 284 rated difficulty charts and one skin pack**. The charts contain 130,323 input objects at 123,028 unique millisecond onsets and 14,941 passive slide-chain pieces. The [machine-readable results](ph_corpus_stats.json) include the entire schema inventory and all metrics overall, for 31 exact difficulty keys, and for ten whole-star buckets. Twenty-six custom keys have one chart each. The other custom key, `sunshine`, has four.

## Density and rhythm

NPS counts each input object once, including each chord member and each serialized `DoubleNote` or `SustainNote` head. The active span runs between the first and last input onsets. Peaks are maxima in half-open 2- and 4-second windows. The table reports chart medians and the active NPS 10th–90th percentile range.

| Difficulty | Charts | Inputs | Active NPS (P10–P90) | Peak 2 s NPS | Peak 4 s NPS | Known-length NPS (charts) |
| --- | --- | --- | --- | --- | --- | --- |
| easy | 26 | 196.00 | 1.64 (1.15–2.08) | 3.50 | 3.00 | 1.50 (10) |
| normal | 42 | 247.00 | 2.33 (1.87–3.18) | 4.50 | 3.88 | 2.02 (17) |
| hard | 82 | 464.50 | 3.05 (2.36–3.95) | 5.50 | 5.00 | 2.61 (30) |
| extreme | 104 | 587.00 | 3.39 (2.51–4.84) | 7.50 | 6.38 | 3.10 (41) |

Known playable length comes from a declared end time (100 charts) or local audio (6 charts). Two of those charts have a serialized note endpoint more than 20 ms beyond the declared end or audio duration. The measured subset has a median length of 123 s. The pooled regression gives **inputs ≈ 3.306 × duration in seconds − 73.69** (R² 0.697, 106 charts). A lower-bound timeline length, derived from the last onset or sustain endpoint across a song’s charts, covers all 284 charts (median 137.87 s, pooled R² 0.642). The JSON stores duration and input-count distributions and fits for both definitions in each group. Full remote audio lengths were unavailable locally.

The beat grid uses song timing changes for 78 charts and legacy BPM and editor offsets for the rest. Each timing change anchors the local grid and bar. The intervals integrate tempo changes in quarter-note beats. Grid classification and interval bins allow 0.025 beat for rounding. Across inputs, **12.0%** are on downbeats, **24.4%** on other whole beats, and **63.6%** off the whole-beat grid. The most common onset gaps are ½ beat (**39.3%**), 1 beat (**26.2%**) and ¼ beat (**7.9%**). Gaps of ⅓ and ⅙ beat account for **1.77%** and **0.026%**. Legacy grid conversion follows the PH chart migration, including the legacy 1/1 signature. [PH chart migration](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/HBChart.gd) · [PH timing defaults](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/timing_points/HBTimingChange.gd)

| Stars | Charts | Active NPS | Peak 2 s NPS | Peak 4 s NPS | ¼-beat gaps | ½-beat gaps | 1-beat gaps |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1–<2 | 6 | 1.38 | 2.50 | 2.12 | 0.0% | 4.9% | 25.5% |
| 2–<3 | 11 | 1.64 | 3.50 | 3.00 | 0.0% | 6.2% | 26.4% |
| 3–<4 | 18 | 1.94 | 3.50 | 3.12 | 0.0% | 17.4% | 50.5% |
| 4–<5 | 27 | 2.34 | 4.00 | 3.75 | 0.4% | 26.3% | 36.5% |
| 5–<6 | 33 | 2.52 | 5.00 | 4.25 | 3.8% | 42.3% | 32.6% |
| 6–<7 | 46 | 2.96 | 5.50 | 5.00 | 2.9% | 40.9% | 27.1% |
| 7–<8 | 54 | 3.14 | 6.50 | 5.38 | 7.6% | 41.9% | 25.7% |
| 8–<9 | 62 | 3.58 | 7.50 | 6.50 | 10.4% | 44.4% | 20.7% |
| 9–<10 | 21 | 4.47 | 9.50 | 8.00 | 13.9% | 44.1% | 19.9% |
| 10–<11 | 6 | 5.80 | 12.25 | 11.00 | 27.2% | 32.8% | 25.3% |

## Button patterns and phrases

Input shares are **21.0% UP, 22.0% LEFT, 24.7% DOWN, 24.2% RIGHT, 2.1% per slide direction and 3.9% HEART**. Adjacent singleton onsets repeat a face button with 58–65% probability, depending on the preceding button. Slides switch to the opposite slide direction about 40% of the time. Singleton runs average **2.41** notes overall (median 1, P90 5). Chords break runs and transition sequences.

Cross-layer chords account for **4.53% of onsets** and **9.43% of input objects**. Exactly two-input cross-layer doubles account for **3.97% of onsets** (4,888). The most frequent pairs are LEFT+UP (1,079), DOWN+RIGHT (1,037), DOWN+LEFT (901) and RIGHT+UP (759). Each pair count refers to simultaneous objects in different layers. The file format also has a single-object `DoubleNote` (6,361 objects, 4.88% of all inputs). [PH scoring guide](https://steamcommunity.com/sharedfiles/filedetails/?id=2843238827)

A phrase break occurs above one beat plus the 0.025-beat timing tolerance. The 19,827 phrases contain a median of **3** inputs (P90 **14**, mean **6.57**). Across phrase boundaries, onset centroids move a median **377 px** (P10–P90 **186–702 px**). Within a phrase the median centroid displacement is **96 px**. The JSON includes a separate heatmap for phrase-start positions.

| Difficulty | Button change | Cross-layer double onsets | Mean run | Median phrase inputs | Median within-phrase singleton step (px) |
| --- | --- | --- | --- | --- | --- |
| easy | 16.5% | 0.4% | 5.83 | 1 | 192 |
| normal | 23.8% | 1.3% | 4.05 | 2 | 185 |
| hard | 29.5% | 2.7% | 3.24 | 4 | 96 |
| extreme | 53.1% | 6.3% | 1.82 | 4 | 96 |

## Layout and approach

The 16×9 heatmap uses 120 px square cells in row-major order on the 1920×1080 canvas. The P01–P99 target ranges are **x = 240–1680, y = 192–918 px**. Observed extrema are **x = −656.19–1881.18, y = 40.81–998.37 px**. There are 86 off-canvas positions among 145,264 objects. Omitted positions use the PH default of (960, 540). [PH base-note defaults](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/timing_points/HBBaseNote.gd)

For adjacent singleton notes, median spacing is **48 px** for 0.20–<0.30 beat, **96 px** for 0.40–<0.60 beat, and **192 px** for 0.80–<1.05 beat. For 75–<125, 125–<200, 200–<300 and 300–<450 ms the medians are 48, 96, 96 and 192 px. The within-phrase median is **96 px** (P10–P90 48–193 px). The OLS fits use `g` in the indicated units and return spacing in pixels.

| Pairs | Using gap in ms | R² | Using gap in beats | R² |
| --- | --- | --- | --- | --- |
| All adjacent singleton onsets | 100.60 + 0.2232g | 0.268 | 99.87 + 83.01g | 0.284 |
| Within phrases | 7.95 + 0.5304g | 0.268 | −13.62 + 232.27g | 0.345 |

Median absolute turn is **0°** (P75 30°, P90 90°). In overlapping within-phrase windows of five singleton targets with steps ≥12 px, **32.7%** classify as straight, **4.3%** as arcs and **2.5%** as zigzags. Near-circles make up **0.31%** of eligible nine-target windows. These are window rates. Thresholds and denominators are in the JSON.

The receiving note’s `entry_angle` is within 22.5° of either perpendicular to the incoming path **76.9%** of the time. The folded median offset is **90°**. Angles within 22.5° of alignment and opposition account for **1.7%** and **2.2%**. Effective oscillation frequency is **+2 or −2 on 91.2%** of objects. Effective amplitude has median **500** and magnitude **500 on 86.1%**. Approach distance has a default-filled median of **1200 px** and explicitly authored median of **880 px** after filtering 2,223 out-of-range distances of magnitude at least 10¹² px. The schema inventory still counts those values. [PH base-note defaults](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/timing_points/HBBaseNote.gd)

## Holds, sustains and slide chains

- **Arcade holds** appear as `Note` with `hold: true` on **3.59%** of inputs (4,677). These objects have no authored release timestamp. **Timed sustains** appear as `SustainNote` on **2.21%** of inputs (2,883) and always serialize `end_time`. Sustain duration has a median of **1.50 beats** and P10–P90 of **0.75–3.75**. [PH note class](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/timing_points/HBNoteData.gd) · [PH scoring guide](https://steamcommunity.com/sharedfiles/filedetails/?id=2843238827)
- **Slide heads** (`note_type` 4/5) are **4.13%** of inputs (5,383). Of those, **26.57%** lead chains. Pieces (`note_type` 6/7) attach to the most recent head of the same direction on the same layer. The 1,430 chains have a median of **8 pieces** over **1.00 beat**, with a median piece gap of **0.125 beats**. All 14,941 pieces matched a head. The secondary slide layers contain heads with codes 4/5 in this corpus. [PH note types](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/timing_points/HBBaseNote.gd) · [PH chain parser](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/HBChart.gd)

## Star estimator

Fit ordinary least squares to the authored star labels. Fractions use 0–1 units. Peak and average densities use the input-object definition above.

```text
stars = -0.217227
      + 0.955471 * average_nps_active
      + 0.101944 * peak_nps_2s
      + 0.159158 * peak_nps_4s
      + 0.592335 * offbeat_fraction
      - 2.683975 * multi_note_fraction
      + 7.188637 * hold_fraction
      + 0.509611 * slide_fraction
      + 4.001426 * button_change_rate
```

`offbeat_fraction` and `multi_note_fraction` use input objects as the denominator. `hold_fraction` includes arcade holds and timed sustains, `slide_fraction` counts slide heads, and `button_change_rate` measures consecutive singleton transitions across the whole chart, breaking at chords. `average_nps_active` uses first-to-last input onset duration. Use the JSON coefficients for full precision.

Five-fold validation holding songs together gives **R² 0.766, MAE 0.758 stars, RMSE 0.988 stars**, and **72.2%** within one star. A training-fold mean baseline gives MAE 1.691 stars. In-sample R² is 0.791. The coefficients describe associations in the Workshop sample. The chord term is conditional on the correlated density and button-change features.

## Export schema

Of the 284 files, 207 omit `format_version`, 5 set it to 1, and 72 set it to 2. All chart layers have `name` and `timing_points`. RIGHT omits `note_type` throughout the corpus, consistent with the PH default code 3. The complete field counts, distinct-value counts and modal examples are under `schema` in each JSON group. The separate song-metadata inventory has 83 `TimingChange` entries with fields `type`, `time`, `bpm`, and `time_signature`. Chart-layer `BpmChange` entries follow the legacy approach-speed model. [PH base-note defaults](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/timing_points/HBBaseNote.gd) · [PH chart migration](https://github.com/EIRTeam/Project-Heartbeat/blob/master/scripts/HBChart.gd)

| Layer | Instances | Timing points | Raw note_type values |
| --- | --- | --- | --- |
| UP | 284 | 27,392 | 0 |
| LEFT | 284 | 28,717 | 1 |
| DOWN | 284 | 32,234 | 2 |
| RIGHT | 284 | 31,519 | omitted |
| SLIDE_LEFT | 284 | 10,170 | 4, 6 |
| SLIDE_RIGHT | 284 | 10,016 | 5, 7 |
| SLIDE_LEFT2 | 284 | 66 | 4 |
| SLIDE_RIGHT2 | 284 | 72 | 5 |
| Events | 284 | 139 | — |
| HEART | 283 | 5,078 | 8 |

| Type | Points | Fields observed |
| --- | --- | --- |
| Note | 136,020 | `time`, `position`, `note_type`, `entry_angle`, `type`, `distance`, `oscillation_amplitude`, `hold`, `oscillation_frequency`, `auto_time_out`, `pos_modified`, `time_out` |
| SustainNote | 2,883 | `time`, `position`, `note_type`, `entry_angle`, `oscillation_frequency`, `end_time`, `type`, `oscillation_amplitude`, `auto_time_out`, `pos_modified`, `distance`, `time_out` |
| DoubleNote | 6,361 | `time`, `position`, `note_type`, `entry_angle`, `oscillation_frequency`, `type`, `distance`, `auto_time_out`, `oscillation_amplitude`, `pos_modified`, `time_out` |
| BpmChange | 124 | `time`, `bpm`, `type`, `speed_factor`, `usage` |
| IntroSkipMarker | 15 | `time`, `type` |

Regenerate the JSON with the scratch script at `~/.cache/mofuchart-research/analyze.py` using Python, NumPy and `ffprobe`.

```sh
python ~/.cache/mofuchart-research/analyze.py --output docs/research/ph_corpus_stats.json
```
