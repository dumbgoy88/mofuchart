# Progress

The CLI generates a native Project Heartbeat song folder with five charted difficulties, converted local audio, Markdown and JSON reports, and a text "listen" grid per difficulty. It supports cached analysis, BPM and offset overrides, eight charting styles with automatic selection, deterministic seeds, batch generation, validation, an officialness evaluator calibrated on 1,054 official Mega Mix+ charts, **EXPERIMENTAL** Mega Mix+ and PPD exports, editable-library installation, safe uninstall, and Steam discovery.

## Learned slot planner

`--planner slots` scores syllables, stem attacks, energy and their context on the audio-derived beat grid. Each tier selects two-beat templates, checks playability across joins and adjusts the note budget against its star window. Repeated sections share evidence by bar, and the upper tier can reuse lower-tier slots. The vocals setting adds syllable emphasis while keeping accompaniment available through breaks. The fitted model includes a variant for analyses without syllables.

The local fit used 18 benchmark dev recordings and 24 additional official recordings. Nine held-out recordings met the model calibration grid threshold. The separate generator comparison uses all 30 benchmark songs. [Slot planner benchmark](docs/research/slot_planner_results.md)

## Tap guides

The GUI **Tap** tab records the notes a player taps along to the song, at full or reduced speed, from the keyboard or a controller (SDL via `pygame-ce`, polled on a background thread without a window). A metronome calibration removes the player's delay, measured through the same audio output. The playback clock is a median fit of the player's position reports to the wall clock. `mofuchart.taps` pairs presses with releases, merges presses within 35 ms into multis, and snaps taps to unique 16th or triplet slots near a sound. Inside covered ranges the slot planner allows only tapped slots. The target tier and above keep every tap within tier limits, with the player's buttons, multis and holds. Lower tiers get the model's own per-cell quota spread over the taps, so they thin a dense take like any busy passage.

## Official-song benchmark

`mofuchart benchmark` runs both note-source modes against 139 official charts from 30 local Mega Mix+ songs. The 20-song development set and 10-song holdout are fixed. The benchmark reads the Steam archives in place and stores extracted audio, analysis caches, and per-song reports under `~/.cache/mofuchart-research/`. The report includes onset and rest agreement, density and flow metrics, and bar strips that show where each chart places actions alongside measured voice activity, stem energy, and candidate counts. In the original holdout baseline, Hard vocals mode measured 13.93 pauses/min and 0.70 jump versus official 5.91 and 0.48. Hard auto measures 7.10 and 0.55, with a 1.81 s median longest gap versus 4.98 s official. The warmed full run took 94 s and the dev rerun took 155 s. [Benchmark baseline](docs/research/benchmark_baseline.md)

## Audio tempo and phase

