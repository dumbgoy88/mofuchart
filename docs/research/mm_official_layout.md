# Official Mega Mix+ playfield layout

Aggregates over **1,042 official Mega Mix+ charts** (176 Easy, 244 Normal, 251 Hard, 251 Extreme, 120 Extra Extreme). pv_610 is excluded, and so are charts with fewer than 20 onsets. The charts were read from the local extraction of the user's install. No per-song note data is stored here.

The numbers come from `tools/official_layout_stats.py` (`uv run --locked python tools/official_layout_stats.py --json docs/research/mm_official_layout.json`). That script reduces each chart to onsets: simultaneous targets are grouped and chain links are dropped. It then applies `mofuchart.playfield.layout_metrics`, and `mofuchart evaluate` uses the same function on generated charts. Beats come from the corpus tooling's local tempo map. Positions are in the 1920 × 1080 editor space.

Each cell is the median chart value. Where shown, "p10–p90" is the spread across charts. "Pooled" weights every onset equally.

## Rules for the generator

1. **The path moves at a constant speed of 192 px per beat.** Step length divided by 192 × gap has a median of **1.00** for quarter-, half- and one-beat gaps on every tier. For two-beat gaps the median is 1.00–1.20. This holds at every tempo. The median distance for a half-beat step is 96 px on all five tiers and at every tempo from under 110 to over 170 BPM. A rest does not reset the speed either: from one phrase to the next, the jump is still about 1.0–1.12 × 192 px per beat (p90 1.4–1.8).
2. **Three step directions.** Half-beat steps are horizontal (96, 0) on Hard **61%** of the time, a shallow diagonal (80, 48) **29%** and vertical (0, 96) **8%**. Easy is 79 / 18 / 2%. Positions sit on a **16 px grid 93–100%** of the time and on a **48 px grid 65–86%**.
3. **Phrases are straight and monotonic.** Within a phrase (no rest of about one beat), **93% of Hard turns are perfectly straight** (Extreme 86%, Extra Extreme 78%). A phrase doubles back (turn over 135°) at a median rate of **0%** on Easy–Hard and 0.3% on Extreme. On Hard, **97%** of phrases with four or more onsets advance monotonically along their start-to-end direction (Extreme 91%).
4. **Turns happen at rests.** Across a rest of one to two beats, the next phrase keeps the same heading **40%** of the time on Hard. It reverses into a new row or lane (turn over 105°) **36%** of the time, bends by 15–75° **17%** and crosses at about 90° **7%**. Easy and Normal keep the heading 53–60% of the time. Rows are about **192 px** apart (Hard p10–p90 104–384 px).
5. **Phrase shapes.** Among phrases of four or more onsets on Hard, **44%** are rows, **21%** diagonals, **6%** columns and **29%** bent (a row that turns into a diagonal, or a bounce at the rim). The bent share rises to 34% on Extreme and 41% on Extra Extreme.
6. **Nothing crowds what is already on screen.** Take any two targets visible at the same time (flight about 4 beats, p10–p90 3.2–4.6) that are at least one beat apart in the rhythm. The median chart has **no such pair within 100 px** on Easy through Hard (Hard p90 3.0% of onsets, pooled 1.6%). Extreme is 0.6% (pooled 2.8%) and Extra Extreme 1.6% (pooled 4.3%). The fifth-percentile nearest distance for such pairs is **187 px** on Easy through Hard. When a phrase starts, it is a median **375 px** (p10 256 px on Hard) from the earlier notes still on screen.
7. **One face per phrase on Easy–Hard.** On Hard, the face changes between consecutive single notes inside a phrase **3.9%** of the time, against **49%** across a phrase boundary. **87%** of Hard phrases with three or more faces use a single face. Extreme changes 34% inside and 72% across, and only 21% of its phrases use one face.
8. **Face changes follow the gap before the note.** Probability that a single note changes face, by the gap before it:

   | Tier | ≤ 16th | 8th | dotted | 1 beat | 1.5–2 | longer |
   | --- | ---: | ---: | ---: | ---: | ---: | ---: |
   | Easy | 0% | 0% | 1.2% | 3.4% | 11% | 25% |
   | Normal | 0% | 0.4% | 5.7% | 10% | 34% | 62% |
   | Hard | 0.2% | 4.2% | 18% | 35% | 63% | 72% |
   | Extreme | 31% | 35% | 51% | 62% | 78% | 77% |
   | Extra Extreme | 59% | 42% | 59% | 66% | 78% | 73% |

   AABB-style changes on eighths begin at Extreme.
9. **Chords sit apart from the path below Extreme.** Normal and Hard chords are wide horizontal pairs with a median of **960 px** between targets (p10–p90 480–1440). **56%** of Hard chords mirror each other about the screen center (all Normal chords do), and none on Normal or Hard are within 200 px. Extreme and Extra Extreme chords are compact. **43–50%** are stacked within 200 px, with a median of 216–288 px and steps of 96 or 192 px, mostly vertical.
10. **Mechanic shares** (median chart, with the pooled share in brackets):

    | Tier | 16th gaps | Chords | Slides | Holds |
    | --- | ---: | ---: | ---: | ---: |
    | Easy | 0% (0.1%) | 0% (0%) | 0.1% (0.7%) | 0% (0%) |
    | Normal | 0% (0.6%) | 0.3% (0.4%) | 0% (1.6%) | 1.1% (1.2%) |
    | Hard | 0% (3.0%) | 1.3% (1.8%) | 0% (3.0%) | 4.6% (5.0%) |
    | Extreme | 4.3% (9.7%) | 6.9% (7.8%) | 0% (4.4%) | 8.6% (8.6%) |
    | Extra Extreme | 3.5% (8.2%) | 11% (11%) | 15% (16%) | 8.1% (8.0%) |

    The median Hard chart has no sixteenth gaps and no slides. Hard p90 is 11% sixteenths and 8% slides.

## Phrase timing

Splitting only at rests of 1.5 beats or more gives "lines" that cross one-beat rests. Hard lines have a median of **5 onsets over 2.5 beats** (p90 10.5 onsets over 6.25 beats). Of phrase starts, **61%** land on a beat on Hard (54–68% across tiers). The rest start off the beat, as a sung pickup would.

This study has no official audio, so it cannot measure directly how phrases line up with vocal phrases. An example is pv_604 Hard (135 BPM). Each layout phrase there is one sung phrase simplified to eighths and quarters. Of its first 200 gaps, 133 are half a beat, 44 one beat, 11 one and a half, 6 two and 5 three, with no sixteenths. Every rest of 1.5 beats or more starts a new row. Generated charts follow the same idea. The rhythm follows syllable onsets from the vocal stem, and phrase breaks fall where the voice rests.

## Definitions

- **Phrase**: run of onsets without a gap of 0.96 beats or more. **Line**: the same, split at 1.49 beats.
- **Straight turn**: turn under 5° between consecutive steps, where both gaps are under 0.96 beats and every onset involved is a single target.
- **Monotonic**: every step's projection onto the phrase's first-to-last vector is at least −1 px. Applies to phrases of four or more single targets.
- **Crowded**: an onset that has a later onset on screen at the same time, at least 0.99 beats later in the rhythm and under 100 px away. Two targets share the screen when the later target spawns, at hit time minus flight, before the earlier one is hit.
- **Entry distance**: distance from a phrase's first target to the nearest still-visible target of earlier phrases. The previous phrase's last target is excluded.
- **Chord geometry**: distance between the two targets of two-target onsets. "Mirror" means x₁ + x₂ is within 60 px of 1920 and |y₁ − y₂| ≤ 34 px.
