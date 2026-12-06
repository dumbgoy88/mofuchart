# Official Mega Mix+ DSC format

## Corpus and extraction

Read-only inspection of the four Steam CPKs produced 1,097 DSC entries. The CPK TOC exposes the scripts directly under platform ROM prefixes, with no intervening FARC. A local Python reader used the same CRI UTF table, aligned offsets, and payload decoding as Project Heartbeat's open-source importer. It verified padding and found no CRILAYLA payloads among the extracted DSCs or text databases. [Project Heartbeat CPK reader][cpk] · [CRI UTF reader][utf]

| Archive | DSC entries | PV text database extracted |
| --- | ---: | --- |
| `diva_main.cpk` | 786 | `pv_db_switch.txt`, Mix Mode CSV references |
| `diva_main_region.cpk` | 17 | `pv_db.txt`, base Arcade charts |
| `diva_dlc00.cpk` | 290 | — |
| `diva_dlc00_region.cpk` | 4 | `mdata_pv_db.txt`, DLC Arcade charts |

The two Arcade databases supply `song_name`, `bpm`, target DSC paths, difficulty and `PV_LV_nn_f` ratings. Extreme `edition=1` and paths ending in `_extreme_1.dsc` map to Extra Extreme. Of 1,065 distinct DSC basenames, 1,054 match the Arcade difficulty records, and 11 have no Arcade DB reference. One Encore DB reference has no matching DSC. Of 32 duplicate basenames, eight have different bytes. The join resolves duplicate basenames in main, main region, DLC, DLC region order, with the last entry winning. The resulting 255 unique PV IDs describe the on-disk catalog, whose entries can differ from the in-game song selector. [Mega Mix+ Steam DLC listing][steam]

All 1,054 selected scripts parsed through `END` exactly at EOF. All had one `MUSIC_PLAY` and a `PV_END`. All 568,653 TARGET records were in gameplay branch 0 and had nonnegative song-relative hit times before `PV_END`. Among the separate mods, 873 database-referenced records parsed, covering 872 unique DSC files. Four use the console F version word with verified FT command bodies. One additional referenced file parsed as a PV script without any TARGET commands.

## Binary layout and gameplay opcodes

The format starts with one version word. Read subsequent words as little-endian 32-bit integers, with each opcode followed by its fixed number of arguments. All selected official scripts used the same arities. Observed version words and counts were `0x13122519` (93), `0x14012316` (118), `0x14031318` (11), `0x14050921` (151), `0x15021718` (247), `0x15122517` (209), and `0x16030121` (225). [DSC Studio FT table][arith] · [Project-DS format notes][ds]

| Hex | Opcode | Argument words | Behavior |
| --- | --- | ---: | --- |
| `00` | `END` | 0 | End of script. |
| `01` | `TIME` | 1 | Absolute script timestamp in 10 μs ticks. Later commands inherit it until the next TIME. |
| `06` | `TARGET` | 7 | `type, x, y, angle, distance, amplitude, frequency`, signed 32-bit words. |
| `19` | `MUSIC_PLAY` | 0 | Starts at the current TIME. Subtract that time to express hits relative to the audio. 48 official charts used a nonzero offset. |
| `1C` | `BAR_TIME_SET` | 2 | `(bpm, beats_per_bar_minus_one)`. Flight duration in seconds is `60 × (beats_per_bar_minus_one + 1) / bpm`. The analysis floors this to whole milliseconds, following Project Heartbeat. |
| `20` | `PV_END` | 0 | Current TIME marks the end of the playable script. |
| `3A` | `TARGET_FLYING_TIME` | 1 | Explicit flight duration in integer milliseconds. |
| `41` | `PV_BRANCH_MODE` | 1 | Selects a PV branch. All observed TARGETs were in branch 0. |
| `54` | `TARGET_FLAG` | 1 | Present 70 times. Arity verified, effect unmeasured. |

