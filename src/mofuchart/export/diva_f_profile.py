"""Convert Project Heartbeat note types and difficulty slots for DIVA f."""

from dataclasses import replace

from .ph_reader import Chart, Note

DIFFICULTIES = ("easy", "normal", "hard", "extreme")
FACE_BUTTONS = (0, 3, 2, 1)
STAR = 12


def target_type(note: Note) -> int:
    if note.button >= len(FACE_BUTTONS):
        return STAR
    face = FACE_BUTTONS[note.button]
    if note.kind == "SustainNote":
        return face + 8
    if note.kind == "DoubleNote":
        return face + 4
    # PH arcade holds have no authored release, which f's timed holds require.
    return face


def fill_charts(
    charts: tuple[Chart, ...], policy: str, *, stock_pv: bool = False,
) -> tuple[tuple[Chart, ...], list[str]]:
    slots = {chart.name: chart for chart in charts}
    warnings = []
    extra = slots.pop("extra extreme", None)
    if extra is not None:
        if "extreme" not in slots:
            slots["extreme"] = replace(extra, name="extreme")
            warnings.append("Extra Extreme was assigned to Extreme")
        else:
            warnings.append("Extra Extreme was omitted because DIVA f has four difficulty slots")
    if policy not in ("copy", "empty", "none"):
        raise ValueError(f"Invalid DIVA f difficulty fill policy {policy!r}")
    source = next(slots[name] for name in reversed(DIFFICULTIES) if name in slots)
    missing = [name for name in DIFFICULTIES if name not in slots]
    if missing and policy == "copy":
        slots.update((name, replace(source, name=name)) for name in missing)
        warnings.append(f"Copied {source.name} to {', '.join(missing)}")
    elif missing and policy == "empty":
        for name in missing:
            if stock_pv:
                slots[name] = replace(source, name=name, stars=1, notes=(), chains={})
            else:
                slots[name] = Chart(name, 1, (), {})
        media = "PV" if stock_pv else "movie"
        warnings.append(f"Filled {', '.join(missing)} with {media}-only scripts")
    return tuple(slots[name] for name in DIFFICULTIES if name in slots), warnings
