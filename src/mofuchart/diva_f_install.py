"""Install one owned Vita override into an existing app directory."""

import json
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .export.diva_f import PV_KEY
from .export.diva_f_layout import OVERRIDE, package_rom, relative_path, rom_files
from .install import MANIFEST, OWNER, checksum, install_lock


def _root(app: Path | None, confirmed: bool) -> Path:
    if not confirmed:
        raise ValueError("Confirm DIVA f installation changes with --yes")
    if app is None or app.is_symlink() or not (app / "rom/pv_db.txt").is_file():
        raise ValueError("Select an existing DIVA f app with a loose rom/pv_db.txt using --app-dir")
    root = app / OVERRIDE.parent
    if root.is_symlink() or (root / "rom").is_symlink():
        raise ValueError("DIVA f override directories must be real directories")
    return root


@contextmanager
def _stage_rom(root: Path):
    target = root / "rom"
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError(f"Invalid Vita override directory {target}")
    with tempfile.TemporaryDirectory(dir=root, prefix=".mofuchart-") as scratch:
        stage, backup = Path(scratch) / "rom", Path(scratch) / "backup"
        if target.exists():
            shutil.copytree(target, stage, symlinks=True)
        else:
            stage.mkdir()
        yield stage
        if target.exists():
            target.rename(backup)
        try:
            stage.rename(target)
        except OSError:
            if backup.exists():
                backup.rename(target)
            raise


def install_mod(source: Path, app: Path | None, *, confirmed: bool = False) -> Path:
    root = _root(app, confirmed)
    rom = package_rom(source)
    if rom.resolve().is_relative_to(root.parent.resolve()) or root.resolve().is_relative_to(rom.resolve()):
        raise ValueError("Choose a Vita package outside the app folder")
    files = rom_files(rom)
    db = files.get(Path("pv_db.txt"))
    if db is None or not PV_KEY.search(db.read_text(encoding="utf-8-sig")):
        raise ValueError("Vita package must contain a PV database")
    with install_lock(root):
        with _stage_rom(root) as stage:
            manifest = stage / MANIFEST
            if manifest.exists() or manifest.is_symlink():
                raise FileExistsError("A MofuChart DIVA f override is already installed")
            existing = {path.relative_to(stage).as_posix().casefold(): path for path in stage.rglob("*")}
            hashes = {}
            for relative, source_file in files.items():
                if relative.as_posix().casefold() in existing:
                    raise FileExistsError(f"Existing Vita override file: {relative}")
                for parent in relative.parents:
                    entry = existing.get(parent.as_posix().casefold())
                    if entry and (entry != stage / parent or entry.is_symlink() or not entry.is_dir()):
                        raise ValueError(f"Conflicting Vita override directory: {parent}")
                path = stage / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source_file, path)
                hashes[relative.as_posix()] = checksum(path)
            manifest.write_text(json.dumps({"owner": OWNER, "format": "diva-f", "files": hashes}, indent=2) + "\n")
    return root / "rom"


def uninstall_mod(app_id: str, app: Path | None, *, confirmed: bool = False) -> list[str]:
    root = _root(app, confirmed)
    if app_id != root.parent.name:
        raise ValueError("Uninstall ID must match the app folder name")
    with install_lock(root):
        with _stage_rom(root) as stage:
            manifest = stage / MANIFEST
            if manifest.is_symlink() or not manifest.is_file():
                raise ValueError("No recorded MofuChart DIVA f installation")
            data = json.loads(manifest.read_text())
            if not isinstance(data, dict) or (data.get("owner"), data.get("format")) != (OWNER, "diva-f"):
                raise ValueError("Invalid DIVA f installation manifest")
            hashes = data.get("files")
            if not isinstance(hashes, dict) or any(not isinstance(digest, str) for digest in hashes.values()):
                raise ValueError("Invalid DIVA f installation files")
            preserved = []
            for name, digest in hashes.items():
                relative = relative_path(name)
                path = stage / relative
                if any((stage / part).is_symlink() for part in (relative, *relative.parents)):
                    preserved.append(name)
                elif path.is_file() and checksum(path) == digest:
                    path.unlink()
                    for parent in path.parents:
                        if parent == stage or any(parent.iterdir()):
                            break
                        parent.rmdir()
                elif path.exists():
                    preserved.append(name)
            manifest.unlink()
    return preserved
