"""Build a VPK that installs DIVA f (MMFE) a second time under its own title ID.

The copy gets its own bubble and its own save folder, so testing MofuChart songs on a
real Vita never touches the main MMFE install or its save. The VPK holds only the
bubble (eboot, modules, sce_sys) and the MofuChart override folder, about 120 MB; the
8 GB `rom` folder is copied on the Vita afterwards (see the printed steps).

Usage:
  python3 tools/vita/side_install.py --mmfe "dumps/MMFE21622 #1.7z" \
      --mod output/diva-f-replace-1 --out output/MOFU00001.vpk

`--mmfe` takes the MMFE archive or an extracted app folder. Leaves `sce_sys/package` out
so VitaShell writes a fresh head.bin for the new content ID.
"""

import argparse
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

BUBBLE = ("eboot.bin", "sce_module/", "sce_sys/")
SKIP = ("sce_sys/package/",)
STORE = {".ogg", ".mp4", ".png", ".farc", ".7z"}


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


def stamp_icon(path: Path, label: str) -> None:
    """Mark the bubble so it can't be mistaken for the main install (Vita wants 8-bit icons)."""
    icon = Image.open(path).convert("RGB")
    draw = ImageDraw.Draw(icon)
    w, h = icon.size
    draw.rectangle((0, h - h // 4, w, h), fill=(255, 64, 160))
    box = draw.textbbox((0, 0), label)
    draw.text(((w - (box[2] - box[0])) // 2, h - h // 8 - (box[3] - box[1]) // 2 - box[1]), label, fill="white")
    icon.quantize(256).save(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--mmfe", required=True, type=Path, help="MMFE .7z or extracted app folder")
    ap.add_argument("--mod", required=True, type=Path, help="MofuChart Vita package (holds rom_patch/)")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--title-id", default="MOFU00001")
    ap.add_argument("--title", default="PD MofuChart Test")
    args = ap.parse_args()
    if not re.fullmatch(r"[A-Z]{4}[0-9]{5}", args.title_id):
        raise SystemExit("--title-id must be four capital letters and five digits")
    if not (args.mod / "rom_patch").is_dir():
        raise SystemExit(f"{args.mod} has no rom_patch folder")

    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp)
        if args.mmfe.is_dir():
            app = args.mmfe
            files = [p for p in app.rglob("*") if p.is_file()]
        else:
            subprocess.run(["7z", "x", "-y", f"-o{tmp}", str(args.mmfe), "eboot.bin", "sce_module", "sce_sys"],
                           check=True, stdout=subprocess.DEVNULL)
            files = [p for p in app.rglob("*") if p.is_file()]
        bubble = {p.relative_to(app).as_posix(): p for p in files}
        bubble = {k: v for k, v in bubble.items() if k.startswith(BUBBLE) and not k.startswith(SKIP)}
        if "eboot.bin" not in bubble or "sce_sys/param.sfo" not in bubble:
            raise SystemExit("MMFE source lacks eboot.bin or sce_sys/param.sfo")

        sfo = bubble["sce_sys/param.sfo"].read_bytes()
        content = re.search(rb"[A-Z]{2}\d{4}-[A-Z]{4}\d{5}_\d\d-[A-Z0-9]{16}", sfo)
        if not content:
            raise SystemExit("param.sfo has no content ID")
        content_id = content[0].decode()
        values = {
            "TITLE_ID": args.title_id,
            "CONTENT_ID": content_id[:7] + args.title_id + content_id[16:],
            "TITLE": args.title,
            "STITLE": args.title[:51],
        }
        patched = Path(tmp) / "param.sfo"
        patched.write_bytes(edit_sfo(sfo, values))
        bubble["sce_sys/param.sfo"] = patched
        if "sce_sys/icon0.png" in bubble:
            icon = Path(tmp) / "icon0.png"
            icon.write_bytes(bubble["sce_sys/icon0.png"].read_bytes())
            stamp_icon(icon, "MOFU TEST")
            bubble["sce_sys/icon0.png"] = icon

        mod = {p.relative_to(args.mod).as_posix(): p for p in (args.mod / "rom_patch").rglob("*") if p.is_file()}
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(args.out, "w") as vpk:
            for name, path in sorted({**bubble, **mod}.items()):
                method = zipfile.ZIP_STORED if path.suffix.lower() in STORE else zipfile.ZIP_DEFLATED
                vpk.write(path, name, compress_type=method)

    print(f"Wrote {args.out} ({args.out.stat().st_size / 1e6:.0f} MB): {args.title_id} '{args.title}', "
          f"content ID {values['CONTENT_ID']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
