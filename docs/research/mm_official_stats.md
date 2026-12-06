# Official Mega Mix+ chart statistics

The local Arcade databases yielded 1,054 official charts from 255 PV IDs, including 120 Extra Extreme charts. They contain 568,653 TARGET records, 513,256 action targets after omitting estimated chain links, and 482,762 playable onsets after grouping chords. The comparison set contains 873 chart references from 12 installed mod packs. [DSC format and corpus audit](mm_official_dsc_notes.md) · [Machine-readable priors and denominators](mm_official_stats.json)

## Density and sections

NPS counts playable onsets from MUSIC_PLAY to PV_END. Same-time actions form one onset, with a 2 ms grouping tolerance that did not change the official counts. A chain counts at its head. Peaks are maximum rates in sliding half-open windows. The density columns are chart medians except where marked p10–p90.

| Tier | Charts | Onsets/song | Raw TARGETs/song | Avg NPS | Avg NPS p10–p90 | Peak 2 s | Peak 4 s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Easy | 179 | 289 | 291 | 1.47 | 1.09–1.85 | 3.50 | 3.00 |
| Normal | 247 | 387 | 397 | 2.01 | 1.61–2.49 | 4.50 | 3.75 |
| Hard | 254 | 478.5 | 516 | 2.51 | 1.87–3.33 | 5.00 | 4.50 |
| Extreme | 254 | 540.5 | 629 | 2.85 | 2.09–3.82 | 6.50 | 5.75 |
| Extra Extreme | 120 | 544 | 835.5 | 2.91 | 2.15–3.92 | 7.00 | 6.00 |

| Tier | 2 s peak / average | 8 s p90 − p10 NPS | Final / first quarter NPS | Final / middle half NPS | Preview / remainder NPS |
| --- | --- | --- | --- | --- | --- |
| Easy | 2.32 | 1.38 | 1.38 | 1.01 | 1.18 |
| Normal | 2.17 | 1.74 | 1.27 | 0.97 | 1.15 |
| Hard | 2.04 | 1.93 | 1.10 | 0.91 | 1.13 |
| Extreme | 2.25 | 2.15 | 1.09 | 0.89 | 1.09 |
| Extra Extreme | 2.34 | 1.98 | 1.03 | 0.90 | 1.05 |

PV DB preview intervals are a highlight proxy. Their median onset density exceeds the remainder by 5–18% across tiers. The final quarter is usually denser than the first and often below the middle half. These statistics contain no verse/chorus labels or audio segmentation.

### Matched editions

| Comparison | Matched PVs | Earlier onsets within 20 ms of later | Same face mask at matched hits | Position shift at matched hits | Δ average NPS | Δ slide share |
| --- | --- | --- | --- | --- | --- | --- |
| Easy → Extreme | 179 | 100.0% | 21.3% | 378 px | 1.25 | +0.0 pp |
| Extreme → Extra Extreme | 119 | 99.8% | 21.8% | 457 px | 0.10 | +14.5 pp |

Each pair contributes one value. Position shift uses event centers. Each earlier onset matches its nearest later timestamp and a face mask records the simultaneous face buttons, with zero for slide-only onsets.

## Rhythm and phrase segmentation

Beat units refer to quarter notes. PV DB BPM is the default. A BAR_TIME_SET BPM is an alternate in a 16 s block if its local IOIs fit better. Flight durations do not set musical tempo. Phase fitting favors overall grid agreement, then whole beats and eighths. We use a 0.05-beat tolerance and require a block to have six onsets and 70% fit. This accepts 478,044 onsets (99.0%). IOI bins separately use 0.04-beat tolerance and the nearest listed class. An eighth gap is 0.5 beats and a sixteenth gap is 0.25.

| Tier | Quarter grid | Off eighth | Off sixteenth | Triplet | Other | IOI 1 beat | IOI ½ beat | IOI ¼ beat | IOI ⅓ or ⅔ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Easy | 66.9% | 20.2% | 4.4% | 6.5% | 2.0% | 37.1% | 13.3% | 0.1% | 0.8% |
| Normal | 59.9% | 26.1% | 5.7% | 6.4% | 2.0% | 38.4% | 25.8% | 0.7% | 1.8% |
| Hard | 52.7% | 31.1% | 7.5% | 6.7% | 2.0% | 26.2% | 41.9% | 3.0% | 3.1% |
| Extreme | 48.9% | 30.8% | 10.7% | 7.4% | 2.2% | 21.4% | 41.5% | 9.8% | 4.5% |
| Extra Extreme | 48.8% | 30.4% | 9.3% | 8.4% | 3.1% | 23.2% | 39.5% | 8.2% | 2.6% |

