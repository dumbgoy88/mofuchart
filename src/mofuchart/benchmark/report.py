"""Render local bar diagnostics and aggregate benchmark measurements."""

from collections import Counter
from statistics import median

import numpy as np

from mofuchart.analysis import write_json
from mofuchart.difficulty import DIFFICULTIES


COMPARE_FIELDS = ("f1", "grid_f1", "bar_mae", "bar_bias", "bar_correlation")
FLOW_FIELDS = ("onsets", "pauses_per_min", "jump", "empty_share", "longest_gap")
SOURCE_FIELDS = ("vocal", "melody/other", "drums", "none", "multiple")


def median_field(rows, key):
    values = [row[key] for row in rows if row[key] is not None]
    return median(values) if values else None


def pool_counts(rows):
    counts = Counter()
    for row in rows:
        counts.update(row)
    return dict(counts)


def tempo_summary(rows):
    grids = [row["grid"] for row in rows]
    return {"median_lattice": median_field(grids, "on_lattice_within_30ms"),
            "median_offset_lattice": median_field(grids, "on_lattice_after_offset"),
            "songs": len(rows), "exact": sum(row["tempo"]["within_1pct"] for row in rows),
            "octave": sum(row["tempo"]["octave_equivalent"] for row in rows),
            "overrides": sum(row["tempo"]["overridden"] for row in rows),
            "statuses": dict(Counter(row["tempo"]["status"] for row in rows))}


def summarize(rows):
    result = {}
    for split in ("dev", "holdout"):
        songs = [song for song in rows if song["split"] == split]
        if not songs:
            continue
        current = {"tempo": tempo_summary(songs), "alignment": {}, "sources": {}, "modes": {}}
        result[split] = current
        keys = ("median_ms", "p90_ms", "signed_median_ms", "within_20ms")
        for kind in ("alignment", "alignment_before_override"):
            current[kind] = {
                label: {"songs": len(values), **{key: median_field(values, key) for key in keys}}
                for label in songs[0][kind]
                if (values := [song[kind][label] for song in songs if song[kind][label] is not None])
            }
        for tier in DIFFICULTIES:
            sources = [song["source_counts"][tier] for song in songs if tier in song["source_counts"]]
            if sources:
                current["sources"][tier] = pool_counts(sources)
        for mode in songs[0]["modes"]:
            tiers = current["modes"][mode] = {}
            for tier in DIFFICULTIES:
                data = [song["modes"][mode]["tiers"][tier] for song in songs
                        if tier in song["modes"][mode]["tiers"]]
                if not data:
                    continue
                metrics = [detail["metrics"] for detail in data]
                totals = {key: median_field(metrics, key) for key in COMPARE_FIELDS}
                totals["nps_ratio"] = median(row["ours"]["onsets"] / row["official"]["onsets"] for row in metrics)
                for side in ("official", "ours"):
                    values = [row[side] for row in metrics]
                    totals[side] = {key: median_field(values, key) for key in FLOW_FIELDS}
                    totals[side]["ioi"] = pool_counts(row["ioi"] for row in values)
                    totals[side]["p10_p90"] = {
                        key: np.percentile([value[key] for value in values], (10, 90)).tolist()
                        for key in ("pauses_per_min", "jump", "longest_gap")
                    }
                rests = [row["rests"] for row in metrics]
                totals["rests"] = {key: median_field(rests, key) for key in rests[0]}
                totals["rests"]["comparable"] = sum(row["iou"] is not None for row in rests)
                patterns = {name for detail in data for name in detail["patterns"]}
                tiers[tier] = {"charts": len(data), "metrics": totals,
                               "patterns": {name: pool_counts(detail["patterns"][name] for detail in data
                                                             if name in detail["patterns"])
                                            for name in sorted(patterns)}}
                checks = [song["modes"][mode]["checks"][tier] for song in songs if "checks" in song["modes"][mode]]
                if checks:
                    shared, lower = np.asarray([row["nesting"] for row in checks]).sum(axis=0).tolist()
                    tiers[tier]["checks"] = {
                        "charts": len(checks), "star_windows_hit": sum(row["star_window_hit"] for row in checks),
                        "validation_errors": sum(len(row["validation_errors"]) for row in checks),
                        "crowded_charts": sum(row["crowding"] > 0 for row in checks),
                        "playability": pool_counts(row["playability"] for row in checks),
                        "nesting": shared / lower if lower else None,
                        "vocal_share": median_field(checks, "vocal_share"),
                    }
    return result


