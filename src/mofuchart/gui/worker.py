"""Run one job off the GUI thread, with cooperative stage-boundary cancellation."""

from PySide6.QtCore import QThread, Signal

from .backend import Cancelled


class Job(QThread):
    progress = Signal(int, str, str)
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, action, parent=None):
        super().__init__(parent)
        self.action = action

    def check(self):
        if self.isInterruptionRequested():
            raise Cancelled()

    def run(self):
        try:
            self.check()
            result = self.action(self.progress.emit, self.check)
        except Cancelled:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc) or type(exc).__name__)
        else:
            self.succeeded.emit(result)
