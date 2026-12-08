"""Read Future Tone chart targets and compatible PV commands into the shared model."""

from collections import Counter
from dataclasses import dataclass, replace

from .megamix import (
    BAR_TIME_SET, BUTTONS, END, MUSIC_PLAY, PV_BRANCH_MODE, PV_END, TARGET, TARGET_FLYING_TIME, TIME,
    read_dsc,
)
from .ph_reader import Chart, Note, PVCommand

# Same command identity and arity in info_FT and info_f, DSC Studio 517c05f.
PV_COMMANDS = {
    2: "MIKU_MOVE", 3: "MIKU_ROT", 5: "MIKU_SHADOW", 7: "SET_MOTION", 8: "SET_PLAYDATA",
    9: "EFFECT", 10: "FADEIN_FIELD", 11: "EFFECT_OFF", 12: "SET_CAMERA", 13: "DATA_CAMERA",
    15: "HIDE_FIELD", 16: "MOVE_FIELD", 17: "FADEOUT_FIELD", 18: "EYE_ANIM", 19: "MOUTH_ANIM",
    20: "HAND_ANIM", 21: "LOOK_ANIM", 22: "EXPRESSION", 23: "LOOK_CAMERA", 29: "SHADOWHEIGHT",
    27: "EDIT_MOTION", 30: "EDIT_FACE", 31: "MOVE_CAMERA", 33: "SHADOWPOS", 36: "EDIT_MOUTH",
    37: "SET_CHARA", 38: "EDIT_MOVE", 39: "EDIT_SHADOW", 40: "EDIT_EYELID", 41: "EDIT_EYE",
    42: "EDIT_ITEM", 43: "EDIT_EFFECT", 45: "EDIT_HAND_ANIM", 46: "AIM", 47: "HAND_ITEM",
    48: "EDIT_BLUSH",
    49: "NEAR_CLIP", 50: "CLOTH_WET", 51: "LIGHT_ROT", 52: "SCENE_FADE", 53: "TONE_TRANS",
    54: "SATURATE", 55: "FADE_MODE", 56: "AUTO_BLINK", 57: "PARTS_DISP", 59: "CHARA_SIZE",
    60: "CHARA_HEIGHT_ADJUST", 61: "ITEM_ANIM", 62: "CHARA_POS_ADJUST", 63: "SCENE_ROT",
    64: "EDIT_MOT_SMOOTH_LEN", 66: "DATA_CAMERA_START", 69: "WIND", 70: "OSAGE_STEP", 71: "OSAGE_MV_CCL",
    72: "CHARA_COLOR", 73: "SE_EFFECT", 74: "EDIT_MOVE_XYZ", 75: "EDIT_EYELID_ANIM",
    76: "EDIT_INSTRUMENT_ITEM", 77: "EDIT_MOTION_LOOP", 78: "EDIT_EXPRESSION",
    79: "EDIT_EYE_ANIM", 80: "EDIT_MOUTH_ANIM", 81: "EDIT_CAMERA", 83: "PV_END_FADEOUT",
}
REPLACED_COMMANDS = {
    4: "MIKU_DISP", 14: "CHANGE_FIELD", 24: "LYRIC", 26: "MODE_SELECT", 34: "EDIT_LYRIC",
    35: "EDIT_TARGET", 44: "EDIT_DISP", 67: "MOVIE_PLAY", 68: "MOVIE_DISP", 82: "EDIT_MODE_SELECT",
}
STOCK_PV_COMMANDS = {
    **{op: PV_COMMANDS[op] for op in (2, 3, 5, 7, 8, 18, 19, 20, 21, 22, 23, 29, 31, 33, 49, 52, 56, 59, 60, 62, 83)},
    4: "MIKU_DISP", 14: "CHANGE_FIELD", 24: "LYRIC", 26: "MODE_SELECT",
}
FT_ONLY = {84: "TARGET_FLAG", 87: "HAND_SCALE", 89: "FACE_TYPE"}
TARGET_BUTTONS = {target: button for button, target in enumerate(BUTTONS)}
TARGET_BUTTONS.update({held + 4: TARGET_BUTTONS[held] for held in range(4)})
TARGET_BUTTONS.update({chance + 18: TARGET_BUTTONS[chance] for chance in range(4)})
TARGET_BUTTONS.update({11: 4, 22: 4, 23: 4, 24: 5})


@dataclass(frozen=True)
class FTChart:
    chart: Chart
    hit_ticks: tuple[int, ...]
    end_ticks: int
    converted: Counter
    dropped: Counter


def read_chart(data: bytes, name: str, stars: float, *, stock_pv: bool = False) -> FTChart:
    visual_commands = STOCK_PV_COMMANDS if stock_pv else PV_COMMANDS
    commands = read_dsc(data, allow_console_header=True)
    targets, pv = [], []
    music, end, flight = None, None, None
    time, branch = 0, 0
    converted, dropped = Counter(), Counter()
    for op, args in commands:
        if op == TIME:
            if args[0] < time:
                raise ValueError(f"{name}: FT TIME must be nondecreasing")
            time = args[0]
        elif op == MUSIC_PLAY:
            if music is not None:
                raise ValueError(f"{name}: multiple FT MUSIC_PLAY commands")
            music = time
        elif op == PV_END:
            end = time
        elif op == PV_BRANCH_MODE:
            branch = args[0]
        elif op == BAR_TIME_SET:
            bpm, beats_minus_one = args
            if bpm <= 0 or beats_minus_one < 0:
                raise ValueError(f"{name}: invalid FT BAR_TIME_SET")
            flight = 60_000 * (beats_minus_one + 1) // bpm
        elif op == TARGET_FLYING_TIME:
            flight = args[0]
        elif op == TARGET:
            if flight is None or flight <= 0:
                raise ValueError(f"{name}: FT TARGET has no positive flight time")
            target, x, y, angle, distance, amplitude, frequency = args
            if branch != 0 or target not in TARGET_BUTTONS:
                dropped[f"TARGET type {target}" if branch == 0 else f"TARGET branch {branch}"] += 1
                continue
            note = Note(0, TARGET_BUTTONS[target], x / 250, y / 250, (angle / 1000 + 270) % 360,
                        hold=4 <= target <= 7, distance=distance / 250, amplitude=amplitude,
                        frequency=frequency, flight_ms=flight)
            targets.append((time + flight * 100, note))
        elif op in visual_commands and branch in (0, 1, 2) and (op != 26 or args in ((31, 1), (31, 3))):
            pv.append(PVCommand(time, op, args, branch))
            converted[visual_commands[op]] += 1
        elif op != END:
            name_in_f = PV_COMMANDS.get(op) or REPLACED_COMMANDS.get(op)
            dropped[name_in_f or (FT_ONLY.get(op) if stock_pv else None) or f"opcode {op}"] += 1
    if music is None or end is None or end < music:
        raise ValueError(f"{name}: incomplete FT music timeline")
    targets.sort(key=lambda target: target[0])
    hits = tuple(tick - music for tick, _ in targets)
    if not hits or hits[0] < 0 or hits[-1] > end - music:
        raise ValueError(f"{name}: missing FT targets or targets outside the music timeline")
    notes = tuple(replace(note, time=round(hit / 100)) for hit, (_, note) in zip(hits, targets))
    chart = Chart(name, stars, notes, {}, tuple(replace(event, tick=event.tick - music) for event in pv), end - music)
    return FTChart(chart, hits, end - music, converted, dropped)
