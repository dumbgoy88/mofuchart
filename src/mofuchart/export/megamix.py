"""Experimental Future Tone DSC and DivaModLoader song packages."""

import json
import re
import shutil
import struct
import tomllib
from bisect import bisect_right
from collections import Counter
from itertools import groupby
from pathlib import Path

import soundfile as sf

from ..audio import ffmpeg
from ..install import MANIFEST, OWNER, checksum, install_lock
from ..steam import detect_installs
from .ph_reader import (
    MEGAMIX_GAME, Chart, ExportResult, Song, Tempo, audio_offset_filter, read_song, require_local_output,
    single_line, staged_output,
)

VERSION = 0x14050921
FT_VERSIONS = {0x13122519, 0x14012316, 0x14031318, VERSION, 0x15021718, 0x15122517, 0x16030121}
# DSC Studio db_ft.js at 517c05fcddb567f26304219b4482f9b618d33089.
FT_ARITIES = (
    0, 1, 4, 2, 2, 2, 7, 4, 2, 6, 2, 1, 6, 2, 1, 1,
    3, 2, 3, 5, 5, 4, 4, 5, 2, 0, 2, 4, 2, 2, 1, 21,
    0, 3, 2, 5, 1, 1, 7, 1, 1, 2, 1, 2, 1, 2, 3, 3,
    1, 2, 2, 3, 6, 6, 1, 1, 2, 3, 1, 2, 2, 4, 4, 1,
    2, 1, 2, 1, 1, 3, 3, 3, 2, 1, 9, 3, 2, 4, 2, 3,
    2, 24, 1, 2, 1, 3, 1, 3, 4, 1, 2, 6, 3, 2, 3, 3,
    4, 1, 1, 3, 3, 4, 2, 3, 3, 8, 2,
)
END, TIME, MIKU_DISP, TARGET, MUSIC_PLAY, BAR_TIME_SET, PV_END, TARGET_FLYING_TIME = (
    0x00, 0x01, 0x04, 0x06, 0x19, 0x1C, 0x20, 0x3A,
)
PV_BRANCH_MODE = 0x41
BUTTONS = (0, 3, 2, 1, 12, 13, 15, 16)
DIFFICULTY_SUFFIX = {"easy": "easy", "normal": "normal", "hard": "hard",
                     "extreme": "extreme", "extra extreme": "extreme_1"}
DEFAULT_PV_ID = 9500
OFFICIAL_CACHE = Path.home() / ".cache/mofuchart-research/official/cpk"
MOD_NAME = re.compile(r"MofuChart-PV([1-9][0-9]{0,3})")
PV_KEY = re.compile(rb"(?im)^\s*pv_([0-9]+)\.")
PV_ASSET = re.compile(r"(?i)(?:^|_)pv_?([0-9]+)(?=\D|$)")


def read_dsc(data: bytes) -> list[tuple[int, tuple[int, ...]]]:
    """Decode FT integer commands using the reference table."""
    if len(data) < 8 or len(data) % 4:
        raise ValueError("Invalid DSC length")
    version, = struct.unpack_from("<I", data)
    if version not in FT_VERSIONS:
        raise ValueError(f"Unsupported FT DSC version 0x{version:08x}")
    commands = []
    offset = 4
    while offset < len(data):
        opcode, = struct.unpack_from("<I", data, offset)
        if opcode >= len(FT_ARITIES):
            raise ValueError(f"Unknown FT DSC opcode {opcode:#x} at byte {offset}")
        count = FT_ARITIES[opcode]
        offset += 4
        if offset + count * 4 > len(data):
            raise ValueError(f"Truncated DSC opcode {opcode:#x}")
        commands.append((opcode, struct.unpack_from(f"<{count}i", data, offset)))
        offset += count * 4
        if opcode == 0:
            if offset != len(data):
                raise ValueError("Trailing data after DSC END")
            return commands
    raise ValueError("Missing DSC END")


