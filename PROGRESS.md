# Progress

The CLI generates a native Project Heartbeat song folder with five independently charted difficulties, converted local audio, and Markdown and JSON reports. It supports cached analysis, BPM and offset overrides, eight charting styles, deterministic seeds, batch generation, validation, editable-library installation, safe uninstall, and Steam discovery.

## Acceptance run

- Title **無重力で（ね！）** · Artist **惑世いと** · Composer **可ラッカ**
- 193.51 seconds · 134.999 BPM · 4/4 · −7.4 LUFS · preview at 124.544 seconds
- All five difficulties generated with the balanced profile, seed 0, and CPU Demucs htdemucs. Cold generation took 56.6 seconds after the model download. Cached regeneration took 1.9 seconds and produced identical song metadata, chart files, and JSON report.
- `mofuchart validate` reported zero errors and warnings. The native folder is `output/無重力で-ね-4dc27fc8/`. The audio and export remain local. No song was installed into the game library.

| Difficulty | Notes | Average NPS | Peak NPS | Estimated stars | Holds | Doubles or chords | Slides |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Easy | 177 | 0.92 | 3 | 2.5 | 29 | 0 | 0 |
| Normal | 315 | 1.63 | 5 | 4.5 | 33 | 0 | 0 |
| Hard | 481 | 2.49 | 5 | 6.5 | 21 | 30 | 0 |
| Extreme | 676 | 3.49 | 8 | 8.5 | 10 | 65 | 14 |
| Extra Extreme | 840 | 4.34 | 9 | 10 | 11 | 108 | 18 |

Note totals count serialized targets. Hard's console doubles add 30 input presses over its target count. The report measures 99.7–100% of selected attacks within 45 ms of the chart grid and 40–52% alignment with the vocal-onset proxy.

The same acceptance folder was converted into **EXPERIMENTAL** formats. The `megamix/` package contains five DSCs for PV ID 9500. The `ppd/` package contains four difficulties in one score and Extra Extreme in a companion score. Neither package was installed in a game. Real chart parsing and local round-trip checks passed. Client loading and live play remain unverified.

## Verification and limits

- 12 synthetic tests pass. They cover constant and changing tempo, beat placement within ±20 ms on the click fixtures, silent regions, syncopation, pitch, cache reuse, deterministic generation, export, injected validation errors, installation, uninstall, CPU-separation fallback, and Steam VDF parsing.
- Project Heartbeat's public serializer and 284 local Workshop charts verify the format and inform the star and placement heuristics. The game's Steam build stopped at Steamworks initialization during the headless check. Live editor loading and playtesting remain unverified.
- The tempo tracker can drift on rubato or weak beats. Meter estimates currently cover 3/4 and 4/4. Section labels, repeated motifs, the vocalist estimate, and stars are heuristics. HPSS can mistake a prominent instrument for the vocalist.
- The layout checker covers target spacing, field bounds, and burst limits. Checking approach-path intersections and real controller transitions needs live playtesting. Generated slides are single inputs. Slide-chain and heart-note generation remain outside this implementation.
