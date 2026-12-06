# Project DIVA Mega Mix+ chart and song packaging

## Local installation and PV database

**VERIFIED (local).** `<game>` below is `/mnt/G/SteamLibrary/steamapps/common/Hatsune Miku Project DIVA Mega Mix Plus/`. Its root has `dinput8.dll` and `config.toml` with `enabled = true`, `mods = "mods"` and an explicit priority list. Doatz Song Pack and F2nd Song Pack use `enabled = true` and `include = ["."]` in their own `config.toml`. EdenProject_Core includes the same ROM path and loads its two DLLs. Loader documentation defines per-mod configuration, search paths and precedence. [DivaModLoader README, lines 24–89][dml]

**VERIFIED (local).** The database is line-oriented `pv_<decimal ID>.<key>=<value>`. The inspected files have dotted nested keys, numbered records, and `#` comment lines. Doatz and PV 913 use UTF-8 with CRLF. Eden core uses UTF-8 with LF. Examples include three-digit `pv_001` and four-digit `pv_3284`. The loader prescan reads decimal digits of arbitrary width into a `uint32_t` and skips ID zero. The effective game ID domain remains unverified. [DivaModLoader PvLoader.cpp, lines 14–57][dmlscan]

| Status | Field or convention | Evidence |
| --- | --- | --- |
| VERIFIED | `song_name` is the primary title, `song_name_en` is the English title, and `song_name_reading` is a reading. `song_file_name` is the game-relative audio path. `bpm` is the song BPM metadata. | `Mr. Triple and Baka/rom/mod_pv_db.txt:1,42–45`, and `Doatz Song Pack/rom/mod_pv_db.txt:5176,5301–5304`. |
| VERIFIED | `difficulty.<easy\|normal\|hard\|extreme>.<index>.script_file_name` points to the DSC. The parent `length` counts indexed records. An Extreme entry can be the sole chart. | `Mr. Triple and Baka/rom/mod_pv_db.txt:9–18`. |
| VERIFIED | `level=PV_LV_08_5` encodes 8.5 stars. `edition=0` is the normal edition. Extra Extreme is an Extreme edition with `edition=1`. When both are present, the example has entries `.0` and `.1`, with `extreme.length=2`. The examples also write `level_sort_index`, `script_format`, `version=1` and difficulty attributes. | `EdenProject_Core/rom/mod_pv_db.txt:7–45`. [Comfy difficulty mapping][comfyexport], [Comfy PV DB exporter][comfydb] |
| VERIFIED | Paths and the database ID can differ. F2nd Song Pack's PV 002 references `rom/script/pv_702_extreme.dsc`. The script filename is independent of the PV record ID in this example. | `F2nd Song Pack/rom/mod_pv_db.txt:153–154,272`. |
| VERIFIED | Local packs set `sabi.start_time` and `sabi.play_time` for the song preview, sound cue names, performer records and localized song credits. | `Mr. Triple and Baka/rom/mod_pv_db.txt:2–5,27–55`. [Community guide][guide] |
| UNVERIFIED | Which individual keys can be omitted while retaining a playable, correctly displayed new PV on this MM+ build. `script_format=0x15122517` occurs with a DSC whose binary header is `0x14050921`; exact validation rules relating these fields are unverified. | Local example above and the measured files below. |

### Smallest inspected song package

**VERIFIED (local structure).** The installed one-song `Mr. Triple and Baka` package has this tree. It supplies no custom sprite or sprite DB, does not reference any custom sprite in its PV entry, and has no custom 3D asset bundle. It uses a movie. This is the smallest complete *on-disk example inspected*, a better export template than stripping arbitrary keys from a large pack. MM+ was not launched during this research.

```text
mods/<mod name>/
  config.toml
  mod.json
  rom/
    mod_pv_db.txt
    script/pv_913_extreme.dsc
    sound/song/pv_913.ogg
    movie/pv_913.usm
```

**VERIFIED (source and local).** A data-only mod uses `config.toml` with `enabled = true` and `include = ["."]`. DivaModLoader documents TOML display metadata as mod-manager data and loads an additive `mod_pv_db.txt`. The local one-song example also has `mod.json`. A conventional movie-backed export can follow this record shape, with all fields below verified in PV 913. The substitutions in angle brackets stand for the new song's values. The example is an excerpt. Keep the PV 913 template's movie mode, preview, sound cue and performer fields when building a movie-backed package pending an in-game minimization test. [DivaModLoader README, lines 44–89][dml]