def write_dsc(song: Song, chart: Chart) -> bytes:
    """Serialize song-relative PH hits as FT appearance timestamps and TARGETs."""
    base = Tempo(0, song.bpm)
    tempo_times = [tempo.time for tempo in song.tempos]
    groups = []
    for hit, group in groupby(enumerate(chart.notes), key=lambda item: item[1].time):
        members = list(group)
        tempo_index = bisect_right(tempo_times, hit) - 1
        tempo = song.tempos[tempo_index] if tempo_index >= 0 else base
        manual = [note.flight_ms for _, note in members if note.flight_ms is not None]
        preferred = min(manual, default=tempo.flight_ms)
        groups.append((hit, preferred, members))

    music = max(0, groups[0][1] - groups[0][0]) if groups else 0
    end = music + round(song.duration * 1000)
    if end * 100 >= 2**31:
        raise ValueError("Song or lead-in exceeds the FT timestamp range")
    current_time = 0
    rounded_bpm = round(song.bpm)
    active_flight = 240_000 // rounded_bpm
    words = [VERSION, PV_BRANCH_MODE, 0, TIME, 0, MIKU_DISP, 0, 0, BAR_TIME_SET, rounded_bpm, 3]

    def at(time: int) -> None:
        nonlocal current_time
        if time != current_time:
            words.extend((TIME, time * 100))
            current_time = time

    music_started = False
    last_spawn = -1
    for hit, preferred, members in groups:
        # Keep consecutive spawn groups distinct when a flight change would reverse their order.
        spawn = max(last_spawn + 1, hit + music - preferred)
        flight = hit + music - spawn
        if not music_started and spawn >= music:
            at(music)
            words.append(MUSIC_PLAY)
            music_started = True
        at(spawn)
        if flight != active_flight:
            words.extend((TARGET_FLYING_TIME, flight))
            active_flight = flight
        for index, note in members:
            if note.button >= len(BUTTONS):
                raise ValueError(f"{chart.name}: PH button {note.button} at {hit} ms has no FT equivalent")
            target = BUTTONS[note.button]
            x = note.x
            if note.hold or (note.kind == "SustainNote" and note.button < 4):
                target += 4
            if index in chart.chains:
                target += 3
                # Reverse the PH importer's visual offset for a chain head.
                x = min(1920, max(0, x + (20 if note.button == 4 else -20)))
            words.extend((
                TARGET, target, round(x * 250), round(note.y * 250),
                round(((note.angle + 270) % 360 - 180) * 1000),
                round(note.distance * 250), round(note.amplitude), round(note.frequency),
            ))
        last_spawn = spawn
    if not music_started:
        at(music)
        words.append(MUSIC_PLAY)
    at(end)
    words.extend((PV_END, END))
    try:
        return struct.pack(f"<{len(words)}i", *words)
    except struct.error as exc:
        raise ValueError(f"{chart.name}: a target value exceeds the FT integer range") from exc


def game_directory(game_dir: Path | None = None) -> Path | None:
    if game_dir is not None:
        if not game_dir.is_dir():
            raise ValueError(f"Missing Mega Mix+ game directory {game_dir}")
        return game_dir.resolve()
    paths = detect_installs()[MEGAMIX_GAME]
    if len(paths) > 1:
        raise ValueError("Multiple Mega Mix+ installations found. Select one with --game-dir.")
    return paths[0] if paths else None


def _mods_directory(game: Path) -> Path:
    config = game / "config.toml"
    name = tomllib.loads(config.read_text(encoding="utf-8-sig")).get("mods", "mods") if config.is_file() else "mods"
    relative = Path(name) if isinstance(name, str) else Path(".")
    target = (game / relative).resolve()
    if relative.is_absolute() or target == game or not target.is_relative_to(game):
        raise ValueError("DivaModLoader's mods directory must be inside the selected game directory")
    return target


