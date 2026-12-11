# Phrase rhythm planner (phase B design)

Status: implemented behind `--planner slots`. The revised plan below supersedes the initial design. Benchmark calibration uses the fixed dev and holdout splits. [Phase A benchmark](../research/benchmark_baseline.md)

## Problem

Playtests report "waiting, then a spasm of notes, then waiting". Our Hard charts against 175 official MM+ Hard charts:

| | Official (median, p10–p90) | Ours |
|---|---|---|
| Pauses ≥1 s per minute | 5.0 (2.1–10.7) | 9–15 |
| 1 s density jump | 0.46 (0.33–0.63) | 0.61–0.77 |
| Longest gap | ~5 s (deliberate rests) | ~2 s |

`select_rhythm` (`src/mofuchart/generate/rhythm.py`) causes this structurally:

1. **Only measured attacks can become notes.** Vocal mode also drops instrument attacks outside vocal gaps of 2+ bars. Held vowels, breaths and short line gaps have no candidates, so they become holes.
2. **`activity_bias` amplifies local attack density on purpose.** It lets `local_goal` range from 0.30× to 1.85× on Extreme, so busy lines become bursts and quiet ones empty out.
3. **Greedy argmax by salience** fills high-scoring clusters (fast syllable runs) first. The flow penalties are soft and arrive late.

Official charters work the other way round. They decide a phrase's flow first (a steady pulse at the tier's grid), then decorate it with what the music offers. They switch between voice and accompaniment to keep the line going, and they rest deliberately where the song does.

## Design

Plan the chart per 2-beat cell (half a 4/4 bar). Planning has two stages, and both are learned from official charts on official songs.

### Stage 1: flow plan (how many notes per cell)

For each cell *c*, predict a target count n̂_c for the tier from audio features with a small regression (ridge or gradient boosting) fit on the official corpus:

- **Energy:** mix loudness, and each stem's energy and onset rate (vocals, drums, other, bass).
- **Vocals:** vocal activity and syllable count.
- **Structure:** section label and cluster, position in the section, distance to the next and previous section boundary.
- **Silence:** silence overlap.

Then smooth n̂ inside a phrase (a run of cells between musical boundaries). A phrase keeps a steady level, and changes happen at phrase and section edges. Next, add **deliberate rests**: cells where the regression predicts below a threshold become empty. The benchmark's rest-agreement metric calibrates that threshold, so long rests come from the music and not from missing candidates. Finally, scale the global level with the existing star-window loop.

### Stage 2: rhythm per cell (where the notes go)

Pick a rhythm template for each cell by dynamic programming over cells:

```
score(c, T) = Σ_{p∈T} evidence(c, p)
            − λ · (|T| − n̂_c)²
            + log P_tier(T)             # official template frequencies
            + log P_tier(T | T_prev)    # official template bigrams
            + ρ · [T == T_ref(c)]       # same template as this cell in the reference occurrence of a repeated section
```

- **Templates:** official 2-beat patterns at 12 ticks per beat, per tier. That means about 16–40 types for Easy to Hard and a few hundred for Extreme, each with an aggregate frequency. These are aggregate statistics, like `priors.py`, not per-song data.
- **Evidence per slot:** the best of the following, weighted by context:
  - a vocal syllable onset while singing (word starts and stressed syllables score higher);
  - a melody/"other" onset (full weight when nobody is singing, reduced while singing);
  - a drum or bass onset (downbeats and backbeats mostly);
  - a **pulse** value on beat and 8th positions whenever the music is sounding (not silent), so a held vowel or a busy instrumental can carry the flow even without a fresh vocal attack.

  The benchmark's "what do official charters follow" breakdown sets the weights per tier.
- **Holds:** a syllable or melody note sustained for at least 1 beat at a template position may become a hold that covers the following cells. A hold counts as flow, so the planner doesn't need to put notes there.
- **Nesting:** tier *k* must keep tier *k−1*'s positions (official ladders are nested, with buttons re-authored). This is a hard constraint in the DP; templates that drop an anchor aren't allowed.
- **Playability** (min gaps, jacks, bursts, 16th share) already holds within official templates. Only cell joins need checking, which is a transition mask.