def fmt(value, decimals=2):
    return "—" if value is None else f"{value:.{decimals}f}"


def comparison_line(label, charts, metrics):
    theirs, ours = metrics["official"], metrics["ours"]

    def pair(key):
        return f"{fmt(ours[key])} / {fmt(theirs[key])}"

    return (f"| {label} | {charts} | {fmt(metrics['f1'])} | {fmt(metrics['grid_f1'])} | "
            f"{pair('pauses_per_min')} | {pair('jump')} | {fmt(metrics['rests']['iou'])} | "
            f"{fmt(metrics['bar_mae'])} | {fmt(metrics['bar_bias'])} | "
            f"{fmt(metrics['bar_correlation'])} | {pair('empty_share')} | {pair('longest_gap')} |")


COMPARISON_HEADER = [
    "| Tier | Charts | F1 ±50 ms | Grid F1 | Pauses/min | Jump | Rest IoU | Bar MAE | Bar bias | Bar r | Empty 1 s | Longest gap (s) |",
    "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
]


def source_line(tier, counts):
    onsets = sum(counts[key] for key in SOURCE_FIELDS[:-1])
    cells = " | ".join(f"{counts[key] / onsets:.1%}" if onsets else "—" for key in SOURCE_FIELDS)
    return f"| {tier.title()} | {onsets:,} | {cells} |"


def follow_control_lines(sources):
    lines = ["| Tier | Vocal | Melody/other | Drums |", "| --- | ---: | ---: | ---: |"]
    for tier, counts in sources.items():
        onsets = sum(counts[key] for key in SOURCE_FIELDS[:-1])
        pairs = []
        for stem in SOURCE_FIELDS[:3]:
            actual = counts[f"{stem} within 20 ms"] / onsets
            control = counts[f"{stem} control within 20 ms"] / onsets
            pairs.append(f"{actual:.1%} / {control:.1%}")
        lines.append(f"| {tier.title()} | " + " | ".join(pairs) + " |")
    return lines


def failure_lines(patterns):
    pause_total = sum(row["pauses"] for row in patterns.values())
    jump_total = sum(row["positive_jump"] for row in patterns.values())
    lines = [
        "| Pattern | Bars | Action error | Generated-only pauses | Share of positive excess jump |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    ranked = sorted(patterns.items(),
                    key=lambda item: (item[0].startswith("unflagged · "), -item[1]["positive_jump"], item[0]))
    for label, counts in ranked:
        pauses = counts["pauses"]
        pause_display = f"{pauses} ({pauses / pause_total:.1%})" if pause_total else "0"
        jump_display = f"{counts['positive_jump'] / jump_total:.1%}" if jump_total else "—"
        lines.append(f"| {label} | {counts.get('bars', 0)} | {counts.get('action_error', 0)} | "
                     f"{pause_display} | {jump_display} |")
    return lines


def alignment_lines(data):
    return [f"| {label} | {values['songs']} | {fmt(values['median_ms'], 1)} | {fmt(values['p90_ms'], 1)} | "
            f"{fmt(values['signed_median_ms'], 1)} | {values['within_20ms']:.1%} |"
            for label, values in data.items()]