| Tier | Gaps ≥1 beat | Median rest gap (beats) | Singleton phrases | 4+ onset phrases | Phrase length p90 |
| --- | --- | --- | --- | --- | --- |
| Easy | 80.5% | 1.39 | 83.0% | 1.3% | 2 |
| Normal | 63.2% | 1.00 | 70.1% | 5.7% | 3 |
| Hard | 41.9% | 1.00 | 58.3% | 17.3% | 5 |
| Extreme | 34.3% | 1.00 | 55.2% | 21.4% | 6 |
| Extra Extreme | 37.7% | 1.00 | 57.7% | 18.6% | 5 |

A gap of 0.96 beat or more starts a new phrase, allowing 0.04 beat tolerance at the 1-beat cutoff. All tiers have a one-onset median phrase by this definition. These phrases describe local gestures. The JSON also includes rest, phrase span and IOI distributions for longer and unclassified gaps.

## Face buttons and chords

| Tier | △ | ○ | × | □ | Button change | 0 face buttons | 1 | 2 | 3 | 4 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Easy | 1.5% | 79.4% | 17.4% | 1.7% | 7.0% | 1.0% | 99.0% | 0.1% | 0.0% | 0.0% |
| Normal | 7.0% | 45.7% | 40.1% | 7.2% | 13.5% | 2.3% | 96.0% | 1.2% | 0.0% | 0.4% |
| Hard | 24.7% | 26.2% | 24.8% | 24.3% | 19.8% | 4.7% | 85.7% | 7.4% | 0.8% | 1.5% |
| Extreme | 23.8% | 24.7% | 26.0% | 25.5% | 43.9% | 6.2% | 56.9% | 24.7% | 5.9% | 6.3% |
| Extra Extreme | 23.0% | 24.1% | 26.7% | 26.2% | 51.0% | 18.8% | 43.5% | 25.5% | 5.6% | 6.7% |

Button frequency pools face targets. Change rate is the chart median over adjacent singleton face onsets, including across phrase gaps. The last five columns count distinct face identities across a phrase. Zero denotes slide-only phrases. The JSON includes full transition matrices and n-grams of lengths 2–6.

| Tier | Same-button run p90 | AAAA | AABB | ABAB | ○○×× | ○×○× | 4-gram samples |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Easy | 2 | 95.3% | 1.3% | 0.0% | 0.4% | 0.0% | 1,272 |
| Normal | 3 | 86.1% | 4.7% | 0.0% | 1.5% | 0.0% | 9,496 |
| Hard | 5 | 72.0% | 9.5% | 0.2% | 1.1% | 0.0% | 35,329 |
| Extreme | 3 | 20.3% | 23.5% | 7.8% | 2.4% | 0.7% | 48,133 |
| Extra Extreme | 3 | 11.2% | 21.7% | 15.2% | 2.4% | 1.5% | 15,227 |

Words are consecutive singleton face hits within one phrase, with letter names assigned on first appearance. Chords and slides break the word. AABB can be any two same-button pairs, optionally moving along a four-point line or arc.

| Tier | Chord | 3+ actions | HOLD | Slide | Chain head | Two slide actions |
| --- | --- | --- | --- | --- | --- | --- |
| Easy | 0.0% | 0.0% | 0.0% | 0.8% | 0.2% | 0.0% |
| Normal | 0.7% | 0.2% | 1.2% | 1.6% | 0.4% | 0.0% |
| Hard | 2.3% | 0.5% | 5.0% | 3.0% | 0.8% | 0.0% |
| Extreme | 8.9% | 1.0% | 8.6% | 4.4% | 1.2% | 0.3% |
| Extra Extreme | 12.7% | 1.7% | 7.9% | 16.1% | 4.9% | 1.2% |

Of 24,638 chords, 21,213 have two actions, 994 have three and 2,431 have four. Among 19,956 two-face chords, ○×, ×□, △○ and △□ make up 80.2%. These are neighboring face buttons. There are 1,257 two-direction slide chords and zero onsets with both a face-button action and a slide action, after excluding chain continuations.

In the fitted note grid, chords account for 5.6% of quarter-grid onsets and 4.3% of off-eighth onsets. The script bar proxy below requires one BAR_TIME_SET at the PV DB BPM and at least 70% fit to its straight sixteenth grid. This supplies a script phase. Audio downbeat identity remains uncertain.

