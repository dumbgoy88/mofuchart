# Project DIVA F export plan (PLANNED, UNVERIFIED)

Status: planning only. Nothing here has been checked against the game's files, an existing mod, or source code. Recollections are marked **(assumed)**. Move each claim to `FORMAT_RESEARCH.md` once it has been verified, with its source revision and references.

## Target

- **Game:** Project DIVA F (the first F, not F 2nd or X), Vita version first.
- **Main test loop:** Vita3K. Mod files go into the emulated `ux0:`, laid out the way rePatch expects, so the same package can be copied to real hardware.
- **Final checks:** a hacked Vita (HENkaku/Enso) with rePatch, using a dump of the user's own copy.
- **PS3 (RPCS3):** later. RPCS3 often stalls building the SPU cache on this machine, so it isn't the main loop. If the two versions differ only in byte order and file wrapping, PS3 support is a platform option on the same writer.
- **Reference:** the Project DIVA Mega Mix F Edition repository and releases, which the user will provide. That project already tests on PS3 and Vita side by side, so treat its outputs as the real exports to match.

## Reference repositories (read 2026-12-07)

- **[megamixfedition/mmfe](https://github.com/megamixfedition/mmfe) at `df64681db53ce41e03ba6a0b38f6509a7138dfdf`** (last commit 2021-10-05). The repository holds only a README and song-list text files: no code, formats or tools. The mod itself is distributed as Google Drive downloads: patched `EBOOT.BIN` files, PS3 PKGs and a Vita VPK. The README says the mod takes 10 GB, so those builds are complete game installs. Their charts, `pv_db` and packing are the real exports to compare against. Work from a copy on this machine, and keep it and anything extracted from it out of Git, as AGENTS.md requires. What we learned from the README:
  - The mod adds ported AFT/FT/Mega39's songs on top of F's own. It lists about 100 working songs on Vita, far more than F shipped with, and a slightly different song list on PS3 and RPCS3. **So F can take many new song slots, not just replacements.** That makes scope step 2 a realistic goal, not a stretch.
  - **Packaging:** on PS3 the mod installs as a separate title (`MMFE00001`) beside vanilla F, and on Vita as a full `.vpk` app. RPCS3 users drop a patched `EBOOT.BIN` into the US title `BLUS31319`. Players must start a new save, and RPCS3 users must clear the vanilla F cache when switching between vanilla and modded F. So the mod ships a whole rebuilt game rather than a small override like rePatch. For our first goal, a rePatch override of one song is still the lighter route, but it hasn't been tested.
  - **Charts:** redesigned for F with Chance Time and possibly technical zones. The README says "there will not be long notes" because they would have to be written by hand, and that a converter turning slide chains into long notes drifted out of sync. Find out exactly what F calls a "long note" and why converting to it drifts; this matters directly for our chain-to-star mapping.
  - **Star notes on Vita** are normally played on the touchscreen. Stick input needs a reVita remap config. That's worth noting for both testing and how charts feel to play.
  - **Tools the mod credits** (to look up next): Samyuu's Script Editor (DSC), UPDC and AE Template; Skyth's MMM and DB converter (likely MikuMikuLibrary); korenkonder's PD Tool. The DSC and database tools are the most likely sources for F format details.
- **[megamixfedition/diva_blender](https://github.com/megamixfedition/diva_blender) at `a90151ea378907e82f5090cff0fe8a3c70b6bc61`** (GPL-3.0). Blender scripts that import A3DA camera and object animation and convert A3DA cameras to MMD. They handle PV visuals, not charts or song packaging, so they aren't relevant to a chart export. They'd only matter if we ever generate PV cameras.

## Scope, from most to least practical

1. **Replace an existing song's chart and audio.** First goal.
2. **Add new song slots.** This needs `pv_db` entries, song-select thumbnails and lyrics, and the game may have a fixed limit on song count. Only attempt it after step 1 works on hardware.
3. **Write charts as Edit Mode data.** Out of scope. Save data is encrypted and tied to the console, and the format is undocumented.

## Format questions to answer first

- **DSC command table for F:** opcodes, how many words each takes, and the header and version. DSC Studio keeps per-game tables next to the FT table that we already cite at `517c05f`.
- **The 13 unrecognised official DSC headers:** 13 of the official Mega Mix+ DSCs have headers our FT decoder doesn't know. Check whether any are console-format (F/F2nd) scripts we could use as free examples.
- **Byte order:** Vita is little-endian, PS3 big-endian **(assumed)**.
- **File wrapping:** DIVAFILE encryption and FARC packing for scripts, `pv_db` and audio **(assumed)**. Find out the audio codec and container the game expects.
- **Song override:** how the reference project replaces a song, including rePatch paths and title IDs per region.
- **Difficulty slots:** probably Easy, Normal, Hard and Extreme. Check whether F has an Extra Extreme slot.

## Note mapping (to design once the format is known)

- F has the four face buttons, hold versions of each, and single star (scratch) notes **(assumed)**. Linked and double stars came in F 2nd **(assumed)**.
- PH slides and chains become single stars or taps, depending on difficulty. Arcade holds and console doubles need an F mapping profile. Keep that profile independently testable next to the existing button mapping.
- Chance Time and technical zones use script commands. They're optional and come after a first playable export.

## Test setup notes

- **Vita3K:** first check that F plays a whole song reliably on each regional title ID. Star notes are played with a mouse drag or a gamepad stick, not the touchscreen. Audio latency in the emulator means Vita3K shows whether a chart loads and plays, not whether it's in sync.
- **Real Vita:** judges sync and how the chart feels to play.

## Local dump

Put the user's own Vita dump of Project DIVA f, plus its DLC (Extra Characters Pack, Snow Miku 2013 Costumes, Extra Songs Pack, DIVA Enhancement Pack), in `dumps/diva_f_vita/`. Git ignores it, along with title-ID folders, `*.vpk`, `*.pkg` and `*.farc`.

## Mod loading without reinstalling (idea)

- **rePatch** already overrides files without a reinstall: copy changed files into `ux0:rePatch/<TITLEID>/` over FTP or USB, then restart the game. Its weakness is that it replaces whole files, so two mods that both touch `pv_db` or the same archive overwrite each other.
- **Merge on the PC (preferred):** a MofuChart command that takes several mod folders, merges their `pv_db` entries, checks PV IDs for collisions, repacks any shared archives, and writes **one** override folder. It then pushes that folder to the Vita over VitaShell's FTP, or into Vita3K's emulated `ux0:`. This needs no Vita code, works the same on the emulator and hardware, and can be tested like the existing installer (`install.py`) on a mock install.
- **taiHEN plugin (later, if ever):** a C/vitasdk plugin that hooks file loading and merges `pv_db` at runtime, like DivaModLoader on PC. It's more convenient for players, but it's real reverse-engineering work and probably can't be tested in Vita3K **(assumed)**. Only consider it if the PC-side merge turns out to be too limiting.

## PVs (idea)

Each step up is a lot harder than the one before:
1. **No custom PV:** chart and audio over an existing stage with the performer hidden or idle. This is the same audio-only approach the Mega Mix+ export uses (still unverified there).
2. **Background video:** F can play videos behind the gameplay, since MMFE's credits mention recorded BG videos. Needs the movie format and encoder confirmed, probably CRI USM **(assumed)**.
3. **Generated 3D PV:** reuse stock motions and stages, and generate camera cuts (A3DA) and motion changes from the analysed beats and sections. diva_blender's A3DA reader is a reference for the format. Doable, but it's a project of its own.
4. **Real choreography** (what MMFE did by hand in MMD): out of scope for automatic generation.

## Mega Mix+ → F PVs (idea, preferred over MMD)

Mega Mix+ PVs come from the Future Tone engine, which descends from F. So their parts already target the DIVA skeleton and the same kinds of PV script commands, with no retargeting from MMD. This seems to be MMFE's main route, since the mod is "AFT/FT songs ported into F", and the tools it credits look like they do these conversions (likely uses, all unverified):
- Script Editor (Samyuu): converting DSC files between game versions.
- PD Tool (korenkonder): motion and A3DA conversion.
- DB converter (Skyth): databases.

The parts to convert, from easiest to hardest:
- **PV script commands** (expressions, mouth, eyes, hands, camera and motion switches): DSC to DSC, translating FT opcodes to F ones and dropping the ones F doesn't have. This belongs with the chart converter.
- **Motion:** FT motion files to F motion files. The skeleton is the same family, so this should be a format conversion, not a retarget **(assumed: check whether FT bones differ from F's)**.
- **Camera (A3DA):** FT A3DA to whatever A3DA variant F reads.
- **Stages, effects and AET:** the heaviest part. Textures and models need converting to Vita formats, and probably shrinking to fit memory. Reuse stock F stages first and convert stages last.

Module (outfit) switching keeps working because only motion, camera and commands are converted, and the game draws its own character. Converted Mega Mix+ content comes from the user's own copy, so it stays on this machine for personal play.

## MMD → F PVs (idea)

Convert the MMD **motion and camera**, not the MMD model. The game then animates its own character, so module (outfit) switching keeps working. MMFE seems to have worked this way: it credits DIVA modules ported to MMD, used to pose and build PVs, plus MMD-made cameras.
- **Motion (VMD → DIVA motion):** retarget MMD bones to the DIVA skeleton. That's easy for motions made on DIVA-rigged MMD models. Ordinary MMD motions are harder: Japanese bone names, a different rest pose, leg IK and fingers all need handling. Also convert 30 fps to the game's frame rate. The F motion file format and its archive are not yet known **(assumed: per-PV motion files in farc archives)**.
- **Face and mouth:** in the DIVA games, expressions, mouth shapes, eyes and hands are driven by commands in the PV script, not by the motion **(assumed for F; true of the FT command table)**. So MMD morph tracks would become extra commands from our DSC writer, which ties PVs to the chart exporter.
- **Camera (VMD camera → A3DA):** diva_blender converts the other way, from A3DA to MMD, so it's a reference for both formats.
- **Stages and props:** converting models is a separate, heavier job. Reuse stock F stages first.
- **Before writing a converter,** check whether the tools MMFE credits (PD Tool, Skyth's MMM/MikuMikuLibrary) already import VMD or export F motions.
- **Vita limits:** the Vita has less memory, and MMFE shipped lighter Vita builds, so long or dense motions may need trimming.
- **Licensing:** MMD motions and cameras have creator-specific terms, and many forbid redistribution or use outside MMD. Use them locally unless the terms allow sharing.



MofuChart's exporters already read a Project Heartbeat song (`export/ph_reader.py`) and write each target format, so PH acts as the shared middle format:
- **PH → F:** works as soon as an F exporter exists.
- **Mega Mix+ → F:** DSC to DSC within the same family. Add an FT DSC reader that builds a PH-shaped song (PH's own importer is the reference), then use the F exporter. The hard part is mapping FT slides, chains and doubles to F notes, which is where MMFE's out-of-sync "long notes" warning applies.
- **PPD → F:** add a PPD reader (the test-side parser is a starting point). PPD allows more freeform notes, so expect to drop or simplify some.
- Converted official charts and audio stay on the user's machine for personal play, like every other export.

## Milestones

1. Research: read the reference repository and its releases, then decode the official F charts from the user's Vita dump. Record the results in `FORMAT_RESEARCH.md`.
2. Build an F DSC writer under `src/mofuchart/export/`, with synthetic round-trip tests and a clean decode of the official corpus.
3. Package a replacement for one existing song, test it in Vita3K, then on the real Vita.
4. Optional: add PS3 byte order and wrapping, then test in RPCS3.
5. Optional: investigate new song slots.

Keep game dumps, decrypted files and generated packages out of Git (see `AGENTS.md`).
