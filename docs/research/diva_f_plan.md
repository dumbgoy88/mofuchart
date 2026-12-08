# Project DIVA F export plan (PLANNED, UNVERIFIED)

Status: planning only. Nothing here has been checked against the game's files, an existing mod, or source code. Recollections are marked **(assumed)**. Move each claim to `FORMAT_RESEARCH.md` once it has been verified, with its source revision and references.

## Target

- **Game:** Project DIVA F (the first F, not F 2nd or X), Vita version first.
- **Main test loop:** Vita3K. Mod files go into the emulated `ux0:`, laid out the way rePatch expects, so the same package can be copied to real hardware.
- **Final checks:** a hacked Vita (HENkaku/Enso) with rePatch, using a dump of the user's own copy.
- **PS3 (RPCS3):** later. RPCS3 often stalls building the SPU cache on this machine, so it isn't the main loop. If the two versions differ only in byte order and file wrapping, PS3 support is a platform option on the same writer.
- **Reference:** the Project DIVA Mega Mix F Edition repository and releases, which the user will provide. That project already tests on PS3 and Vita side by side, so treat its outputs as the real exports to match.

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

## Milestones

1. Research: read the reference repository and its releases, then decode the official F charts from the user's Vita dump. Record the results in `FORMAT_RESEARCH.md`.
2. Build an F DSC writer under `src/mofuchart/export/`, with synthetic round-trip tests and a clean decode of the official corpus.
3. Package a replacement for one existing song, test it in Vita3K, then on the real Vita.
4. Optional: add PS3 byte order and wrapping, then test in RPCS3.
5. Optional: investigate new song slots.

Keep game dumps, decrypted files and generated packages out of Git (see `AGENTS.md`).