Exact DP over all cells and templates is cheap: about 200 cells × 300² templates.

### Output

Each chosen slot becomes an `Event` with `source` ∈ {vocals, other, drums, bass, pulse}. Button assignment and layout stay as they are. The ghost check must accept `pulse` notes only while the music is sounding.

## Success criteria (dev and holdout)

- **Pauses ≥1 s per minute and the 1 s jump** sit inside the official p10–p90 band for every tier, near the median.
- **Rest IoU** improves on the baseline.
- **Onset F1 against the official chart** improves on the baseline for every tier.
- **The per-bar density curve correlates with the official curve** better than the baseline does.
- **Songs the user played** (doggirl anthem, 無重力で（ね！）): no holes during sung lines, no clumps, and vocal syllables still lead while singing.
- **Stars** stay in the current windows.

## Findings from the official-song study (2026-12-11)

These are local research results on 27 benchmark songs with a steady tempo, using grids fitted from official notes (constant pv_db BPM plus phase). Only aggregate numbers are recorded here. The scripts are in `~/.cache/mofuchart-research/tools/`: `slots.py`, `planner.py` and `study*.py`.

1. **Official 2-beat templates are simple.** Top-30 coverage: Easy 0.99, Normal 0.95, Hard 0.90, Extreme 0.84. Most patterns sit on the 8th lattice. Empty cells: Easy 21%, Normal 16%, Hard 12%, Extreme 11%. Per-cell counts change by at most 1 between consecutive cells 75–88% of the time. Identical templates rarely repeat back to back (mean run 1.25).
2. **The slot likelihood is the key signal.** P(official note | slot evidence) on Hard:
   - syllable on the beat or an 8th: 0.74–0.78, in sung and non-sung cells alike (the vocal-activity gate misses sung cells, while syllables are reliable);
   - drum and melody/bass onsets together on the beat: 0.44–0.51;
   - melody/bass alone on the beat: 0.25;
   - nothing on the beat or an 8th: 0.03–0.06.
   Official charts almost never place a note where there is no sound, so a "pulse" filler is wrong. Accompaniment coincidences are the real fill source.
3. **Per-cell count regression is weak** (holdout R² ≈ 0–0.23). Don't plan counts separately; let the slot model carry density.
4. **A logistic slot model** (grid class × evidence interactions plus ±2-beat and ±8-beat context: syllable/drum/melody density, energy, phrase starts), trained on dev and tested on holdout at the official note count:

   | Tier | F1 vs official | Pauses/min (official → ours) | 1 s jump (official → ours) |
   |---|---|---|---|
   | Hard | 0.60 | 6.8 → 7.5 | 0.53 → 0.46 |
   | Extreme | 0.62 | 6.6 → 7.9 | 0.47 → 0.46 |
   | Normal | 0.58 | 9.1 → 9.2 | 0.58 → 0.55 |
   | Easy | 0.47 | 8.5 → 11.3 | 0.59 → 0.57 |

   Current generator (its own grid): Hard F1 0.51–0.60, pauses 7–15/min.
5. **Strong DP smoothing hurts.** A count-change penalty of γ=0.6 gives 2.6 pauses/min (too even) and lower F1. Use γ≈0 and α≈0: the DP only constrains each cell to official templates and checks playability across cell joins. Flow comes from the slot model.

### Revised plan

- **Model.** Logistic slot model with the features in `planner.py` `design()`. Train it on as many official songs as practical, on official-fitted grids, excluding benchmark holdout songs from training. Commit the coefficients and the template vocabulary as aggregate parameters. Keep a second variant without syllable features for runs without the lyrics extra.
- **Inference.** Run on our own grid (the new lattice-fit tempo estimator). Per tier, pick per-cell templates by summed slot log-odds plus β·count. β comes from the existing star-window loop. Lower tiers' notes act as anchors: a bonus, not a hard constraint.
- **Output.** Sources are attributed from the evidence (syllable → vocals, etc.). Holds come from sustained syllables. Buttons and layout are unchanged.
- **Vocal mode** = an added log-odds bonus for syllable slots, not a separate pipeline.

## Implementation

