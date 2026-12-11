#!/usr/bin/env bash
# Build a self-contained MofuChart AppImage for x86_64 Linux.
#
#   packaging/appimage/build.sh [--lite] [--work DIR] [--out DIR]
#
# The full edition bundles the desktop studio, Demucs stem separation and Whisper
# lyrics; --lite leaves out the AI extras (about a quarter of the size) and falls
# back to HPSS separation and acoustic syllables. Both bundle a portable CPython
# 3.12 (python-build-standalone via uv), the locked dependencies and a static
# ffmpeg, so nothing needs to be installed on the target machine.
set -euo pipefail

EDITION=full
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="${MOFUCHART_APPIMAGE_WORK:-$REPO/build/appimage}"
OUT="$REPO/dist"
while [[ $# -gt 0 ]]; do
    case "$1" in
        --lite) EDITION=lite ;;
        --work) WORK="$2"; shift ;;
        --out) OUT="$2"; shift ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
    shift
done

# Pinned downloads (checked against these SHA-256 sums).
APPIMAGETOOL_URL=https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
APPIMAGETOOL_SHA=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
RUNTIME_URL=https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
RUNTIME_SHA=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
FFMPEG_URL=https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/ffmpeg-n8.1.3-27-g8dca1586f4-linux64-gpl-8.1.tar.xz
FFMPEG_SHA=41e9c565594c390622cf968d82fa4135d9e9a11d06c1515644288cbc844e3380

VERSION="$(sed -n 's/^version = "\(.*\)"/\1/p' "$REPO/pyproject.toml" | head -1)"
GIT_REV="$(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown)"
NAME="MofuChart"; [[ $EDITION == lite ]] && NAME="MofuChart-lite"
TARGET="$OUT/$NAME-$VERSION-x86_64.AppImage"
TOOLS="$WORK/tools"
APPDIR="$WORK/$NAME.AppDir"
mkdir -p "$TOOLS" "$OUT"

fetch() {  # url sha256 destination
    if [[ ! -f "$3" ]] || ! echo "$2  $3" | sha256sum -c --status; then
        echo "Downloading $(basename "$1")"
        curl -fL --retry 3 -o "$3.part" "$1"
        echo "$2  $3.part" | sha256sum -c --quiet
        mv "$3.part" "$3"
    fi
}
fetch "$APPIMAGETOOL_URL" "$APPIMAGETOOL_SHA" "$TOOLS/appimagetool"
fetch "$RUNTIME_URL" "$RUNTIME_SHA" "$TOOLS/runtime"
fetch "$FFMPEG_URL" "$FFMPEG_SHA" "$TOOLS/ffmpeg.tar.xz"
chmod +x "$TOOLS/appimagetool"

echo "== AppDir ($EDITION) in $APPDIR"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin"

# Portable CPython: copy uv's managed python-build-standalone install.
uv python install --managed-python 3.12 >/dev/null
PYBIN="$(uv python find --managed-python --no-project 3.12)"
PYROOT="$(dirname "$(dirname "$(readlink -f "$PYBIN")")")"
cp -a "$PYROOT" "$APPDIR/usr/python"
rm -rf "$APPDIR"/usr/python/lib/python3.12/{test,idlelib,tkinter,turtledemo} \
       "$APPDIR"/usr/python/lib/{libtcl,libtk}* "$APPDIR"/usr/python/lib/{tcl,tk}* \
       "$APPDIR"/usr/python/lib/python3.12/EXTERNALLY-MANAGED
PY="$APPDIR/usr/python/bin/python3.12"

# Locked dependencies, hash-checked.
EXTRAS=(--extra gui)
[[ $EDITION == full ]] && EXTRAS+=(--extra demucs --extra lyrics)
(cd "$REPO" && uv export --locked --no-dev --no-emit-project "${EXTRAS[@]}" \
    --format requirements-txt -o "$WORK/requirements-$EDITION.txt" >/dev/null)
