# Project Project Dxxx (PPD) score format

**VERIFIED.** KHCmaster publishes the PPD client, editor and parsers under Apache-2.0. The public score library lists downloadable scores and browser-playable entries. The Windows source below is pinned to commit `538d53da10f7a0f6021fca0237b4ad3eb94976e7`. [PPD README, lines 1–9][readme], [LICENSE, lines 1–4][license], [Score Library][library]

## Installation and package layout

**VERIFIED (source).** Extract one folder for the score under the client's configured song directory, which defaults to `songs`. The database scans folders recursively. Keep `data.ini` in the score folder alongside the difficulty files and the local media. The available chart basenames are `Easy.ppd`, `Normal.ppd`, `Hard.ppd`, and `Extreme.ppd` on Windows. `data.ini` holds base BPM, optional BPM display text, difficulty labels, author, GUID, preview start/end, song start/end, and movie crop. The loader defaults invalid or absent BPM to 100 and sends missing `data.ini` to its error dialog. [PPD.ini handling][setting], [directory scanner][scanner], [score folder predicate][directory], [SongInformation.cs, lines 884–948][songinfo]

**VERIFIED (source and sample).** The sample uses `[formattype]` and `isini=1`. The client switches to INI parsing when it finds `[formattype]`. The client opens a difficulty file as a PPDPACK container with members named exactly `ppd` and `evd`. It loads members whose names start with `Scripts` via `FlowScriptManager`. The editor can also write `resource.pak`, `soundset.txt`, per-difficulty `.scd`, `kasi.txt` and a `sound/` directory. `.scd` is a sound-assignment stream of repeated 7-byte records (`float32 time`, `uint8 button`, `uint16 sound index`). A song can define just one difficulty. [Game loader, lines 248–293][game], [editor writer, lines 458–501][editor], [SCDReader.cs, lines 33–47][scd], [SettingReader.cs, lines 45–57][ini]

```text
songs/<score folder>/
  data.ini
  Extreme.ppd              PPDPACK members ppd, evd and any Scripts\… entries
  movie.mp4                example local media name
  Extreme.scd              sound assignments, when supplied
  soundset.txt
  sound/
  kasi.txt
  resource.pak             resources used by score scripts
```

**VERIFIED.** The legacy gameplay route uses a raw difficulty `.ppd` and loads events from a separate difficulty `.evd`. The modern score uses the same raw mark/event encodings inside its pack. The public sample and the client discovery path use `data.ini` and difficulty-named `.ppd` files. **UNVERIFIED.** `data.ppd` as a recognized desktop score or metadata filename. [SongInformation.cs, lines 894–948][songinfo], [gameplay loading][game], [legacy event reader][legacyevd]

**VERIFIED (source).** Media discovery first searches for `movie.*`, then searches configured video extensions, then configured music extensions. The distributed PPD.ini lists video `mp4;flv;avi;wmv;mkv;divx;mov;ogv;webm` and audio `wav;mp3;ogg;flac;aac`. Consequently an audio-only local media file is discoverable, and a codec/container still has to open in the media backend. The sample download has no main movie/audio file (its `sound/sound.wav` is a chart sound asset). Desktop installation pairs the score with separately obtained matching media. [Media lookup, lines 998–1046][media], [distributed PPD.ini, lines 20–22][formats], [editor asset copying][editor]

## Bytes on disk

**VERIFIED (PPDPACK V1).** ASCII `PPDPACKV1` (9 bytes), followed by a list of `uint8` UTF-8 member-name byte lengths terminated by zero. Then one metadata record per name in that order (`name[length]` and `uint32le size`). Member data follows contiguously in the same order. The version matters: a separate V2 pack implementation in the repo has different framing, and the game difficulty code above uses the V1 namespace reader. [V1 magic][packmagic], [V1 reader, lines 64–137][pack], [V2 reader, lines 51–111][packv2]

