# MofuChart

MofuChart turns local music into five independently generated, Project DIVA-style difficulty charts for the Project Heartbeat editor. It runs locally on Linux and writes Ogg Vorbis audio, native song and chart JSON, and a quality report.

## Setup

Install `uv` and make sure `ffmpeg` is on your PATH. The following commands use a project virtual environment and a user-local Python 3.12.

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
uv python install 3.12
uv sync
```

For optional vocal, drum, bass, and other stems, run `uv sync --extra demucs`. The extra uses CPU PyTorch wheels on Linux. Demucs downloads its model on first use. The default `--separation auto` uses Demucs when installed and HPSS otherwise. Use `--separation hpss` to select the lightweight backend explicitly.

Add `--extra lyrics` alongside `--extra demucs` to estimate syllables from local Whisper transcription and the vocal stem. MofuChart uses CPU int8 inference, prefers a cached multilingual model, and downloads `small` on first use when needed. Whisper only finds the words and their order. Syllable timing comes from forced alignment of each word's letters against the vocal stem with torchaudio's MMS aligner (the `demucs` extra provides it), which downloads a 1.2 GB model on first use. The default without the extra estimates voiced syllables acoustically.

## Desktop studio (GUI)

```sh
uv sync --locked --extra gui --extra demucs --extra lyrics
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart-gui
```

Keep the extras you use in both commands. The studio always uses Demucs when installed. In **Vocals** mode, **Lyrics file** accepts a local UTF-8 text file. The model and language fields accept the same settings as the CLI. Mofu, the pixel puppy in the corner, shows whether it is idle, thinking, working, happy, or stuck. Dark mode is remembered between runs.

| Song studio (light) | Song studio (dark) |
| --- | --- |
| ![Song studio in light mode](docs/screenshots/studio-light.png) | ![Song studio in dark mode](docs/screenshots/studio-dark.png) |
| **Preview** | **Export & report** |
| ![Chart preview with holds and a slide chain](docs/screenshots/preview-dark.png) | ![Scores and Extreme candidate comparison](docs/screenshots/export-report.png) |

The screenshots use a synthesized test song.

**Song studio.** Drop in audio, fill in the title, artist, composer, creator, and vocalist (separate several names with `;`), and adjust the style and weights. `auto` compares eight styles for Extreme on songs of 24 seconds or more; only the sliders you move override them. `console` uses doubles and timed sustains. The format selector writes a Project Heartbeat song, optionally with an **Experimental** Mega Mix+ or PPD package inside it.

**Preview and editing.** The playfield shows approach paths, a clock-style judgement ring on each target, hold trails, slides, and slide chains.

- Space plays or pauses. Set A and B to loop a range.
- Drag a target to move it. A slide head carries its chain.
- Click empty space, then press W, A, S, D (△ □ × ○) or ← / → (slides) to add a note on the edit grid.
- `[` and `]` move the selected note along the grid. Delete removes it.
- **Save edits** writes the chart and keeps the previous files as `.bak`. **Revert** discards unsaved changes.

**Playtest** judges your key presses while the song plays: W A S D or I J K L for the four buttons, arrows for slides (hold the arrow through a chain). The windows are COOL ±30 ms, FINE ±70, SAFE ±100, SAD ±130, otherwise MISS. This is practice feedback from the studio and has not been checked against a game's judge.

**Regenerate a section.** Pick a section from the list or click its band on the timeline, choose a style, seed, and density, and press **Regenerate section**. Only that time range changes. Notes you added, moved, retimed, or deleted are marked and kept; clear **Keep my edits** to replace them too. New notes that would collide with kept ones are left out, and the status line says how many. This needs the original audio file. For a CLI export, load that audio in Song studio first; weight flags passed to the CLI are not recorded, so the section uses the style's own weights.

**Tap.** Chart a song yourself where the automatic chart gets it wrong. Press **Calibrate…** once and tap any button on each metronome click, so your reaction delay is removed from every tap. Then click a spot on the bar under the lane, choose a speed (100, 75, 60 or 50%, pitch kept), press **Tap from here**, and tap along:

- W A S D, I J K L or the arrow keys enter △ □ × ○. Space lets MofuChart choose the button.
- A controller works through SDL (`pygame-ce`, part of the `gui` extra): face buttons and the d-pad enter △ □ × ○ by position (north, west, south, east). Shoulder buttons and triggers are automatic.
- Set **Buttons** to **Automatic (any button)** to make every key and controller button just place a note, so you can alternate d-pad and face buttons on fast streams. MofuChart picks the buttons, and two keys pressed together still make a multi.
- Press two buttons together for a multi. Hold a button for a hold note. Esc stops. Presses pair by physical key, so overlapping presses on two keys for the same button still count as two notes.

Each take replaces the taps in the range it covered. **Undo take** restores the previous taps. Taps are saved per audio file under `~/.local/share/mofuchart/taps/`. **Generate with taps** charts with the slot planner. Each tap snaps to the nearest 16th or triplet slot that has a sound, keeping the spacing between your taps. In tapped ranges, only tapped slots get notes. The chosen difficulty and every one above it keep every tap that fits the tier's speed limits, with your buttons, multis and holds. Lower difficulties thin your taps and choose their own buttons. Untapped parts stay automatic. The CLI accepts the same file with `mofuchart generate … --taps FILE`.

**Export & report.** This tab shows the officialness score for each difficulty and the Extreme candidate comparison from `quality.json`. **Use selected as Extreme** replaces the Extreme chart only; the other difficulties stay as generated. You can also validate, convert to the experimental formats, and install to Project Heartbeat. Project Heartbeat is the verified format. Installing a Mega Mix+ mod is done from the CLI.

The studio keeps its edit marks and generation settings, including the path of your source audio, in `mofuchart-studio.json` inside the export folder. Install and format conversion leave that file out. Remove it before sharing a folder by hand.

## CLI

```sh
uv run mofuchart analyze '曲.opus'
uv run mofuchart generate '曲.opus' --title '曲' --artist 'アーティスト' --composer '作曲者'
uv run mofuchart --help
uv run mofuchart generate --help
```

Pass the extras you use to `uv run` so it retains them. You can also use `.venv/bin/mofuchart` directly.

Outputs go in `output/<title>-<audio-hash>/`. Use `--out` to choose the parent directory and `--force` to regenerate an existing output. Each song has `quality.md` and `quality.json`, plus `listen/<difficulty>.txt` text grids that place every bar's notes next to voice activity and raw vocal and drum attacks. To set a constant grid manually, use `--bpm 135 --offset 120`, where the offset is the first downbeat in milliseconds. `analyze --json` prints the cached analysis, with any overrides applied.

```sh
uv run mofuchart generate 'track.flac' --difficulty hard,extra-extreme --style vocal-focus --density 0.9 --seed 42
uv run --locked --extra demucs --extra lyrics mofuchart generate 'track.flac' \
  --separation demucs --note-source vocals --lyrics 'track.txt'
