"""Remove parts of the installed dependencies MofuChart never loads.

PySide6 ships every Qt module (WebEngine, QML, 3D, designer tools...), which is most of
its size. This keeps the Python bindings the studio imports, the platform and
multimedia plugins, and the Qt libraries those need (the ELF DT_NEEDED closure), and
removes the rest. Headers, static libraries and test suites go too.

    python trim.py SITE_PACKAGES
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

KEEP_BINDINGS = {"QtCore", "QtGui", "QtWidgets", "QtMultimedia", "QtMultimediaWidgets",
                 "QtNetwork", "QtDBus", "QtOpenGL", "QtOpenGLWidgets"}
KEEP_PLUGINS = {"platforms", "platformthemes", "platforminputcontexts", "imageformats",
                "iconengines", "multimedia", "networkinformation", "tls", "generic",
                "xcbglintegrations", "egldeviceintegrations", "wayland-decoration-client",
                "wayland-graphics-integration-client", "wayland-shell-integration"}
PYSIDE_JUNK = ("assistant", "balsam", "balsamui", "designer", "linguist", "lrelease", "lupdate",
               "qmlformat", "qmllint", "qmlls", "qsb", "doc", "include", "typesystems",
               "Qt/qml", "Qt/metatypes", "Qt/libexec", "Qt/resources")
DROP_PLUGINS = ("imageformats/libqpdf.so", "platforminputcontexts/libqtvirtualkeyboardplugin.so")
TEST_DIRS = {"tests", "test"}
TEST_PACKAGES = ("numpy", "scipy", "sklearn", "pandas", "sympy", "librosa", "numba", "llvmlite",
                 "networkx", "soundfile", "joblib", "onnxruntime", "av")


def needed(path: Path) -> list[str]:
    out = subprocess.run(["readelf", "-d", str(path)], capture_output=True, text=True).stdout
    return re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", out)


def remove(path: Path) -> int:
    if not path.exists() and not path.is_symlink():
        return 0
    size = sum(p.stat().st_size for p in path.rglob("*") if p.is_file()) if path.is_dir() else path.stat().st_size
    shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
    return size


def trim_pyside(site: Path) -> int:
    root = site / "PySide6"
    if not root.exists():
        return 0
    freed = sum(remove(root / name) for name in PYSIDE_JUNK)
    for binding in root.glob("Qt*.abi3.so"):
        if binding.name.split(".")[0] not in KEEP_BINDINGS:
            freed += remove(binding) + remove(binding.with_name(binding.name.split(".")[0] + ".pyi"))
    plugins = root / "Qt/plugins"
    for folder in plugins.iterdir():
        if folder.name not in KEEP_PLUGINS:
            freed += remove(folder)
    for plugin in DROP_PLUGINS:
        freed += remove(plugins / plugin)
    freed += sum(remove(p) for p in root.glob("libpyside6qml*"))
    for translation in (root / "Qt/translations").glob("*"):
        if not translation.name.startswith(("qtbase_", "qtmultimedia_")):
            freed += remove(translation)

    libdir = root / "Qt/lib"
    available = {p.name: p for p in libdir.iterdir()}
    queue = [*root.glob("*.so*"), *plugins.rglob("*.so")]
    keep: set[str] = set()
    while queue:
        for name in needed(queue.pop()):
            if name in available and name not in keep:
                keep.add(name)
                queue.append(available[name])
    for name, path in available.items():
        if name not in keep and not path.is_dir():
            freed += remove(path)
    return freed


def trim_generic(site: Path) -> int:
    freed = 0
    for junk in ("pip", "torch/include", "torch/share", "torchaudio/include"):
        freed += remove(site / junk)
    for archive in site.rglob("*.a"):
        freed += remove(archive)
    for package in TEST_PACKAGES:
        base = site / package
        if base.is_dir():
            for folder in sorted(base.rglob("*"), reverse=True):
                if folder.is_dir() and folder.name in TEST_DIRS:
                    freed += remove(folder)
    return freed


def main() -> None:
    site = Path(sys.argv[1])
    freed = trim_pyside(site) + trim_generic(site)
    print(f"trimmed {freed / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