def occupied_pv_ids(*roots: Path) -> set[int]:
    ids = set()
    for root in roots:
        for path in root.rglob("*"):
            if "pv_db" in path.name.lower() and path.suffix.lower() == ".txt" and path.is_file():
                ids.update(int(match) for match in PV_KEY.findall(path.read_bytes().removeprefix(b"\xef\xbb\xbf")))
            match = PV_ASSET.search(path.name)
            if match and path.is_file():
                ids.add(int(match[1]))
    return ids


def choose_pv_id(requested: int | None, game: Path | None, output_parent: Path) -> int:
    roots = [OFFICIAL_CACHE, output_parent]
    if game is not None:
        roots.extend((_mods_directory(game), game / "rom"))
    occupied = occupied_pv_ids(*roots)
    if requested is not None:
        if not 1 <= requested <= 9999:
            raise ValueError("PV ID must be between 1 and 9999")
        if requested in occupied:
            raise ValueError(f"PV ID {requested} is already in use")
        return requested
    for candidate in (*range(DEFAULT_PV_ID, 10000), *range(9000, DEFAULT_PV_ID)):
        if candidate not in occupied:
            return candidate
    raise ValueError("No free PV ID in the 9000–9999 range")


def _pv_database(song: Song, pv_id: int) -> str:
    title, artist = single_line(song.title), single_line(song.artist)
    stem = f"pv_{pv_id:03d}"
    fields = {
        "bpm": round(song.bpm),
        "difficulty.attribute.original": 1,
        "difficulty.attribute.slide": int(any(n.button in (4, 5) for c in song.charts for n in c.notes)),
        "difficulty.encore.length": 0,
        "song_name": title,
        "song_name_en": title,
        "song_name_reading": "",
        "song_file_name": f"rom/sound/song/{stem}.ogg",
        "songinfo.music": artist,
        "songinfo_en.music": artist,
        "performer.num": 1,
        "performer.0.chara": "MIK",
        "performer.0.pv_costume": 1,
        "performer.0.type": "VOCAL",
        "motion.01": "CMN_POSE_DEFAULT_T",
        "sabi.start_time": f"{song.preview / 1000:.3f}",
        "sabi.play_time": f"{min(20, song.duration - song.preview / 1000):.6f}",
        "se_name": "01_button1",
        "slide_name": "slide_se13",
        "slidertouch_name": "slide_windchime",
        "chainslide_first_name": "slide_long02a",
        "chainslide_sub_name": "slide_button08",
        "chainslide_success_name": "slide_ok03",
        "chainslide_failure_name": "slide_ng03",
    }
    counts = dict.fromkeys(("easy", "normal", "hard", "extreme"), 0)
    for chart in song.charts:
        extra = chart.name == "extra extreme"
        category = "extreme" if extra else chart.name
        stem_key = f"difficulty.{category}.{counts[category]}"
        counts[category] += 1
        half_stars = int(chart.stars * 2 + 0.5)
        fields.update({
            f"{stem_key}.edition": int(extra),
            f"{stem_key}.attribute.extra": int(extra),
            f"{stem_key}.attribute.original": int(not extra),
            f"{stem_key}.attribute.slide": int(any(note.button in (4, 5) for note in chart.notes)),
            f"{stem_key}.level": f"PV_LV_{half_stars // 2:02d}_{half_stars % 2 * 5}",
            f"{stem_key}.level_sort_index": 50,
            f"{stem_key}.script_file_name": f"rom/script/{stem}_{DIFFICULTY_SUFFIX[chart.name]}.dsc",
            f"{stem_key}.script_format": f"0x{VERSION:08x}",
            f"{stem_key}.version": 1,
        })
    fields.update({f"difficulty.{name}.length": count for name, count in counts.items()})
    return "".join(f"{stem}.{key}={val}\n" for key, val in sorted(fields.items()))


