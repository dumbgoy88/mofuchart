"""Build a whole Vita song set from one playlist file, then install or push it.

A playlist is a TOML file (see docs/vita-playlist.example.toml). Each `[[song]]` names a
Project Heartbeat song folder (`ph`) or a Mega Mix+ PV (`mm_pv_id`) and the MMFE slot it
replaces. `mofuchart vita-build PLAYLIST` exports every song (reusing packages whose
inputs and exporter code are unchanged), merges them into one `rom_patch` folder and
writes the side-install VPK. `--vita3k` copies the result into Vita3K, and `--push`
uploads only the files that changed since the last push to the Vita over FTP, reading
each one back to verify it.
"""

import hashlib
import json
import re
import shutil
import tomllib
from dataclasses import dataclass
from ftplib import FTP, error_perm
from pathlib import Path

from . import diva_f, diva_f_merge, megamix_to_f

EXPORT_CODE = Path(__file__).parent


@dataclass(frozen=True)
class SongSpec:
    slot: int
    ph: Path | None = None
    mm_pv_id: int | None = None
    mod_dir: Path | None = None
    song_name: str | None = None

    @property
    def label(self) -> str:
        source = self.ph.name if self.ph else f"mm{self.mm_pv_id}"
        return f"{self.slot}-{source}"


@dataclass(frozen=True)
class Playlist:
    pv_db: Path
    out: Path
    songs: tuple[SongSpec, ...]
    mmfe: Path | None = None
    title_id: str = "MOFU00001"
    title: str = "PD MofuChart Test"
    vita3k_app: Path | None = None
    vita_ftp: str | None = None


def load_playlist(path: Path) -> Playlist:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    here = path.resolve().parent

    def where(value) -> Path:
        return (here / Path(value).expanduser()).resolve()

    songs = []
    for item in data.get("song", []):
        if not isinstance(item, dict) or not isinstance(item.get("slot"), int):
            raise ValueError("Each [[song]] needs an integer slot (the MMFE PV it replaces)")
        if ("ph" in item) == ("mm_pv_id" in item):
            raise ValueError(f"Song for slot {item['slot']} needs exactly one of ph or mm_pv_id")
        songs.append(SongSpec(
            slot=item["slot"], ph=where(item["ph"]) if "ph" in item else None,
            mm_pv_id=item.get("mm_pv_id"), mod_dir=where(item["mod_dir"]) if "mod_dir" in item else None,
            song_name=item.get("song_name"),
        ))
    if not songs:
        raise ValueError("The playlist has no [[song]] entries")
    if len({song.slot for song in songs}) != len(songs):
        raise ValueError("Two songs replace the same slot")
    for key in ("pv_db", "out"):
        if key not in data:
            raise ValueError(f"The playlist needs {key} =")
    return Playlist(
        pv_db=where(data["pv_db"]), out=where(data["out"]), songs=tuple(songs),
        mmfe=where(data["mmfe"]) if "mmfe" in data else None,
        title_id=data.get("title_id", "MOFU00001"), title=data.get("title", "PD MofuChart Test"),
        vita3k_app=where(data["vita3k_app"]) if "vita3k_app" in data else None,
        vita_ftp=data.get("vita_ftp"),
    )


def _code_digest() -> str:
    digest = hashlib.sha256()
    for path in sorted(EXPORT_CODE.glob("*.py")) + sorted((EXPORT_CODE.parent / "audio").glob("*.py")):
        digest.update(path.name.encode() + path.read_bytes())
    return digest.hexdigest()


