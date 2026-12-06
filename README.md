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

## CLI

```sh
uv run mofuchart analyze '曲.opus'
uv run mofuchart generate '曲.opus' --title '曲' --artist 'アーティスト' --composer '作曲者'
uv run mofuchart --help
uv run mofuchart generate --help
```

After installing the optional extra, add `--extra demucs` to `uv run` so it retains the extra. You can also use `.venv/bin/mofuchart` directly.

Outputs go in `output/<title>-<audio-hash>/`. Use `--out` to choose the parent directory and `--force` to regenerate an existing output. Each song has `quality.md` and `quality.json`. To set a constant grid manually, use `--bpm 135 --offset 120`, where the offset is the first downbeat in milliseconds. `analyze --json` prints the cached analysis, with any overrides applied.

```sh
uv run mofuchart generate 'track.flac' --difficulty hard,extra-extreme --style vocal-focus --density 0.9 --seed 42
uv run mofuchart batch ./audio --out ./output --style classic-diva
uv run mofuchart validate ./output/SONG_ID
uv run mofuchart install ./output/SONG_ID
uv run mofuchart uninstall SONG_ID
uv run mofuchart cache list
uv run mofuchart steam
```

The eight styles set the default weights for vocal emphasis, instrumental emphasis, density, holds, slides, multi-notes, and complexity. Each weight accepts an override from 0 to 3. Use the same seed, audio analysis backend, and settings to reproduce the generated chart.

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