def export_song(source: Path, output: Path, *, pv_id: int | None = None,
                game_dir: Path | None = None) -> ExportResult:
    require_local_output(output, game_dir)
    game = game_directory(game_dir)
    song = read_song(source)
    pv_id = choose_pv_id(pv_id, game, output.parent)
    name = f"MofuChart-PV{pv_id}"
    stem = f"pv_{pv_id:03d}"
    warnings = []
    for chart in song.charts:
        kinds = Counter(n.kind for n in chart.notes)
        if kinds["DoubleNote"]:
            warnings.append(f"{chart.name}: {kinds['DoubleNote']} console doubles converted to taps")
        if kinds["SustainNote"]:
            warnings.append(f"{chart.name}: {kinds['SustainNote']} timed sustains converted to arcade holds")
        for _, chord in groupby(chart.notes, key=lambda note: note.time):
            members = list(chord)
            explicit = {note.flight_ms for note in members if note.flight_ms is not None}
            if len(explicit) > 1:
                warnings.append(f"{chart.name}: chord at {members[0].time} ms uses its shortest manual flight")
    with staged_output(output) as stage:
        mod = stage / "mods" / name
        rom = mod / "rom"
        (rom / "script").mkdir(parents=True)
        (rom / "sound/song").mkdir(parents=True)
        title = json.dumps(single_line(song.title), ensure_ascii=False)
        (mod / "config.toml").write_text(
            f'enabled = true\ninclude = ["."]\nname = {title}\n'
            'author = "MofuChart"\ndescription = "EXPERIMENTAL audio-only chart export"\n',
            encoding="utf-8",
        )
        (rom / "mod_pv_db.txt").write_text(_pv_database(song, pv_id), encoding="utf-8", newline="\r\n")
        for chart in song.charts:
            suffix = DIFFICULTY_SUFFIX[chart.name]
            (rom / "script" / f"{stem}_{suffix}.dsc").write_bytes(write_dsc(song, chart))
        audio = rom / "sound/song" / f"{stem}.ogg"
        info = sf.info(song.audio)
        if not song.audio_offset_ms and (
            info.format, info.subtype, info.channels, info.samplerate
        ) == ("OGG", "VORBIS", 2, 44100):
            shutil.copyfile(song.audio, audio)
        else:
            ffmpeg(["-loglevel", "error", "-i", str(song.audio.resolve()), "-map", "0:a:0",
                    "-map_metadata", "-1", *audio_offset_filter(song.audio_offset_ms),
                    "-ac", "2", "-ar", "44100", "-c:a", "libvorbis",
                    "-q:a", "6", str(audio.resolve())])
    return ExportResult(output / "mods" / name, tuple(warnings), pv_id)


def _package_files(pv_id: int) -> tuple[set[Path], set[Path]]:
    stem = f"pv_{pv_id:03d}"
    required = {Path("config.toml"), Path("rom/mod_pv_db.txt"), Path(f"rom/sound/song/{stem}.ogg")}
    scripts = {Path(f"rom/script/{stem}_{suffix}.dsc") for suffix in DIFFICULTY_SUFFIX.values()}
    return required, scripts


def _safe_file(root: Path, relative: Path) -> bool:
    path = root / relative
    return path.is_file() and not any((root / part).is_symlink() for part in (relative, *relative.parents))


def _install_root(game_dir: Path | None) -> tuple[Path, Path]:
    game = game_directory(game_dir)
    if game is None or not (game / "DivaMegaMix.exe").is_file() or not (game / "dinput8.dll").is_file():
        raise ValueError("Select a Mega Mix+ installation with DivaModLoader using --game-dir")
    return game, _mods_directory(game)


