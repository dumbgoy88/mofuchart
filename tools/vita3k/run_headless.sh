#!/bin/sh
# Run DIVA f (PCSE00326) in Vita3K inside a headless gamescope, so it can be driven
# without the desktop (works while the session is locked).
# Usage: tools/vita3k/run_headless.sh LOGFILE
# Then: python3 tools/vita3k/vpad.py FIFO &   (virtual Xbox 360 pad)
#       echo "A; WAIT 2000" > FIFO
#       tools/vita3k/shot.sh out.png
exec gamescope --backend headless -W 960 -H 544 -w 960 -h 544 -- \
  env SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1 \
  "${VITA3K:-$HOME/Applications/Vita3K-x86_64.AppImage}" --frontend sdl -r "${TITLE_ID:-PCSE00326}" \
  > "${1:-/dev/null}" 2>&1
