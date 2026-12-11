"""Build a VPK that installs DIVA f (MMFE) a second time under its own title ID.

The copy gets its own bubble and its own save folder, so testing MofuChart songs on a
real Vita never touches the main MMFE install or its save. The VPK holds only the
bubble (eboot, modules, sce_sys) and the MofuChart override folder; the 8 GB `rom`
folder is copied on the Vita afterwards. `sce_sys/package` is left out so VitaShell
writes a fresh head.bin for the new content ID.
"""

import re
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path

from ..audio import ffmpeg

BUBBLE = ("eboot.bin", "sce_module/", "sce_sys/")
SKIP = ("sce_sys/package/",)
STORE = {".ogg", ".mp4", ".avc", ".png", ".farc", ".7z"}


def edit_sfo(data: bytes, values: dict[str, str]) -> bytes:
    """Rewrite UTF-8 string entries of a param.sfo in place, within each entry's max length."""
    out = bytearray(data)
    magic, _, key_table, data_table, count = struct.unpack_from("<4sIIII", data)
    if magic != b"\0PSF":
        raise ValueError("not a param.sfo")
    seen = set()
    for i in range(count):
        base = 20 + 16 * i
        key_off, fmt, _, max_len, data_off = struct.unpack_from("<HHIII", data, base)
        start = key_table + key_off
        key = data[start:data.index(b"\0", start)].decode()
        if key not in values:
            continue
        if fmt != 0x0204:
            raise ValueError(f"{key} is not a UTF-8 string entry")
        raw = values[key].encode() + b"\0"
        if len(raw) > max_len:
            raise ValueError(f"{key} is longer than {max_len - 1} bytes")
        out[data_table + data_off:data_table + data_off + max_len] = raw.ljust(max_len, b"\0")
        struct.pack_into("<I", out, base + 4, len(raw))
        seen.add(key)
    if missing := values.keys() - seen:
        raise ValueError(f"param.sfo lacks {sorted(missing)}")
    return bytes(out)


def stamp_icon(source: Path, target: Path, label: str) -> bool:
    """Mark the bubble with a pink strip so it can't be mistaken for the main install.

    The Vita wants 8-bit (palette) icons. Returns False when ffmpeg can't draw text, in
    which case the caller keeps the original icon.
    """
    graph = (
        "drawbox=x=0:y=ih*3/4:w=iw:h=ih/4:color=0xff40a0:t=fill,"
        f"drawtext=text='{label}':fontcolor=white:fontsize=h/10:x=(w-tw)/2:y=h*7/8-th/2,"
        "split[a][b];[a]palettegen=max_colors=256[p];[b][p]paletteuse"
    )
    try:
        ffmpeg(["-i", str(source), "-filter_complex", graph, "-pix_fmt", "pal8", str(target)])
    except Exception:  # noqa: BLE001 - a missing font or filter only costs the marker
        return False
    return target.exists()


def build_vpk(mmfe: Path, rom_patch: Path, output: Path, *, title_id: str = "MOFU00001",
              title: str = "PD MofuChart Test") -> str:
    """Write the VPK; `rom_patch` is the merged override folder. Returns the new content ID."""
    if not re.fullmatch(r"[A-Z]{4}[0-9]{5}", title_id):
        raise ValueError("The Vita title ID must be four capital letters and five digits")
    if not rom_patch.is_dir():
        raise ValueError(f"{rom_patch} is not a rom_patch folder")
    with tempfile.TemporaryDirectory(prefix=".mofuchart-vpk-") as tmp:
        app = Path(tmp)
        if mmfe.is_dir():
            app = mmfe
        else:
            subprocess.run(["7z", "x", "-y", f"-o{tmp}", str(mmfe), "eboot.bin", "sce_module", "sce_sys"],
                           check=True, stdout=subprocess.DEVNULL)
        bubble = {path.relative_to(app).as_posix(): path for path in app.rglob("*") if path.is_file()}
        bubble = {name: path for name, path in bubble.items() if name.startswith(BUBBLE) and not name.startswith(SKIP)}
        if "eboot.bin" not in bubble or "sce_sys/param.sfo" not in bubble:
            raise ValueError("The MMFE source lacks eboot.bin or sce_sys/param.sfo")

        sfo = bubble["sce_sys/param.sfo"].read_bytes()
        content = re.search(rb"[A-Z]{2}\d{4}-[A-Z]{4}\d{5}_\d\d-[A-Z0-9]{16}", sfo)
        if not content:
            raise ValueError("param.sfo has no content ID")
        content_id = content[0].decode()
        values = {
            "TITLE_ID": title_id,
            "CONTENT_ID": content_id[:7] + title_id + content_id[16:],
            "TITLE": title,
            "STITLE": title[:51],
        }
        patched = Path(tmp) / "param.sfo"
        patched.write_bytes(edit_sfo(sfo, values))
        bubble["sce_sys/param.sfo"] = patched
        if "sce_sys/icon0.png" in bubble:
            icon = Path(tmp) / "icon0.png"
            if stamp_icon(bubble["sce_sys/icon0.png"], icon, "MOFU TEST"):
                bubble["sce_sys/icon0.png"] = icon

        mod = {"rom_patch/" + path.relative_to(rom_patch).as_posix(): path
               for path in rom_patch.rglob("*") if path.is_file()}
        output.parent.mkdir(parents=True, exist_ok=True)
        partial = output.with_suffix(".partial")
        with zipfile.ZipFile(partial, "w") as vpk:
            for name, path in sorted({**bubble, **mod}.items()):
                method = zipfile.ZIP_STORED if path.suffix.lower() in STORE else zipfile.ZIP_DEFLATED
                vpk.write(path, name, compress_type=method)
        partial.replace(output)
    return values["CONTENT_ID"]
