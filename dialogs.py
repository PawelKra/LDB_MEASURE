"""Messages and questions shared by the windows. Each belongs to its window,
so it opens above it and names what it is about."""
from PyQt6.QtWidgets import QMessageBox


def message(parent, title, text, icon=QMessageBox.Icon.Information):
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(text)
    box.exec()


def warn(parent, title, text):
    message(parent, title, text, QMessageBox.Icon.Warning)


def confirm(parent, title, text):
    """Ask before something that cannot be undone. Escape and Enter mean no."""
    button = QMessageBox.StandardButton
    return QMessageBox.question(
        parent, title, text, button.Yes | button.No,
        button.No) == button.Yes