```ini
pv_<id>.bpm=<integer BPM>
pv_<id>.difficulty.attribute.original=1
pv_<id>.difficulty.attribute.slide=1
pv_<id>.difficulty.easy.length=0
pv_<id>.difficulty.normal.length=0
pv_<id>.difficulty.hard.length=0
pv_<id>.difficulty.extreme.length=1
pv_<id>.difficulty.extreme.0.edition=0
pv_<id>.difficulty.extreme.0.level=PV_LV_10_0
pv_<id>.difficulty.extreme.0.level_sort_index=20
pv_<id>.difficulty.extreme.0.script_file_name=rom/script/pv_<id>_extreme.dsc
pv_<id>.difficulty.extreme.0.script_format=0x15122517
pv_<id>.difficulty.extreme.0.version=1
pv_<id>.movie_file_name=rom/movie/pv_<id>.mp4
pv_<id>.movie_pv_type=ONLY
pv_<id>.movie_surface=FRONT
pv_<id>.song_file_name=rom/sound/song/pv_<id>.ogg
pv_<id>.song_name=<localized title>
pv_<id>.song_name_en=<English title>
```

**VERIFIED (local and documented).** Audio is loose under `rom/sound/song/`. `ffprobe` identifies Doatz's `pv_3284.ogg` as Ogg Vorbis, 44.1 kHz stereo. Comfy calls its Ogg Vorbis encoder. The game’s complete supported sample-rate and channel-count range is **UNVERIFIED**. `Mr. Triple and Baka/rom/mod_pv_db.txt:24–26` refers to `rom/movie/pv_913.mp4` while the local file is `pv_913.usm`. Doatz's Lagtrain entry at lines 5289–5291 references its actual `.usm` path. The community guide also documents a static-sprite alternative to a movie. [Comfy audio export, lines 60–72][comfyaudio], [community guide, file formatting and movie settings][guide]

**VERIFIED (local).** Doatz has `rom/2D/mod_spr_db.bin` and `rom/2D/spr_sel_pv3284.farc`; the archive begins with ASCII `FArC` and names an internal `spr_sel_pv3284.bin`. Hoshikuzu connects a custom field sprite using `pv_470.field.01.spr_set_back=SPR_SEL_PV470` and `field.length=1` at lines 20–21 of its PV DB. F2nd adds substantial PV data (including `auth_3d`, `objset`, `rob`, `pv_field.txt` and stage assets); Eden core supplies shared ROM assets and has no `rom/script` directory. These are different packages and the movie-backed single-song tree above omits the custom sprite and 3D paths. **UNVERIFIED.** An audio-only mod with neither a movie nor any stage or sprite setup, the absolute minimum PV key set, and the game's fallback behavior for an absent jacket.

**VERIFIED (source and local).** IDs collide across databases even with the additive prefix. The current loader source has a high-ID patch and removes a UI truncation to 16 bits. Local DB ranges observed include Doatz 3284–3421 (135 distinct IDs), EdenProject_Core 1–832 (254), F2nd 2–735 (39) and Love Live! Nijigasaki 5116–5129 (14). These are occupied ranges or endpoints, with possible gaps. Select a fresh ID by checking base and DLC, installed mods and the community reservation list. Check both PV keys and asset names when renumbering. **UNVERIFIED.** The upper bound supported by this exact installed loader and game combination. [DivaModLoader README, lines 85–89][dml], [PvLoader.cpp, lines 138–160][dmlpatch], [DivaModLoader release notes][dmlrelease], [PV Spreadsheet][pvsheet]

## DSC binaries

