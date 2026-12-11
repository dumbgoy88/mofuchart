# MofuChart: Project DIVA f on the Vita (`vita-f` branch)

This branch adds a **Project DIVA f (PS Vita) export** to [MofuChart](https://github.com/dumbgoy88/mofuchart). It takes songs charted in Project Heartbeat or official Mega Mix+ PVs and turns them into songs for Project DIVA f running the [MMFE](https://github.com/megamixfedition/mmfe) ROM. One command builds a whole playlist, installs it into Vita3K, and pushes it to a real Vita over Wi-Fi.

> [!WARNING]
> This is experimental, work-in-progress code. Every package is checked offline and songs have been played in Vita3K. Testing on real hardware is still in progress, so expect rough edges. Back up your saves.
>
> This branch is behind `main`. For chart generation, the desktop studio, tap mode and the other export formats, see the [main README](https://github.com/dumbgoy88/mofuchart#readme).

## What works

| | Status |
| --- | --- |
| Project Heartbeat charts to f (DSC scripts, quad Ogg audio, H.264 background) | Working |
| Mega Mix+ PVs to f, including the 3D PV (stages, motions, camera, lyrics) | Working for tested songs, such as One-Sided Love Samba |
| Song shows up in song select by **replacing an existing MMFE slot** | Working |
| Song shows up under a **new PV ID** (695 and up) | Not yet: new IDs stay hidden in song select |
| Hard and Extreme | Locked until the song's lower difficulty is cleared, as in the stock game |
| PS3 / RPCS3 | Not supported yet |

Notes on the conversion:

- f has no chords. A chord becomes a single target: a hold or star wins, otherwise the first face button becomes a double.
- Star runs faster than 90 ms apart are thinned to an even stride, and a star squeezed between two quick buttons becomes a button, so the chart stays playable on the Vita.
- Unknown target types are counted, reported and left out.

All details and evidence are in the [f section of FORMAT_RESEARCH.md](FORMAT_RESEARCH.md#project-diva-f-vita-export-experimental).

## You need

- **Your own dump of Project DIVA f** for the Vita (retail `PCSE00326`), with MMFE's `rom/` copied over it. Retail f reads `rom_patch/rom/` inside its app folder before `rom/`, so MofuChart's files go there and never touch the game's own files.
- MofuChart set up as on `main`: Linux, Python 3.12, ffmpeg and [uv](https://docs.astral.sh/uv/). Install with `uv sync --locked --all-extras`.
- To convert Mega Mix+ PVs: a local Steam install of Mega Mix+.
- To test in an emulator: [Vita3K](https://vita3k.org) with f installed (MMFE's own eboot does not boot in Vita3K, so use the retail one).
- To test on hardware: a hacked Vita with VitaShell, and bgFTP or VitaShell's FTP server.

No game files, audio or builds are stored in this repo.

## Build a playlist

Copy [docs/vita-playlist.example.toml](docs/vita-playlist.example.toml) and edit it:

```toml
pv_db = "/path/to/Vita3K/ux0/app/PCSE00326/rom/pv_db.txt"   # base MMFE song database
out = "vita-build"                                         # build folder
mmfe = "/path/to/MMFE21622.7z"                             # for --vpk
vita3k_app = "/path/to/Vita3K/ux0/app/PCSE00326"            # for --vita3k
vita_ftp = "192.168.0.10:1337"                              # for --push
title_id = "MOFU00001"                                      # side install on the Vita
title = "PD MofuChart Test"

[[song]]
ph = "/path/to/steamapps/workshop/content/1216230/1234567890"  # Project Heartbeat song folder
slot = 607                                                     # MMFE slot it replaces

[[song]]
mm_pv_id = 401                   # Mega Mix+ PV from your Steam install
song_name = "Kataomoi Samba"     # optional song-list title
slot = 600
```

Each `[[song]]` takes exactly one of `ph` or `mm_pv_id` (add `mod_dir` for a loose Mega Mix+ mod), and a `slot`: the MMFE PV it replaces in the song list. Relative paths are relative to the playlist file.

```sh
uv run --locked --all-extras mofuchart vita-build playlist.toml            # build only
uv run --locked --all-extras mofuchart vita-build playlist.toml --vita3k   # ...and install into Vita3K
uv run --locked --all-extras mofuchart vita-build playlist.toml --push     # ...and send to the Vita
uv run --locked --all-extras mofuchart vita-build playlist.toml --vpk      # ...and write the side-install VPK
```

The flags can be combined. What each step does:

- **Build** re-exports only songs whose source files, base database or exporter code changed (`--force` redoes all of them). It then merges every song into `<out>/merged/rom_patch`.
- **`--vita3k`** mirrors that folder into the Vita3K app's `rom_patch/`, copying only changed files and removing ones no longer built.
- **`--push`** uploads only files that changed since the last verified push, reads each one back to check it, and records it in `<out>/pushed-<title_id>.json`. An interrupted push resumes where it stopped.
- **`--vpk`** writes a VPK that installs f a second time under `title_id`, with its own bubble and its own save. Your main MMFE install and save are never touched.

### First-time setup on a real Vita

1. Run `vita-build playlist.toml --vpk` and install the VPK with VitaShell.
2. On the Vita, **copy** (not move) `ux0:app/MMFE21622/rom` into `ux0:app/<title_id>/`. The VPK leaves out the 8 GB `rom` folder.
3. Start bgFTP or VitaShell's FTP server, set `vita_ftp` to the address it shows, and run `vita-build playlist.toml --push`.

After that, `--push` alone keeps the Vita up to date.

## Individual commands

The playlist builder wraps these, and they can also be run on their own:

```sh
BASE=/path/to/PCSE00326/rom/pv_db.txt

# One Project Heartbeat song
uv run --locked --extra demucs mofuchart export ./ph-song --format diva-f \
    --pv-db "$BASE" --unlock-record --out output/ph-vita

# One Mega Mix+ PV (official, or a loose mod with --mod-dir)
uv run --locked --extra demucs mofuchart convert-megamix-to-f --mm-pv-id 1 \
    --game-dir '/path/to/Hatsune Miku Project DIVA Mega Mix Plus' \
    --pv-db "$BASE" --unlock-record --out output/mm-vita

# Merge packages against the base database
uv run --locked mofuchart merge-diva-f output/ph-vita output/mm-vita \
    --pv-db "$BASE" --renumber --out output/merged-vita

# Install into, or remove from, an app folder
uv run --locked mofuchart install output/merged-vita --format diva-f --app-dir /path/to/PCSE00326 --yes
uv run --locked mofuchart uninstall PCSE00326 --format diva-f --app-dir /path/to/PCSE00326 --yes
```

| Option | Effect |
| --- | --- |
| `--pv-id` | Destination PV ID |
| `--unlock-record` | Add a row to the adjacent MMFE unlock table |
| `--renumber` | Give a free ID to a later package that collides with an earlier one |
| `--replace PACKAGE=PV` | Put a package in an existing slot (what playlists use) |
| `--layout repatch` | Write a legacy `MMFE21622/rom` package for `ux0:rePatch/` |
| `--title-id` | Target a title ID other than `PCSE00326` |

Merged databases are written in natural key order with CRLF line endings. In live tests on Vita3K, that was what made replaced songs appear in song select.

## Tests

```sh
uv run --locked pytest -q
```

`tests/test_diva_f.py`, `tests/test_diva_f_merge.py`, `tests/test_megamix_to_f.py` and `tests/test_vita_build.py` cover the f writer, the merger, the Mega Mix+ converter and the playlist builder using synthetic songs only.

## Further reading

- [FORMAT_RESEARCH.md](FORMAT_RESEARCH.md): DSC timing and target IDs, the unlock list, song-select visibility tests, and what is still unverified.
- [docs/research/diva_f_pv_assets.md](docs/research/diva_f_pv_assets.md): how Mega Mix+ PV assets (motions, stages, cameras, sprites) map to f.