**VERIFIED (raw PPD mark stream).** Start with ASCII `PPD` (three bytes). Read sequential little-endian records. Each begins with four IEEE 754 float32 values (`hit_time_seconds, x, y, angle_radians`), followed by one unsigned byte `encoded_type`. Decode by subtracting 40 if `>=40` (an ID follows), then subtract 20 if the remainder is `>=20` (extended mark). If extended, read float32 release/end time. If ID is present, read `uint32le mark_id` after the optional end time. No count precedes the marks. The editor uses an 800×450 logical coordinate space with top-left origin. The game applies the mark angle via a rotation matrix, and the sample angles include `0`, `π/2` and `π`. [PPDWriter.cs, lines 32–69][writer], [PPDReader.cs, lines 69–149][reader], [editor position clamping][coords], [angle transform][angle], [client playback clock][clock]

**VERIFIED (optional parameter tail).** Instead of a mark time, a float32 NaN starts the final parameter section. It is followed by an int32 count and records of `uint32le mark_id, int32le XML byte length, UTF-8 XML`. XML is a `Root` element containing `Parameter` elements whose attributes are `Key` and `Value`. The current writer uses UTF-8 byte counts. The reader repairs some older writers' character-count lengths by reading through `</Root>`. [PPDWriter.cs, lines 70–94][writerparams], [PPDReader.cs, lines 49–117][readerparams]

| Status | Encoding | Meaning |
| --- | --- | --- |
| VERIFIED | Buttons 0–3 | Square, cross, circle, triangle. [ButtonType.cs][buttons] |
| VERIFIED | Buttons 4–9 | Left, down, right, up, R, L. [ButtonType.cs][buttons] |
| VERIFIED (enum) | 10–11 | Start, Home. Their use as playable authored targets is **UNVERIFIED**. [ButtonType.cs][buttons] |
| VERIFIED | Extended mark (+20), with an end time | The runtime constructs NormalExMark in Normal mode and HoldExMark in AC mode. In ACFT mode it uses SlideExMark for scratch marks, otherwise HoldExMark. R and L are scratch controls. The client also handles triangle/circle with an R/L at the same timing. Note semantics depend on the active EVD mode and same-time grouping. [MarkManager.cs, lines 589–651][marktypes] |

**VERIFIED (EVD).** Headerless stream of float32 time and one byte event ID, followed by an event-specific payload. Multi-byte numeric values are little-endian in the observed V1 sample and source-backed Windows encoding. The client has no generic length field for unknown events. [EVDReader.cs, lines 35–113][evd], [NoteType enum][modes]

| ID | Payload | Meaning |
| ---: | --- | --- |
| 0 | u8 channel, u8 volume percent | Volume |
| 1 | f32 BPM | BPM change |
| 2 | f32 BPM, u8 boolean | Rapid BPM change |
| 3 | u8 channel, u8 boolean | Continuous sound play mode |
| 4 | u8 state | Display state |
| 5 | u8 state | Move state |
| 6 | u8 channel, u8 boolean | Release sound |
| 7 | u8 mode | Note mode, 0 Normal, 1 AC, 2 ACFT |
| 8 | 10 × u8 button ID | Initialization order |
| 9 | f32 scale | Slide scale |

**VERIFIED (script data).** The script resources and bundled chart code can affect gameplay. For instance, the runtime calls the script manager to set a mark's fixed BPM, handle its position, and process allowed buttons. The sample's per-mark `Distance`, `Amplitude`, `Frequency`, and `FlyingTime` XML keys are observed conventions for that chart. **UNVERIFIED.** Their universal meaning across all PPD charts/clients and the behavior of arbitrary score scripts in another engine. [Game script loading][game], [MarkManager.cs, lines 650–668][markscript], [Mark.cs, lines 687–709][motion]

**VERIFIED (Project Heartbeat importer).** Its published PPD conversion scales X and Y by 2.4 to PH's 1920×1080 space, converts seconds to milliseconds, and sets the entry angle to `360 − degrees(rotation)`. It interprets R/L according to the score's EVD mode and recognizes some console double encodings. This provides an independent format reference. The PH client is source-available under all rights reserved. [PH PPD importer][phppd], [PH source terms][phlic]

