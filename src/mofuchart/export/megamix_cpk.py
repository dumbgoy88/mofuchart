"""Read selected members from the local Mega Mix+ CPKs."""

import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

# Mega Mix+ CPK format constants verified against Project Heartbeat's CPKArchive.gd
# at 6e283f8d7cb609b5cbcff8e0ad79c43ae30243bc.
KEY = "cf53bf9c3767afb035544eb996aa2439265d40897ed01c3a6ba65dd5fd6c19a3"
IV = "c255fd73d830faefd5320854a2264414"
ARCHIVES = ("diva_main.cpk", "diva_main_region.cpk", "diva_dlc00.cpk", "diva_dlc00_region.cpk")
UTF_FORMATS = ("B", "b", "H", "h", "I", "i", "Q", "q", "f", "d", "I", "II")


def _utf_rows(data: bytes) -> list[dict]:
    if data[:4] != b"@UTF":
        mask = 0x5F
        plain = bytearray(data)
        for i in range(len(plain)):
            plain[i] ^= mask
            mask = mask * 21 & 255
        data = bytes(plain)
    if data[:4] != b"@UTF":
        raise ValueError("Missing CPK @UTF signature")

    version, row_start, strings, binary, _, field_count, stride, row_count = struct.unpack_from(">HHIIIHHI", data, 8)
    if row_start + 8 + stride * row_count > len(data):
        raise ValueError("Truncated CPK @UTF rows")
    position = 32

    def value(kind: int):
        nonlocal position
        fmt = ">" + UTF_FORMATS[kind]
        decoded = struct.unpack_from(fmt, data, position)
        position += struct.calcsize(fmt)
        if kind == 10:
            if decoded[0] == 0:
                return ""
            start = strings + 8 + decoded[0]
            return data[start:data.index(b"\0", start)].decode("utf-8" if version == 1 else "shift_jis")
        if kind == 11:
            offset, length = decoded
            start = binary + 8 + offset
            return data[start:start + length]
        return decoded[0]

    fields = []
    for _ in range(field_count):
        flags = value(0)
        kind = flags & 15
        field = value(10) if flags & 16 else ""
        default = value(kind) if flags & 32 else None
        fields.append((field, kind, bool(flags & 64 and not flags & 32), default))

    rows = []
    for index in range(row_count):
        position = row_start + 8 + index * stride
        rows.append({field: value(kind) if per_row else default for field, kind, per_row, default in fields})
    return rows


def _table(stream: BinaryIO, offset: int, signature: bytes) -> list[dict]:
    stream.seek(offset)
    magic, length = struct.unpack("<4s4xQ", stream.read(16))
    if magic != signature:
        raise ValueError(f"Missing CPK chunk {signature!r}")
    if length > 64 * 1024 * 1024:
        raise ValueError("Invalid CPK table size")
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("Truncated CPK table")
    return _utf_rows(data)


@dataclass(frozen=True)
class Member:
    archive: Path
    offset: int
    length: int

    def read(self) -> bytes:
        with self.archive.open("rb") as stream:
            stream.seek(self.offset)
            payload = stream.read(self.length)
        if len(payload) != self.length:
            raise ValueError(f"Truncated CPK member in {self.archive}")
        try:
            data = subprocess.run(
                ["openssl", "enc", "-d", "-aes-256-cbc", "-K", KEY, "-iv", IV],
                input=payload, capture_output=True, check=True,
            ).stdout
        except FileNotFoundError as exc:
            raise ValueError("Reading official Mega Mix+ CPKs requires openssl") from exc
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"Invalid Mega Mix+ CPK payload in {self.archive}") from exc
        if data.startswith(b"CRILAYLA"):
            raise ValueError("CRILAYLA-compressed CPK members are unsupported")
        return data


def rom_name(name: str) -> str:
    name = name.replace("\\", "/")
    prefix, _, rest = name.partition("/")
    return (rest if prefix.casefold().startswith("rom_") else name).casefold()


def read_index(path: Path) -> dict[str, Member]:
    try:
        with path.open("rb") as stream:
            header = _table(stream, 0, b"CPK ")[0]
            toc = header["TocOffset"]
            origin = min(toc, header["ContentOffset"])
            alignment = header["Align"]
            if alignment <= 0:
                raise ValueError("Invalid CPK payload alignment")
            files = {}
            for row in _table(stream, toc, b"TOC "):
                name = rom_name(f"{row['DirName']}/{row['FileName']}")
                offset = origin + row["FileOffset"]
                offset = (offset + alignment - 1) // alignment * alignment
                files[name] = Member(path, offset, row["FileSize"])
            return files
    except (IndexError, KeyError, struct.error, TypeError, ValueError) as exc:
        raise ValueError(f"Could not read CPK index {path}: {exc}") from exc
