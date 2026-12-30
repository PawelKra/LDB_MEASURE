"""Generate the ui_LDB_*.py modules from the Designer .ui files.

    conda run -n ldb python scripts/build_ui.py            # all
    conda run -n ldb python scripts/build_ui.py settings   # those matching
    conda run -n ldb python scripts/build_ui.py --check    # change nothing,
                                                           # fail if stale

Edit the .ui file, run this, commit both. Plain pyuic6 is not enough: it
writes QPixmap("ikonki/..."), which a PyInstaller bundle cannot find, so the
paths are wrapped in respath.resource_path() here.
"""

import io
import os
import re
import sys

from PyQt6 import uic

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FORMS = {
    "ui_LDB_measure.ui": "ui_LDB_Measure.py",
    "ui_LDB_settings.ui": "ui_LDB_Settings.py",
    "ui_LDB_ccresults.ui": "ui_LDB_Ccresults.py",
    "ui_LDB_ccoptions.ui": "ui_LDB_Ccoptions.py",
}


def generate(source):
    """The module text for one .ui file."""
    out = io.StringIO()
    uic.compileUi(os.path.join(ROOT, source), out)
    text = re.sub(
        r"^# Form implementation generated from reading ui file .*$",
        f"# Form implementation generated from reading ui file '{source}'\n"
        "# by scripts/build_ui.py",
        out.getvalue(), count=1, flags=re.M)
    # pyuic6 resolves the paths against the .ui file; keep them relative to
    # the resource root
    text, icons = re.subn(r'QPixmap\("[^"]*?(ikonki/[^"]*)"\)',
                          r'QPixmap(resource_path("\1"))', text)
    if icons:
        text = text.replace(
            "from PyQt6 import QtCore, QtGui, QtWidgets\n",
            "from PyQt6 import QtCore, QtGui, QtWidgets\n\n"
            "from respath import resource_path\n", 1)
    return text


def _code(text):
    """Without comments: the header names the pyuic6 version that ran."""
    return [line for line in text.splitlines()
            if line and not line.startswith("#")]


def main(argv):
    check = "--check" in argv
    wanted = [a.lower() for a in argv if not a.startswith("-")]
    stale = []
    for source, target in FORMS.items():
        if wanted and not any(w in source.lower() for w in wanted):
            continue
        text = generate(source)
        path = os.path.join(ROOT, target)
        with open(path, encoding="utf-8") as handle:
            same = _code(handle.read()) == _code(text)
        if same:
            continue
        stale.append(target)
        if not check:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
    for target in stale:
        print("stale:" if check else "written:", target)
    return 1 if check and stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
