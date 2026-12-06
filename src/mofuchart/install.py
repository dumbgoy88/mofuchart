"""Install and remove owned files in Project Heartbeat's editable song directory."""

import fcntl
import hashlib
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .export.heartbeat import write_json
from .validate import local_file, read_object, validate

MANIFEST = ".mofuchart-install.json"
OWNER = "MofuChart"


def data_directory() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "Project Heartbeat"


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def install_lock(root: Path):
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".mofuchart.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def song_path(root: Path, song_id: str) -> Path:
    if not song_id or song_id.startswith(".") or "/" in song_id or "\\" in song_id:
        raise ValueError("Invalid song ID")
    path = root / song_id
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError(f"Invalid song directory {path}")
    return path


def owned_files(folder: Path) -> dict:
    if not (folder / MANIFEST).exists():
        return {}
    manifest = read_object(local_file(folder, MANIFEST))
    files = manifest.get("files")
    if manifest.get("owner") != OWNER or manifest.get("id") != folder.name or not isinstance(files, dict):
        raise ValueError("Invalid MofuChart installation manifest")
    for name, digest in files.items():
        if name.startswith(".") or "/" in name or "\\" in name or not isinstance(digest, str):
            raise ValueError("Invalid entry in MofuChart installation manifest")
    return files


def install(source: Path, data_root: Path | None = None, *, force: bool = False) -> Path:
    source = source.resolve()
    validation = validate(source)
    if not validation.valid:
        raise ValueError("Cannot install invalid song: " + "; ".join(validation.errors))
    song = read_object(source / "song.json")
    names = {"song.json", song["audio"], *(chart["file"] for chart in song["charts"].values())}
    names.update(song[key] for key in ("preview_image", "background_image", "video") if song.get(key))
    if any(name.startswith(".") for name in names):
        raise ValueError("Cannot install hidden media or chart files")
    root = (data_root or data_directory()) / "editor_songs"
    with install_lock(root):
        target = song_path(root, source.name)
        if target.resolve() == source:
            raise ValueError("Source is already in the installation directory")
        if target.exists() and not force:
            raise FileExistsError(f"{target} already exists. Use --force to replace matching files.")
        old = owned_files(target)
        with tempfile.TemporaryDirectory(dir=root, prefix=".mofuchart-") as scratch:
            stage = Path(scratch) / "staged"
            backup = Path(scratch) / "previous"
            if target.exists():
                shutil.copytree(target, stage, symlinks=True)
            else:
                stage.mkdir()
            for name in old.keys() - names:
                file = stage / name
                if not file.is_symlink() and file.is_file() and checksum(file) == old[name]:
                    file.unlink()
            hashes = {}
            for name in sorted(names):
                file = stage / name
                if file.is_symlink():
                    file.unlink()
                shutil.copyfile(local_file(source, name), file)
                hashes[name] = checksum(file)
            (stage / MANIFEST).unlink(missing_ok=True)
            write_json(stage / MANIFEST, {"owner": OWNER, "id": target.name, "files": hashes})
            if target.exists():
                target.rename(backup)
            try:
                stage.rename(target)
            except OSError:
                if backup.exists():
                    backup.rename(target)
                raise
    return target


def uninstall(song_id: str, data_root: Path | None = None) -> list[str]:
    root = (data_root or data_directory()) / "editor_songs"
    with install_lock(root):
        target = song_path(root, song_id)
        files = owned_files(target)
        if not files:
            raise ValueError(f"No MofuChart installation for {song_id}")
        preserved = []
        for name, digest in files.items():
            file = target / name
            if not file.is_symlink() and file.is_file() and checksum(file) == digest:
                file.unlink()
            elif file.exists() or file.is_symlink():
                preserved.append(name)
        (target / MANIFEST).unlink()
        if not any(target.iterdir()):
            target.rmdir()
    return preserved
