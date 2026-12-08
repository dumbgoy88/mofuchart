"""Shared motion, field and lyric records for a stock-asset Vita PV."""

from dataclasses import dataclass

PV_FIELD_PATH = "pv_field.txt"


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
