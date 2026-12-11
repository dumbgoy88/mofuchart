# Testing

```sh
uv sync --locked --extra gui --extra demucs --extra lyrics
QT_QPA_PLATFORM=offscreen uv run --locked --extra gui --extra demucs --extra lyrics pytest -q
```

The tests create local synthetic WAVs with click trains, a 120-to-150 BPM transition, syncopation, a two-pitch sine melody, and silence. They check exact BPM and beat placement within 20 ms on the click fixtures. Synthetic stem attacks cover a competing dotted-quarter pulse, and a fractional-tempo track with a noisy middle checks drift and false tempo changes. The suite also exercises analysis caching and overrides, deterministic generation, difficulty ordering, native export and schema checks, validation failures, installation and safe uninstall in a temporary directory, and Steam VDF parsing.

The headless official-song benchmark has synthetic coverage for DSC flight changes, nonzero MUSIC_PLAY offsets, chord and chain handling, one-to-one onset matching, variable beat grids, rest overlap, flow metrics, and bar diagnostics. To run the local acceptance sample, use the official Steam installation and run:

```sh
export QT_QPA_PLATFORM=offscreen OPENBLAS_NUM_THREADS=1
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart benchmark \
  --game-dir '/path/to/Hatsune Miku Project DIVA Mega Mix Plus' --split all --jobs 2
```

Use `--split dev` during development, `--split holdout` for the held-out check, and `--songs 1,10` to run a subset of the selected split. `--prepare-only` warms the research cache. The benchmark defaults to CPU Demucs, Whisper `small`, style selection `auto`, and seed 0. Cold runs serialize the peak-memory pitch analysis stage while other workers separate, transcribe, or chart their songs. Increase `--jobs` for warmed reruns. The command prints the local report path under `~/.cache/mofuchart-research/benchmark/`.

## Tap guides

`tests/test_taps.py` checks press pairing, chords, slowed-playback time mapping, calibration, retaking a range, JSON round trips, and snapping (sounding 16ths, take spacing, no shared slots). `tests/test_tapping_gui.py` drives the Tap tab offscreen without playing audio: clock jitter, a half-speed take with latency correction and per-song saving, undo, calibration, and painting. `tests/conftest.py` keeps the forced-alignment model out of unit tests. Controller input was not tested with hardware.

## Slot planner

Rebuild the bundled model from the local Mega Mix+ installation and run both planners on the same audio-derived timing map.

```sh
export QT_QPA_PLATFORM=offscreen OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=3 MKL_NUM_THREADS=3
uv run --locked --extra gui --extra demucs --extra lyrics python tools/train_slot_model.py --additional 100 --jobs 2
for planner in legacy slots; do
  uv run --locked --extra gui --extra demucs --extra lyrics mofuchart benchmark \
    --split all --planner "$planner" --audio-grid-only --jobs 5
done
```

Both commands auto-detect the installation or accept `--game-dir`. Training accepts `--prepare-only` to warm the shared cache, `--cached-only` for a staged fit, and `--output` for a separate model file. Keep corpus audio and per-song comparisons in the research cache. `tests/test_slot_planner.py` covers feature order, mixed-tempo cell phase, template selection and joins, burst repair, evidence-supported gap repair, repeated-section blending, the beta loop and the bundled model.

Use `--additional 24` to rebuild the bundled fit. The local song comparisons in `output/planner-review/` use automatic audio timing, Whisper large-v3 and both note-source modes. The doggirl review uses the local lyric text from the acceptance run below. The comparison reads the installed editor charts and verifies their checksums before and after generation.

`tests/test_vocal_source.py` uses a synthetic vowel envelope and stem attacks to verify gain-independent gating with hysteresis, weak echo and unpitched drum rejection, and quarter-grid accompaniment fills in extended vocal gaps. It also checks Hard's one-face phrases, nested anchors, and source alignment on the five-tier ladder. The full suite passed 58 tests with Python 3.12, ffmpeg, both extras, and `QT_QPA_PLATFORM=offscreen`.

`tests/test_syllables.py` synthesizes pitched vowels with short gaps, legato glides, and an exponential reverb tail. It checks known and imprecise word spans, acoustic-only detection, melisma duration, lyric alignment, Japanese morae, analysis-cache keys, eighth-note Hard, and the syllable metrics. The Whisper tests use an in-memory stand-in and verify mono float32 PCM at 16 kHz. The full headless suite passed 67 tests.

`tests/test_motifs_and_grids.py` builds `Analysis` objects directly from synthetic attack lists at 120 BPM, so chart-engine rules can be checked without decoding audio. It verifies that each beat uses one grid (16ths or triplets, never both), that straight music gets no triplets below Extreme, and that a repeated chorus keeps its rhythm (Jaccard ≥ 0.9), at least 70% of its face relations, and its geometry, mirrored or rotated in some seeds and not in every one. It also checks that slides never share a timestamp with a face, never sit in a sung run, and that no face hit falls inside a slide chain. The evaluator's new flags (face during chain, sixteenth alternation below Extreme), ghost-note and stem-error metrics, and the listen grid are covered as well.