| Tier | Proxy charts | Chord rate at script bar marker | Chord rate at other onsets |
| --- | --- | --- | --- |
| Easy | 26 | 0.0% | 0.0% |
| Normal | 38 | 1.9% | 0.5% |
| Hard | 41 | 4.2% | 1.0% |
| Extreme | 40 | 11.2% | 6.5% |
| Extra Extreme | 17 | 16.3% | 10.7% |

## Holds and slides

HOLD encodes an optional bonus hold start. For an independent-button duration proxy, we stop at the next hit on that button, PV_END, or five seconds. Player release and hold stacking can change the result. Intervening face, slide, chord and another-hold categories can overlap. [Arcade gameplay mechanics](https://projectdiva.wiki/wiki/Game_Mechanics_%28Arcade%29)

| Tier | Hold buttons | Median available beats | Any intervening action | 5 s available | Median intervening onsets | Slide share of intervening |
| --- | --- | --- | --- | --- | --- | --- |
| Easy | 12 | 8.33 | 0.0% | 100.0% | 0.00 | — |
| Normal | 1,751 | 9.95 | 58.1% | 44.4% | 3.00 | 2.8% |
| Hard | 7,821 | 8.17 | 62.7% | 35.0% | 4.00 | 3.7% |
| Extreme | 15,882 | 7.50 | 80.6% | 23.5% | 5.00 | 4.7% |
| Extra Extreme | 7,314 | 7.50 | 80.4% | 22.8% | 5.00 | 17.2% |

Same-direction chain records are grouped by positive successive hit gaps above 2 ms and at most the longer active flight divided by 12, limited to 120–280 ms plus 3 ms tolerance. There are 6,401 inferred directional chains, with a median 9 targets over 1.00 beat. The p25–p75 spans 5–12 targets and 0.50–1.40 beats. The p90 duration is 2.00 beats. The first record is the action, subsequent records are links, and concurrent directions are measured separately. [Project Heartbeat chain importer](https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L354-L408)

## Spatial grammar and flight

The position histogram pools raw target centers, including chain links. Each cell below is the percentage of all TARGETs in that screen region. The JSON has counts and maps by difficulty and star.

| Y band / X bin | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0–180 px | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |
| 180–360 px | 0.0% | 2.1% | 2.8% | 4.2% | 4.3% | 4.5% | 4.2% | 2.9% | 2.0% | 0.2% |
| 360–540 px | 0.1% | 1.7% | 2.2% | 2.8% | 2.2% | 2.4% | 2.8% | 2.2% | 1.7% | 0.2% |
| 540–720 px | 0.0% | 1.6% | 2.4% | 3.2% | 3.0% | 3.1% | 3.3% | 2.5% | 1.6% | 0.2% |
| 720–900 px | 0.0% | 2.2% | 3.3% | 5.0% | 5.6% | 5.8% | 5.3% | 3.6% | 2.4% | 0.3% |
| 900–1080 px | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% |

All official centers are in bounds and 0.36% are in the outer 10% of either axis. Median nearest side and top/bottom margins are 672 and 336 px, with p10 at 288 and 216 px. The largest row share is y=720–900 px. Consecutive action landmarks use chord centroids. The pooled fit is distance_px ≈ 505 × gap_seconds^0.942 over nonzero distances and 30 ms–2 s gaps, with log-space R² 0.696. The table gives median px distances within beat-gap bins.

| Tier | .20-.35 | .35-.65 | .65-.96 | .96-1.5 | 1.5+ |
| --- | --- | --- | --- | --- | --- |
| Easy | 61 | 96 | 187 | 192 | 384 |
| Normal | 57 | 96 | 144 | 192 | 387 |
| Hard | 48 | 96 | 144 | 192 | 413 |
| Extreme | 48 | 96 | 144 | 192 | 419 |
| Extra Extreme | 48 | 96 | 144 | 192 | 431 |

For centroid vectors at least 15 px long, 58.1% of turns are 0–20°, 15.8% are 20–60°, 12.8% are 60–120°, and 13.3% are 120–180°. For consecutive singleton positions at least 15 px apart, the incoming approach-origin bearing is within 30° of the previous-to-current movement direction in 1.6% of pairs, and within 30° of its opposite in 4.5%.

The median approach distance is 1,200 px and flight time is 1,481 ms. 59.7% of TARGETs are within 0.15 nominal beats of 4 beats, and p10–p90 is 3.33–4.57 beats. The unconstrained pooled fit flight_ms ≈ 801 + 1.864 × beat_period_ms has R² 0.38. Typical raw amplitude is 500 and frequency is nonzero at 90.4% of targets, mostly ±2.

### Formation estimates

A line has turns ≤20° and ≥92% endpoint progression. A square uses four approximately equal edges including closure with turns within 20° of right angles. A zigzag alternates signed turns of 20–160°. Our arc/circle detector uses consistent turn direction, a circle fit with radius variation ≤17%, and limited step variation. A circle requires five points, at least 155° cumulative turn and near closure. Four-event windows use singleton onsets. Five-event windows require four singleton onsets and can use one chord centroid. Mirrored pairs are an independent check on two-action onsets using an axis through screen center, midpoint tolerance of 30 px, and cross-axis tolerance of 34 px.

| Tier | 4-event windows | Line | Arc | Zigzag | Square | Circle in 5-event windows | Mirrored chord pairs |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Easy | 1,272 | 72.8% | 16.3% | 1.3% | 0.0% | 0.0% | 0.0% |
| Normal | 9,590 | 74.3% | 12.3% | 2.2% | 0.2% | 0.1% | 55.3% |
| Hard | 36,142 | 73.3% | 13.9% | 2.2% | 0.2% | 0.1% | 55.6% |
| Extreme | 51,146 | 67.9% | 13.1% | 5.2% | 0.3% | 0.2% | 23.9% |
| Extra Extreme | 19,670 | 57.6% | 17.1% | 8.4% | 0.1% | 0.1% | 26.1% |

Lines account for 88.1% of eligible first four-onset windows at phrase starts and 68.4% of all eligible windows. Of 3,799 phrase starts with 4+ onsets in the script-grid subset, 17.6% align to a four-beat marker and 7.5% to an eight-beat marker. These rates measure gap-defined phrase starts. Authored formation boundaries and musical measures remain uncertain.

## Repeated rhythm and variation

A candidate has at least five onsets and two distinct consecutive gap values, quantized to 1/24 beat. Each compares to the most recent section with identical relative rhythm at least eight beats earlier. We measure gap phrases and nonoverlapping 8- or 16-beat blocks on the inferred song-wide grid. Block bar phase is ambiguous and chart signatures do not establish repeated audio. Button matching compares face masks and slide direction. Shape matching centers and scales centroid positions, with normalized RMSE ≤0.18. It tests original orientation before axis reflections, then rotation.

| Scope | Matched repeats | Share of eligible | Exact buttons | Same shape | Mirrored | Rotated | Varied |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Gap phrases | 4,388 | 46.2% | 10.6% | 18.5% | 29.4% | 18.4% | 33.8% |
| 8-beat blocks | 15,318 | 33.0% | 16.0% | 6.7% | 14.5% | 13.2% | 65.5% |
| 16-beat blocks | 3,987 | 13.9% | 16.0% | 5.1% | 8.9% | 5.5% | 80.5% |
| Easy gap phrases | 54 | 35.5% | 72.2% | 31.5% | 44.4% | 11.1% | 13.0% |
| Normal gap phrases | 477 | 46.4% | 35.0% | 22.2% | 34.0% | 17.2% | 26.6% |
| Hard gap phrases | 1,395 | 48.6% | 12.3% | 19.3% | 30.8% | 19.3% | 30.6% |
| Extreme gap phrases | 1,827 | 45.7% | 3.2% | 17.3% | 27.9% | 18.8% | 36.1% |
| Extra Extreme gap phrases | 635 | 43.7% | 4.6% | 16.1% | 26.0% | 16.9% | 41.1% |

Extreme reuses the exact button sequence in 3.2% of matched gap phrases. In 63.9% of matches the geometry is the same, reflected or rotated. Easy reuses exact buttons in 39 of 54 matches. This provides separate priors for repeat rhythm, geometry and face choices.

## Star bins and regression

| Stars | Charts | Median onsets | Avg NPS | Peak 2 s | Peak 4 s | Chord | HOLD | Slide |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1.0 | 17 | 157 | 0.83 | 2.00 | 1.75 | 3.3% | 1.7% | 5.5% |
| 1.5 | 17 | 251 | 1.14 | 3.00 | 2.50 | 0.0% | 0.0% | 1.3% |
| 2.0 | 51 | 281 | 1.39 | 3.50 | 3.00 | 0.0% | 0.0% | 0.9% |
| 2.5 | 26 | 279.5 | 1.65 | 3.50 | 3.25 | 0.0% | 0.0% | 0.7% |
| 3.0 | 52 | 313.5 | 1.57 | 3.50 | 3.25 | 0.2% | 0.4% | 1.1% |
| 3.5 | 34 | 333 | 1.66 | 3.75 | 3.25 | 0.3% | 0.4% | 1.3% |
| 4.0 | 100 | 368.5 | 1.87 | 4.00 | 3.75 | 0.6% | 1.3% | 1.2% |
| 4.5 | 55 | 355 | 1.94 | 4.50 | 3.75 | 0.8% | 1.6% | 2.0% |
| 5.0 | 92 | 421 | 2.12 | 4.50 | 4.00 | 1.2% | 3.2% | 1.4% |
| 5.5 | 54 | 439.5 | 2.27 | 5.00 | 4.38 | 1.3% | 3.2% | 2.4% |
| 6.0 | 90 | 465.5 | 2.48 | 5.00 | 4.50 | 2.3% | 5.2% | 2.2% |
| 6.5 | 65 | 479 | 2.55 | 5.00 | 4.75 | 2.9% | 6.3% | 3.1% |
| 7.0 | 68 | 504.5 | 2.73 | 5.50 | 5.00 | 4.9% | 8.1% | 2.4% |
| 7.5 | 67 | 495 | 2.57 | 6.00 | 5.25 | 6.2% | 8.0% | 7.0% |
| 8.0 | 107 | 535 | 2.83 | 6.00 | 5.50 | 9.0% | 8.8% | 6.9% |
| 8.5 | 77 | 593 | 3.10 | 7.50 | 6.25 | 11.3% | 7.4% | 10.2% |
| 9.0 | 42 | 664 | 3.63 | 8.00 | 7.25 | 11.4% | 6.3% | 9.9% |
| 9.5 | 25 | 703 | 3.64 | 9.00 | 8.00 | 12.5% | 6.2% | 10.8% |
| 10.0 | 15 | 811 | 4.30 | 10.50 | 9.00 | 13.7% | 5.8% | 12.2% |

OLS fits 1,043 charts. Five folds hold out whole PV IDs across all editions. Out-of-fold R² is 0.906, MAE 0.53★ and RMSE 0.67★, with 54.9% within half a star. The training-tier mean baseline gives R² 0.867 and MAE 0.63★. In-sample R² is 0.911. Within-tier held-out R² is −0.03 for Easy and 0.47 for Extreme. Correlated predictors and approximate beat phase affect the coefficients.

| Feature | Coefficient |
| --- | --- |
| Intercept | 0.03739 |
| avg nps | +1.35081 |
| peak 2s nps | +0.04306 |
| peak 4s nps | +0.10757 |
| offbeat fraction | +0.74550 |
| sixteenth fraction | +1.18535 |
| triplet fraction | -0.66200 |
| multi fraction | +2.57241 |
| hold fraction | +9.93468 |
| slide fraction | +1.37672 |
| button change rate | +3.17725 |

Use NPS directly and fractions on 0–1 scales. Offbeat includes classified eighth, sixteenth and triplet positions, with denominators restricted to accepted grid blocks. Multi, hold and slide use all playable onsets. See the JSON for per-star distributions and fit scores.

## Installed custom-song comparison

| Tier | References | Median average NPS | Median 2 s peak | Chord share | HOLD share | Slide share |
| --- | --- | --- | --- | --- | --- | --- |
| Easy | 78 | 1.35 | 3.50 | 0.0% | 1.1% | 3.0% |
| Normal | 91 | 1.94 | 4.00 | 0.8% | 1.8% | 3.1% |
| Hard | 235 | 2.65 | 5.50 | 2.9% | 3.7% | 5.9% |
| Extreme | 402 | 3.14 | 7.00 | 12.3% | 6.2% | 10.0% |
| Extra Extreme | 67 | 3.20 | 7.50 | 15.7% | 7.1% | 16.1% |

The comparison retains the mod authors’ stars and includes one chart used by two PV entries. It covers 872 distinct database-referenced chart files across 12 packs. Twenty unreferenced files and one referenced PV-only script are outside this comparison. Four files have the console version word with verified FT command bodies, including two with commands after the first END. The packs include ports and authored charts.

## Reproducing the measurements

The scripts and inputs are in ~/.cache/mofuchart-research/official/. Run python extract.py, OPENBLAS_NUM_THREADS=1 python analyze.py, OPENBLAS_NUM_THREADS=1 python supplement.py, then python report.py there. The scripts use NumPy, PyCryptodome, and adjacent Project Heartbeat and DSC Studio source checkouts cited in the format notes. The generated aggregate is aggregate_final.json.