Use the most recent `BAR_TIME_SET` or `TARGET_FLYING_TIME` for a TARGET, then compute `hit_seconds = TIME_target / 100000 + flight_seconds - TIME_music / 100000`. 320 official charts used `BAR_TIME_SET` with 4-beat settings, 734 used explicit flight times, and four of the 320 BAR charts had two settings. In 84 charts a declared flight BPM differed from the PV DB BPM somewhere in the script. Treat a flight setting as a visual timing instruction. Musical BPM and phase require their own evidence. [Comfy timing importer][time] · [Project Heartbeat DSC converter][phdsc] · [Project-DS gameplay implementation][dsengine]

## Coordinates and trajectory parameters

The top-left origin canvas is **480,000 × 270,000 raw units**, equivalent to **1920 × 1080 editor pixels**. Right and down are positive. Divide `x`, `y` and approach `distance` by **250** for editor pixels, or by **1,000** for the 480 × 270 reference canvas. Divide approach `angle` by **1,000** for degrees. It points from the hit position toward the approach origin, with 0° up and positive clockwise. Angles wrap modulo 360°. 22,264 official records exceed ±180° in raw representation. Amplitude and frequency are separate integer trajectory fields. The editor writes them directly. The stock engine's exact oscillation equation was outside this measurement. [Comfy exporter][write] · [Project-DS format notes][ds]

Official target centers ranged from (96, 144) to (1824, 912) in editor coordinates, measured as independent axis extrema. 567,139 of 568,653 positions lie on the integer pixel lattice on both axes. Those bounds describe the authored corpus and provide a placement prior.

## TARGET type map

IDs below are decimal. Counts count raw TARGET records and include chain continuations. Each chord member gets its own record at the shared TIME, including two directional slides when both are needed.

| ID | FT/MM+ meaning | Official count |
| --- | --- | ---: |
| 0 / 1 / 2 / 3 | Triangle / Circle / Cross / Square tap | 80,655 / 161,783 / 127,339 / 86,178 |
| 4 / 5 / 6 / 7 | Triangle / Circle / Cross / Square arcade HOLD | 8,678 / 8,536 / 7,907 / 7,659 |
| 8 / 9 / 10 | Random / Random HOLD / Random repeat, named by Comfy | 0 |
| 11 | Both-direction slide, named by Comfy | 0 |
| 12 / 13 | Left / right slide | 8,782 / 8,792 |
| 14 / 17 | Unverified slots | 0 |
| 15 / 16 | Left / right chain target, used for both head and links | 31,279 / 30,519 |
| 18 / 19 / 20 / 21 | Triangle / Circle / Cross / Square chance/event | 125 / 143 / 118 / 112 |
| 22 | Both-direction chance slide, named by Comfy | 0 |
| 23 / 24 | Left / right chance/event slide | 24 / 24 |

HOLD variants encode a button with an optional score hold and carry no release timestamp. The first 15/16 in a same-direction group represents the chain head. Later 15/16 records represent links. The format has no separate head ID. The official corpus showed no console-style W targets, star/scratch targets or rush targets. Project Heartbeat maps those in its console and New Classics enums, where several IDs overlap the stock FT table. Stock two-button chords are separate TARGETs together. [Comfy type enum][type] · [Project Heartbeat FT, console and New Classics enums][phdsc] · [Arcade hold and chord rules][arcade]

[cpk]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/CPKArchive.gd
[utf]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/CriUTFTable.gd
[arith]: https://github.com/nastys/nastys.github.io/blob/517c05fcddb567f26304219b4482f9b618d33089/dsceditor/db_ft.js
[ds]: https://github.com/Hydr8gon/Project-DS/blob/a679f0ee35170d35d03086a29daed900716a2eeb/notes.txt
[dsengine]: https://github.com/Hydr8gon/Project-DS/blob/a679f0ee35170d35d03086a29daed900716a2eeb/src/game.cpp#L431-L443
[time]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptUtil.cpp
[type]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.h#L329-L366
[write]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptExportWindow.cpp#L181-L194
[phdsc]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd
[arcade]: https://projectdiva.wiki/wiki/Game_Mechanics_%28Arcade%29
[steam]: https://store.steampowered.com/dlc/1761390/
