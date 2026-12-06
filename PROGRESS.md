# Progress

The CLI generates a native Project Heartbeat song folder with five charted difficulties, converted local audio, Markdown and JSON reports, and a text "listen" grid per difficulty. It supports cached analysis, BPM and offset overrides, eight charting styles with automatic selection, deterministic seeds, batch generation, validation, an officialness evaluator calibrated on 1,054 official Mega Mix+ charts, **EXPERIMENTAL** Mega Mix+ and PPD exports, editable-library installation, safe uninstall, and Steam discovery.

## Acceptance run

- Title **無重力で（ね！）** · Artist **惑世いと** · Composer **可ラッカ**
- 193.51 seconds · 134.999 BPM · 4/4 · cached CPU Demucs htdemucs analysis (v7)
- Command: `uv run --locked --extra demucs mofuchart generate '<audio>' --title '無重力で（ね！）' --artist '惑世いと' --composer '可ラッカ' --difficulty all --separation demucs --out output/ --force`. Auto style picked `melody-focus` at seed 0. Cached regeneration takes about 7 seconds (eight Extreme candidate ladders).
- `mofuchart validate` passes. `mofuchart export … --format megamix` (PV ID 9500) and `--format ppd` wrote `output/無重力で-ね-4dc27fc8/megamix` and `…/ppd`. The DSCs parse back with exactly the PH target count on every difficulty (286 / 440 / 598 / 715 / 903 including chain links). PPD marks equal the PH non-link notes (280 / 422 / 572 / 665 / 695), with each chain written as one extended slide mark. Nothing was installed. Client loading and live play remain unverified.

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

- `uv run --locked pytest -q` passes 43 tests, including the GUI tests maintained separately. `tests/test_motifs_and_grids.py` builds synthetic `Analysis` fixtures. It covers one grid per beat, no triplets below Extreme in straight music, rhythm, shape and button-relation reuse across a repeated chorus, deliberate mirrored or rotated geometry reuse, slide and chord exclusivity with no face hit inside a chain, the new evaluator flags, ghost-note metrics and the listen grid.
- The listen grids for Hard and Extreme bars 20–28 show dense passages on clusters of vocal attacks, 16th pairs on one face on Hard, instrumental fills in vocal gaps (bar 28) and the 2.5-beat rest in bar 26 matching a vocal gap.

## Remaining weaknesses

- **16th share stays high.** Extreme and ExEx have 19% 16th gaps against official 8–10%. Hard has 9% against 3%. The vocal line really uses many ta-ka-ta figures, and the mid-band star targets need about 3.2 NPS at 135 BPM. Once phrase rests are enforced, the extra notes become 16ths. Lowering the star targets to the official tier medians (Hard 6, Extreme 8) would reduce this.
- **Rests only partly follow vocal gaps.** 62–64% of chart rest time falls where the voice is inactive, against 50% for sung sections overall. The chorus singing is nearly continuous, so most rests that the phrase-length rule requires have no vocal gap to land in. A breath-preference experiment gained one point and lowered the density-to-vocal-attack correlation (0.48 to 0.42), so it was reverted.
- **Flat peaks.** The 2 s peak-to-average ratio is 1.6–1.8 against 2.0–2.3 official. At 135 BPM, official peak densities need longer unbroken eighth runs than the phrase-length prior allows.
- **Button words.** Hard words are 48% AAAA against 72%. ExEx "other" words remain above the prior.
- **Analysis.** The intro and outro vocal activity cannot be confirmed by ear here. Section clusters, stars (regression MAE 0.53★) and Demucs onset strengths are heuristics.
- **Playtesting.** Live Project Heartbeat, Mega Mix+ and PPD play remain unverified. The style auto-pick changes between near-tied profiles as the engine changes, so before/after comparisons mix profiles.