uv run mofuchart batch ./audio --out ./output --style classic-diva
uv run mofuchart validate ./output/SONG_ID
uv run mofuchart install ./output/SONG_ID
uv run mofuchart uninstall SONG_ID
uv run mofuchart cache list
uv run mofuchart steam
```

The eight styles set the default weights for vocal emphasis, instrumental emphasis, density, holds, slides, multi-notes, and complexity. Each weight accepts an override from 0 to 3. Use the same seed, audio analysis backend, and settings to reproduce the generated chart.

`--planner slots` uses a learned likelihood for each beat slot and arranges them in two-beat patterns from the official corpus. Its `auto` source mode uses detected syllables and accompaniment together. `--note-source vocals` adds emphasis to syllables, and either mode accepts `--lyrics`, `--vocal-model`, and `--vocal-language`. The planner uses a second fitted model when syllables are unavailable. [Planner design and training](docs/design/phrase_planner.md#revised-plan)

`--planner legacy` selects the original attack-based charting engine. In this planner, `--note-source vocals` requires Demucs, follows syllable onsets, and can turn sustained syllables into holds. Easy and Normal favor word starts and stress. Hard uses an eighth-note grid and one face per straight phrase. After two bars of vocal-stem quiet, the chart can add sparse accompaniment hits. The default `auto` uses the style's usual source mix.

Use `--vocal-model large-v3` to select a different model or pass a local Whisper model directory. `--vocal-language en` or `--vocal-language ja` overrides automatic language detection. English readings use pronunciation and stress when available. Japanese readings use kana morae. `--lyrics FILE` uses local line breaks and text to correct the transcript. In a batch it applies to every file in that invocation.

`quality.json` and `quality.md` report syllable recall, note-on-syllable precision, and word-start recall within ±50 ms of detected timing. Instrumental fills count toward the precision denominator. Each `listen/<difficulty>.txt` includes a lyric and timing view above the beat grids. The local analysis cache contains the separated voice and transcript measurements, and `listen/` can contain supplied lyrics. Share the validated song files or use the installer to copy the game files.

Install copies a validated song into Project Heartbeat's `editor_songs` directory. Use `--data-dir` if the game uses a custom content directory. Installation requires `--force` when a folder already exists. Uninstall uses a manifest and preserves files that were added or edited after install.

## Experimental Mega Mix+ and PPD exports

```sh
uv run mofuchart generate 'track.flac' --format megamix
uv run mofuchart generate 'track.flac' --format ppd
uv run mofuchart export ./output/SONG_ID --format megamix --out ./exports/megamix
uv run mofuchart export ./output/SONG_ID --format ppd --out ./exports/ppd
```

Both **EXPERIMENTAL** converters read local Project Heartbeat song folders, including editor-saved changes. With `generate`, look for the converted package inside the generated PH folder. Both package formats have been checked against reference files. Client loading and playback still need verification.

Mega Mix+ writes an audio-only DivaModLoader package under `megamix/mods/`. The exporter checks the detected installation for PV ID collisions and prints the chosen ID. Use `--pv-id` to select a different ID or `--game-dir` to select a particular installation. In stock FT, console doubles become taps and timed sustains become arcade holds.

```sh
uv run mofuchart install ./exports/megamix --format megamix --yes
uv run mofuchart uninstall MofuChart-PV9500 --format megamix --yes
```

Use the actual mod ID printed by export for uninstall. The installer refuses existing mod folders and PV IDs. Uninstall removes unchanged installed files and preserves local edits.

PPD writes score folders containing `data.ini`, difficulty-named `.ppd` files and `movie.ogg`. These folders go under PPD's configured songs directory. When a song has both Extreme and Extra Extreme, the export includes a second score folder whose Extreme slot contains Extra Extreme.

See [TESTING.md](TESTING.md) for checks and [FORMAT_RESEARCH.md](FORMAT_RESEARCH.md) for the verified file format.

## Experimental Project DIVA f Vita overrides

Use a local loose MMFE `rom/pv_db.txt` as the base. The default package targets retail `PCSE00326` and its `rom_patch/rom` override folder. Use `--layout repatch` for a legacy `MMFE21622/rom` package or `--title-id` to select a different title ID. `--unlock-record` adds an unlock record using the adjacent MMFE unlock table.

```sh
BASE=/path/to/PCSE00326/rom/pv_db.txt
uv run --locked --extra demucs mofuchart export ./ph-song --format diva-f \
    --pv-db "$BASE" --unlock-record --out output/ph-vita

uv run --locked --extra demucs mofuchart convert-megamix-to-f --mm-pv-id 1 \
    --game-dir '/path/to/Hatsune Miku Project DIVA Mega Mix Plus' \
    --pv-db "$BASE" --unlock-record --out output/mm-vita

uv run --locked mofuchart merge-diva-f output/ph-vita output/mm-vita \
    --pv-db "$BASE" --renumber --out output/merged-vita

uv run --locked mofuchart install output/merged-vita --format diva-f \
    --app-dir /path/to/PCSE00326 --yes
uv run --locked mofuchart uninstall PCSE00326 --format diva-f \
    --app-dir /path/to/PCSE00326 --yes
```

For loose Mega Mix+ mods, pass `--mod-dir /path/to/mod` and use `--mm-pv-id` to choose a song if the mod lists several. Official CPK conversion uses OpenSSL. `--pv-id` selects the destination PV ID in either export command. Conversion preserves supported visual script commands and uses a black background. See the [format notes](FORMAT_RESEARCH.md) for the offline checks and outstanding in-game verification.