## Public download verification

**VERIFIED (observed download).** An anonymous request to the library's download link returned HTTP 200 with `Content-Disposition: attachment; filename="Melodiniq.zip"`. The linked listing was labelled “Try it now” when inspected, so the sample is identified here by the actual response and archive. SHA-256 of the ZIP was `a99eb0d7eef49be8edbec0e2ab4aee97d65e8e740421beaf1c1b4ef4423ff6ab`. Members under `Melodiniq/` include `data.ini`, `Extreme.ppd`, `Extreme.scd`, `kasi.txt`, `resource.pak`, `soundset.txt` and `sound/sound.wav`. The file was downloaded to scratch and no asset was added to the repo. [Public listing][sample], [download link][samplezip]

**VERIFIED (observed bytes).** A scratch Python parser consumed the complete 675,693-byte `Extreme.ppd` as V1. Its index contained 13 script entries, a 296,046-byte `ppd` member, and a 1,110-byte `evd` member. The note stream contained 1,302 marks (286 extended), all with IDs and all with the four XML keys above. Its first mark is a triangle at 7.74913 s, (400, 140), angle 0. The first extended mark begins at 10.23618 s and stores end time 10.24618 s. The event stream starts with mode 2 (ACFT) and a ten-button initialization-order event, followed by slide-scale events. The sample metadata gives BPM 192 and Extreme ☆10. **UNVERIFIED.** Playback in the Windows desktop client, redistribution rights for the score or its assets, and license coverage of author-supplied scripts.

[readme]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/README.md#L1-L9
[license]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/LICENSE#L1-L4
[library]: https://projectdxxx.me/score-library
[sample]: https://projectdxxx.me/score/index/id/c2f16d50c122a88276904125b1c0cc74
[samplezip]: https://projectdxxx.me/score-library/download/id/c2f16d50c122a88276904125b1c0cc74
[angle]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDCore/Mark.cs#L250-L324
[buttons]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/ButtonType.cs#L8-L58
[clock]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDCore/MainGameComponent.cs#L1224-L1252
[coords]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDEditor/PPDEditor/Command/PPDSheet/PPDSheet.cs#L441-L452
[directory]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDDatabase.cs#L795-L807
[editor]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDEditor/PPDEditor/ViewModels/MainWindowViewModel.Project.cs#L458-L519
[evd]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDStructure/EVDReader.cs#L35-L113
[formats]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/release/resource/Data/PPD/PPD.ini#L20-L22
[game]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDCore/MainGameComponent.cs#L248-L293
[legacyevd]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDCore/EventManager.cs#L125-L140
[markscript]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDCore/MarkManager.cs#L650-L668
[marktypes]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDCore/MarkManager.cs#L589-L651
[media]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/SongInformation.cs#L998-L1046
[modes]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/NoteType.cs#L6-L20
[motion]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDCore/Mark.cs#L687-L709
[pack]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDPack/PackReader.cs#L64-L137
[packmagic]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDPack/PackUtility.cs#L3-L17
[packv2]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDPack/V2/PackReader.cs#L51-L111
[reader]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDStructure/PPDReader.cs#L69-L149
[readerparams]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDStructure/PPDReader.cs#L49-L117
[scanner]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDDatabase.cs#L481-L506
[scd]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDStructure/SCDReader.cs#L33-L47
[setting]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDSetting.cs#L14-L76
[songinfo]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/SongInformation.cs#L884-L948
[writer]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDStructure/PPDWriter.cs#L32-L69
[writerparams]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDFramework/PPDStructure/PPDWriter.cs#L70-L94
[ini]: https://github.com/KHCmaster/PPD/blob/538d53da10f7a0f6021fca0237b4ad3eb94976e7/Win/PPDConfiguration/SettingReader.cs#L45-L57
[phppd]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/scripts/PPDLoader.gd#L177-L244
[phlic]: https://github.com/EIRTeam/Project-Heartbeat/blob/6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc/README.md#L16-L18