def _source_key(song: SongSpec, pv_db: Path, code: str) -> str:
    stats = []
    for folder in (song.ph, song.mod_dir):
        if folder is not None:
            stats += [(p.name, p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(folder.iterdir()) if p.is_file()]
    spec = {"slot": song.slot, "ph": str(song.ph), "mm": song.mm_pv_id, "mod": str(song.mod_dir),
            "name": song.song_name, "pv_db": pv_db.stat().st_mtime_ns, "files": stats, "code": code}
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()


def build(playlist: Playlist, *, force: bool = False, log=print) -> Path:
    """Export changed songs and merge everything; returns the merged rom_patch folder."""
    packages_dir = playlist.out / "packages"
    packages_dir.mkdir(parents=True, exist_ok=True)
    code = _code_digest()
    packages = {}
    for song in playlist.songs:
        package = packages_dir / song.label
        stamp = package / ".mofuchart-key"
        key = _source_key(song, playlist.pv_db, code)
        if not force and stamp.exists() and stamp.read_text() == key:
            log(f"{song.label}: unchanged")
        else:
            shutil.rmtree(package, ignore_errors=True)
            log(f"{song.label}: exporting")
            if song.ph is not None:
                result = diva_f.export_song(song.ph, package, pv_db=playlist.pv_db)
            else:
                result = megamix_to_f.convert(package, mm_pv_id=song.mm_pv_id, mod_dir=song.mod_dir,
                                              song_name=song.song_name, pv_db=playlist.pv_db, unlock_record=True)
            for warning in result.warnings:
                log(f"  warning: {warning}")
            stamp.write_text(key)
        packages[package] = song.slot
    merged = playlist.out / "merged"
    staging = playlist.out / "merged.partial"
    shutil.rmtree(staging, ignore_errors=True)
    diva_f_merge.merge_packages(list(packages), staging, pv_db=playlist.pv_db, renumber=True, replace=packages)
    shutil.rmtree(merged, ignore_errors=True)
    staging.replace(merged)
    log(f"Merged {len(packages)} songs into {merged / 'rom_patch'}")
    return merged / "rom_patch"


def _md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _files(root: Path) -> dict[str, Path]:
    return {path.relative_to(root).as_posix(): path for path in sorted(root.rglob("*")) if path.is_file()}


def install_vita3k(rom_patch: Path, app: Path, *, log=print) -> None:
    """Mirror the merged rom_patch into a Vita3K app folder, copying only changed files."""
    if not (app / "eboot.bin").exists():
        raise ValueError(f"{app} is not an installed Vita3K app folder")
    target = app / "rom_patch"
    wanted = _files(rom_patch)
    copied = 0
    for name, source in wanted.items():
        destination = target / name
        if destination.exists() and destination.stat().st_size == source.stat().st_size \
                and _md5(destination) == _md5(source):
            continue
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        copied += 1
    removed = 0
    for name, path in _files(target).items() if target.exists() else ():
        if name not in wanted:
            path.unlink()
            removed += 1
    log(f"Vita3K: {copied} files copied, {removed} removed, {len(wanted) - copied} already current")


class VitaFTP:
    """Minimal client for the Vita's FTP servers (VitaShell, bgFTP), which use ux0:-style roots."""

    def __init__(self, address: str, timeout: float = 60):
        host, _, port = address.rpartition(":")
        if not host or not port.isdigit():
            raise ValueError("vita_ftp must look like 192.168.0.10:1337")
        self.ftp = FTP()
        try:
            self.ftp.connect(host, int(port), timeout=timeout)
            self.ftp.login()
        except OSError as exc:
            raise ValueError(f"Could not reach the Vita FTP server at {address}; is bgFTP or VitaShell's FTP "
                             f"running? ({exc})") from exc

    def _enter(self, folder: str, create: bool) -> None:
        self.ftp.cwd("/")
        for part in folder.strip("/").split("/"):
            try:
                self.ftp.cwd(part)
            except error_perm:
                if not create:
                    raise
                self.ftp.mkd(part)
                self.ftp.cwd(part)

    def exists(self, folder: str) -> bool:
        try:
            self._enter(folder, create=False)
        except error_perm:
            return False
        return True

    def put(self, local: Path, remote: str) -> None:
        folder, _, name = remote.rpartition("/")
        self._enter(folder, create=True)
        with local.open("rb") as handle:
            self.ftp.storbinary(f"STOR {name}", handle, blocksize=1 << 16)

    def md5(self, remote: str) -> str:
        folder, _, name = remote.rpartition("/")
        self._enter(folder, create=False)
        digest = hashlib.md5()
        self.ftp.retrbinary(f"RETR {name}", digest.update, blocksize=1 << 16)
        return digest.hexdigest()

    def close(self) -> None:
        try:
            self.ftp.quit()
        except Exception:  # noqa: BLE001 - the server may already have dropped us
            self.ftp.close()


def push(rom_patch: Path, address: str, title_id: str, manifest: Path, *, log=print) -> int:
    """Upload files that changed since the last verified push; returns how many were sent.

    The manifest records the checksum of every file confirmed on the Vita, so an
    interrupted push resumes where it stopped. Files are read back after upload.
    """
    if not re.fullmatch(r"[A-Z]{4}[0-9]{5}", title_id):
        raise ValueError("Invalid Vita title ID")
    pushed = json.loads(manifest.read_text()) if manifest.exists() else {}
    local = {name: (path, _md5(path)) for name, path in _files(rom_patch).items()}
    pending = [name for name, (_, digest) in local.items() if pushed.get(name) != digest]
    if not pending:
        log("Vita: already up to date")
        return 0
    size = sum(local[name][0].stat().st_size for name in pending)
    log(f"Vita: sending {len(pending)} files ({size / 1e6:.1f} MB)")
    client = VitaFTP(address)
    try:
        app = f"ux0:/app/{title_id}"
        if not client.exists(app):
            raise ValueError(f"{title_id} is not installed on the Vita; install the VPK first")
        for name in pending:
            path, digest = local[name]
            remote = f"{app}/rom_patch/{name}"
            client.put(path, remote)
            if client.md5(remote) != digest:
                raise ValueError(f"{name} did not arrive intact; restart the Vita FTP server and push again")
            pushed[name] = digest
            manifest.write_text(json.dumps(pushed, indent=1, sort_keys=True))
            log(f"  ok {name}")
    finally:
        client.close()
    stale = sorted(set(pushed) - set(local))
    if stale:
        log(f"Vita: {len(stale)} files from earlier pushes are no longer built (left in place): {stale[:3]}")
    return len(pending)