The acceptance run uses the local recording of 無重力で（ね！） by 惑世いと. To reproduce it on the development machine with the optional CPU backend installed, run:

```sh
uv sync --locked --extra demucs
uv run --locked --extra demucs mofuchart generate \
  '/home/dumbgoy/無重力で（ね！）- 惑世いと (Music Video) [UmSQgsqDb5g].opus' \
  --title '無重力で（ね！）' --artist '惑世いと' --composer '可ラッカ' \
  --separation demucs --difficulty all --seed 0 --out output --force
uv run --locked --extra demucs mofuchart validate 'output/無重力で-ね-4dc27fc8'
uv run --locked mofuchart evaluate 'output/無重力で-ね-4dc27fc8'
uv run --locked mofuchart export 'output/無重力で-ね-4dc27fc8' --format megamix --out 'output/無重力で-ね-4dc27fc8/megamix'
uv run --locked mofuchart export 'output/無重力で-ね-4dc27fc8' --format ppd --out 'output/無重力で-ね-4dc27fc8/ppd'
```

Without `--style`, generation compares eight profiles on the Extreme candidate and keeps the best ladder. Review `quality.md` for stem error, ghost notes, repeat measures and playability flags. Read `listen/<difficulty>.txt` as a listening proxy: each bar shows the chart on a 16th-slot lane above voice activity and raw vocal and drum attacks, then each note's position, motivating stem and pitch. Dense passages should sit on clusters of vocal attacks and rests on vocal gaps.

The acceptance folder stays in `output/`. The game format checks use the public serializer and real Workshop files. A headless attempt with the installed Steam build stopped at Steamworks initialization before it could load the chart. Live editor and gameplay verification remain open.

## Automatic tempo acceptance

Run automatic detection with the CPU separation backend on the two local recordings. The `analyze` command prints the inferred timing without installing or exporting anything.

```sh
export QT_QPA_PLATFORM=offscreen OPENBLAS_NUM_THREADS=1
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart analyze \
  '/home/dumbgoy/Music/mofuchart/doggirl anthem (Remix) [JxtZ6yQQ3ec].opus' --separation demucs
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart analyze \
  '/home/dumbgoy/無重力で（ね！）- 惑世いと (Music Video) [UmSQgsqDb5g].opus' --separation demucs
```

Expect a single tempo for each song, 188.000 BPM for doggirl anthem and 135.000 BPM for 無重力で（ね！）. Doggirl anthem's first nonnegative downbeat should be near 320 ms. Use `--json` to see the downbeat list. The first printed tempo start can be one bar earlier.

The official-song benchmark fits the phase of each track's PV DB tempo to the official action times at ±12 ms. It reports the tempo ratio and the percentage of unique Hard and Extreme actions within ±30 ms of the raw audio grid's 16th or triplet slots. The compensated score shows the best share after applying one constant shift to the official times within ±35 ms. The grid audit uses the audio analysis before any benchmark-only PV DB override. Keep detailed per-song results in the local research cache.

## Vocal-source acceptance run

The doggirl remake uses the existing 188 BPM beat grid and local audio. The original preview and background artwork were supplied from the previous export.

```sh
export QT_QPA_PLATFORM=offscreen
uv sync --locked --extra gui --extra demucs --extra lyrics
uv run --locked --extra gui --extra demucs --extra lyrics pytest -q
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart generate \
  '/home/dumbgoy/Music/mofuchart/doggirl anthem (Remix) [JxtZ6yQQ3ec].opus' \
  --title 'doggirl anthem (Remix)' --artist 'astrid, zombAe, milkypossum' --vocalist astrid \
  --note-source vocals --separation demucs --difficulty all --seed 3 --style technical --density 1.04 \
  --bpm 188 --offset 320 --lyrics output/syllable-acceptance/doggirl-lyrics.txt \
  --preview-image output/acceptance-before/vocal-mode/doggirl-anthem-Remix-14efc1f4/preview_image.jpg \
  --background-image output/acceptance-before/vocal-mode/doggirl-anthem-Remix-14efc1f4/background_image.jpg \
  --out output --force
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart validate output/doggirl-anthem-Remix-14efc1f4
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart evaluate output/doggirl-anthem-Remix-14efc1f4
for tier in hard extreme; do
  uv run --locked --extra gui --extra demucs --extra lyrics python tools/playfield_snapshots.py ph \
    output/doggirl-anthem-Remix-14efc1f4 "$tier" "output/snapshots/doggirl-syllables-$tier.png" \
    0.32,2.87,5.106,12.766,26.489,40.532,51.38,173.94
done
```

The lyric text file is local to the acceptance run. Omit `--lyrics` and choose a separate `--out` folder to compare transcription alone. Set `HF_HUB_OFFLINE=1` to reproduce the run with cached `large-v3`. Review the first 45 seconds in `listen/hard.txt` against the transcript and separated voice. An assigned note shows its timing difference in milliseconds. A dot indicates an omitted syllable. Inspect the headless Hard and Extreme playfield PNGs in `output/snapshots/`. Verify the installed `hard.json` with `cmp`.
