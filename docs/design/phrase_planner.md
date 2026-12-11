# Phrase rhythm planner (phase B design)

Status: draft. It gets calibrated against the official-song benchmark (phase A, `docs/research/benchmark_baseline.md`).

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