uv pip install --python "$PY" --no-cache --link-mode copy --require-hashes \
    --index-strategy unsafe-best-match --extra-index-url https://download.pytorch.org/whl/cpu \
    -r "$WORK/requirements-$EDITION.txt"
(cd "$REPO" && uv build --wheel --out-dir "$WORK/wheel" >/dev/null)
uv pip install --python "$PY" --no-cache --no-deps "$WORK"/wheel/mofuchart-"$VERSION"-*.whl

# Trim: unused Qt modules (WebEngine, QML, 3D, designer tools...), headers, tests.
"$PY" "$REPO/packaging/appimage/trim.py" "$APPDIR/usr/python/lib/python3.12/site-packages"

# Host libraries Qt needs that desktops don't reliably have: VA-API for Qt's FFmpeg
# (video preview) and the xcb-util family Qt 6 requires on X11. GL/EGL, X11 itself,
# fontconfig, D-Bus and the audio server stay with the host, as is usual for AppImages.
QTLIB="$APPDIR/usr/python/lib/python3.12/site-packages/PySide6/Qt/lib"
for lib in libva.so.2 libva-drm.so.2 libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 \
           libxcb-keysyms.so.1 libxcb-render-util.so.0 libxcb-util.so.1 libxkbcommon-x11.so.0; do
    src="$(ldconfig -p | awk -v l="$lib" '$1==l && /x86-64/ && !f {print $NF; f=1}')"
    [[ -n $src ]] || { echo "build host is missing $lib (needed for bundling)" >&2; exit 1; }
    install -m644 "$(readlink -f "$src")" "$QTLIB/$lib"
done
"$PY" -m compileall -q -j0 "$APPDIR/usr/python/lib/python3.12/site-packages" >/dev/null || true

# Static ffmpeg (GPL build: libx264 and libvorbis are needed by the exporters).
tar -xJf "$TOOLS/ffmpeg.tar.xz" -C "$WORK" --wildcards '*/bin/ffmpeg' '*/LICENSE.txt'
FFDIR="$(find "$WORK" -maxdepth 1 -type d -name 'ffmpeg-n*' | head -1)"
install -m755 "$FFDIR/bin/ffmpeg" "$APPDIR/usr/bin/"
mkdir -p "$APPDIR/usr/share/licenses/ffmpeg"
cp "$FFDIR/LICENSE.txt" "$APPDIR/usr/share/licenses/ffmpeg/"
echo "$FFMPEG_URL" > "$APPDIR/usr/share/licenses/ffmpeg/SOURCE"
rm -rf "$FFDIR"

# Launcher, desktop entry, icon.
install -m755 "$REPO/packaging/appimage/AppRun" "$APPDIR/AppRun"
cp "$REPO/packaging/appimage/mofuchart.desktop" "$APPDIR/mofuchart.desktop"
cp "$REPO/assets/icon.svg" "$APPDIR/mofuchart.svg"
ln -sf mofuchart.svg "$APPDIR/.DirIcon"
printf '%s %s (%s)\n' "$NAME" "$VERSION" "$GIT_REV" > "$APPDIR/VERSION"

# Smoke test inside the AppDir before packing.
PATH="$APPDIR/usr/bin:$PATH" QT_QPA_PLATFORM=offscreen "$APPDIR/AppRun" --help >/dev/null
QT_QPA_PLATFORM=offscreen "$PY" -c "import mofuchart.gui.window, PySide6.QtMultimedia"
[[ $EDITION == full ]] && "$PY" -c "import demucs, torchaudio, faster_whisper"

echo "== Packing $TARGET"
rm -f "$TARGET"
ARCH=x86_64 "$TOOLS/appimagetool" --appimage-extract-and-run --no-appstream --comp zstd \
    --runtime-file "$TOOLS/runtime" "$APPDIR" "$TARGET"
du -h "$TARGET"
