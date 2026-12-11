"""Command-line entry points for the local MofuChart workflow."""

import argparse
import json
import re
import sys
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

from .analysis import analyze, cache_entries
from .analysis.levels import analyze_with_levels
from .analysis.separation import available as demucs_available
from .analysis.transcript import resolve_model
from .difficulty import DIFFICULTIES
from . import diva_f_install
from .export import diva_f, diva_f_merge, megamix, megamix_to_f, ppd, vita_build, vita_vpk
from .export.heartbeat import Metadata, chart_data, export_song, write_json
from .export.ph_reader import require_local_output
from .evaluate import evaluate_folder
from .generate.planner import DEFAULT_PLANNER, PLANNERS
from .generate.selection import select_arrangement
from .install import install, uninstall
from .profiles import KNOBS, NOTE_SOURCES, PROFILES
from .report import write_report
from .steam import detect_installs
from .validate import validate

AUDIO_EXTENSIONS = {".aac", ".aif", ".aiff", ".alac", ".flac", ".m4a", ".mka", ".mp3",
                    ".mp4", ".ogg", ".opus", ".wav", ".webm", ".wma"}
EXPERIMENTAL_FORMATS = ("megamix", "ppd")


def difficulty_names(value: str) -> list[str]:
    if value.lower() == "all":
        return list(DIFFICULTIES)
    names = [re.sub(r"[_-]+", " ", name.strip().lower()) for name in value.split(",")]
    if any(name not in DIFFICULTIES for name in names):
        raise argparse.ArgumentTypeError("Choose from all, easy, normal, hard, extreme, extra-extreme")
    return list(dict.fromkeys(names))


def multiplier(value: str) -> float:
    number = float(value)
    if not 0 <= number <= 3:
        raise argparse.ArgumentTypeError("Enter a weight between 0 and 3")
    return number


def analysis_options(parser):
    parser.add_argument("--bpm", type=float, help="Override tempo in BPM")
    parser.add_argument("--offset", type=float, help="Set the first downbeat in milliseconds")
    parser.add_argument("--separation", choices=("auto", "hpss", "demucs"), default="auto",
                        help="Audio separation backend. Auto uses Demucs when the optional extra is installed.")


def generate_options(parser):
    analysis_options(parser)
    parser.add_argument("--artist", default="Unknown artist")
    parser.add_argument("--composer", action="append", default=[])
    parser.add_argument("--vocalist", action="append", default=[])
    parser.add_argument("--difficulty", type=difficulty_names, default=list(DIFFICULTIES))
    parser.add_argument("--style", choices=("auto", *PROFILES), default="auto",
                        help="Auto compares arcade-style profiles when generating a full-length Extreme chart")
    parser.add_argument("--note-source", choices=NOTE_SOURCES, default="auto",
                        help="Vocals emphasizes syllables")
    parser.add_argument("--planner", choices=PLANNERS, default=DEFAULT_PLANNER,
                        help="Select the greedy legacy or learned two-beat slot planner")
    parser.add_argument("--lyrics", type=Path, help="UTF-8 lyric text for vocal transcript alignment")
    parser.add_argument("--vocal-model", help="Whisper size, Hugging Face repository, or local model directory")
    parser.add_argument("--vocal-language", help="Override detected lyric language, e.g. en or ja")
    parser.add_argument("--format", choices=("heartbeat", *EXPERIMENTAL_FORMATS), default="heartbeat",
                        help="Mega Mix+ and PPD exports are EXPERIMENTAL")
    megamix_export_options(parser)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=Path("output"), help="Parent directory for generated song folders")
    parser.add_argument("--preview-image", type=Path)
    parser.add_argument("--background-image", type=Path)
    parser.add_argument("--force", action="store_true", help="Replace the existing generated output folder")
    for knob in KNOBS:
        parser.add_argument("--" + knob.replace("_", "-"), type=multiplier,
                            help="Override the corresponding style weight (0–3)")


def megamix_export_options(parser):
    parser.add_argument("--pv-id", type=int, help="Override the automatically selected PV ID")
    parser.add_argument("--game-dir", type=Path, help="Select a Mega Mix+ installation for the read-only ID scan")


