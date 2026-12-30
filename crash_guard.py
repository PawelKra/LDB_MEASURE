"""Last-resort handler for exceptions nobody caught.

PyQt aborts the process when an exception leaves a slot, and with it goes
every series that was not saved. install() replaces that: the traceback is
logged, the user is told what happened and can still save.
"""
import logging
import sys
import traceback

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QApplication, QMessageBox

logger = logging.getLogger(__name__)
translate = QCoreApplication.translate

_MAX_DIALOGS = 20        # an error inside a repaint can come back every frame
_shown = 0


def handle(exc_type, exc, tb):
    global _shown
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    logger.error("unhandled exception:\n%s", "".join(
        traceback.format_exception(exc_type, exc, tb)))
    if QApplication.instance() is None or _shown >= _MAX_DIALOGS:
        return
    _shown += 1
    box = QMessageBox(QApplication.activeWindow())
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(translate('CrashGuard', 'Something went wrong'))
    box.setText(translate(
        'CrashGuard',
        'The last operation was stopped by an error. The program is still '
        'running: end the series and save your work.'))
    box.setInformativeText("%s: %s" % (exc_type.__name__, exc))
    box.setDetailedText("".join(traceback.format_exception(exc_type, exc, tb)))
    box.exec()


def install():
    sys.excepthook = handle
