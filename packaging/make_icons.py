"""Render the application icon in the formats the builds need.

    python packaging/make_icons.py

Writes:
    ikonki/app.png                1024x1024, also the window icon at run time
    packaging/LDB_Measure.icns    macOS bundle icon (needs iconutil, macOS only)
    packaging/LDB_Measure.ico     Windows executable icon

Same frame as LDB_Analysis (white mark on a rounded wood-coloured square);
the mark is drawn here as vectors: an increment core with ring boundaries of
uneven width, a ruler under it and a cursor on the ring being measured - what
the program does. The outputs are committed so a build does not depend on this
script running; re-run it after changing the drawing or the colours below.
"""

import os
import struct
import subprocess
import sys
import tempfile

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PyQt6.QtWidgets import QApplication

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PNG_OUT = os.path.join(ROOT, "ikonki", "app.png")
ICNS_OUT = os.path.join(ROOT, "packaging", "LDB_Measure.icns")
ICO_OUT = os.path.join(ROOT, "packaging", "LDB_Measure.ico")

BG_TOP = QColor("#8A5A33")  # warm wood, light at the top (as LDB_Analysis)
BG_BOTTOM = QColor("#5C3A20")
MARK = QColor("#FFFFFF")
CORNER = 0.22  # corner radius as a fraction of the side
# ring boundaries inside the core, as fractions of its length: wide rings
# near the pith on the left, narrowing towards the bark on the right
RINGS = [0.15, 0.28, 0.39, 0.49, 0.58, 0.66, 0.73, 0.79, 0.84, 0.885]
# the few, bolder rings drawn when the icon is small (taskbar, title bar)
SMALL_RINGS = [0.27, 0.52, 0.72]
CURSOR_RING = 4  # index in RINGS the measuring cursor points at
TICKS = 21  # ruler ticks, every 5th one long
SMALL = 48  # this size and below use the simplified mark
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]


def render(side):
    """The icon at `side` x `side` pixels, as a QImage."""
    s = float(side)
    img = QImage(side, side, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    gradient = QLinearGradient(0, 0, 0, s)
    gradient.setColorAt(0, BG_TOP)
    gradient.setColorAt(1, BG_BOTTOM)
    frame = QPainterPath()
    frame.addRoundedRect(QRectF(0, 0, s, s), s * CORNER, s * CORNER)
    p.fillPath(frame, QBrush(gradient))

    # small sizes get fewer, bolder lines and a larger mark, so it does not
    # blur into a grey smudge in a taskbar or title bar
    small = side <= SMALL
    rings = SMALL_RINGS if small else RINGS
    cursor_at = SMALL_RINGS[1] if small else RINGS[CURSOR_RING]

    left, right = (0.13 * s, 0.87 * s) if small else (0.19 * s, 0.81 * s)
    width = right - left
    core_top, core_h = (0.40 * s, 0.24 * s) if small else (0.40 * s, 0.20 * s)

    # the core: a rounded outline, ring boundaries as vertical lines
    outline = QPen(MARK, s * (0.065 if small else 0.026))
    outline.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(outline)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(left, core_top, width, core_h),
                      core_h * 0.30, core_h * 0.30)
    ring_pen = QPen(MARK, s * (0.065 if small else 0.016))
    ring_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    p.setPen(ring_pen)
    for r in rings:
        x = left + r * width
        p.drawLine(QPointF(x, core_top), QPointF(x, core_top + core_h))

    # the ruler under the core
    base_y = (0.74 if small else 0.70) * s
    rule = QPen(MARK, s * (0.065 if small else 0.018))
    rule.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(rule)
    p.drawLine(QPointF(left, base_y), QPointF(right, base_y))
    if not small:
        tick = QPen(MARK, s * 0.012)
        tick.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(tick)
        for i in range(TICKS):
            x = left + i * width / (TICKS - 1)
            h = 0.055 * s if i % 5 == 0 else 0.030 * s
            p.drawLine(QPointF(x, base_y), QPointF(x, base_y - h))

    # the measuring cursor: a solid caret above the core and a hairline
    # through it onto the ruler
    x = left + cursor_at * width
    if not small:
        hair = QPen(MARK, s * 0.010)
        hair.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(hair)
        p.drawLine(QPointF(x, 0.34 * s), QPointF(x, base_y))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(MARK)
    caret_w, caret_h = (0.26 * s, 0.17 * s) if small else (0.12 * s, 0.09 * s)
    tip = (0.36 if small else 0.355) * s
    p.drawPolygon(QPolygonF([
        QPointF(x - caret_w / 2, tip - caret_h),
        QPointF(x + caret_w / 2, tip - caret_h),
        QPointF(x, tip),
    ]))
    p.end()
    return img


def write_png(side, path):
    if not render(side).save(path, "PNG"):
        raise SystemExit(f"cannot write {path}")
    return path


def write_icns(path):
    """Build a real multi-resolution .icns via iconutil (macOS only)."""
    if sys.platform != "darwin":
        print("skipping .icns: iconutil is macOS-only")
        return False
    with tempfile.TemporaryDirectory() as tmp:
        iconset = os.path.join(tmp, "LDB_Measure.iconset")
        os.makedirs(iconset)
        for base in (16, 32, 128, 256, 512):
            write_png(base, os.path.join(iconset, f"icon_{base}x{base}.png"))
            write_png(base * 2,
                      os.path.join(iconset, f"icon_{base}x{base}@2x.png"))
        subprocess.run(["iconutil", "-c", "icns", iconset, "-o", path],
                       check=True)
    return True


def write_ico(path):
    """A multi-size .ico of PNG-compressed entries: a header, one directory
    entry per size, then the PNG bytes themselves."""
    images = []
    with tempfile.TemporaryDirectory() as tmp:
        for size in ICO_SIZES:
            png = write_png(size, os.path.join(tmp, f"{size}.png"))
            with open(png, "rb") as handle:
                images.append((size, handle.read()))

    offset = 6 + 16 * len(images)
    header = struct.pack("<HHH", 0, 1, len(images))  # reserved, icon, count
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack(
            "<BBBBHHII",
            0 if size >= 256 else size,  # 0 means 256
            0 if size >= 256 else size,
            0,  # palette colours: 0 for a true-colour image
            0,  # reserved
            1,  # colour planes
            32,  # bits per pixel
            len(data),
            offset,
        )
        blobs += data
        offset += len(data)

    with open(path, "wb") as handle:
        handle.write(header + entries + blobs)


if __name__ == "__main__":
    app = QApplication(sys.argv)  # noqa: F841 - QImage/QPainter need one
    write_png(1024, PNG_OUT)
    print("wrote", PNG_OUT)
    if write_icns(ICNS_OUT):
        print("wrote", ICNS_OUT)
    write_ico(ICO_OUT)
    print("wrote", ICO_OUT)
