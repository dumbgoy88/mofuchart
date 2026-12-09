#!/bin/sh
# Boot DIVA f headless, load the MMFE save, open Rhythm Game and play the first song.
# Usage: play_first_song.sh OUTDIR [RB_PRESSES] [SHOTS]
#   RB_PRESSES: difficulty tab steps right from Easy (0=Easy, 1=Normal, ...)
#   SHOTS: gameplay screenshots, one about every 3.5 s (default 16)
# Leaves Vita3K running; kill with: pkill -f gamescope
set -u
OUT=$1; RB=${2:-0}; SHOTS=${3:-16}
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"; FIFO=$OUT/pad.fifo
pkill -f "gamescope --backend headless" 2>/dev/null; pkill -f vpad.py 2>/dev/null; sleep 2
python3 "$HERE/vpad.py" "$FIFO" > "$OUT/vpad.log" 2>&1 &
sleep 2
"$HERE/run_headless.sh" "$OUT/vita3k.log" &
send() { echo "$1" > "$FIFO"; echo "WAIT 1" > "$FIFO"; }  # second write returns once the first batch ran
shot() { "$HERE/shot.sh" "$OUT/$1.png"; }
# attract movie
i=0; until grep -aq "BGM\|adv.mp4" "$OUT/vita3k.log" 2>/dev/null || [ $i -ge 60 ]; do sleep 2; i=$((i+1)); done
sleep 12; send "START; WAIT 3000"; send "A; WAIT 3000"; send "A; WAIT 3000"
send "A 300; WAIT 2500"; send "SRIGHT 600; WAIT 800; A 300; WAIT 6000"
send "SDOWN 300; WAIT 500; A 500; WAIT 8000"; shot 01_home
send "A; WAIT 5000"; send "A; WAIT 7000"; shot 02_select
n=0; while [ $n -lt "$RB" ]; do send "RB; WAIT 1000"; n=$((n+1)); done
shot 03_difficulty
send "A; WAIT 4000"; send "A; WAIT 8000"; shot 04_prestart
send "A"
k=1; while [ $k -le "$SHOTS" ]; do sleep 2; shot "play_$(printf %02d $k)"; k=$((k+1)); done
