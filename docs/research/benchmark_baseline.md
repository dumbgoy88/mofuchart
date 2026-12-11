# Official-song benchmark baseline

Steam build `11004484` supplied 139 charts on 30 distinct recordings. The 20-song dev split spans 85–234 PV DB BPM and the 10-song holdout spans 82–290. The fixed sample includes ballads, dance, electronic pop, rock, jazz, folk, duets, sparse vocals, and rapid vocals. Chart availability in the sample is 26 Easy, 29 Normal, 30 Hard, 30 Extreme, and 24 Extra Extreme.

The baseline uses the charting logic at `83ce0a4`, default automatic style selection, seed 0, CPU Demucs htdemucs, and CPU int8 Whisper `small` at snapshot `536b0662742c02347bc0e980a01041f333bce120`. Both note-source modes generate the full difficulty ladder from the decoded song. Chart comparison then uses the available official tiers. The run used Python 3.12 and FFmpeg with Qt offscreen.

```sh
export QT_QPA_PLATFORM=offscreen OPENBLAS_NUM_THREADS=1
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart benchmark \
  --game-dir '/path/to/Hatsune Miku Project DIVA Mega Mix Plus' --split all --jobs 6
```

The command writes its report and song diagnostics to `~/.cache/mofuchart-research/benchmark/<run-id>/`. Use `--split dev` during planner tuning and reserve `--split holdout` for evaluation.

## Measurement