Analysis v11 fits exact tempo to the weighted stem attacks, with refined mix attacks and HPSS available when using the mix alone. The fit tests dotted and octave interpretations of the tracked pulse. It checks local windows for evidence of a tempo change before introducing a new segment. Bar phase still comes from audio accents. The benchmark now measures raw tempo and grid alignment against locally decoded official action times, with a second lattice score after fitting a bounded constant shift. All 27 steady songs matched the tagged tempo or its octave, and 25 reached 97% lattice agreement before offset compensation. Holdout Hard F1 reached 0.62 in auto and 0.56 in vocals. [Benchmark results](docs/research/benchmark_baseline.md#audio-tempo-refit)

## Syllable-timed vocal charts

Vocal mode takes the sung words and their order from Whisper, then force-aligns each word's letters against the vocal stem (torchaudio MMS aligner, 20 ms frames). Each syllable then moves to the nearest vocal attack, at most 65 ms earlier or 35 ms later. Whisper's own timestamps ran one syllable early through fast lines (doggirl anthem: "get" at 27.58 s, sung at 28.08 s), so every note landed on the previous syllable. Words that fail to align keep the older Whisper-span fit, which combines word spans with vocal-band flux, energy dips, and pitch and voicing evidence. The analysis cache keeps separated voice and raw transcription. The v14 cache keeps the fitted syllable timing by audio, model, language override, and lyric text. English uses dictionary pronunciation and stress where available. Japanese reassembles Whisper's word fragments and counts morae. The acoustic detector also covers strong attacks in long gaps in the transcript.

The installed doggirl remake used CPU int8 large-v3, the supplied lyrics, the 188 BPM grid at 320 ms, and technical style at density 1.04. Seed 3 passed the layout checks at that density. The lyric-assisted version matched 98.4% of the supplied token sequence by sequence alignment, compared with 84.3% from the transcript alone. Hard word-start recall rose from 67.6% to 68.3%. Extreme and Extra Extreme syllable recall rose from 74.7% and 78.6% to 75.6% and 79.5%.

| Tier | Notes | Stars | Syllable recall | Note-on-syllable precision | Word-start recall | Drum capture | Officialness |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 304 | 3 | 37.7% | 100% | 41.9% | 1.7% | 75.9 |
| Normal | 418 | 4.5 | 51.3% | 100% | 57.3% | 2.9% | 83.1 |
| Hard | 520 | 5.5 | 63.9% | 100% | 68.3% | 5.8% | 76.5 |
| Extreme | 683 | 7.5 | 75.6% | 100% | 80.6% | 5.8% | 77.7 |
| Extra Extreme | 747 | 8.5 | 79.5% | 100% | 83.4% | 5.8% | 74.0 |

The chart detects 848 syllables and 747 word starts. The full eighth grid can reach 598 of those word starts within ±50 ms before selection, about 80%. Both upper tiers fell short of 90% syllable recall under the density, burst and phrase limits. Audio review used the separated stem's onset evidence and the first 45 seconds of the text report. The opening's second bark has an attack at 329 ms and a Hard note at 320 ms. The first detected syllable falls before the first playable chart slot. Listening and live playtesting remain open.

All tiers passed validation and the exported playability checks. Headless Hard and Extreme snapshots were reviewed at eight points including the opening and verse. The installer replaced `doggirl-anthem-Remix-14efc1f4`. `cmp` confirmed the installed Hard chart and all nine installed files matched the export by SHA-256.

The scratch run for 無重力で（ね！） used large-v3 with the Japanese override, the 135 BPM grid at 100 ms, vocal-focus style, and seed 1. It detected 488 syllables and 141 word starts. All tiers validated. Syllable recall was 52.7%, 65.2%, 65.4%, 94.3%, and 93.0% from Easy through Extra Extreme. Precision was 99.6–99.8%. Hard word-start recall was 64.5%. Hard and Extra Extreme were below their star targets at 4.5 and 7.5 stars. The installed Japanese folder retained its pre-install checksums.

## Earlier vocal-source remake of doggirl anthem (Remix)

The five-tier remake uses Demucs and the v9 analysis cache, with technical style, density 1, seed 0 and the same 188 BPM grid. The default source mix remains available through `--note-source auto`. Vocal mode uses the stem's own smoothed level to detect singing, rejects weak attacks and unpitched drum leakage, and charts legato pitch changes and sustained vowels. Hard uses straight eighth-note phrases with one face and has 22 holds, zero sixteenth gaps and zero crowding.

| Tier | Notes | Stars | Vocal-sourced | Instrumental fills | Drum capture | Ghosts | Officialness |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 305 → 289 | 3 → 3 | 39.3% → 99.3% | 0% → 0% | 2.6% → 1.6% | 0% → 0% | 73.9 → 76.1 |
| Normal | 415 → 398 | 4.5 → 4.5 | 40.2% → 99.5% | 0% → 0% | 2.6% → 1.6% | 0% → 0% | 81.4 → 79.8 |
| Hard | 494 → 495 | 5.5 → 5.5 | 37.0% → 99.2% | 0% → 0% | 5.1% → 4.0% | 0% → 0% | 79.7 → 77.6 |
| Extreme | 642 → 614 | 8 → 7.5 | 34.4% → 99.4% | 0% → 0% | 5.1% → 4.8% | 0% → 0% | 78.2 → 76.9 |
| Extra Extreme | 688 → 658 | 8.5 → 8.5 | 33.3% → 99.4% | 0% → 0% | 5.1% → 6.3% | 0% → 0% | 76.4 → 76.6 |

Note totals count both targets in chords and omit slide-chain links. Vocal-sourced notes have a motivating vocal-stem attack within ±50 ms. Legato pitch changes are counted separately as pitch evidence. The before figures were reproduced from v8 and checked against the original chart JSON. Drum capture uses each mode's vocal gate. The only quiet stretch over two bars was the closing fade after 194.1 s, with no eligible accompaniment attacks. Synthetic coverage verifies fills in active instrumental gaps.

All five tiers validate and have zero crowding and zero playability flags. Hard and Extreme were reviewed using offscreen snapshots. The remake replaced `doggirl-anthem-Remix-14efc1f4` in the Project Heartbeat editor library. All nine installed files match the export, including a byte-for-byte comparison of `hard.json`. The other installed song passed the pre-install checksums. Live playtesting and listening assessment of the separated vocal attacks remain open.

## Two-song acceptance run

In the earlier two-song run, both five-tier Project Heartbeat exports validated, and `mofuchart evaluate` reported zero playability flags across all ten charts. The installed files matched the exports by SHA-256 under the existing IDs `doggirl-anthem-Remix-14efc1f4` and `無重力で-ね-4dc27fc8`. Both used CPU Demucs and the v8 analysis cache. The game and GUI stayed closed during the headless run.

- **Tempo.** The remix tracks at **188.000 BPM in 4/4** with the first positive downbeat at **320 ms**. The old 126.488 BPM was the dominant segment of a 19-segment fallback. With a free offset for each trial, 126 and 126.5 BPM both had weighted beat-phase coherence below .009, versus .097 for 188 BPM. At 188 the eighth-note phase differed by 1.4 ms from the first to the last eighth of the recording. The selected bar phase had the strongest mean low-frequency attack of the four beat positions. 無重力で（ね！） fits **135.000 BPM** with the first positive downbeat at **100 ms** and 1.1 ms of eighth-note phase drift by the same test. Snapping now requires a new offset fit and at most 10 ms of added drift.
- **Structure and repetition.** The old 0–22.7 s intro grouping blurred several passages into a chorus cluster. The new 0–8.0 s opening has its own cluster, with recurring sections around 34.8 and 136.9 s, and around 51.4, 102.5 and 173.9 s. Clustering compares harmonic motion, spectral balance and vocal activity with every member of a candidate cluster. With a coherent beat lattice, repeat rhythm matching on the remix improved from 0–9% Jaccard to 96–100%. Three shared onsets within the same phrase on both sides are enough to compare a formation. The remix Easy has no repeat meeting that condition. Reused shapes also compete with spacing and approach clearance when choosing a layout.
- **Percussion and source attribution.** All tiers prefer supported vocal or melody attacks while the voice is active. Percussion fills spaces in the vocals and can mark strong downbeats. The previous ghost notes were mostly slots labeled as vocals from mix energy even when a vocal stem attack was farther than 50 ms. Candidates now use the measured stem for attribution and record legato pitch changes separately. The current exports have zero notes flagged by the assigned-source ghost metric.
- **Playfield.** Hard and Extreme snapshots were rendered offscreen and reviewed against *Just Be Friends* (pv_066, 128 BPM, the original tempo estimate) and *Marginal* (pv_012, 190 BPM). The remix's Hard targets in the outer 10% fell from 5 to 0 and Extreme from 16 to 0. Its Hard and Extreme screen crowding fell from 0.4% and 0.7% to 0%. Extreme chords keep 192 px between their two targets. The layout compares incoming paths using their actual approach angles, including within a phrase.

Before values come from the two prior exports at `eeb6c8a`. Onsets, repeat shapes and officialness are measured on both exports by the current evaluator. Drum-only capture counts strong drum attacks in sung passages without a nearby vocal attack. Ghost notes are from the audio-alignment reports generated with each export. Auto style moved from `classic-diva` to `technical` on the remix and from `denpa-chaos` to `vocal-focus` on 無重力で（ね！）.

### doggirl anthem (Remix)

| Tier | Onsets | Stars | Drum-only capture | Ghost notes | Repeat shapes | Officialness |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 284 → 305 | 3 → 3 | 17.9% → 2.6% | 2.1% → 0.0% | — → — | 78.1 → 73.9 |
| Normal | 387 → 413 | 4 → 4.5 | 20.5% → 2.6% | 3.4% → 0.0% | — → 3/3 | 72.1 → 81.4 |
| Hard | 485 → 486 | 5.5 → 5.5 | 20.5% → 5.1% | 3.5% → 0.0% | — → 7/8 | 76.6 → 79.6 |
| Extreme | 618 → 590 | 7.5 → 8 | 23.1% → 5.1% | 3.4% → 0.0% | 2/2 → 6/13 | 75.9 → 78.1 |
| Extra Extreme | 634 → 612 | 8 → 8.5 | 30.8% → 5.1% | 3.3% → 0.0% | 1/1 → 3/13 | 73.4 → 76.3 |

The earlier report showed no repeat shapes because it matched against the intro and required at least four shared onsets. The current evaluator finds a few three-onset matches even on that export.

### 無重力で（ね！）

| Tier | Onsets | Stars | Drum-only capture | Ghost notes | Repeat shapes | Officialness |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 297 → 282 | 3 → 3 | 11.4% → 2.3% | 1.4% → 0.0% | 3/3 → 3/3 | 85.2 → 82.6 |
| Normal | 409 → 385 | 4 → 4 | 27.3% → 20.4% | 1.0% → 0.0% | 20/21 → 12/12 | 79.7 → 80.5 |
| Hard | 508 → 480 | 5.5 → 5.5 | 38.6% → 31.8% | 1.0% → 0.0% | 16/21 → 13/14 | 80.5 → 80.9 |
| Extreme | 587 → 545 | 8 → 7.5 | 56.8% → 31.8% | 1.5% → 0.0% | 19/26 → 5/14 | 76.7 → 81.5 |
| Extra Extreme | 612 → 572 | 8.5 → 8 | 56.8% → 34.1% | 1.5% → 0.0% | 11/28 → 2/14 | 71.7 → 75.2 |

The first song's upper tiers use fewer onsets and repeat fewer formations after the stricter clustering. The new Extreme and Extra Extreme land at 2.82 and 2.96 onsets/s, near the official tier medians of 2.85 and 2.91.

Headless verification with Python 3.12 and ffmpeg used `uv sync --locked --extra gui --extra demucs` and `QT_QPA_PLATFORM=offscreen uv run --locked --extra gui --extra demucs pytest -q` (54 passed).

## Earlier acceptance run

- Title **無重力で（ね！）** · Artist **惑世いと** · Composer **可ラッカ**
- 193.51 seconds · 134.999 BPM · 4/4 · cached CPU Demucs htdemucs analysis (v7)
- Command: `uv run --locked --extra demucs mofuchart generate '<audio>' --title '無重力で（ね！）' --artist '惑世いと' --composer '可ラッカ' --difficulty all --separation demucs --out output/ --force`. Auto style now picks `denpa-chaos` at seed 0 (was `melody-focus`). Cached regeneration takes about 7 seconds (eight Extreme candidate ladders).
- `mofuchart validate` passes. `mofuchart export … --format megamix` (PV ID 9500) and `--format ppd` wrote `output/無重力で-ね-4dc27fc8/megamix` and `…/ppd`. The DSCs parse back with exactly the PH target count on every difficulty (286 / 440 / 598 / 715 / 903 including chain links). PPD marks equal the PH non-link notes (280 / 422 / 572 / 665 / 695), with each chain written as one extended slide mark. These exports date from engine v2 and were not regenerated after the playtest rework.

### Playtest rework (official playfield model)

The user loaded the v2 Hard chart in Project Heartbeat. They reported that the timing was decent but notes overlapped, it was harder than a typical Hard, and it charted every percussive peak. The engine now follows actual official Mega Mix+ charts. `docs/research/mm_official_layout.md` has aggregates over 1,042 official charts, with pv_610 excluded. The main findings:

- The path moves at a constant **192 px per beat** on every tier and tempo, across rests too.
- Phrases are straight, monotonic rows, 5:3 diagonals or columns on a 16 px grid. Turns and new rows come at rests.
- Targets that are on screen together almost never come within 100 px of each other.
- Hard changes face inside a phrase 3.9% of the time and across phrases 49%. The median Hard chart has no sixteenths and no slides, and 1.3% chords set wide and mirrored.

The layout, rhythm, buttons and star targets were rebuilt to match. The new chart is installed in `~/.local/share/Project Heartbeat/editor_songs/無重力で-ね-4dc27fc8` and has not been played since the rework.

Before is the playtested export (commit `1ec7bda`) and after is commit `5de6df8` plus the rim tweak. Both are measured with the current evaluator and `mofuchart.playfield`. Officialness changed between the two evaluators, so the before values here differ from the table below.

| Tier | Version | Onsets | NPS | Stars (regression) | 16th gaps | Chords | Slides | Crowded on screen | Straight turns | Face change in / across phrases | Drum-only hits charted | Officialness |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | before | 280 | 1.45 | 3 (2.79) | 0% | 0 | 3 | 6.8% | 100% | 15% / 6% | 11% | 67.2 |
| Easy | after | 297 | 1.53 | 3 (3.05) | 0% | 0 | 1 | 0% | 100% | 0% / 14% | 11% | 85.2 |
| Normal | before | 419 | 2.17 | 4.5 (4.30) | 0% | 3 | 8 | 16.5% | 92% | 17% / 11% | 20% | 53.3 |
| Normal | after | 409 | 2.11 | 4 (4.14) | 0% | 2 | 4 | 0% | 100% | 1% / 21% | 27% | 79.7 |
| Hard | before | 560 | 2.89 | 6.5 (6.36) | 9.3% | 12 | 19 | 17.5% | 80% | 23% / 29% | 43% | 56.3 |
| Hard | after | 508 | 2.63 | 5.5 (5.63) | 0% | 8 | 7 | 0% | 98% | 7% / 45% | 39% | 80.5 |
| Extreme | before | 617 | 3.19 | 8.5 (8.27) | 19.3% | 48 | 30 | 9.9% | 79% | 54% / 52% | 52% | 64.6 |
| Extreme | after | 587 | 3.03 | 8 (7.90) | 10.1% | 47 | 20 | 0% | 92% | 57% / 44% | 57% | 76.7 |
| Extra Extreme | before | 625 | 3.23 | 9 (8.78) | 18.6% | 70 | 113 | 13.0% | 77% | 63% / 66% | 50% | 61.6 |
| Extra Extreme | after | 612 | 3.16 | 8.5 (8.47) | 10.5% | 71 | 108 | 0% | 81% | 58% / 71% | 57% | 71.7 |

The official medians for comparison:

| Tier | Crowded on screen | Straight turns | Face change in / across phrases | 16th gaps (median / pooled) |
| --- | ---: | ---: | ---: | ---: |
| Hard | 0% | 93% | 3.9% / 49% | 0% / 3.0% |
| Extreme | 0.6% | 86% | 34% / 72% | 4.3% / 9.7% |

"Crowded on screen" is the share of onsets that have another target under 100 px away, at least one beat later in the rhythm, while both are on screen. "Drum-only hits charted" is the share of strong drum attacks in sung passages, with no vocal attack within 50 ms, that got a note. Path reversals are 0% on every tier, and the 5th-percentile nearest crowd distance is 152–165 px (official 187 px on Easy through Hard).

What changed:

- **Layout** (`layout/__init__.py`): one constant-speed path. Each phrase is scored over every entry jump, heading (horizontal, 5:3 diagonal or vertical) and optional bend against the official boundary-turn, heading, heatmap and rim priors. Gumbel sampling makes those priors come out at their official rates. Crowding is a hard constraint: pairs at least a beat apart keep 100 px, and closer pairs keep 75% of their timed spacing. Easy through Hard chords are wide mirrored pairs. Extreme and above stack the chord partner 192 px beside the path. Approaches come from the nearer screen side.
- **Rhythm**: vocal-led slot scoring. While the voice sings, Easy through Hard drop off-beat slots without vocal evidence. Instrumental stretches get a lower density share. Hard has no sixteenth subdivisions, and Extreme and above cap sixteenth gaps near 9%. Easy through Hard keep a steadier local flow. Star windows are centered on the official tier medians of the regression (2.9 / 4.2 / 5.6 / 7.7 / 8.3).
- **Buttons**: Easy through Hard change face with the official probability for the gap before each note (Hard: 4% after an eighth, 35% after one beat, 63% after 1.5–2 beats). AABB-style words stay on Extreme and above. Chord and slide shares moved to the median official chart.
- **Evaluator**: scores screen crowding, path reversals, monotonic phrases, within-phrase face changes and straight turns. `quality.md` gains a playfield table and percussion-following measures (sung notes off the vocal line, drum-only hits charted, top-10% mix peaks charted).
- **Tools**: `tools/official_layout_stats.py` aggregates the local official corpus. `tools/playfield_snapshots.py` renders 4-beat playfield panels (`uv run --locked --extra gui python tools/playfield_snapshots.py ph <folder> hard out.png 30,45,…` or `official pv_604 hard …`) into `output/snapshots/`.

### Before and after (chart engine v2 review fixes)

"Before" is commit `3426835`. Both rows are measured by the current `mofuchart evaluate` on the exported folders, so the playability checks and repeat measures are the same for both. Before, the old report showed officialness 78 / 76 / 72 / 73 / 66.

| Tier | Version | Onsets | NPS | Stars (regression) | Holds | Chords | Slides (chains) | 16th / triplet gaps | Line windows | Opening lines | Phrase p90 | Repeat rhythm Jaccard | Repeat shapes | Repeat button relations | Chain-face / fast-alt flags | Officialness |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | before | 282 | 1.46 | 3 (2.83) | 0 | 0 | 2 (0) | 0% / 0% | 100% | 100% | 2 | 0.62 | 0/0 | 89% | 0 / 0 | 78.4 |
| Easy | after | 280 | 1.45 | 3 (2.79) | 0 | 0 | 3 (1) | 0% / 0% | — | — | 2 | 0.85 | 0/0 | 97% | 0 / 0 | 80.3 |
| Normal | before | 385 | 1.99 | 4 (4.04) | 5 | 2 | 5 (0) | 0% / 0% | 59% | 62% | 4 | 0.70 | 2/9 | 76% | 0 / 0 | 75.8 |
| Normal | after | 419 | 2.17 | 4.5 (4.30) | 5 | 3 | 8 (2) | 0% / 0% | 82% | 89% | 3 | 0.92 | 7/7 | 93% | 0 / 0 | 76.6 |
| Hard | before | 524 | 2.71 | 6 (6.19) | 29 | 10 | 12 (3) | 9% / 4.6% | 54% | 53% | 7.4 | 0.76 | 2/11 | 76% | 3 / 12 | 64.4 |
| Hard | after | 560 | 2.89 | 6.5 (6.36) | 30 | 12 | 19 (4) | 9% / 0% | 68% | 97% | 6 | 0.96 | 15/22 | 90% | 0 / 0 | 83.1 |
| Extreme | before | 597 | 3.09 | 8 (8.09) | 58 | 46 | 21 (6) | 19% / 5.7% | 46% | 44% | 10 | 0.71 | 0/13 | 57% | 5 / 0 | 70.2 |
| Extreme | after | 617 | 3.19 | 8.5 (8.27) | 48 | 48 | 30 (8) | 19% / 0% | 67% | 97% | 7 | 0.96 | 14/23 | 83% | 0 / 0 | 80.4 |
| Extra Extreme | before | 677 | 3.50 | 9 (9.04) | 60 | 68 | 86 (21) | 21% / 5.8% | 40% | 41% | 13.3 | 0.71 | 1/13 | 68% | 39 / 0 | 52.2 |
| Extra Extreme | after | 625 | 3.23 | 9 (8.78) | 48 | 70 | 113 (33) | 19% / 0% | 64% | 100% | 6 | 0.97 | 15/23 | 84% | 0 / 0 | 76.1 |

Official references: Extreme line windows 68%, opening lines 88%, phrase p90 6 (ExEx 5), 16th gaps 9.8% (ExEx 8.2%), repeated-phrase shape reuse 64% with 3.2% exact buttons, ExEx slides +14.5 points over Extreme. "Repeat shapes" counts phrases in later occurrences of a section cluster that match the first occurrence's formation up to translation, scale, rotation and reflection. "Repeat button relations" is the share of consecutive matched note pairs whose same-or-different face relation is preserved. Exact phrase copies on Extreme and ExEx are now 0 of 23. Other measures from the same run:

- Every note now records the stem that motivated it. Median error to that stem's nearest raw attack is 11.0–11.7 ms. Ghost notes (no attack of the motivating stem within ±50 ms) are 0–0.2%. No notes fall in silence, and at most one note per chart is credited to the voice while it is inactive. The intro and outro have 11–17 voice-sourced notes each. Their vocal activity is about half the chorus level. Whether that is a vocal chop or Demucs bleed needs a listen.
- Holds sit on measured sustains. The median is 1.5–1.8 beats of stable pitch with no new strong attack of the same stem. 94–97% are vocal, and 90–100% are followed by another face, as in official hold-and-press play.
- No slide sits inside a sung syllable run. About 40–50% of slides start a phrase after a rest and about 60% end one. Chains end before the next action, so no face hit falls inside a chain.
- Target rows now follow the official heatmap's upper and lower bands. Extreme rows from y=180 to 900 are 26 / 16 / 23 / 34% against the official 26 / 20 / 22 / 32%. The old layout put about 65% of targets in the center rows. Lyrics sit below 900 px, which both layouts avoid.

### What changed

- **Per-beat grids.** Raw attacks vote for whether each beat is binary or ternary, and only that grid's slots become candidates. No beat mixes 2.33 with 2.75. Triplets are allowed on Extreme and above, and on Hard only when at least 25% of beats with off-beat material are ternary (official median triplet share is zero on every tier). Easy and Normal never chart them.
- **Motif memory.** After selection, later occurrences of a section cluster copy the first occurrence's bar and phase slots when the repeat has its own attack there. A repeat is skipped when its audio supports fewer than 60% of the reference slots. Lower-tier anchors are kept. Repeated phrases reuse their geometry deliberately at 40–75% by tier, either unchanged, mirrored or rotated. A repeat that is not reused gets a fresh shape. Faces are remembered per bar and phase, and each later occurrence applies one rotation or reflection of the controller diamond (identity on Easy and Normal, half the time on Hard).
- **Phrases.** A soft penalty and a hard cap at 2 × p90 + 1 use the official p90 phrase length. Layout phrases split only at rests of about one beat. A long stream split for screen space continues its heading. Curves develop after an opening line.
- **Extra Extreme** is now Extreme's sibling on Hard's anchors. It is capped at Extreme +0.15 NPS (official +0.10), so it differs through slides, chords and switches instead of extra density.
- **Buttons.** Same-face 16ths are allowed (jack threshold `min(JACK_MS, 0.235 beat)`, at least 85 ms). Hard keeps 16th figures, including any chord at their end, on one face. Words can return to earlier faces, giving ABAB at the official rate.
- **Stars.** The density loop accepts predictions from the official regression inside per-tier windows. Each window displays the middle of the band within the corpus density ceiling. Half stars round up (Python's `round` turned 8.25 into 8). At tier-median official features the regression gives about 2.9 / 4.2 / 5.6 / 7.7 / 8.3, so 6.5 and 8.5 need slightly denser charts than the official median.
- **Reports.** `quality.md` replaces the tautological raw alignment rate (every candidate is near an attack by construction) with stem error, ghost notes, silence and voice-gating counts, repeat measures and playability flags. `listen/<difficulty>.txt` shows each bar on a 16th-slot lane, with voice activity, raw vocal and drum attacks, and per-note position, motivating stem and pitch.

## Verification

- `uv run --locked --extra gui --extra demucs pytest -q` passes 48 tests. `tests/test_layout_paths.py` covers constant-speed straight phrases, no crowding of visible targets, chord geometry by tier, the new evaluator flags and a vocal-led Hard on a synthetic song with sixteenth-note drums. The run includes the GUI tests, which are maintained separately. `tests/test_motifs_and_grids.py` builds synthetic `Analysis` fixtures. It covers one grid per beat, no triplets below Extreme in straight music, rhythm, shape and button-relation reuse across a repeated chorus, slide and chord exclusivity with no face hit inside a chain, the new evaluator flags, ghost-note metrics and the listen grid.
- The listen grids for Hard and Extreme bars 20–28 show dense passages on clusters of vocal attacks, 16th pairs on one face on Hard, instrumental fills in vocal gaps (bar 28) and the 2.5-beat rest in bar 26 matching a vocal gap.

## Remaining weaknesses

- **16th share.** Hard now has 0% and Extreme and Extra Extreme about 10%, against an official pooled 9.7% and a median chart of 4.3%.
- **Rests only partly follow vocal gaps.** 62–64% of chart rest time falls where the voice is inactive, against 50% for sung sections overall. The chorus singing is nearly continuous, so most rests that the phrase-length rule requires have no vocal gap to land in. A breath-preference experiment gained one point and lowered the density-to-vocal-attack correlation (0.48 to 0.42), so it was reverted.
- **Flat peaks.** The 2 s peak-to-average ratio is 1.6–1.8 against 2.0–2.3 official. At 135 BPM, official peak densities need longer unbroken eighth runs than the phrase-length prior allows.
- **Buttons.** Hard changes face inside a phrase 7% of the time, against 3.9% official. Hold-face avoidance and remembered faces from repeated sections cause most of the extra changes. Consecutive phrase pairs do not yet mirror with a button swap as official charts often do.
- **Percussion following on Extreme.** Drum-only hits charted rose from 52% to 57% on Extreme, because higher tiers still accept instrumental slots while the voice sings. Strong drum hits that coincide with syllables are still charted on every tier, which is intended.
- **Analysis.** The intro and outro vocal activity cannot be confirmed by ear here. Section clusters, stars (regression MAE 0.53★) and Demucs onset strengths are heuristics.
- **Playtesting.** The reworked charts are installed in Project Heartbeat but have not been played yet. Mega Mix+ and PPD play remain unverified. The style auto-pick changes between near-tied profiles as the engine changes, so before/after comparisons mix profiles.
