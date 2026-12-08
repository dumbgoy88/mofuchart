"""Locate local Vita package ROMs and enumerate their regular files."""

from pathlib import Path

OVERRIDE = Path("rom_patch/rom")
TITLE_IDS = {"rom-patch": "PCSE00326", "repatch": "MMFE21622"}


def package_rom(source: Path) -> Path:
    if source.is_symlink() or not source.is_dir():
        raise ValueError(f"Expected a Vita override directory: {source}")
    if source.name == "rom" or (source / "pv_db.txt").is_file():
        return source
    roots = [source, *(path for path in source.iterdir() if path.is_dir() and not path.is_symlink())]
    candidates = set()
    for root in roots:
        for suffix in (OVERRIDE, Path("rom")):
            if (root / suffix).is_dir() and not any((root / part).is_symlink() for part in (suffix, *suffix.parents)):
                candidates.add(root / suffix)
    if len(candidates) != 1:
        raise ValueError(f"Expected exactly one Vita override ROM under {source}")
    return candidates.pop()


def relative_path(name: str) -> Path:
    path = Path(name)
    if not path.parts or path.is_absolute() or any(part.startswith(".") for part in path.parts) or any(c in name for c in "\\\0"):
        raise ValueError(f"Invalid ROM path {name!r}")
    return path


def rom_files(rom: Path) -> dict[Path, Path]:
    files = {}
    names = set()
    for path in sorted(rom.rglob("*")):
        relative = relative_path(path.relative_to(rom).as_posix())
        name = relative.as_posix().casefold()
        if name in names or path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError(f"Unsupported or ambiguous ROM path {path}")
        names.add(name)
        if path.is_file():
            files[relative] = path
    return files
