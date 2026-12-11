# MofuChart

MofuChart turns your own music files into Project DIVA-style rhythm game charts. It analyzes a song locally (beats, sections, vocals and drums), then writes five charts from Easy to Extra Extreme, each generated separately. Results are written as a ready-to-play [Project Heartbeat](https://github.com/EIRTeam/Project-Heartbeat) song, with experimental exports for Mega Mix+, PPD and Project DIVA f on the Vita.

It runs entirely on your machine (Linux, Python 3.12, ffmpeg). No audio leaves it.

| Song studio | Preview | Export & report |
| --- | --- | --- |
| ![Song studio in dark mode](docs/screenshots/studio-dark.png) | ![Chart preview with holds and a slide chain](docs/screenshots/preview-dark.png) | ![Scores and Extreme candidate comparison](docs/screenshots/export-report.png) |

<sub>Screenshots use a synthesized test song.</sub>

## Highlights

- **Five difficulties, eight styles.** Each tier is generated on its own and checked against statistics from the official Mega Mix+ charts, with an "officialness" score per difficulty.
- **Vocal-led charting.** Optional Demucs stem separation, Whisper transcription and forced alignment place notes on sung syllables. A lyrics file can correct the transcript.
- **Desktop studio.** Preview, drag-to-edit, playtest with a COOL/FINE/SAFE judge, and regenerate a single section without losing your edits.
- **Tap mode.** Tap along on a keyboard or controller where the automatic chart is wrong. MofuChart snaps your taps to the music and charts around them.
- **Reproducible.** The same audio, seed and settings give the same chart. Analysis is cached, so changing chart settings is fast.

## Output formats

| Format | Status | What you get |
| --- | --- | --- |
| Project Heartbeat | **Verified** | Song folder with Ogg Vorbis audio and native song and chart JSON. Can be installed into the editor library |
| Mega Mix+ | Experimental | DivaModLoader mod (audio only) |
| PPD | Experimental | Score folders with `data.ini`, `.ppd` charts and `movie.ogg` |
| Project DIVA f (Vita) | Experimental | `rom_patch` override folder for retail `PCSE00326` with MMFE. The playlist builder is on the [`vita-f`](https://github.com/dumbgoy88/mofuchart/tree/vita-f) branch |

Experimental formats have been checked against reference files. Loading and playback in each game still need confirming. See [FORMAT_RESEARCH.md](FORMAT_RESEARCH.md).

## Download (AppImage)

The easiest way to run MofuChart on Linux is a single AppImage from the [latest release](https://github.com/dumbgoy88/mofuchart/releases/latest). It includes Python, every dependency and ffmpeg, so there is nothing else to install.

| File | Size | Includes |
| --- | --- | --- |
| `MofuChart-<version>-x86_64.AppImage` | ~530 MB | Everything: studio, Demucs stem separation, Whisper lyrics |
| `MofuChart-lite-<version>-x86_64.AppImage` | ~265 MB | Studio and charting without the AI extras (HPSS separation, acoustic syllables) |

```sh
chmod +x MofuChart-*.AppImage
./MofuChart-0.1.0-x86_64.AppImage                       # open the studio
./MofuChart-0.1.0-x86_64.AppImage generate song.flac --title 'Song' --artist 'Artist' --composer 'Composer'
./MofuChart-0.1.0-x86_64.AppImage --help                # every CLI command works the same way
```

With no arguments it opens the studio. With arguments it runs the command line, so read `uv run mofuchart …` in this README as `./MofuChart….AppImage …`. Models for the full edition download on first use, as below.

If it complains about FUSE, install your distribution's `fuse` package or run it with `--appimage-extract-and-run`. To get a menu entry, use a tool such as Gear Lever or AppImageLauncher.

## Run from source

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh   # if you don't have uv
uv python install 3.12
uv sync --locked

uv run mofuchart generate 'song.flac' --title 'Song' --artist 'Artist' --composer 'Composer'
```

The song is written to `output/<title>-<audio-hash>/`. Open `quality.md` there for the report, or install it into Project Heartbeat:

```sh
uv run mofuchart install ./output/SONG_ID
```

### Optional extras

| Extra | Adds | Notes |
| --- | --- | --- |
| `gui` | Desktop studio (PySide6) and controller input (pygame-ce) | |
| `demucs` | Vocal, drum, bass and other stems; torchaudio's MMS aligner | CPU PyTorch wheels on Linux. Models download on first use (the aligner is 1.2 GB) |
| `lyrics` | Whisper transcription and syllable readings for English and Japanese | Use together with `demucs`. Downloads the `small` model on first use unless a multilingual model is cached |

```sh
uv sync --locked --extra gui --extra demucs --extra lyrics
```

Pass the same extras to `uv run` (or use `.venv/bin/mofuchart` directly), or uv will remove them.

Without `demucs`, separation falls back to lightweight HPSS (`--separation auto` picks for you). Without `lyrics`, voiced syllables are estimated acoustically. With both, Whisper only finds the words and their order. Syllable timing comes from aligning each word's letters against the vocal stem.

## Desktop studio

```sh
uv run --locked --extra gui --extra demucs --extra lyrics mofuchart-gui
```

Mofu, the pixel puppy in the corner, shows whether the studio is idle, thinking, working, happy or stuck. Dark mode is remembered between runs.

### Song studio

Drop in audio, fill in the title, artist, composer, creator and vocalist (separate several names with `;`), and adjust the style and weights. `auto` compares eight styles for Extreme on songs of 24 seconds or more. Only the sliders you move override them. `console` uses doubles and timed sustains. In **Vocals** mode, **Lyrics file** accepts a local UTF-8 text file. The studio always uses Demucs when it is installed. The format selector writes a Project Heartbeat song, optionally with an experimental Mega Mix+ or PPD package inside it.

### Preview and editing

The playfield shows approach paths, a clock-style judgement ring on each target, hold trails, slides and slide chains.

| Key | Action |
| --- | --- |
| Space | Play or pause. Set A and B to loop a range |
| Drag | Move a target. A slide head carries its chain |
| W A S D (△ □ × ○), ← → (slides) | After clicking empty space, add a note on the edit grid |
| `[` `]` | Move the selected note along the grid |
| Delete | Remove the selected note |

**Save edits** writes the chart and keeps the previous files as `.bak`. **Revert** discards unsaved changes.

### Playtest

Plays the song and judges your presses: W A S D or I J K L for the four buttons, arrows for slides (hold the arrow through a chain). Windows are COOL ±30 ms, FINE ±70, SAFE ±100, SAD ±130, otherwise MISS. This is practice feedback only and has not been checked against a game's judge.

### Regenerate a section

Pick a section from the list or click its band on the timeline, choose a style, seed and density, and press **Regenerate section**. Only that time range changes. Notes you added, moved, retimed or deleted are marked and kept. Clear **Keep my edits** to replace them too. New notes that would collide with kept ones are left out, and the status line says how many.

This needs the original audio. For a CLI export, load that audio in Song studio first. Weight flags passed to the CLI are not recorded, so the section uses the style's own weights.

### Tap

Chart a song yourself where the automatic chart gets it wrong.

1. Press **Calibrate…** once and tap any button on each metronome click, so your reaction delay is removed from every tap.
2. Click a spot on the bar under the lane, choose a speed (100, 75, 60 or 50%, pitch kept), and press **Tap from here**.
3. Tap along:
   - W A S D, I J K L or the arrow keys enter △ □ × ○. Space lets MofuChart choose the button.
   - A controller works through SDL. Face buttons and the d-pad enter △ □ × ○ by position (north, west, south, east). Shoulder buttons and triggers are automatic.
   - Set **Buttons** to **Automatic (any button)** to make every key and controller button just place a note, so you can alternate d-pad and face buttons on fast streams. Two keys pressed together still make a multi.
   - Press two buttons together for a multi. Hold a button for a hold note. Esc stops.

Each take replaces the taps in the range it covered, and **Undo take** restores the previous taps. Taps are saved per audio file under `~/.local/share/mofuchart/taps/`.

**Generate with taps** snaps each tap to the nearest 16th or triplet slot that has a sound, keeping the spacing between your taps. In tapped ranges only tapped slots get notes. The chosen difficulty and every one above it keep every tap that fits the tier's speed limits, with your buttons, multis and holds. Lower difficulties thin your taps and pick their own buttons. Untapped parts stay automatic. On the CLI, use `mofuchart generate … --taps FILE`.

### Export & report

Shows the officialness score for each difficulty and the Extreme candidate comparison from `quality.json`. **Use selected as Extreme** replaces only the Extreme chart. You can also validate, convert to the experimental formats, and install to Project Heartbeat. Installing a Mega Mix+ mod is done from the CLI.

> [!NOTE]
> The studio keeps its edit marks and settings, including the path of your source audio, in `mofuchart-studio.json` in the export folder. Install and format conversion leave it out. Remove it yourself before sharing a folder by hand.

## Command line

```sh
uv run mofuchart --help
uv run mofuchart analyze 'song.opus'                 # analyze and cache; --json prints it
uv run mofuchart generate 'song.opus' --title … --artist … --composer …
uv run mofuchart batch ./audio --out ./output --style classic-diva
uv run mofuchart validate ./output/SONG_ID
uv run mofuchart evaluate ./output/SONG_ID           # compare with official Mega Mix+ chart stats
uv run mofuchart install ./output/SONG_ID            # --data-dir for a custom PH folder
uv run mofuchart uninstall SONG_ID
uv run mofuchart cache list
uv run mofuchart steam                               # find supported game installs
```

Useful `generate` options:

| Option | Effect |
| --- | --- |
| `--difficulty hard,extra-extreme` | Generate only some tiers |
| `--style vocal-focus`, `--density 0.9` | Pick one of the eight styles and override its weights (each 0–3) |
| `--seed 42` | Reproduce a chart exactly (with the same audio, backend and settings) |
| `--bpm 135 --offset 120` | Force a constant grid; offset is the first downbeat in ms |
| `--out DIR`, `--force` | Choose the parent output folder; regenerate an existing song |
| `--format megamix` / `ppd` | Also write an experimental package inside the PH folder |
| `--taps FILE` | Use taps recorded in the studio |

Styles set default weights for vocal emphasis, instrumental emphasis, density, holds, slides, multi-notes and complexity.

### Planners

- **`--planner slots`** uses a learned likelihood for each beat slot and arranges notes in two-beat patterns taken from the official corpus. Its `auto` source uses detected syllables and accompaniment together. `--note-source vocals` weights syllables more. When syllables are unavailable it uses a second fitted model. [Planner design and training](docs/design/phrase_planner.md#revised-plan)
- **`--planner legacy`** is the original attack-based engine. Its `--note-source vocals` needs Demucs, follows syllable onsets, and can turn sustained syllables into holds. Easy and Normal favor word starts and stress. Hard uses an eighth-note grid and one face per straight phrase. After two bars without vocals it can add sparse accompaniment hits.

### Vocals and lyrics

```sh
uv run --locked --extra demucs --extra lyrics mofuchart generate 'track.flac' \
  --separation demucs --note-source vocals --lyrics 'track.txt'
```

- `--vocal-model large-v3` picks another Whisper model, or a local model directory.
- `--vocal-language en|ja` overrides language detection. English uses pronunciation and stress. Japanese uses kana morae.
- `--lyrics FILE` corrects the transcript with your text and line breaks. In `batch` it applies to every file in that run.

### What's in an output folder

- The Project Heartbeat song: audio, song metadata and one chart per difficulty.
- `quality.md` / `quality.json`: officialness scores, syllable recall, note-on-syllable precision and word-start recall (±50 ms). Instrumental fills count toward the precision denominator.
- `listen/<difficulty>.txt`: text grids with each bar's notes next to voice activity and raw vocal and drum attacks, plus a lyric timing view.

`listen/` can contain the lyrics you supplied, and the local analysis cache holds separated voice and transcript data. Share the validated song files or use the installer rather than copying the whole folder.

Install copies a validated song into Project Heartbeat's `editor_songs`. It needs `--force` if the folder exists. Uninstall uses a manifest and keeps files added or edited after install.

## Experimental exports

### Mega Mix+ and PPD

```sh
uv run mofuchart export ./output/SONG_ID --format megamix --out ./exports/megamix
uv run mofuchart export ./output/SONG_ID --format ppd --out ./exports/ppd
```

Both converters read a local Project Heartbeat song folder, including changes saved in the editor.

**Mega Mix+** writes an audio-only DivaModLoader package under `megamix/mods/`. It checks the detected install for PV ID collisions and prints the chosen ID. Use `--pv-id` to choose one and `--game-dir` to pick an install. In stock FT, console doubles become taps and timed sustains become arcade holds.

```sh
uv run mofuchart install ./exports/megamix --format megamix --yes
uv run mofuchart uninstall MofuChart-PV9500 --format megamix --yes   # use the ID export printed
```

The installer refuses existing mod folders and PV IDs. Uninstall removes unchanged files and keeps your local edits.

**PPD** writes score folders for PPD's configured songs directory. When a song has both Extreme and Extra Extreme, a second score folder puts Extra Extreme in the Extreme slot.

### Project DIVA f (Vita)

Writes override files for retail `PCSE00326` with MMFE's ROM, starting from a local loose MMFE `rom/pv_db.txt`. Songs can come from Project Heartbeat folders or from Mega Mix+ (official PVs or loose mods), and several packages can be merged into one.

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
```

- `--layout repatch` writes a legacy `MMFE21622/rom` package. `--title-id` sets another title ID.
- `--unlock-record` adds a row to the adjacent MMFE unlock table.
- `--pv-id` chooses the destination PV. For a loose Mega Mix+ mod pass `--mod-dir`.
- Conversion keeps supported PV script commands and uses a black background.

For a one-command playlist build that installs into Vita3K and pushes to a real Vita over FTP, use the [`vita-f`](https://github.com/dumbgoy88/mofuchart/tree/vita-f) branch.

## Development

```sh
uv sync --locked
uv run --locked pytest -q
```

Tests need ffmpeg and generate their audio from synthetic signals. Code lives in `src/mofuchart/`, with analysis, difficulty, layout and each format writer kept separately testable.

| Document | Contents |
| --- | --- |
| [TESTING.md](TESTING.md) | Checks and acceptance runs |
| [FORMAT_RESEARCH.md](FORMAT_RESEARCH.md) | Each file format, the sources it was checked against, and what is still unverified |
| [ROADMAP.md](ROADMAP.md) / [PROGRESS.md](PROGRESS.md) | Plans and progress notes |
| [docs/design/](docs/design/) | Planner design |
| [AGENTS.md](AGENTS.md) | Repository rules |

Keep copyrighted audio, game files, generated exports, model weights and cached analysis out of Git. `.gitignore` covers the usual cases.

### Building the AppImage

```sh
packaging/appimage/build.sh          # full edition, written to dist/
packaging/appimage/build.sh --lite   # without Demucs and Whisper
```

The script needs uv, curl and `readelf`. It downloads pinned, checksum-verified copies of appimagetool, the AppImage runtime and a static ffmpeg build. Pushing a `v*` tag that matches the version in `pyproject.toml` makes the [AppImage workflow](.github/workflows/appimage.yml) build and smoke-test both editions and attach them to that release.