def vita_export_options(parser, *, required=False):
    parser.add_argument("--pv-db", type=Path, required=required, help="Base MMFE rom/pv_db.txt required by DIVA f")
    parser.add_argument("--fill-difficulties", choices=("copy", "empty", "none"),
                            help="Fill missing DIVA f slots by copying the highest chart (default), "
                                 "using a movie-only script, or omitting the slot")
    parser.add_argument("--layout", choices=tuple(diva_f.TITLE_IDS), help="Vita install layout (default rom-patch)")
    parser.add_argument("--title-id", help="Override the Vita title ID")
    parser.add_argument("--unlock-record", action="store_true", help="Add a PV record to the adjacent MMFE unlock list")


def convert_export(source: Path, output: Path, args):
    if args.format == "diva-f":
        if args.pv_db is None:
            raise ValueError("--pv-db is required for DIVA f")
        if args.game_dir is not None:
            raise ValueError("--game-dir applies only to Mega Mix+")
        return diva_f.export_song(source, output, pv_db=args.pv_db, pv_id=args.pv_id,
                                  fill_difficulties=args.fill_difficulties or "copy",
                                  layout=args.layout or "rom-patch", title_id=args.title_id,
                                  unlock_record=args.unlock_record)
    if any(getattr(args, name, None) for name in ("pv_db", "fill_difficulties", "layout", "title_id", "unlock_record")):
        raise ValueError("Vita export options apply only to DIVA f")
    if args.format == "megamix":
        return megamix.export_song(source, output, pv_id=args.pv_id, game_dir=args.game_dir)
    if args.pv_id is not None or args.game_dir is not None:
        raise ValueError("--pv-id and --game-dir apply only to Mega Mix+")
    return ppd.export_song(source, output)


def announce_export(result, format_name: str) -> None:
    label = {"megamix": "Mega Mix+", "ppd": "PPD", "diva-f": "Project DIVA f (PS Vita)"}[format_name]
    suffix = f" (PV ID {result.pv_id})" if result.pv_id is not None else ""
    print(f"EXPERIMENTAL {label}{suffix}: {result.path}")
    for warning in result.warnings:
        print(f"Warning: {warning}", file=sys.stderr)


def generate_one(path: Path, args, title: str) -> Path:
    if not title.strip():
        raise ValueError("Song title must not be empty")
    require_local_output(args.out, args.game_dir)
    if args.format != "megamix" and (args.pv_id is not None or args.game_dir is not None):
        raise ValueError("--pv-id and --game-dir apply only to Mega Mix+")
    if args.note_source == "vocals" and args.separation == "hpss":
        raise ValueError("--note-source vocals requires Demucs separation")
    slots = args.planner == "slots"
    has_lyrics_options = bool(args.lyrics or args.vocal_model or args.vocal_language)
    if args.note_source != "vocals" and has_lyrics_options and not slots:
        raise ValueError("--lyrics, --vocal-model and --vocal-language require --note-source vocals or --planner slots")
    use_vocals = args.note_source == "vocals"
    model = args.vocal_model
    if slots and not use_vocals:
        use_vocals = args.separation != "hpss" and demucs_available() and (
            has_lyrics_options or resolve_model(model) is not None)
        if has_lyrics_options and not use_vocals:
            raise ValueError("Syllable options require Demucs separation")
    weights = {
        knob: getattr(args, knob) for knob in KNOBS if getattr(args, knob) is not None
    }
    options = dict(bpm=args.bpm, offset_ms=args.offset, separation=args.separation,
                   vocals=use_vocals, lyrics=args.lyrics, vocal_model=model, vocal_language=args.vocal_language)
    if slots:
        analysis, levels = analyze_with_levels(
            path, **options, optional_vocals=args.note_source == "auto" and not has_lyrics_options)
    else:
        analysis, levels = analyze(path, **options), {}
    slug = re.sub(r"[^\w-]+", "-", title, flags=re.UNICODE).strip("-_")[:48] or "song"
    folder = args.out / f"{slug}-{analysis.audio_hash[:8]}"
    if folder.exists() and (not args.force or not (folder / "quality.json").is_file()):
        raise FileExistsError(f"{folder} already exists. Use --force to regenerate a MofuChart output.")
    if folder.is_symlink():
        raise ValueError(f"Output folder {folder} is a symbolic link")
    charts, style, comparison, alternatives = select_arrangement(
        analysis, args.difficulty, args.seed, weights, args.style, note_source=args.note_source,
        planner=args.planner, levels=levels,
    )
    metadata = Metadata(title, args.artist, tuple(args.composer), tuple(args.vocalist),
                        args.preview_image, args.background_image)
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mofuchart-", dir=args.out) as scratch:
        stage = Path(scratch) / "staged"
        song = export_song(stage, path, analysis, charts, metadata)
        validation = validate(stage)
        if alternatives:
            (stage / "candidates").mkdir()
            for name, events in alternatives.items():
                write_json(stage / comparison[name]["file"], chart_data(events))
        write_report(stage, analysis, charts, song, validation, style, args.seed, candidates=comparison,
                     note_source=args.note_source, planner=args.planner)
        if not validation.valid:
            raise ValueError("Generated export failed validation: " + "; ".join(validation.errors))
        converted = None
        if args.format in EXPERIMENTAL_FORMATS:
            converted = convert_export(stage, stage / args.format, args)
        backup = Path(scratch) / "previous"
        if folder.exists():
            if not args.force or not (folder / "quality.json").is_file():
                raise FileExistsError(f"{folder} already exists")
            folder.rename(backup)
        try:
            stage.rename(folder)
        except OSError:
            if backup.exists():
                backup.rename(folder)
            raise
        if converted is not None:
            announce_export(replace(converted, path=folder / converted.path.relative_to(stage)), args.format)
    return folder


