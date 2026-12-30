"""Shared look and helpers of every matplotlib chart in the program.

Colours come from theme.py, so charts and widgets agree. A colour has one
meaning everywhere:

    SAMPLE      the series in focus            blue
    REFERENCE   what it is compared with       dark grey
    CONTEXT     anything drawn for orientation light grey
    CATEGORY    series side by side            teal, ochre, violet ...
    AGREE       two curves move the same way   grey
    OPPOSITE    disagreement, a problem        red

Never tell two states apart by colour alone: add a letter, a position or a
label, for greyscale prints and colour-blind readers.
"""

import matplotlib
from cycler import cycler
from matplotlib import ticker

import theme
from era_axis import HalfStep, no_year_zero_ticks

SAMPLE = theme.FOCUS
REFERENCE = "#404040"
CONTEXT = "#b5b5b5"
AGREE = "#8c8c8c"
OPPOSITE = theme.CRITICAL
CATEGORY = ("#198676", "#9c6912", "#7a569d", "#7f9d4d", "#1c5b52", "#b473b4", "#724403")

RC = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Helvetica Neue", "Arial", "Segoe UI", "DejaVu Sans"],
    "font.size": 9,
    "axes.titlesize": 11,
    "axes.titleweight": "bold",
    "axes.titlelocation": "left",
    "axes.labelsize": 9,
    "axes.labelcolor": theme.INK2,
    "axes.edgecolor": theme.AXIS,
    "axes.linewidth": 0.8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.axisbelow": True,
    "axes.prop_cycle": cycler(color=CATEGORY),
    "figure.facecolor": theme.SURFACE,
    "axes.facecolor": theme.SURFACE,
    "text.color": theme.INK,
    "xtick.color": theme.AXIS,
    "ytick.color": theme.AXIS,
    "xtick.labelcolor": theme.INK2,
    "ytick.labelcolor": theme.INK2,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "grid.color": theme.GRID,
    "grid.linewidth": 0.8,
    "legend.frameon": False,
    "legend.fontsize": 9,
    "lines.solid_joinstyle": "round",
    # an exported chart keeps its text as text, and is white whatever the app is
    "savefig.facecolor": "white",
    "savefig.dpi": 300,
    "pdf.fonttype": 42,
    "svg.fonttype": "none",
}


def use():
    """Make the shared style matplotlib's default. theme.apply() calls it."""
    matplotlib.rcParams.update(RC)


def style_axes(ax, xgrid=True, ygrid=False):
    """Hairline chrome on `ax`, also when a chart was cleared or built before
    use() ran."""
    ax.set_facecolor(theme.SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(theme.AXIS)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(which="both", color=theme.AXIS, labelcolor=theme.INK2, labelsize=9)
    ax.set_axisbelow(True)
    ax.grid(False, which="both")
    if xgrid:
        ax.xaxis.grid(True, "major", color=theme.GRID, linewidth=0.8, linestyle="-")
    if ygrid:
        ax.yaxis.grid(True, "major", color=theme.GRID, linewidth=0.8, linestyle="-")


def style_year_axis(ax, label="Calendar year"):
    """Round year ticks that follow the zoom, and no tick on year 0. Call it
    after era_axis.squeeze_year_zero(), if the chart uses it."""
    major = ticker.MaxNLocator(nbins=10, steps=[1, 2, 5, 10], integer=True)
    ax.xaxis.set_major_locator(major)
    ax.xaxis.set_minor_locator(HalfStep(major))
    ax.xaxis.set_major_formatter(ticker.FormatStrFormatter("%d"))
    no_year_zero_ticks(ax)
    if label:
        ax.set_xlabel(label)

def glk_strip(ax, intervals, y=0.0, height=1.0, **kwargs):
    """Draw [(year, score), ...] around the line `y`: agreement (1) grey and
    above it, half agreement (0.5) at half height, disagreement (0) red and
    below. The position carries the meaning, so it survives a greyscale
    print. `kwargs` go to broken_barh()."""
    half = height / 2
    for state, low, tall, color in (
        (1, y, half, AGREE),
        (0.5, y, half / 2, AGREE),
        (0, y - half, half, OPPOSITE),
    ):
        spans = [(year - 0.43, 0.86) for year, score in intervals if score == state]
        if spans:
            ax.broken_barh(spans, (low, tall), facecolors=color, linewidth=0, **kwargs)


class YearCursor:
    """A vertical line that snaps to a calendar year under the pointer.

    Only the line and its label are redrawn (blitting), so it stays fast on a
    chart with many curves, and neither ends up in an exported file.

    axes      the Axes sharing the year axis; the line is drawn on each
    readout   readout(year) -> text shown in the corner, or None for the year
              only. It runs on every move, so keep it cheap.

    Keep a reference to the cursor, and call close() before clearing the axes
    or building a new one on the same canvas.
    """

    def __init__(self, canvas, axes, readout=None):
        self.canvas = canvas
        self.axes = list(axes)
        self.readout = readout
        self.year = None
        self._background = None
        self._lines = [
            ax.axvline(0, color=theme.INK2, linewidth=0.8, visible=False, animated=True)
            for ax in self.axes
        ]
        self._label = self.axes[0].text(
            0.995, 1.0, "", transform=self.axes[0].transAxes,
            ha="right", va="bottom", fontsize=9, color=theme.INK2,
            visible=False, animated=True,
        )
        self._cids = [
            canvas.mpl_connect("draw_event", self._on_draw),
            canvas.mpl_connect("motion_notify_event", self._on_move),
            canvas.mpl_connect("figure_leave_event", self._on_leave),
        ]

    def close(self):
        for cid in self._cids:
            self.canvas.mpl_disconnect(cid)
        self._cids = []
        for artist in [*self._lines, self._label]:
            try:
                artist.remove()
            except (ValueError, NotImplementedError):
                pass  # the axes were cleared first

    def _on_draw(self, event):
        self._background = self.canvas.copy_from_bbox(self.canvas.figure.bbox)

    def _on_leave(self, event):
        self._show(None)

    def _on_move(self, event):
        inside = event.inaxes in self.axes and event.xdata is not None
        year = int(round(event.xdata)) if inside else None
        if year == 0:  # the calendar has no year 0
            year = 1 if event.xdata >= 0 else -1
        if year != self.year:
            self._show(year)

    def _show(self, year):
        self.year = year
        if self._background is None or not self._cids:
            return
        self.canvas.restore_region(self._background)
        if year is not None:
            text = self.readout(year) if self.readout else None
            self._label.set_text(str(year) if text is None else text)
            for line in self._lines:
                line.set_xdata([year, year])
            for artist in [*self._lines, self._label]:
                artist.set_visible(True)
                artist.axes.draw_artist(artist)
                artist.set_visible(False)
        self.canvas.blit(self.canvas.figure.bbox)
