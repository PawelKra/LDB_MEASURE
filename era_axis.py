"""A calendar-year x axis without the empty slot where year 0 would be.

Year 0 does not exist, but a plain numeric matplotlib axis still reserves
one unit for it: a sample crossing 1 BC / 1 AD is drawn one unit longer
than it has rings, and a curve's step from -1 to 1 is twice as wide as any
other. The scale below keeps all data, limits, ticks and mouse positions in
real calendar years and only squeezes the open interval (-1, 1) into one
unit on screen, so every calendar year gets the same width.

Outside (-1, 1) the mapping is a plain shift, so it changes nothing for a
chart that stays on one side of the era boundary.
"""

import numpy as np
from matplotlib import ticker


def _to_axis(year):
    """Calendar year -> continuous axis position (1 BC and 1 AD adjacent)."""
    y = np.asarray(year, dtype=float)
    return np.where(y <= -1, y + 1, np.where(y >= 1, y, (y + 1) / 2))


def _to_year(pos):
    """Inverse of _to_axis."""
    a = np.asarray(pos, dtype=float)
    return np.where(a <= 0, a - 1, np.where(a >= 1, a, 2 * a - 1))


def crosses_era(first, last):
    """True when the years `first`..`last` run from BC into AD."""
    return first < 0 < last


class YearZeroToOne(ticker.Locator):
    """The ticks of `base` with the one on the non-existent year 0 moved to
    1 AD, so the era boundary keeps its tick mark, label and grid line, on
    a real year."""

    def __init__(self, base):
        self.base = base

    def set_axis(self, axis):
        super().set_axis(axis)
        self.base.set_axis(axis)

    def __call__(self):
        return self._zero_to_one(self.base())

    def tick_values(self, vmin, vmax):
        return self._zero_to_one(self.base.tick_values(vmin, vmax))

    @staticmethod
    def _zero_to_one(ticks):
        moved = [1.0 if -0.5 < t < 0.5 else t for t in ticks]
        return sorted(set(moved))


class HalfStep(ticker.Locator):
    """Minor ticks halfway between the ticks of `major` (the raw locator,
    not the YearZeroToOne wrapper, whose moved tick would skew the step),
    so they follow it when a zoom changes the major step."""

    def __init__(self, major):
        self.major = major

    def __call__(self):
        return self.tick_values(*self.axis.get_view_interval())

    def tick_values(self, vmin, vmax):
        ticks = self.major.tick_values(vmin, vmax)
        if len(ticks) < 2:
            return []
        step = (ticks[1] - ticks[0]) / 2
        return ticker.MultipleLocator(step).tick_values(vmin, vmax)


def no_year_zero_ticks(ax):
    """Wrap `ax`'s current x locators (major and minor) in YearZeroToOne.
    Call it after the chart has set its locators."""
    ax.xaxis.set_major_locator(YearZeroToOne(ax.xaxis.get_major_locator()))
    ax.xaxis.set_minor_locator(YearZeroToOne(ax.xaxis.get_minor_locator()))


def squeeze_year_zero(ax):
    """Close the year-0 gap on `ax`'s x axis. Call it before plotting and
    before setting locators or formatters: changing the scale resets them."""
    ax.set_xscale("function", functions=(_to_axis, _to_year))
