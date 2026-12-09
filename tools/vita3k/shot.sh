#!/bin/sh
# Screenshot the headless gamescope (960x544) to $1.
GAMESCOPE_WAYLAND_DISPLAY=${GAMESCOPE_WAYLAND_DISPLAY:-gamescope-0} gamescopectl screenshot "$1" >/dev/null 2>&1
sleep 1.5