def install_mod(source: Path, game_dir: Path | None, *, confirmed: bool = False) -> Path:
    if not confirmed:
        raise ValueError("Confirm Mega Mix+ installation with --yes")
    game, root = _install_root(game_dir)
    match = MOD_NAME.fullmatch(source.name)
    if match is None:
        package = source / "mods"
        candidates = [p for p in package.iterdir() if MOD_NAME.fullmatch(p.name)]
        if len(candidates) != 1:
            raise ValueError("Expected one MofuChart Mega Mix+ mod")
        source = candidates[0]
        match = MOD_NAME.fullmatch(source.name)
    if source.is_symlink() or (source.resolve().is_relative_to(root)):
        raise ValueError("Choose an exported mod outside the DivaModLoader mods directory")
    pv_id = int(match[1])
    required, scripts = _package_files(pv_id)
    present = {path for path in scripts if _safe_file(source, path)}
    if not present or not all(_safe_file(source, path) for path in required):
        raise ValueError("Incomplete MofuChart Mega Mix+ mod")
    database = (source / "rom/mod_pv_db.txt").read_bytes()
    if {int(value) for value in PV_KEY.findall(database)} != {pv_id}:
        raise ValueError("PV database does not match the mod ID")
    script_refs = {Path(ref.decode("ascii")) for ref in re.findall(
        rb"(?m)^[^\r\n=]+\.script_file_name=(rom/script/pv_[0-9]+_[a-z0-9_]+\.dsc)\r?$", database,
    )}
    if script_refs != present:
        raise ValueError("PV database chart paths do not match the mod files")
    for script in present:
        read_dsc((source / script).read_bytes())
    config = tomllib.loads((source / "config.toml").read_text(encoding="utf-8"))
    if config.get("include") != ["."] or any(key in config for key in ("dll", "dlls")):
        raise ValueError("Expected a data-only DivaModLoader configuration")
    target = root / source.name
    with install_lock(root):
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"{target} already exists")
        if pv_id in occupied_pv_ids(root, game / "rom", OFFICIAL_CACHE):
            raise ValueError(f"PV ID {pv_id} is already in use")
        # Use the shared staging and exclusive destination claim under the installer lock.
        with staged_output(target) as stage:
            hashes = {}
            for relative in sorted(required | present):
                path = stage / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source / relative, path)
                hashes[relative.as_posix()] = checksum(path)
            manifest = {"owner": OWNER, "format": "megamix", "id": target.name, "files": hashes}
            (stage / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return target


def uninstall_mod(mod_id: str, game_dir: Path | None, *, confirmed: bool = False) -> list[str]:
    if not confirmed:
        raise ValueError("Confirm Mega Mix+ removal with --yes")
    match = MOD_NAME.fullmatch(mod_id)
    if match is None:
        raise ValueError("Expected a mod ID of the form MofuChart-PV9500")
    _, root = _install_root(game_dir)
    target = root / mod_id
    manifest_path = target / MANIFEST
    with install_lock(root):
        if not _safe_file(target, Path(MANIFEST)):
            raise ValueError(f"No MofuChart installation for {mod_id}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        required, scripts = _package_files(int(match[1]))
        if not isinstance(manifest, dict) or (manifest.get("owner"), manifest.get("format"), manifest.get("id")) != (
            OWNER, "megamix", mod_id,
        ) or not isinstance(manifest.get("files"), dict):
            raise ValueError("Invalid MofuChart installation manifest")
        allowed = {path.as_posix() for path in required | scripts}
        hashes = manifest["files"]
        if any(name not in allowed or not isinstance(digest, str) for name, digest in hashes.items()):
            raise ValueError("Invalid file in MofuChart installation manifest")
        preserved = []
        parents = set()
        for name, digest in hashes.items():
            relative = Path(name)
            path = target / relative
            if _safe_file(target, relative) and checksum(path) == digest:
                path.unlink()
                parents.update(target / parent for parent in relative.parents)
            elif path.exists() or any((target / parent).is_symlink() for parent in (relative, *relative.parents)):
                preserved.append(name)
        manifest_path.unlink()
        for parent in sorted(parents, key=lambda path: len(path.parts), reverse=True):
            if not parent.is_symlink() and parent.is_dir() and not any(parent.iterdir()):
                parent.rmdir()
    return preserved