def aggregate_lines(aggregate):
    lines = []
    for split, group in aggregate.items():
        totals = group["tempo"]
        lines.extend([f"## {split.title()}", "",
                      f"Tempo agreement at ±1% was {totals['exact']}/{totals['songs']} at the PV DB rate "
                      f"and {totals['octave']}/{totals['songs']} including half/double tempo. "
                      f"Audio-supported PV DB overrides totaled {totals['overrides']}. "
                      f"Median raw Hard/Extreme lattice share was {totals['median_lattice']:.1%} "
                      f"and {totals['median_offset_lattice']:.1%} with constant-offset compensation.",
                      "", "### Hard DSC alignment", "",
                      "| Audio evidence | Songs | Median absolute (ms) | Median p90 (ms) | Median signed (ms) | Within 20 ms |",
                      "| --- | ---: | ---: | ---: | ---: | ---: |", *alignment_lines(group["alignment"]),
                      "", "### Official action-onset attribution", "",
                      "| Tier | Onsets | Vocal | Melody/other | Drums | None | Multiple stems in range |",
                      "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
                      *[source_line(tier, counts) for tier, counts in group["sources"].items()], "",
                      "Stem coincidence within ±20 ms, decoded timing / +125 ms control", "",
                      *follow_control_lines(group["sources"]), ""])
        for mode, tiers in group["modes"].items():
            lines.extend([f"### {mode.title()} note source", "", *COMPARISON_HEADER])
            lines.extend(comparison_line(tier.title(), data["charts"], data["metrics"])
                         for tier, data in tiers.items())
            lines.append("")
            if any("checks" in detail for detail in tiers.values()):
                lines.extend([
                    "| Tier | NPS ratio | Star windows hit | Validator errors | Crowded charts | Lower-tier notes retained | Vocal-sourced |",
                    "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
                ])
                for tier, data in tiers.items():
                    if checks := data.get("checks"):
                        lines.append(f"| {tier.title()} | {data['metrics']['nps_ratio']:.2f} | "
                                     f"{checks['star_windows_hit']}/{checks['charts']} | {checks['validation_errors']} | "
                                     f"{checks['crowded_charts']} | {fmt(checks['nesting'])} | "
                                     f"{checks['vocal_share']:.1%} |")
                lines.append("")
            if "hard" in tiers:
                lines.extend(["Hard failure patterns, ranked by positive excess jump", "",
                              *failure_lines(tiers["hard"]["patterns"]), ""])
    return lines


def diagnostic_lines(detail):
    bars = detail["bars"]
    lines = []
    for kind in ("hole", "burst", "missing rest"):
        failures = [row for row in detail["failures"] if row["kind"] == kind]
        worst = sorted(failures, key=lambda row: (-row["action_error"], row["bar"]))[:3]
        for item in worst:
            index = item["bar"]
            lines.extend([f"**{kind.title()}, bar {index + 1}** · {item['pattern']}", "", "```text",
                          " bar   start      official          generated         vocal activity    syll  section"])
            for i in range(max(0, index - 2), min(len(bars), index + 3)):
                bar = bars[i]
                flag = ">" if i == index else " "
                off, ours = bar["official"], bar["ours"]
                vocal = int(round(bar["vocal_share"] * 10))
                lines.append(f"{flag}{i+1:3}  {bar['start']:7.2f}s   {off:2} {'#' * off:14} "
                             f"{ours:2} {'#' * ours:14} {bar['vocal_share']:5.0%} "
                             f"{'#' * vocal + '.' * (10 - vocal)} {bar['syllables']:4}  {bar['section']}")
            focus = bars[index]
            energetic = ", ".join(focus["energetic_stems"]) or "none"
            lines.extend(["```", "", f"Energetic stems · {energetic}. "
                          f"Stem RMS relative to song p90 in dB · {show_counts(focus['stem_levels_db'])}. "
                          f"Detected stem attacks · {show_counts(focus['stem_attacks'])}. "
                          f"Sustained syllables · {focus['sustained_syllables']}. "
                          f"Candidate slots · {show_counts(focus['candidates'])}. "
                          f"Selected · {show_counts(focus['selected'])}.", ""])
    return lines


def show_counts(counts):
    return ", ".join(f"{name}={value}" for name, value in counts.items()) or "none"


