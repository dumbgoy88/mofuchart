# Driving Vita3K without a person

For automated checks of DIVA f overrides. Needs gamescope, python-evdev, and write
access to `/dev/uinput`.

1. `tools/vita3k/run_headless.sh /path/to/log` (run in the background).
2. `python3 tools/vita3k/vpad.py /path/to/fifo &` creates a virtual "Xbox 360" pad.
   Write `;`-separated commands to the FIFO: `A B X Y LB RB START BACK`, D-pad
   `UP DOWN LEFT RIGHT`, left stick `SUP SDOWN SLEFT SRIGHT`, `WAIT ms`, `QUIT`.
   An optional number after a button is the hold time in ms (default 120).
   Restarting vpad.py disconnects the pad, which cancels open system dialogs.
3. `tools/vita3k/shot.sh out.png` saves a screenshot.

Never send keyboard events with uinput: they go to the real desktop (or its lock
screen), not to the headless gamescope.

## Pad mapping (Vita3K default)

A = Cross (confirm), B = Circle (back), Y = Triangle, X = Square, START = Start.

## Menu path to song select (MMFE save, observed 2026-12-09)

| Screen | Input | Notes |
| --- | --- | --- |
| Attract movie (about 20 s after boot) | `START` | Title appears |
| Title "Press X button" | `A` | NEW GAME / LOAD GAME, LOAD GAME focused |
| | `A` | Vita3K save list opens |
| Save list "System Data1" | `A 300` | "Load this saved data?" No/Yes |
| No/Yes dialog | `SRIGHT 600` then `A 300` | Vita3K's dialogs ignore the D-pad; use the stick |
| "Loading complete." OK | `SDOWN 300; A 500` | A plain A was ignored once |
| Home (PLAY focused) | `A` | Play menu |
| Play menu (Rhythm Game focused) | `A` | Song select, Easy tab, first song focused |

Song select: `LB`/`RB` change difficulty, D-pad moves, `A` picks.

Only one virtual pad may exist. Vita3K binds the first "Microsoft X-Box 360 pad"
it finds, so a leftover vpad.py from an earlier run silently swallows all input.
Check `grep -c "X-Box 360 pad" /proc/bus/input/devices` is 1 before a run.
