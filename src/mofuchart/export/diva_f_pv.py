"""Text databases and stock-asset PV records for DIVA f."""

import re
from codecs import BOM_UTF8
from dataclasses import dataclass

PV_FIELD_PATH = "pv_field.txt"
PV_LINE = re.compile(rb"[ \t]*pv_[0-9]+\.", re.I)
KEY_NUMBERS = re.compile(rb"([0-9]+)")


def pv_sort_key(line: bytes) -> tuple:
    if not PV_LINE.match(line):
        return ()
    parts = KEY_NUMBERS.split(line.partition(b"=")[0].strip())
    return tuple(int(part) if index % 2 else part for index, part in enumerate(parts))


def pv_lines(entries: dict[int, dict[str, str]]) -> list[bytes]:
    return [f"pv_{pv_id:03}.{key}={value}".encode("utf-8")
            for pv_id, fields in entries.items() for key, value in fields.items()]


def write_pv_database(original: bytes, entries: dict[int, dict[str, str]]) -> bytes:
    bom = BOM_UTF8 if original.startswith(BOM_UTF8) else b""
    lines = original[len(bom):].splitlines() + pv_lines(entries)
    return bom + b"".join(line + b"\r\n" for line in sorted(lines, key=pv_sort_key))


@dataclass(frozen=True)
class StockPV:
    motions: tuple[str, ...]
    fields: tuple[dict[str, str], ...]
    lyrics: dict[str, str]

    def field_entries(self) -> dict[str, str]:
        return {
            "field.length": str(len(self.fields)),
            **{f"field.{index:02}.{key}": value for index, field in enumerate(self.fields, 1)
               for key, value in field.items()},
        }