The training command reads the local Steam archives and shares the benchmark's audio, Demucs, pYIN, stem-level and Whisper small caches. It fits a constant PV DB BPM on the union of decoded action timings, discards fits below 95% within 12 ms, and chooses the two-beat phase with the most on-beat hits. It reserves the benchmark holdout from all fitting and excludes PV 610 before decoding. Each tier fits the L2-regularized logistic objective on the 78 prototype features and again without syllable terms. The vocabulary stores aggregate counts through 98.5% of observed cells.

The shipped fit uses Steam build `11004484`, analysis v11, CPU Demucs htdemucs and CPU int8 Whisper small snapshot `536b0662742c02347bc0e980a01041f333bce120`. The model contains 18 dev and 24 additional training recordings, with nine qualifying holdout recordings reserved for calibration. The larger preparation attempt exhausted memory with five workers. The two-worker retry completed the smaller corpus. It used a local sparse Viterbi implementation of the same pYIN transitions, checked against librosa for exact pitch and voicing output. The documented command uses the standard librosa path.

At generation time, templates run on the analysis beat grid. The search constrains minimum intervals within and between cells. A second pass re-picks cells that violate rolling burst or peak limits, including windows that span several cells. A long internal gap may gain a one-hit template when strong syllable or coincident accompaniment evidence spans the gap. The grid masks silent slots in both modes. The normal button author assigns holds, chords and slides. The same layout routine retries a deterministic seed when a placement crowds the screen.

The packaged JSON records feature order, model version, fit date, per-tier song populations, 10-bin holdout calibration and official-grid template results at the official count. The separate headless benchmark measures the full generator on the audio grid and tunes beta by the generated star prediction. [Benchmark results](../research/slot_planner_results.md) · [Reproduction](../../TESTING.md)

### Model v2 changes (2026-12-11, after the doggirl review)

- **Syllable snapping.** Syllables used the stem-onset tolerance (0.6 tick, 16 ms at 188 BPM). Whisper/acoustic syllable estimates scatter by 20–45 ms, so most syllables never reached the model on fast songs. Each syllable now claims its single nearest 16th/triplet slot (σ 28 ms, limit 60 ms). A new `syl8` feature snaps each syllable to the nearest 8th within a 16th, which is how official Hard collapses fast lines. Holdout F1 at the official count: Easy 0.498→0.511, Normal 0.572→0.604, Hard 0.579→0.595, Extreme 0.602→0.617, Extra Extreme 0.678→0.688, with lower log loss on every tier.
- **Per-cell quotas instead of a global threshold.** The star window often allows far fewer notes than the model expects. Doggirl Hard: about 730 expected, 420–490 allowed. A global log-odds threshold then deletes whole passages of moderately likely slots (an instrumental drop) while sung lines keep every strong slot. Each cell now gets a quota of `exp(beta) · mean · (expected/mean)^1.5`, smoothed over three cells, with a squared penalty of weight 0.7. Beta remains the star-loop knob. Holdout at the official count: pauses per minute match official (Hard 6.0 vs 6.1, Extreme 5.8 vs 6.1). F1 is about 2 points below the threshold selector (Hard 0.576, Extreme 0.590), and 1 s jump is about 0.41 vs official 0.51, so density is slightly smoother than official.
- **Listen views undercount syllables.** `planner.events` attributes a slot to a syllable only within 16 ms, so listen views and `vocal_sourced_share` undercount syllable coverage. Measured at ±60 ms, doggirl Hard covers 52–62% of syllables, and about 90% of its notes sit on a syllable.

### Forced syllable alignment (2026-12-11)

The doggirl review found syllable times one syllable early through fast lines. Whisper word timestamps lead the voice by 100–500 ms there, and the span-based fit attached each syllable to the previous syllable's attack. Vocal-led charts therefore placed every note on the wrong syllable, even though about 90% of notes sat on some vocal attack. Syllables now come from CTC forced alignment of the transcript's letters against the vocal stem (`analysis/alignment.py`), tightened to the nearest attack. `syllable_times` pins aligned syllables within 25 ms instead of 60 ms. The slot model was fitted on span-based syllables, so a refit on aligned syllables is pending.
