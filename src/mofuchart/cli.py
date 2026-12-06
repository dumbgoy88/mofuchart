"""Command-line entry points for the local MofuChart workflow."""

import argparse
import json
import re
import sys
import tempfile
from dataclasses import asdict, replace
from pathlib import Path

from .analysis import analyze, cache_entries
from .difficulty import DIFFICULTIES
from .export.heartbeat import Metadata, export_song
from .generate import generate_chart
from .install import install, uninstall
from .profiles import KNOBS, PROFILES
from .report import write_report
from .steam import detect_installs
from .validate import validate

AUDIO_EXTENSIONS = {".aac", ".aif", ".aiff", ".alac", ".flac", ".m4a", ".mka", ".mp3",
                    ".mp4", ".ogg", ".opus", ".wav", ".webm", ".wma"}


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
    parser.add_argument("--style", choices=PROFILES, default="balanced")
    parser.add_argument("--format", choices=["heartbeat"], default="heartbeat")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=Path("output"), help="Parent directory for generated song folders")
    parser.add_argument("--preview-image", type=Path)
    parser.add_argument("--background-image", type=Path)
    parser.add_argument("--force", action="store_true", help="Replace the existing generated output folder")
    for knob in KNOBS:
        parser.add_argument("--" + knob.replace("_", "-"), type=multiplier,
                            help="Override the corresponding style weight (0–3)")


def generate_one(path: Path, args, title: str) -> Path:
    if not title.strip():
        raise ValueError("Song title must not be empty")
    profile = replace(PROFILES[args.style], **{
        knob: getattr(args, knob) for knob in KNOBS if getattr(args, knob) is not None
    })
    analysis = analyze(path, bpm=args.bpm, offset_ms=args.offset, separation=args.separation)
    slug = re.sub(r"[^\w-]+", "-", title, flags=re.UNICODE).strip("-_")[:48] or "song"
    folder = args.out / f"{slug}-{analysis.audio_hash[:8]}"
    if folder.exists() and (not args.force or not (folder / "quality.json").is_file()):
        raise FileExistsError(f"{folder} already exists. Use --force to regenerate a MofuChart output.")
    if folder.is_symlink():
        raise ValueError(f"Output folder {folder} is a symbolic link")
    charts = {name: generate_chart(analysis, name, profile, args.seed) for name in args.difficulty}
    metadata = Metadata(title, args.artist, tuple(args.composer), tuple(args.vocalist),
                        args.preview_image, args.background_image)
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".mofuchart-", dir=args.out) as scratch:
        stage = Path(scratch) / "staged"
        song = export_song(stage, path, analysis, charts, metadata)
        validation = validate(stage)
        write_report(stage, analysis, charts, song, validation, args.style, args.seed)
        if not validation.valid:
            raise ValueError("Generated export failed validation: " + "; ".join(validation.errors))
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
    return folder


def build_parser():
    parser = argparse.ArgumentParser(prog="mofuchart")
    commands = parser.add_subparsers(dest="command", required=True)
    analysis_parser = commands.add_parser("analyze", help="Cache audio analysis and print a summary")
    analysis_parser.add_argument("audio", type=Path)
    analysis_parser.add_argument("--json", action="store_true", help="Print the complete serialized analysis")
    analysis_options(analysis_parser)
    single = commands.add_parser("generate", help="Generate a native Project Heartbeat song")
    single.add_argument("audio", type=Path)
    single.add_argument("--title")
    generate_options(single)
    batch = commands.add_parser("batch", help="Generate charts for audio files in a directory")
    batch.add_argument("directory", type=Path)
    generate_options(batch)
    validation_parser = commands.add_parser("validate", help="Validate a generated song folder")
    validation_parser.add_argument("path", type=Path)
    installation = commands.add_parser("install", help="Copy an export into the editable song library")
    installation.add_argument("song_dir", type=Path)
    installation.add_argument("--force", action="store_true")
    installation.add_argument("--data-dir", type=Path, help="Override the Project Heartbeat user data directory")
    removal = commands.add_parser("uninstall", help="Remove unchanged files from a recorded installation")
    removal.add_argument("id")
    removal.add_argument("--data-dir", type=Path, help="Override the Project Heartbeat user data directory")
    cache = commands.add_parser("cache", help="Manage cached analysis")
    cache.add_argument("action", choices=("list", "clear"))
    commands.add_parser("steam", help="Find supported game installations")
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
            case "install":
                print(install(args.song_dir, args.data_dir, force=args.force))
            case "uninstall":
                for file in uninstall(args.id, args.data_dir):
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
