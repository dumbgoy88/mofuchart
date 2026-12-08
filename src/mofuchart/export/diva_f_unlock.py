"""Read and extend the little-endian unlock table observed in MMFE Vita."""

import struct
from dataclasses import dataclass, replace

UNLOCK_PATH = "unlock_list/unlock_list.bin"
HEADER_SIZE = 128
STRIDES = (48, 72, 48, 12, 56, 56, 72, 64, 36, 16, 16, 16, 16, 16, 16, 0)
PV_SECTION = 1
TEMPLATE_PV = 600


def record_id(record: bytes) -> int:
    return struct.unpack_from("<i", record)[0]


def with_id(record: bytes, pv_id: int) -> bytes:
    return struct.pack("<i", pv_id) + record[4:]


@dataclass(frozen=True)
class UnlockTable:
    sections: tuple[tuple[bytes, ...], ...]
    present: tuple[bool, ...]

    @classmethod
    def read(cls, data: bytes) -> "UnlockTable":
        if len(data) < HEADER_SIZE:
            raise ValueError("Truncated DIVA f unlock list header")
        sections, present = [], []
        cursor = HEADER_SIZE
        for (count, offset), stride in zip(struct.iter_unpack("<II", data[:HEADER_SIZE]), STRIDES):
            end = cursor + count * stride
            if (offset != cursor and (count or offset)) or (count and not stride) or end > len(data):
                raise ValueError("Unsupported DIVA f unlock list section layout")
            sections.append(tuple(data[i:i + stride] for i in range(cursor, end, stride)) if count else ())
            present.append(bool(offset))
            cursor = end
        if cursor != len(data):
            raise ValueError("Trailing bytes in DIVA f unlock list")
        table = cls(tuple(sections), tuple(present))
        if len(table.pv_records) != len(sections[PV_SECTION]):
            raise ValueError("Duplicate PV ID in DIVA f unlock list")
        return table

    @property
    def pv_records(self) -> dict[int, bytes]:
        return {record_id(record): record for record in self.sections[PV_SECTION]}

    def add(self, records: tuple[bytes, ...]) -> "UnlockTable":
        ids = {record_id(record) for record in records}
        if len(ids) != len(records) or ids & self.pv_records.keys():
            raise ValueError("Duplicate PV ID in DIVA f unlock list")
        rows = self.sections[PV_SECTION] + records
        return replace(self, sections=self.sections[:PV_SECTION] + (rows,) + self.sections[PV_SECTION + 1:])

    def clone_unconditional(self, pv_id: int) -> "UnlockTable":
        template = self.pv_records.get(TEMPLATE_PV)
        if template is None or struct.unpack("<18i", template)[1:] != (0, -100, -1, -1, -1, -1, 4, 6, 0,
                                                                         -1, -1, -1, -1, -1, 4, 6, 0):
            raise ValueError("Missing expected MMFE PV 600 unlock template")
        return self.add((with_id(template, pv_id),))

    def serialize(self) -> bytes:
        header = bytearray()
        payload = bytearray()
        for records, present in zip(self.sections, self.present):
            header += struct.pack("<II", len(records), HEADER_SIZE + len(payload) if records or present else 0)
            payload.extend(b"".join(records))
        return bytes(header + payload)