| Status | Family | Header and framing |
| --- | --- | --- |
| VERIFIED (source tool) | f/F | Open PD Script Editor's F writer emits integer `302121504` = `0x12020220` in the selected byte order, then the script. Its reader skips four bytes and uses the F opcode table. Four installed JP PPD Song Pack7 DSCs had this little-endian word. Acceptance of all F opcodes in stock MM+ is **UNVERIFIED**. [Open PD Script Editor DSC.cpp, lines 70–125][openscript] |
| VERIFIED (source tool) | F 2nd | Open PD Script Editor emits ASCII `PVSC` (`0x43535650` read little-endian), begins command parsing at byte 72 and terminates at the `EOFC` marker. Command byte order is selected in the editor and the writer explicitly leaves the endianness-flag detail unresolved. Native game variants and remaining wrapper fields are **UNVERIFIED** here. [Open PD Script Editor DSC.cpp, lines 128–195][openscript2] |
| VERIFIED (source and local) | FT and installed MM+ | One leading little-endian 32-bit version word. In the local scan of 893 `*.dsc` files, 885 opened with `0x14050921` (also Comfy's FT default), four with `0x15122517`, and the four above with `0x12020220`. DSC Studio recognizes `0x14050921` and `0x15122517` as FT-table variants. The F2nd Song Pack contains ported FT-format charts. The public Project Heartbeat importer explicitly maps MM+ to the FT table. [Comfy header][comfyversion], [DSC Studio format list][fmt], [DSC Studio format selection][fmtselect], [PH opcode selection][phopcode] |

**VERIFIED.** FT-style commands are a little-endian 32-bit opcode followed immediately by that opcode's fixed number of 32-bit words, with signed values for parameters such as angles. Record widths come from the opcode table. The editor reads the version at byte 0 and commands from byte 4. Comfy's writer appends `END` if needed. An unknown opcode has no in-stream length to guide a reader. [DSC Studio reader, lines 54–98][dscread], [Comfy parser/writer, lines 57–105][comfybin]

### Gameplay commands and fixed-point units

| Opcode | Words after opcode | Verified interpretation |
| --- | --- | --- |
| `0x00 END` | 0 | Script terminator. Comfy writes it at EOF if absent. [Comfy parser/writer][comfybin] |
| `0x01 TIME` | 1 | Absolute script time in units of 10 µs, so 100,000 = 1 second. Later commands use the most recent timestamp. [Comfy layout][comfytime], [Comfy import][comfyutil] |
| `0x06 TARGET` | 7 | `type, x, y, angle, distance, amplitude, frequency`, all signed 32-bit words in Comfy's layout. Simultaneous targets share a timestamp. [Comfy layout][comfytarget], [Comfy builder][comfybuilder], [Project-DS notes][dsnotes] |
| `0x19 MUSIC_PLAY` | 0 | Starts song audio at the current time. Parsed samples use time zero. [Project-DS notes][dsnotes], [Comfy import][comfyutil] |
| `0x1C BAR_TIME_SET` | 2 | `(bpm, beats_per_bar_minus_one)`. Sets flight seconds to `60 * (second_word + 1) / bpm`. `(165, 3)` gives about 1454.55 ms. [Comfy layouts][comfylayout], [Comfy import][comfyutil] |
| `0x20 PV_END` | 0 | Ends the PV at the current time. All five parsed examples put it immediately before `END`. [Comfy export][comfyexporttail] |
| `0x3A TARGET_FLYING_TIME` | 1 | Sets flight duration in integer milliseconds. The chart hit time is `TARGET command time + active flight duration`. Song-relative hit time also accounts for the `MUSIC_PLAY` timestamp. [Comfy layouts][comfylayout], [Comfy import][comfyutil] |

**VERIFIED (Comfy coordinate convention).** On a top-left-origin 1920×1080 editor space, encode `x`, `y` and distance with a factor of 250. The resulting screen rectangle is 480000×270000 in DSC units (equivalently 480×270 scaled by 1000). The angle is degrees × 1000. Project-DS describes 0° at the top and positive angles clockwise, and Comfy exports amplitude and frequency as integer values directly. Duration and distance are separate. **UNVERIFIED.** A formal MM+ engine clamp, a 272-unit screen height, exact game wobble equation, and behavior of unusual angle or position values. [Comfy placement geometry][comfygeom], [Comfy target export][comfycoords], [Project-DS notes][dsnotes]

### TARGET IDs

| Status | IDs | Meaning and evidence |
| --- | --- | --- |
| VERIFIED | 0–3 | Triangle, circle, cross, square. [Comfy target enum][comfytarget] |
| VERIFIED | 4–7 | Arcade hold variants, in the same order. No end-time parameter in the FT TARGET layout. [Comfy target enum][comfytarget] |
| VERIFIED (named by Comfy) | 8–10 | Random, random hold, random repeat. [Comfy target enum][comfytarget] |
| VERIFIED | 11–13 | Both-direction slide, left slide, right slide. [Comfy target enum][comfytarget] |
| VERIFIED | 15–16 | Left/right chain-fragment type. Comfy emits normal 12/13 for non-chain sliders and 15/16 for chain members. The local files contain runs of repeated 15/16 records. [Comfy target enum][comfytarget], [Comfy mapping][comfytypes] |
| VERIFIED (named by Comfy) | 18–24 | Chance variants triangle, circle, cross, square, both slide, left slide, right slide. Type 18 appears in the parsed F2nd port below. [Comfy target enum][comfytarget] |
| VERIFIED / UNVERIFIED | Multinotes and console doubles | FT represents a chord as separate TARGETs at the same TIME. No dedicated console-double ID was established for stock FT/MM+. Console doubles are a different mechanic in the F 2nd manual. [Project-DS notes][dsnotes], [F 2nd manual][f2manual] |
| UNVERIFIED | Stock FT/MM+ IDs 14, 17 and rush | Comfy leaves 14/17 commented out. Project Heartbeat's FT importer has no rush IDs. [Comfy target enum][comfytarget], [PH FT enum][phaft] |
| VERIFIED (importer definitions) | Console and New Classics variants | Project Heartbeat's console-family table assigns 4–7 to doubles, 8–11 to sustains, and 0x19–0x1C to face-button rush notes (0x11 for star rush). Its New Classics mod variant assigns 0x19–0x1C to rush, 0x1D–0x20 to doubles, and 0x21–0x24 to sustains. The mod variant uses a different TARGET layout. These mappings describe the importer and are **UNVERIFIED** in stock MM+ or across all native console titles. [PH console enum][phf], [PH New Classics enum][phnc], [PH opcode selection][phopcode] |

### Read-only local parser results

**VERIFIED (local).** A scratch Python decoder unpacked all words in the files below, using DSC Studio's FT arities. Each ended at EOF after `PV_END; END`, with no unknown or truncated opcode. Times shown are the timestamp at `PV_END`. SHA-256 prefixes identify the inspected bytes.

| Path relative to `<game>/mods/` | Song or identifier | Header | Commands / targets | PV end (s) | SHA-256 prefix |
| --- | --- | --- | ---: | ---: | --- |
| `Doatz Song Pack/rom/script/pv_3284_extreme.dsc` | Amaterase | `0x14050921` | 2663 / 1269 | 255.72413 | `5a0cbddaead3` |
| `Doatz Song Pack/rom/script/pv_3319_extreme.dsc` | Lagtrain | `0x14050921` | 1758 / 892 | 251.12244 | `d2123d7d430c` |
| `F2nd Song Pack/rom/script/pv_702_extreme.dsc` | The World is Mine – F2nd Edition | `0x14050921` | 3198 / 465 | 173.83333 | `f5a08b6b6d77` |
| `Mr. Triple and Baka/rom/script/pv_913_extreme.dsc` | Mr. Triple and Baka | `0x14050921` | 2387 / 1272 | 241.02312 | `c2171b532515` |
| `F2nd Song Pack/rom/script/pv_699_easy.dsc` | PV script 699, Easy | `0x15122517` | 262 / 42 | 248.00000 | `8952dd6c79d6` |

**VERIFIED (local).** Amaterase has its first TARGET at `TIME(1272724)`, following `TARGET_FLYING_TIME(1655)`, with tuple `(0, 60000, 72000, -45000, 220000, 500, 0)`. Under the documented conversion that is a hit at 14.38224 s, at editor position (240, 288). Lagtrain has flight changes to 1484 and 1361 ms. World is Mine has `BAR_TIME_SET(165, 3)` at zero and later `TARGET_FLYING_TIME(1455)`. The two Doatz charts and PV 913 use types 0–7, 12–13, 15–16.

### Project Heartbeat and Project HeartAttack

**VERIFIED (site and served client bundle).** Project HeartAttack's beta tool offers both PH `.json` → MM+ `.dsc` and the reverse direction. Its converter accepts multiple chart files and a default BPM (initially 150). It submits the selected formats, BPM and files to its server and names the returned ZIP `charts.zip`. The converter bundle also exposes New Classics selections and gates other format choices behind debug mode. **UNVERIFIED.** Server-side transforms, returned ZIP member names, special-note fallbacks and conversion fidelity. The site was inspected without uploading local charts. [Chart Converter][phconv], [observed client bundle][phbundle]

**VERIFIED (Project Heartbeat's FT importer).** It converts positions and distance by dividing by 250, computes `PH entry_angle = DSC angle / 1000 − 90°`, and copies amplitude and frequency. For a straightforward inverse, multiply PH positions and distance by 250 and encode `(PH entry_angle + 90°) × 1000`, with integer quantization. It constructs PH hit times from DSC appearance time plus flight time, then removes the music start offset. PH's millisecond timeline and the DSC 10 µs grid have different resolution. [PH note fields][phbase], [PH FT importer][phimport], [PH audio offset handling][phoffset]

**VERIFIED (representability).** Standard taps, arcade holds, simultaneous hits and left/right sliders have corresponding data. PH maps FT chains to parent slides plus chain pieces, inferring chain boundaries using direction and timing and shifting the imported chain parent's X by ±20 editor pixels. PH also supports console doubles, sustains and hearts. Its published client is source-available under all rights reserved. The separate console and New Classics importer branches supply semantics absent from the verified stock FT layout. Use those as examples of format-specific conversions. **UNVERIFIED.** A lossless round trip for arbitrary PH charts, including game-identical chart motion, chain boundaries and scoring. [PH FT button map][phmap], [PH FT importer][phimport], [PH console importer][phconsole], [PH editor manual][phmanual], [PH source terms][phlic]

## FT opcode table

**VERIFIED (open-source tables).** These are the 107 word arities from DSC Studio FT, cross-checked against Comfy. All arities agree. Opcode `0x40` is named `MOT_SMOOTH` in Comfy and `EDIT_MOT_SMOOTH_LEN` in DSC Studio. The five local samples exercise a subset of these commands. For native f/F or F 2nd, use the separate `info_f` and `info_F2` tables. Their TARGET arities are 11 and 12 respectively in the PH command database, compared with 7 for FT. [DSC Studio table][fttable], [Comfy table][comfyops], [Open PD Script Editor lookup][openlookup], [PH TARGET arities][pharities]

| Opcode | Command | Parameter words |
| --- | --- | ---: |
| `0x00` | `END` | 0 |
| `0x01` | `TIME` | 1 |
| `0x02` | `MIKU_MOVE` | 4 |
| `0x03` | `MIKU_ROT` | 2 |
| `0x04` | `MIKU_DISP` | 2 |
| `0x05` | `MIKU_SHADOW` | 2 |
| `0x06` | `TARGET` | 7 |
| `0x07` | `SET_MOTION` | 4 |
| `0x08` | `SET_PLAYDATA` | 2 |
| `0x09` | `EFFECT` | 6 |
| `0x0A` | `FADEIN_FIELD` | 2 |
| `0x0B` | `EFFECT_OFF` | 1 |
| `0x0C` | `SET_CAMERA` | 6 |
| `0x0D` | `DATA_CAMERA` | 2 |
| `0x0E` | `CHANGE_FIELD` | 1 |
| `0x0F` | `HIDE_FIELD` | 1 |
| `0x10` | `MOVE_FIELD` | 3 |
| `0x11` | `FADEOUT_FIELD` | 2 |
| `0x12` | `EYE_ANIM` | 3 |
| `0x13` | `MOUTH_ANIM` | 5 |
| `0x14` | `HAND_ANIM` | 5 |
| `0x15` | `LOOK_ANIM` | 4 |
| `0x16` | `EXPRESSION` | 4 |
| `0x17` | `LOOK_CAMERA` | 5 |
| `0x18` | `LYRIC` | 2 |
| `0x19` | `MUSIC_PLAY` | 0 |
| `0x1A` | `MODE_SELECT` | 2 |
| `0x1B` | `EDIT_MOTION` | 4 |
| `0x1C` | `BAR_TIME_SET` | 2 |
| `0x1D` | `SHADOWHEIGHT` | 2 |
| `0x1E` | `EDIT_FACE` | 1 |
| `0x1F` | `MOVE_CAMERA` | 21 |
| `0x20` | `PV_END` | 0 |
| `0x21` | `SHADOWPOS` | 3 |
| `0x22` | `EDIT_LYRIC` | 2 |
| `0x23` | `EDIT_TARGET` | 5 |
| `0x24` | `EDIT_MOUTH` | 1 |
| `0x25` | `SET_CHARA` | 1 |
| `0x26` | `EDIT_MOVE` | 7 |
| `0x27` | `EDIT_SHADOW` | 1 |
| `0x28` | `EDIT_EYELID` | 1 |
| `0x29` | `EDIT_EYE` | 2 |
| `0x2A` | `EDIT_ITEM` | 1 |
| `0x2B` | `EDIT_EFFECT` | 2 |
| `0x2C` | `EDIT_DISP` | 1 |
| `0x2D` | `EDIT_HAND_ANIM` | 2 |
| `0x2E` | `AIM` | 3 |
| `0x2F` | `HAND_ITEM` | 3 |
| `0x30` | `EDIT_BLUSH` | 1 |
| `0x31` | `NEAR_CLIP` | 2 |
| `0x32` | `CLOTH_WET` | 2 |
| `0x33` | `LIGHT_ROT` | 3 |
| `0x34` | `SCENE_FADE` | 6 |
| `0x35` | `TONE_TRANS` | 6 |
| `0x36` | `SATURATE` | 1 |
| `0x37` | `FADE_MODE` | 1 |
| `0x38` | `AUTO_BLINK` | 2 |
| `0x39` | `PARTS_DISP` | 3 |
| `0x3A` | `TARGET_FLYING_TIME` | 1 |
| `0x3B` | `CHARA_SIZE` | 2 |
| `0x3C` | `CHARA_HEIGHT_ADJUST` | 2 |
| `0x3D` | `ITEM_ANIM` | 4 |
| `0x3E` | `CHARA_POS_ADJUST` | 4 |
| `0x3F` | `SCENE_ROT` | 1 |
| `0x40` | `EDIT_MOT_SMOOTH_LEN` | 2 |
| `0x41` | `PV_BRANCH_MODE` | 1 |
| `0x42` | `DATA_CAMERA_START` | 2 |
| `0x43` | `MOVIE_PLAY` | 1 |
| `0x44` | `MOVIE_DISP` | 1 |
| `0x45` | `WIND` | 3 |
| `0x46` | `OSAGE_STEP` | 3 |
| `0x47` | `OSAGE_MV_CCL` | 3 |
| `0x48` | `CHARA_COLOR` | 2 |
| `0x49` | `SE_EFFECT` | 1 |
| `0x4A` | `EDIT_MOVE_XYZ` | 9 |
| `0x4B` | `EDIT_EYELID_ANIM` | 3 |
| `0x4C` | `EDIT_INSTRUMENT_ITEM` | 2 |
| `0x4D` | `EDIT_MOTION_LOOP` | 4 |
| `0x4E` | `EDIT_EXPRESSION` | 2 |
| `0x4F` | `EDIT_EYE_ANIM` | 3 |
| `0x50` | `EDIT_MOUTH_ANIM` | 2 |
| `0x51` | `EDIT_CAMERA` | 24 |
| `0x52` | `EDIT_MODE_SELECT` | 1 |
| `0x53` | `PV_END_FADEOUT` | 2 |
| `0x54` | `TARGET_FLAG` | 1 |
| `0x55` | `ITEM_ANIM_ATTACH` | 3 |
| `0x56` | `SHADOW_RANGE` | 1 |
| `0x57` | `HAND_SCALE` | 3 |
| `0x58` | `LIGHT_POS` | 4 |
| `0x59` | `FACE_TYPE` | 1 |
| `0x5A` | `SHADOW_CAST` | 2 |
| `0x5B` | `EDIT_MOTION_F` | 6 |
| `0x5C` | `FOG` | 3 |
| `0x5D` | `BLOOM` | 2 |
| `0x5E` | `COLOR_COLLE` | 3 |
| `0x5F` | `DOF` | 3 |
| `0x60` | `CHARA_ALPHA` | 4 |
| `0x61` | `AOTO_CAP` | 1 |
| `0x62` | `MAN_CAP` | 1 |
| `0x63` | `TOON` | 3 |
| `0x64` | `SHIMMER` | 3 |
| `0x65` | `ITEM_ALPHA` | 4 |
| `0x66` | `MOVIE_CUT_CHG` | 2 |
| `0x67` | `CHARA_LIGHT` | 3 |
| `0x68` | `STAGE_LIGHT` | 3 |
| `0x69` | `AGEAGE_CTRL` | 8 |
| `0x6A` | `PSE` | 2 |

[comfyaudio]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptExportWindow.cpp#L60-L72
[comfybin]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.cpp#L57-L105
[comfybuilder]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.cpp#L7-L35
[comfycoords]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptExportWindow.cpp#L181-L195
[comfydb]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptExportWindow.cpp#L392-L449
[comfyexport]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptExportWindow.cpp#L95-L110
[comfyexporttail]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptExportWindow.cpp#L181-L206
[comfygeom]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/TargetPropertyRules.h#L39-L49
[comfylayout]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.h#L383-L431
[comfyops]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.h#L131-L240
[comfytarget]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.h#L329-L373
[comfytime]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.h#L298-L305
[comfytypes]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptExportWindow.cpp#L75-L92
[comfyutil]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyStudio/src/Editor/Chart/PVScript/PVScriptUtil.cpp#L34-L88
[comfyversion]: https://github.com/samyuu/Comfy/blob/2d196a04c79713803ebdf16e5c9a7f6dadb00a48/ComfyLib/src/Script/PVScript.h#L461-L475
[dml]: https://github.com/blueskythlikesclouds/DivaModLoader/blob/0abc2c89229c4b307bfa1555656c54c2e5cff480/README.md#L24-L89
[dmlpatch]: https://github.com/blueskythlikesclouds/DivaModLoader/blob/0abc2c89229c4b307bfa1555656c54c2e5cff480/Source/DivaModLoader/PvLoader.cpp#L138-L160
[dmlrelease]: https://github.com/blueskythlikesclouds/DivaModLoader/releases
[dmlscan]: https://github.com/blueskythlikesclouds/DivaModLoader/blob/0abc2c89229c4b307bfa1555656c54c2e5cff480/Source/DivaModLoader/PvLoader.cpp#L14-L57
[dscread]: https://github.com/nastys/nastys.github.io/blob/517c05fcddb567f26304219b4482f9b618d33089/dsceditor/dsc_worker_read.js#L54-L98
[dsnotes]: https://github.com/Hydr8gon/Project-DS/blob/a679f0ee35170d35d03086a29daed900716a2eeb/notes.txt#L128-L184
[f2manual]: https://device.report/m/e5bec145c79d75d0da925769d556f20595e81c6e3551f783a1242d8341f2b51b.pdf#page=5
[fmt]: https://github.com/nastys/nastys.github.io/blob/517c05fcddb567f26304219b4482f9b618d33089/dsceditor/fmtlist.js#L18-L21
[fmtselect]: https://github.com/nastys/nastys.github.io/blob/517c05fcddb567f26304219b4482f9b618d33089/dsceditor/fmt.js#L20-L42
[fttable]: https://github.com/nastys/nastys.github.io/blob/517c05fcddb567f26304219b4482f9b618d33089/dsceditor/db_ft.js#L19-L127
[guide]: https://www.scribd.com/document/1068658901/Hatsune-Miku-Project-DIVA-Mega-Mix-Song-Mod-Creation-Guide
[openlookup]: https://github.com/nastys/Open-PD-Script-Editor/blob/93c10c83f9e36e4f45b2cd0404eb99b9a6de1400/DSC.cpp#L20-L54
[openscript]: https://github.com/nastys/Open-PD-Script-Editor/blob/93c10c83f9e36e4f45b2cd0404eb99b9a6de1400/DSC.cpp#L70-L125
[openscript2]: https://github.com/nastys/Open-PD-Script-Editor/blob/93c10c83f9e36e4f45b2cd0404eb99b9a6de1400/DSC.cpp#L128-L195
[phaft]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L97-L117
[phbase]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/scripts/timing_points/HBBaseNote.gd#L52-L58
[phconsole]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L509-L547
[phconv]: https://projectheartattack.com/tool/chart-converter
[phf]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L72-L94
[phimport]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L350-L403
[phmanual]: https://github.com/linobigatti/ph-editor-reference/blob/d844fd0c5cc9406ff7fc787333b776819dcc06ed/src/introduction.md#L3-L5
[phmap]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L186-L205
[phnc]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L119-L159
[phoffset]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCConverter.gd#L590-L595
[phopcode]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/DSCOpcodeMap.gd#L11-L40
[pvsheet]: https://divamodarchive.com/pv_spreadsheet
[phbundle]: https://projectheartattack.com/_nuxt/BUcAyvTj.js
[phlic]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/README.md#L16-L18
[pharities]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/autoloads/song_loader/song_loaders/dsc_opcode_db.json#L2458-L2486