def song_report(song):
    tempo = song["tempo"]
    grid = song["grid"]
    lines = [f"# {song['title']} ({song['id']})", "",
             f"{song['split'].title()} · {song['duration_s']:.1f} s · {song['meter']}/4 · {song['vocal_timing']}",
             f"Tempo in BPM · detected {tempo['detected']:g} · PV DB {tempo['official']:g} · "
             f"used {tempo['used_bpm']:g} · {tempo['status']}", "",
             f"Official fixed-grid fit within 12 ms · {grid['official_fit_within_12ms']:.1%}. "
             f"Raw audio / PV DB tempo ratio · {grid['tempo_ratio']:.3f}. "
             f"Hard/Extreme on the raw audio lattice within 30 ms · {grid['on_lattice_within_30ms']:.1%}, "
             f"or {grid['on_lattice_after_offset']:.1%} after subtracting "
             f"{grid['official_offset_ms']:+d} ms from the official hit times.", "",
             "Hard alignment errors on the chosen audio grid", "",
             "| Evidence | Median absolute (ms) | p90 absolute (ms) | Signed median (ms) |",
             "| --- | ---: | ---: | ---: |"]
    for label, summary in song["alignment"].items():
        if summary is not None:
            lines.append(f"| {label} | {fmt(summary['median_ms'], 1)} | {fmt(summary['p90_ms'], 1)} | "
                         f"{fmt(summary['signed_median_ms'], 1)} |")
    lines.extend(["", "| Tier | Onsets | Vocal | Melody/other | Drums | None | Multiple in range |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
                  *[source_line(tier, counts) for tier, counts in song["source_counts"].items()], ""])
    for mode, group in song["modes"].items():
        lines.extend([f"## {mode.title()} · {group['style']} style", "", *COMPARISON_HEADER])
        lines.extend(comparison_line(tier.title(), 1, detail["metrics"])
                     for tier, detail in group["tiers"].items())
        for tier, detail in group["tiers"].items():
            lines.extend(["", f"### {tier.title()} · {detail['stars']:g}★ official", ""])
            metrics = detail["metrics"]
            rests = metrics["rests"]
            lines.extend([f"Rest overlap {rests['overlap_s']:.2f} s · "
                          f"official rests {rests['official_s']:.2f} s · generated rests {rests['ours_s']:.2f} s.",
                          f"Official IOIs by beat length · {show_counts(metrics['official']['ioi'])}.",
                          f"Generated IOIs by beat length · {show_counts(metrics['ours']['ioi'])}.",
                          f"Flagged bars · {show_counts(Counter(row['kind'] for row in detail['failures']))}.",
                          "", *diagnostic_lines(detail)])
    lines.append(f"[All bar measurements and flags]({song['id']}.json)")
    return "\n".join(lines) + "\n"


METHOD_LINES = [
    "Values in paired columns are generated / official. Tier measurements use song medians unless "
    "noted. Attribution and IOI distributions pool action onsets. Chords count once and slide-chain links "
    "are omitted. Bar boundaries and beat positions come from audio analysis.",
    "",
    "The official fixed-grid check fits the phase of the PV DB tempo to all available tiers at ±12 ms. "
    "The lattice check tests unique Hard and Extreme action times against the raw audio 1/16 or triplet "
    "grid at ±30 ms and repeats the comparison after the best constant shift within ±35 ms.",
    "",
    "Onset F1 uses one-to-one matching within ±50 ms. Grid F1 matches occupied 1/16 slots exactly after "
    "snapping and merging. Bar bias is generated minus official. The jump metric divides mean absolute "
    "change between consecutive whole-second counts by mean count. Pauses and longest gap use adjacent "
    "actions. The pause rate uses total audio duration. Rest IoU uses seconds of overlap and union between "
    "gaps of ≥1 audio bar, including the edges. An empty union has no IoU.",
    "",
    "Source attribution uses the closest cleaned vocal, other/bass, or drum attack within ±50 ms. "
    "The multiple-stem column overlaps the assigned categories. The ±20 ms control shifts every official "
    "action 125 ms later and checks each stem independently. These are audio coincidences.",
    "",
    "Bar strips use cleaned vocal-stem activity. An energetic stem has mean-square RMS across the bar "
    "at least 10% of its own song p90 and 3.2% of the loudest stem's song p90. Candidate counts are "
    "the chosen profile's pool before difficulty selection. Intervals are measured from decoded audio zero.",
    "",
    "Failure tables assign each generated internal pause of at least 1 s to its midpoint bar if official "
    "pauses cover less than half its duration. The positive excess jump adds the positive part of the "
    "generated minus official normalized change at every 1 s boundary. A bar that is both a burst and "
    "a missing rest contributes to the missing-rest row.",
]


def write_report(output, songs, settings, failures):
    aggregate = summarize(songs)
    lines = ["# MofuChart official-song benchmark", "",
             f"{len(songs)} songs · seed {settings['seed']} · style {settings['style']} · "
             f"Whisper {settings['whisper']} · {settings['elapsed_s']:.1f} s wall time", "",
             *METHOD_LINES, "", *aggregate_lines(aggregate), "## Song reports", ""]
    for song in songs:
        filename = f"{song['id']}.md"
        lines.append(f"- [{song['title']} ({song['id']}, {song['split']})]({filename})")
        (output / filename).write_text(song_report(song), encoding="utf-8")
    lines.extend(["", "[Aggregate measurements, including IOI histograms](aggregate.json)"])
    if failures:
        lines.extend(["", "## Failed songs", "", *[f"- {name} — {error}" for name, error in failures.items()]])
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_json(output / "aggregate.json", {"settings": settings, "results": aggregate, "failures": failures})