- Action onsets count chords once and omit inferred chain continuations. DSC hit times use appearance plus flight minus MUSIC_PLAY. Ten charts, including two Hard charts, used a nonzero MUSIC_PLAY timestamp. The empirical Hard alignment check compares decoded hit times to the stronger half of mix attacks, a +125 ms control, and an audio-derived beat grid. [Format source and extraction notes](../../FORMAT_RESEARCH.md#official-song-benchmark-timing)
- Tempo accuracy is agreement with the PV DB tag before any override. The octave-tolerant count includes half- and double-tempo matches. An override requires a PV DB rate mismatch, track-wide phase consistency at the tagged BPM, and stronger audio pulse support than the detected grid. The benchmark keeps the audio-derived grid in ambiguous cases. Meter and bar phase are inferred from audio.
- F1 matches actions one-to-one within ±50 ms. Grid F1 matches occupied slots exactly after snapping both charts to the same audio-derived 1/16 lattice. Chart pairs share the same bar edges and whole-second count windows. Pauses count adjacent action gaps of at least 1 s per minute of audio. Jump divides the mean absolute change in consecutive 1 s note counts by the mean count. Rest IoU measures overlap over union in seconds for gaps of at least one inferred bar, including the track edges.
- Stem attribution chooses the nearest cleaned vocal, other/bass, or drum onset within ±50 ms. The independent ±20 ms coincidence check compares each stem group with the +125 ms control. Multiple stems can coincide with the same action, and other/bass pools two stems. The results measure timing support from detected onsets.
- The Hard diagnostic ranking assigns each generated-only pause to its midpoint bar when official ≥1 s gaps cover less than half of it. For jump, it sums the positive part of generated minus official normalized count changes at the 1 s boundaries in each bar. Bars flagged as both missing rests and bursts count under missing rests in the ranking. Other bars are grouped by whether their action count is lower, equal, or higher.

The tables report per-song medians. Paired values show generated / official. Stem attribution pools official actions by tier.

## Dev

Tempo agreement at ±1% was 9/20 at the PV DB rate and 14/20 including half/double tempo. Audio-supported PV DB overrides totaled 1.

### Hard DSC alignment

| Audio evidence | Songs | Median absolute (ms) | Median p90 (ms) | Median signed (ms) | Within 20 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| nearest strong mix attack | 20 | 9.0 | 33.3 | -1.1 | 83.1% |
| mix attack control (+125 ms) | 20 | 47.0 | 120.9 | -21.5 | 15.5% |
| nearest audio 1/16 grid | 20 | 9.2 | 14.3 | 0.6 | 97.4% |
| nearest audio 1/16 or triplet grid | 20 | 6.3 | 13.6 | 0.6 | 98.1% |

### Official action-onset attribution

| Tier | Onsets | Vocal | Melody/other | Drums | None | Multiple stems in range |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 4,795 | 22.9% | 61.1% | 16.0% | 0.0% | 96.4% |
| Normal | 7,301 | 23.1% | 63.3% | 13.5% | 0.1% | 95.5% |
| Hard | 9,561 | 22.2% | 63.6% | 14.0% | 0.2% | 93.4% |
| Extreme | 10,811 | 21.6% | 64.1% | 14.1% | 0.2% | 91.9% |
| Extra Extreme | 9,955 | 20.5% | 65.9% | 13.3% | 0.3% | 90.8% |

Stem coincidence within ±20 ms, decoded timing / +125 ms control

| Tier | Vocal | Melody/other | Drums |
| --- | ---: | ---: | ---: |
| Easy | 43.4% / 20.2% | 83.6% / 47.2% | 73.4% / 29.3% |
| Normal | 43.0% / 20.9% | 84.1% / 49.3% | 68.3% / 32.8% |
| Hard | 41.2% / 20.6% | 83.2% / 49.3% | 67.1% / 33.6% |
| Extreme | 39.4% / 19.9% | 82.8% / 49.1% | 65.4% / 33.7% |
| Extra Extreme | 38.0% / 18.2% | 82.9% / 49.0% | 63.9% / 34.4% |

### Auto note source

| Tier | Charts | F1 ±50 ms | Grid F1 | Pauses/min | Jump | Rest IoU | Bar MAE | Bar bias | Bar r | Empty 1 s | Longest gap (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 17 | 0.49 | 0.49 | 16.48 / 9.71 | 0.68 / 0.57 | 0.34 | 1.24 | 0.04 | 0.31 | 0.15 / 0.24 | 2.41 / 6.25 |
| Normal | 19 | 0.56 | 0.56 | 10.88 / 7.94 | 0.56 / 0.49 | 0.31 | 1.44 | 0.13 | 0.43 | 0.10 / 0.20 | 2.00 / 5.75 |
| Hard | 20 | 0.60 | 0.59 | 7.02 / 6.76 | 0.50 / 0.48 | 0.29 | 1.83 | 0.01 | 0.48 | 0.07 / 0.17 | 1.96 / 5.82 |
| Extreme | 20 | 0.61 | 0.59 | 5.44 / 5.84 | 0.51 / 0.42 | 0.27 | 1.95 | 0.34 | 0.43 | 0.06 / 0.16 | 1.67 / 5.48 |
| Extra Extreme | 18 | 0.60 | 0.60 | 4.69 / 5.56 | 0.47 / 0.42 | 0.27 | 1.88 | 0.39 | 0.44 | 0.06 / 0.14 | 1.64 / 4.59 |

Hard failure patterns, ranked by positive excess jump

| Pattern | Bars | Action error | Generated-only pauses | Share of positive excess jump |
| --- | ---: | ---: | ---: | ---: |
| missing rest · multi-bar official rest | 106 | 461 | 8 (2.3%) | 9.0% |
| burst · voice active, slower syllables | 125 | 433 | 0 (0.0%) | 4.2% |
| hole · voice active, ≥3 candidate slots | 56 | 175 | 42 (12.1%) | 2.7% |
| burst · low voice | 44 | 154 | 0 (0.0%) | 1.7% |
| hole · low voice with energetic accompaniment | 28 | 87 | 21 (6.1%) | 1.4% |
| missing rest · single empty official bar | 36 | 150 | 0 (0.0%) | 1.2% |
| burst · fast syllable run | 12 | 35 | 0 (0.0%) | 0.4% |
| hole · sustained voice, ≤2 syllables | 4 | 12 | 3 (0.9%) | 0.2% |
| unflagged · fewer actions | 922 | 1989 | 186 (53.6%) | 38.2% |
| unflagged · more actions | 627 | 900 | 31 (8.9%) | 26.9% |
| unflagged · equal action count | 535 | 0 | 56 (16.1%) | 14.1% |

### Vocals note source

| Tier | Charts | F1 ±50 ms | Grid F1 | Pauses/min | Jump | Rest IoU | Bar MAE | Bar bias | Bar r | Empty 1 s | Longest gap (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 17 | 0.50 | 0.48 | 17.26 / 9.71 | 0.69 / 0.57 | 0.41 | 1.27 | -0.55 | 0.42 | 0.25 / 0.24 | 6.00 / 6.25 |
| Normal | 19 | 0.54 | 0.53 | 14.23 / 7.94 | 0.60 / 0.49 | 0.43 | 1.39 | -0.84 | 0.54 | 0.20 / 0.20 | 5.82 / 5.75 |
| Hard | 20 | 0.56 | 0.55 | 14.61 / 6.76 | 0.60 / 0.48 | 0.43 | 1.88 | -1.72 | 0.54 | 0.20 / 0.17 | 5.73 / 5.82 |
| Extreme | 20 | 0.59 | 0.57 | 6.98 / 5.84 | 0.49 / 0.42 | 0.47 | 1.55 | -1.01 | 0.58 | 0.14 / 0.16 | 4.69 / 5.48 |
| Extra Extreme | 18 | 0.58 | 0.55 | 7.26 / 5.56 | 0.50 / 0.42 | 0.52 | 1.70 | -1.21 | 0.59 | 0.15 / 0.14 | 4.69 / 4.59 |

Hard failure patterns, ranked by positive excess jump

| Pattern | Bars | Action error | Generated-only pauses | Share of positive excess jump |
| --- | ---: | ---: | ---: | ---: |
| hole · voice active, ≥3 candidate slots | 93 | 424 | 72 (11.3%) | 6.1% |
| hole · voice active, <3 candidate slots | 88 | 395 | 37 (5.8%) | 4.2% |
| hole · low voice with energetic accompaniment | 104 | 424 | 66 (10.3%) | 3.2% |
| hole · sustained voice, ≤2 syllables | 59 | 219 | 33 (5.2%) | 2.4% |
| burst · fast syllable run | 10 | 23 | 0 (0.0%) | 0.6% |
| burst · voice active, slower syllables | 6 | 15 | 0 (0.0%) | 0.4% |
| hole · gap of ≤2 bars between vocal bars | 6 | 28 | 4 (0.6%) | 0.2% |
| missing rest · multi-bar official rest | 3 | 9 | 0 (0.0%) | 0.1% |
| missing rest · single empty official bar | 5 | 16 | 0 (0.0%) | 0.0% |
| unflagged · fewer actions | 1242 | 2981 | 353 (55.2%) | 58.5% |
| unflagged · equal action count | 577 | 0 | 29 (4.5%) | 14.5% |
| unflagged · more actions | 302 | 410 | 45 (7.0%) | 9.9% |


## Holdout

Tempo agreement at ±1% was 4/10 at the PV DB rate and 7/10 including half/double tempo. Audio-supported PV DB overrides totaled 1.

### Hard DSC alignment

| Audio evidence | Songs | Median absolute (ms) | Median p90 (ms) | Median signed (ms) | Within 20 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| nearest strong mix attack | 10 | 12.6 | 35.5 | -3.3 | 73.4% |
| mix attack control (+125 ms) | 10 | 72.4 | 130.4 | -13.3 | 18.9% |
| nearest audio 1/16 grid | 10 | 13.7 | 21.3 | 0.8 | 90.0% |
| nearest audio 1/16 or triplet grid | 10 | 8.9 | 17.7 | -5.5 | 93.8% |

### Official action-onset attribution

| Tier | Onsets | Vocal | Melody/other | Drums | None | Multiple stems in range |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 2,432 | 29.3% | 53.5% | 16.7% | 0.5% | 92.8% |
| Normal | 3,816 | 28.2% | 56.2% | 15.1% | 0.4% | 91.7% |
| Hard | 5,064 | 27.5% | 56.9% | 15.0% | 0.6% | 89.6% |
| Extreme | 5,917 | 24.9% | 58.1% | 16.3% | 0.7% | 86.2% |
| Extra Extreme | 3,315 | 27.1% | 58.1% | 14.4% | 0.5% | 90.2% |

Stem coincidence within ±20 ms, decoded timing / +125 ms control

| Tier | Vocal | Melody/other | Drums |
| --- | ---: | ---: | ---: |
| Easy | 46.6% / 20.6% | 76.6% / 45.5% | 64.1% / 15.3% |
| Normal | 43.9% / 20.2% | 77.3% / 47.8% | 60.0% / 20.4% |
| Hard | 41.8% / 19.4% | 76.8% / 47.8% | 58.5% / 20.6% |
| Extreme | 38.4% / 17.8% | 78.2% / 47.2% | 60.6% / 17.3% |
| Extra Extreme | 40.9% / 16.3% | 75.5% / 54.5% | 53.6% / 28.0% |

### Auto note source

| Tier | Charts | F1 ±50 ms | Grid F1 | Pauses/min | Jump | Rest IoU | Bar MAE | Bar bias | Bar r | Empty 1 s | Longest gap (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 9 | 0.39 | 0.39 | 14.55 / 8.61 | 0.58 / 0.60 | 0.33 | 1.17 | 0.27 | 0.36 | 0.14 / 0.22 | 3.11 / 7.12 |
| Normal | 10 | 0.49 | 0.50 | 8.15 / 7.19 | 0.52 / 0.53 | 0.27 | 1.49 | 0.29 | 0.43 | 0.09 / 0.19 | 2.36 / 5.39 |
| Hard | 10 | 0.54 | 0.55 | 7.10 / 5.91 | 0.55 / 0.48 | 0.26 | 1.85 | 0.40 | 0.43 | 0.07 / 0.14 | 1.81 / 4.98 |
| Extreme | 10 | 0.55 | 0.55 | 6.08 / 5.61 | 0.53 / 0.48 | 0.25 | 2.03 | 0.34 | 0.39 | 0.07 / 0.13 | 1.72 / 5.14 |
| Extra Extreme | 6 | 0.55 | 0.56 | 4.05 / 4.11 | 0.45 / 0.45 | 0.27 | 1.88 | 0.48 | 0.41 | 0.07 / 0.12 | 1.65 / 4.12 |

Hard failure patterns, ranked by positive excess jump

| Pattern | Bars | Action error | Generated-only pauses | Share of positive excess jump |
| --- | ---: | ---: | ---: | ---: |
| missing rest · multi-bar official rest | 46 | 203 | 2 (1.2%) | 5.7% |
| burst · voice active, slower syllables | 54 | 173 | 0 (0.0%) | 3.5% |
| hole · voice active, ≥3 candidate slots | 27 | 93 | 16 (9.7%) | 2.5% |
| burst · low voice | 27 | 88 | 0 (0.0%) | 2.4% |
| hole · low voice with energetic accompaniment | 26 | 69 | 16 (9.7%) | 1.9% |
| missing rest · single empty official bar | 19 | 75 | 0 (0.0%) | 1.3% |
| burst · fast syllable run | 9 | 27 | 0 (0.0%) | 1.0% |
| hole · sustained voice, ≤2 syllables | 8 | 21 | 6 (3.6%) | 0.9% |
| hole · gap of ≤2 bars between vocal bars | 2 | 5 | 2 (1.2%) | 0.2% |
| unflagged · fewer actions | 467 | 982 | 94 (57.0%) | 40.4% |
| unflagged · more actions | 350 | 502 | 11 (6.7%) | 23.6% |
| unflagged · equal action count | 301 | 0 | 18 (10.9%) | 16.5% |

### Vocals note source

| Tier | Charts | F1 ±50 ms | Grid F1 | Pauses/min | Jump | Rest IoU | Bar MAE | Bar bias | Bar r | Empty 1 s | Longest gap (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 9 | 0.45 | 0.45 | 16.62 / 8.61 | 0.73 / 0.60 | 0.38 | 1.03 | -0.29 | 0.38 | 0.30 / 0.22 | 5.59 / 7.12 |
| Normal | 10 | 0.48 | 0.48 | 13.93 / 7.19 | 0.68 / 0.53 | 0.35 | 1.52 | -0.77 | 0.43 | 0.25 / 0.19 | 5.91 / 5.39 |
| Hard | 10 | 0.51 | 0.51 | 13.93 / 5.91 | 0.70 / 0.48 | 0.32 | 2.20 | -2.04 | 0.42 | 0.25 / 0.14 | 5.91 / 4.98 |
| Extreme | 10 | 0.55 | 0.57 | 7.87 / 5.61 | 0.53 / 0.48 | 0.37 | 2.28 | -1.94 | 0.46 | 0.13 / 0.13 | 5.16 / 5.14 |
| Extra Extreme | 6 | 0.61 | 0.60 | 7.06 / 4.11 | 0.51 / 0.45 | 0.38 | 1.87 | -1.11 | 0.47 | 0.11 / 0.12 | 5.16 / 4.12 |

Hard failure patterns, ranked by positive excess jump

| Pattern | Bars | Action error | Generated-only pauses | Share of positive excess jump |
| --- | ---: | ---: | ---: | ---: |
| hole · voice active, ≥3 candidate slots | 58 | 252 | 46 (12.7%) | 5.2% |
| hole · low voice with energetic accompaniment | 82 | 325 | 37 (10.2%) | 4.2% |
| hole · voice active, <3 candidate slots | 52 | 239 | 19 (5.2%) | 2.5% |
| hole · sustained voice, ≤2 syllables | 44 | 168 | 15 (4.1%) | 2.0% |
| burst · fast syllable run | 7 | 16 | 0 (0.0%) | 0.6% |
| missing rest · single empty official bar | 1 | 4 | 0 (0.0%) | 0.3% |
| missing rest · multi-bar official rest | 1 | 4 | 1 (0.3%) | 0.3% |
| hole · gap of ≤2 bars between vocal bars | 8 | 41 | 3 (0.8%) | 0.1% |
| unflagged · fewer actions | 635 | 1597 | 213 (58.7%) | 58.4% |
| unflagged · equal action count | 279 | 0 | 10 (2.8%) | 13.3% |
| unflagged · more actions | 169 | 220 | 19 (5.2%) | 13.0% |


## What drives the Hard flow gap

1. **Smaller density deficits explain the largest share of excess jumps.** Bars with fewer actions than the reference that fall outside the strict hole threshold account for 58.5% and 58.4% of vocals-mode positive excess jump on dev and holdout, and 38.2% and 40.4% in auto. They contain 566 of 1,002 generated-only vocal pauses. Even equal-count bars contribute 14.5% and 13.3% of the vocal jump excess. Plan counts per phrase and space those actions within each bar. Use the one-second jump alongside bar-density correlation to evaluate placement inside the bars.
2. **Many vocal holes already have candidate slots.** The biggest flagged vocal jump category has 93 dev and 58 holdout holes during active voice despite at least three preselection candidates. These contribute 6.1% and 5.2% of positive excess jump and 118 generated-only pauses. A further 140 active-voice holes had fewer than three candidates, and 103 sustained-voice holes had at most two syllables. First allocate viable candidates across the phrase. Then test beat or eighth-note pulse candidates and holds for sustained or attack-poor passages, with the tier's spacing constraints.
3. **Energetic accompaniment can carry low-vocal bars.** There are 104 dev and 82 holdout vocals-mode holes with low voice and an energetic nonvocal stem. They contain 103 generated-only pauses. The narrower one-to-two-bar gap between active vocal bars accounts for 14 vocal holes. Evaluate accompaniment switching at phrase boundaries and inside short gaps using local stem energy and pulse. The independent ±20 ms control shows substantial timing support from melody/bass and drums as well as vocals in every tier. On holdout Hard, coincidence rates were 76.8% versus 47.8% on the shifted control for other/bass, 58.5% versus 20.6% for drums, and 41.8% versus 19.4% for voice.
4. **Auto fills deliberate rests and sometimes crowds sung bars.** Empty bars in multi-bar official rests gained 664 actions across 152 auto Hard bars. Those bars account for 9.0% and 5.7% of positive excess jump, the leading strict auto category on both splits. Auto's median duration in ≥1-bar Hard rests is 14.0 s and 14.9 s versus 40.1 s and 32.2 s official. The next strict auto category is bursts under active voice at slower syllable rates, with 179 bars and 606 extra actions. Fast syllable runs account for 21 auto and 17 vocals-mode flagged bursts across both splits. Give the planner an explicit rest state and a smooth local note budget. Test both against the same F1 and rest IoU metrics.

For Phase B, use the dev Hard official median of 6.76 pauses/min and 0.48 jump as calibration targets. The official dev 10th–90th percentile bands are 1.29–9.12 pauses/min and 0.35–0.59 jump. On holdout the bands are 2.23–10.59 and 0.34–0.63. The Hard acceptance comparison should improve on each mode's holdout rest IoU (0.26 auto, 0.32 vocals) and bar correlation (0.43 auto, 0.42 vocals) while preserving baseline F1 (0.54 auto, 0.51 vocals). Compare the gains across all five tiers.

## Run verification

The Hard attack-alignment median was within 20 ms on 18 of 20 dev songs and 8 of 10 holdout songs. The largest song median was 35.8 ms on dev and 20.7 ms on holdout. The dev rerun took 155 s with three workers, and the full warmed run took 94 s with six. The two dev aggregates matched exactly. The analysis used Whisper plus acoustic syllable fitting on 29 songs and acoustic syllable fitting on one. The headless synthetic test suite passed all 104 tests.

## Audio tempo refit

The 30-song before/after comparison used the same charts, source modes, seed, and style selection as the baseline. The before run used the warmed analysis cache at `82f3339`. The after run regenerated timing and sections from the same decoded audio and reused cached Demucs attacks, pitch, activity, and syllable measurements. The activity and intensity arrays used to rebuild sections were read at cache precision. An independent cold analysis of nine songs reproduced the grid audit and all 88 tier and mode comparison rows.

The official reference fits the phase of the PV DB BPM against the union of action times across available tiers. The steady cohort comprises the 27 songs with at least 90% of those times within 12 ms of a fixed 16th-or-triplet lattice. The raw-grid test uses unique Hard and Extreme actions within ±30 ms of a 16th or triplet slot on the detected timing map. A second pass shifts all official actions by one constant in the ±35 ms range. These two scores precede any audio-supported metadata overrides used for chart generation.

| Timing result | Before | After |
| --- | ---: | ---: |
| Dev PV DB BPM within ±1%, including half/double | 14/20 | 18/20 |
| Holdout PV DB BPM within ±1%, including half/double | 7/10 | 9/10 |
| Steady songs at the PV DB tempo or its octave | 20/27 | 27/27 |
| Steady songs with at least 97% of actions on the raw lattice | 15/27 | 25/27 |
| Steady songs with at least 97% of actions on the lattice after shifting | 18/27 | 27/27 |
| Songs with a single estimated segment | 14/30 | 29/30 |

All six dotted-quarter readings recovered the PV DB tempo. Two raw lattice failures have late official actions and both reach 100% with one offset. The one segmented result closely follows the official actions despite a dominant tempo mismatch against the PV DB tag. Three other charts previously suspected of needing a variable grid had complete reference fits in every tested window on a constant lattice at twice the tracked audio pulse.

The warmed baseline took 94 s with six workers. The after replay took 419 s with four workers, including mix feature extraction and section rebuilding. With one BLAS thread, tempo fitting alone took 0.070 → 0.096 s median CPU time over the sample and under 1 s on its 235 s recording. Both local acceptance recordings passed automatic tempo detection using fresh CPU Demucs analysis. The headless suite passed 108 tests.

Values below are before → after song medians. Count-based flow columns describe the generated charts. The official comparison values are in the preceding baseline tables. Hard onset F1 improved in all four split and source groups. Auto pauses and jump increased in each split, and vocal-mode pauses fell. Holdout Hard rest IoU increased in both modes.

### Dev

| Mode | Tier | F1 | Grid F1 | Pauses/min | Jump | Rest IoU | Bar MAE | Bar bias | Bar r | Empty 1 s | Longest gap (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| auto | easy | 0.49 → 0.51 | 0.49 → 0.51 | 16.48 → 17.35 | 0.68 → 0.72 | 0.34 → 0.32 | 1.24 → 1.06 | 0.04 → 0.06 | 0.31 → 0.31 | 0.15 → 0.15 | 2.41 → 2.45 |
| auto | normal | 0.56 → 0.60 | 0.56 → 0.60 | 10.88 → 12.26 | 0.56 → 0.60 | 0.31 → 0.34 | 1.44 → 1.26 | 0.13 → 0.10 | 0.43 → 0.38 | 0.10 → 0.11 | 2.00 → 2.25 |
| auto | hard | 0.60 → 0.61 | 0.59 → 0.61 | 7.02 → 10.30 | 0.50 → 0.62 | 0.29 → 0.31 | 1.83 → 1.62 | 0.01 → -0.05 | 0.48 → 0.45 | 0.07 → 0.09 | 1.96 → 2.03 |
| auto | extreme | 0.61 → 0.63 | 0.59 → 0.62 | 5.44 → 8.00 | 0.51 → 0.56 | 0.27 → 0.32 | 1.95 → 1.84 | 0.34 → 0.24 | 0.43 → 0.42 | 0.06 → 0.07 | 1.67 → 1.84 |
| auto | extra extreme | 0.60 → 0.63 | 0.60 → 0.63 | 4.69 → 6.61 | 0.47 → 0.52 | 0.27 → 0.33 | 1.88 → 1.92 | 0.39 → 0.39 | 0.44 → 0.43 | 0.06 → 0.07 | 1.64 → 1.93 |
| vocals | easy | 0.50 → 0.50 | 0.48 → 0.47 | 17.26 → 14.39 | 0.69 → 0.68 | 0.41 → 0.40 | 1.27 → 1.10 | -0.55 → -0.46 | 0.42 → 0.39 | 0.25 → 0.22 | 6.00 → 5.82 |
| vocals | normal | 0.54 → 0.54 | 0.53 → 0.54 | 14.23 → 11.61 | 0.60 → 0.59 | 0.43 → 0.44 | 1.39 → 1.25 | -0.84 → -0.62 | 0.54 → 0.50 | 0.20 → 0.18 | 5.82 → 5.64 |
| vocals | hard | 0.56 → 0.57 | 0.55 → 0.57 | 14.61 → 11.58 | 0.60 → 0.65 | 0.43 → 0.42 | 1.88 → 1.56 | -1.72 → -1.21 | 0.54 → 0.55 | 0.20 → 0.18 | 5.73 → 5.73 |
| vocals | extreme | 0.59 → 0.58 | 0.57 → 0.54 | 6.98 → 7.09 | 0.49 → 0.49 | 0.47 → 0.46 | 1.55 → 1.41 | -1.01 → -0.59 | 0.58 → 0.55 | 0.14 → 0.14 | 4.69 → 4.54 |
| vocals | extra extreme | 0.58 → 0.57 | 0.55 → 0.53 | 7.26 → 7.58 | 0.50 → 0.50 | 0.52 → 0.50 | 1.70 → 1.55 | -1.21 → -0.86 | 0.59 → 0.54 | 0.15 → 0.15 | 4.69 → 4.54 |

### Holdout

| Mode | Tier | F1 | Grid F1 | Pauses/min | Jump | Rest IoU | Bar MAE | Bar bias | Bar r | Empty 1 s | Longest gap (s) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| auto | easy | 0.39 → 0.43 | 0.39 → 0.43 | 14.55 → 15.74 | 0.58 → 0.76 | 0.33 → 0.32 | 1.17 → 1.17 | 0.27 → 0.22 | 0.36 → 0.36 | 0.14 → 0.16 | 3.11 → 2.34 |
| auto | normal | 0.49 → 0.55 | 0.50 → 0.55 | 8.15 → 12.73 | 0.52 → 0.66 | 0.27 → 0.30 | 1.49 → 1.35 | 0.29 → -0.04 | 0.43 → 0.38 | 0.09 → 0.11 | 2.36 → 2.16 |
| auto | hard | 0.54 → 0.62 | 0.55 → 0.62 | 7.10 → 11.32 | 0.55 → 0.62 | 0.26 → 0.27 | 1.85 → 1.51 | 0.40 → 0.30 | 0.43 → 0.44 | 0.07 → 0.10 | 1.81 → 2.06 |
| auto | extreme | 0.55 → 0.62 | 0.55 → 0.62 | 6.08 → 9.93 | 0.53 → 0.62 | 0.25 → 0.25 | 2.03 → 1.81 | 0.34 → 0.20 | 0.39 → 0.38 | 0.07 → 0.08 | 1.72 → 2.01 |
| auto | extra extreme | 0.55 → 0.64 | 0.56 → 0.63 | 4.05 → 8.79 | 0.45 → 0.62 | 0.27 → 0.26 | 1.88 → 1.66 | 0.48 → 0.41 | 0.41 → 0.31 | 0.07 → 0.07 | 1.65 → 2.17 |
| vocals | easy | 0.45 → 0.47 | 0.45 → 0.47 | 16.62 → 15.30 | 0.73 → 0.69 | 0.38 → 0.44 | 1.03 → 1.04 | -0.29 → -0.13 | 0.38 → 0.42 | 0.30 → 0.24 | 5.59 → 5.59 |
| vocals | normal | 0.48 → 0.52 | 0.48 → 0.52 | 13.93 → 12.75 | 0.68 → 0.63 | 0.35 → 0.34 | 1.52 → 1.31 | -0.77 → -0.48 | 0.43 → 0.45 | 0.25 → 0.19 | 5.91 → 5.08 |
| vocals | hard | 0.51 → 0.56 | 0.51 → 0.56 | 13.93 → 10.80 | 0.70 → 0.63 | 0.32 → 0.33 | 2.20 → 1.45 | -2.04 → -0.91 | 0.42 → 0.47 | 0.25 → 0.19 | 5.91 → 5.08 |
| vocals | extreme | 0.55 → 0.56 | 0.57 → 0.52 | 7.87 → 7.66 | 0.53 → 0.50 | 0.37 → 0.39 | 2.28 → 1.61 | -1.94 → -0.90 | 0.46 → 0.46 | 0.13 → 0.13 | 5.16 → 4.78 |
| vocals | extra extreme | 0.61 → 0.65 | 0.60 → 0.58 | 7.06 → 6.80 | 0.51 → 0.49 | 0.38 → 0.39 | 1.87 → 1.16 | -1.11 → -0.33 | 0.47 → 0.48 | 0.11 → 0.11 | 5.16 → 4.78 |