def build_parser():
    from .benchmark.runner import add_parser as benchmark_parser

    parser = argparse.ArgumentParser(prog="mofuchart")
    commands = parser.add_subparsers(dest="command", required=True)
    analysis_parser = commands.add_parser("analyze", help="Cache audio analysis and print a summary")
    analysis_parser.add_argument("audio", type=Path)
    analysis_parser.add_argument("--json", action="store_true", help="Print the complete serialized analysis")
    analysis_options(analysis_parser)
    single = commands.add_parser("generate", help="Generate a song and optionally convert it")
    single.add_argument("audio", type=Path)
    single.add_argument("--title")
    generate_options(single)
    batch = commands.add_parser("batch", help="Generate charts for audio files in a directory")
    batch.add_argument("directory", type=Path)
    generate_options(batch)
    conversion = commands.add_parser("export", help="Convert a local PH song to an EXPERIMENTAL format")
    conversion.add_argument("song_dir", type=Path)
    conversion.add_argument("--format", choices=(*EXPERIMENTAL_FORMATS, "diva-f"), required=True)
    conversion.add_argument("--out", type=Path, required=True)
    megamix_export_options(conversion)
    vita_export_options(conversion)
    port = commands.add_parser("convert-megamix-to-f", help="Convert a local Mega Mix+ PV to a Vita override")
    port.add_argument("--mm-pv-id", type=int, help="Source PV ID in the official catalog or selected mod")
    port.add_argument("--mod-dir", type=Path, help="Read a local DivaModLoader mod folder")
    port.add_argument("--out", required=True, type=Path)
    port.add_argument("--song-name", help="Song list title for the Vita (default: the source's romaji, else its title)")
    megamix_export_options(port)
    vita_export_options(port, required=True)
    vita = commands.add_parser("vita-build", help="Build a playlist of Vita songs; optionally install or push it")
    vita.add_argument("playlist", type=Path, help="Playlist TOML (see docs/vita-playlist.example.toml)")
    vita.add_argument("--force", action="store_true", help="Re-export every song even if unchanged")
    vita.add_argument("--vpk", action="store_true", help="Also write the side-install VPK (needs mmfe =)")
    vita.add_argument("--vita3k", action="store_true", help="Copy the result into Vita3K (needs vita3k_app =)")
    vita.add_argument("--push", action="store_true", help="Send changed files to the Vita over FTP (needs vita_ftp =)")
    merger = commands.add_parser("merge-diva-f", help="Merge Vita overrides against a loose base ROM")
    merger.add_argument("packages", nargs="+", type=Path)
    merger.add_argument("--pv-db", required=True, type=Path, help="Base loose rom/pv_db.txt")
    merger.add_argument("--out", required=True, type=Path)
    merger.add_argument("--renumber", action="store_true", help="Assign fresh IDs to colliding PVs")
    merger.add_argument("--replace", action="append", default=[], metavar="PACKAGE=PV",
                        help="Put a single-PV package in place of an existing base PV (repeatable)")
    validation_parser = commands.add_parser("validate", help="Validate a generated song folder")
    validation_parser.add_argument("path", type=Path)
    evaluation = commands.add_parser("evaluate", help="Compare generated charts with official Mega Mix+ priors")
    evaluation.add_argument("song_dir", type=Path)
    evaluation.add_argument("--json", action="store_true", help="Print metric distances and playability checks")
    installation = commands.add_parser("install", help="Copy an export into the editable song library")
    installation.add_argument("song_dir", type=Path)
    installation.add_argument("--force", action="store_true")
    installation.add_argument("--data-dir", type=Path, help="Override the Project Heartbeat user data directory")
    removal = commands.add_parser("uninstall", help="Remove unchanged files from a recorded installation")
    removal.add_argument("id")
    removal.add_argument("--data-dir", type=Path, help="Override the Project Heartbeat user data directory")
    for command in (installation, removal):
        command.add_argument("--format", choices=("heartbeat", "megamix", "diva-f"), default="heartbeat")
        command.add_argument("--game-dir", type=Path, help="Select the Mega Mix+ game directory")
        command.add_argument("--app-dir", type=Path, help="Select the DIVA f Vita app directory")
        command.add_argument("--yes", action="store_true", help="Confirm changes to the game installation")
    cache = commands.add_parser("cache", help="Manage cached analysis")
    cache.add_argument("action", choices=("list", "clear"))
    commands.add_parser("steam", help="Find supported game installations")
    benchmark_parser(commands)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        match args.command:
            case "analyze":
                analysis = analyze(args.audio, bpm=args.bpm, offset_ms=args.offset, separation=args.separation)
                if args.json:
                    print(json.dumps(asdict(analysis), indent=2, ensure_ascii=False, allow_nan=False))
                else:
                    print(f"{analysis.duration:.2f} s · {analysis.timing.bpm:g} BPM · "
                          f"{analysis.timing.meter}/4 · {len(analysis.onsets)} attacks · {analysis.separation}")
                    for segment in analysis.timing.segments:
                        print(f"  {segment.start:8.3f} s  {segment.bpm:g} BPM")
            case "benchmark":
                from .benchmark.runner import run

                return run(args)
            case "generate":
                print(generate_one(args.audio, args, args.title if args.title is not None else args.audio.stem))
            case "batch":
                files = sorted(p for p in args.directory.iterdir()
                               if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS)
                if not files:
                    raise ValueError("No supported audio files in the batch directory")
                failures = 0
                for audio in files:
                    try:
                        print(generate_one(audio, args, audio.stem))
                    except (OSError, ValueError) as exc:
                        print(f"{audio.name}: {exc}", file=sys.stderr)
                        failures += 1
                return int(bool(failures))
            case "export":
                announce_export(convert_export(args.song_dir, args.out, args), args.format)
            case "convert-megamix-to-f":
                if args.mm_pv_id is None and args.mod_dir is None:
                    raise ValueError("Select an official song with --mm-pv-id or supply --mod-dir")
                result = megamix_to_f.convert(
                    args.out, mm_pv_id=args.mm_pv_id, mod_dir=args.mod_dir, game_dir=args.game_dir, pv_id=args.pv_id,
                    song_name=args.song_name,
                    pv_db=args.pv_db, layout=args.layout or "rom-patch", title_id=args.title_id,
                    unlock_record=args.unlock_record, fill_difficulties=args.fill_difficulties or "copy",
                )
                announce_export(result, "diva-f")
            case "vita-build":
                playlist = vita_build.load_playlist(args.playlist)
                rom_patch = vita_build.build(playlist, force=args.force)
                if args.vpk:
                    if playlist.mmfe is None:
                        raise ValueError("Set mmfe = in the playlist to build the VPK")
                    vpk = playlist.out / f"{playlist.title_id}.vpk"
                    vita_vpk.build_vpk(playlist.mmfe, rom_patch, vpk, title_id=playlist.title_id, title=playlist.title)
                    print(f"VPK: {vpk}")
                if args.vita3k:
                    if playlist.vita3k_app is None:
                        raise ValueError("Set vita3k_app = in the playlist to install into Vita3K")
                    vita_build.install_vita3k(rom_patch, playlist.vita3k_app)
                if args.push:
                    if playlist.vita_ftp is None:
                        raise ValueError("Set vita_ftp = in the playlist to push to the Vita")
                    vita_build.push(rom_patch, playlist.vita_ftp, playlist.title_id,
                                    playlist.out / f"pushed-{playlist.title_id}.json")
            case "merge-diva-f":
                require_local_output(args.out)
                replacements = {}
                for item in args.replace:
                    package, sep, pv_id = item.rpartition("=")
                    if not sep or not package or not pv_id.isdigit():
                        raise ValueError(f"--replace expects PACKAGE=PV, got {item!r}")
                    replacements[Path(package)] = int(pv_id)
                for package, old, new in diva_f_merge.merge_packages(args.packages, args.out, pv_db=args.pv_db,
                                                                      renumber=args.renumber, replace=replacements):
                    print(f"{package}: PV {old} → {new}")
                print(args.out / "rom_patch/rom")
            case "validate":
                path = args.path.parent if args.path.is_file() and args.path.name == "song.json" else args.path
                result = validate(path)
                for message in result.warnings:
                    print(f"Warning: {message}", file=sys.stderr)
                for message in result.errors:
                    print(f"Error: {message}", file=sys.stderr)
                if result.valid:
                    print(f"Valid Project Heartbeat song: {path}")
                return int(not result.valid)
            case "evaluate":
                results = evaluate_folder(args.song_dir)
                if args.json:
                    print(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False))
                else:
                    for name, data in results.items():
                        flags = ", ".join(f"{count} {key.replace('_', ' ')}" for key, count in data["playability"].items() if count)
                        print(f"{name.title():<15} {data['officialness']:5.1f}/100 · {data['measurements']['onsets']} onsets"
                              + (f" · {flags}" if flags else " · no playability flags"))
            case "install":
                if args.app_dir is not None and args.format != "diva-f":
                    raise ValueError("--app-dir applies only to DIVA f")
                if args.format == "diva-f":
                    if args.force or args.data_dir is not None or args.game_dir is not None:
                        raise ValueError("DIVA f uses --app-dir and refuses to overwrite existing files")
                    print(diva_f_install.install_mod(args.song_dir, args.app_dir, confirmed=args.yes))
                elif args.format == "megamix":
                    if args.force or args.data_dir is not None:
                        raise ValueError("Mega Mix+ uses --game-dir and refuses to overwrite an installed mod")
                    target = megamix.install_mod(args.song_dir, args.game_dir, confirmed=args.yes)
                    print(f"Installed EXPERIMENTAL Mega Mix+ mod: {target}")
                else:
                    if args.data_dir is not None:
                        require_local_output(args.data_dir / "editor_songs" / args.song_dir.name)
                    print(install(args.song_dir, args.data_dir, force=args.force))
            case "uninstall":
                if args.app_dir is not None and args.format != "diva-f":
                    raise ValueError("--app-dir applies only to DIVA f")
                if args.format == "diva-f":
                    if args.data_dir is not None or args.game_dir is not None:
                        raise ValueError("Use --app-dir for DIVA f")
                    preserved = diva_f_install.uninstall_mod(args.id, args.app_dir, confirmed=args.yes)
                elif args.format == "megamix":
                    if args.data_dir is not None:
                        raise ValueError("Use --game-dir for Mega Mix+")
                    preserved = megamix.uninstall_mod(args.id, args.game_dir, confirmed=args.yes)
                else:
                    if args.data_dir is not None:
                        require_local_output(args.data_dir / "editor_songs" / args.id)
                    preserved = uninstall(args.id, args.data_dir)
                for file in preserved:
                    print(f"Preserved modified file: {file}")
            case "cache":
                entries = cache_entries()
                if args.action == "clear":
                    for path in entries:
                        path.unlink(missing_ok=True)
                    print(f"Removed {len(entries)} cached analyses")
                else:
                    for path in entries:
                        print(f"{path.name}  {path.stat().st_size:,} bytes")
            case "steam":
                for name, paths in detect_installs().items():
                    print(f"{name}: {', '.join(map(str, paths)) if paths else 'not found'}")
    except (OSError, ValueError) as exc:
        print(f"mofuchart: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
