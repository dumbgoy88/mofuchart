"""Optional PySide6 desktop interface."""

import sys


def main() -> int:
    try:
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication
    except ModuleNotFoundError as exc:
        if exc.name != "PySide6":
            raise
        print("Install the GUI with `uv sync --locked --extra gui`.", file=sys.stderr)
        return 1

    from .style import puppy_icon
    from .window import MainWindow

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("MofuChart")
    app.setOrganizationName("MofuChart")
    # Lets Wayland match the window to an installed mofuchart.desktop launcher.
    app.setDesktopFileName("mofuchart")
    font = QFont()
    font.setFamilies(["Inter", "Noto Sans CJK JP", "Sans Serif"])
    font.setPointSize(10)
    app.setFont(font)
    app.setWindowIcon(puppy_icon())
    window = MainWindow()
    window.show()
    return app.exec()
