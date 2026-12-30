"""Comparing the series being measured with a reference, ring by ring. Qt-free.

A reference is an aligned list: item i is the width of the ring that lies
opposite ring i of the measured series, None where the reference has none.

The check answers one question: do the recent rings fit the reference clearly
better when the measured series is moved by one ring? That is what a boundary
that was passed over, or one that was read twice, looks like. It proposes a
place to look at and never changes a measurement.
"""
import math

import numpy as np

WINDOW = 15         # year-to-year changes compared at a time
MARGIN = 0.35       # how much better the moved position must correlate
LEAST_FIT = 0.5     # ... and how well at least
IN_A_ROW = 3        # rings in a row that must say the same
WHOLE_FIT = 0.5     # correlation up to the last ring once the moved position is
                    # taken from the place named: a reference that never fitted
                    # says nothing about a boundary

MISSED = 1          # the reference has one ring more: a boundary passed over
DOUBLE = -1         # the reference has one ring less: a boundary read twice


def align(reference, offset, reverse, first, last):
    """The widths of `reference` opposite the rings first..last-1.

    offset   index of the reference ring opposite ring 0
    reverse  True when the two were measured in opposite directions
    """
    widths = list(reversed(reference)) if reverse else list(reference)
    return [widths[i + offset] if 0 <= i + offset < len(widths) else None
            for i in range(first, last)]


def intervals(measured, aligned):
    """[(i, score), ...] for every ring i that can be compared with the ring
    before it: 1 the same direction (two level steps included), 0.5 one of
    them level, 0 opposite directions."""
    out = []
    for i in range(1, min(len(measured), len(aligned))):
        a0, a1, b0, b1 = measured[i-1], measured[i], aligned[i-1], aligned[i]
        if not (a0 and a1 and b0 and b1):
            continue
        da = (a1 > a0) - (a1 < a0)
        db = (b1 > b0) - (b1 < b0)
        out.append((i, 1 - abs(da - db) / 2))
    return out


def _changes(widths):
    """Logarithm of each width divided by the one before; nan without both."""
    x = np.array([w if w else np.nan for w in widths], dtype=np.float64)
    return np.diff(np.log(x))


def _r(x, y):
    x, y = x - x.mean(), y - y.mean()
    var = float((x * x).sum() * (y * y).sum())
    return float((x * y).sum()) / math.sqrt(var) if var > 1e-18 else 0.0


def _running_r(a, b):
    """Pearson r of the last WINDOW values up to each position; nan where a
    value is missing or a window does not vary."""
    out = np.full(len(a), np.nan)
    if len(a) < WINDOW:
        return out
    x = np.lib.stride_tricks.sliding_window_view(a, WINDOW)
    y = np.lib.stride_tricks.sliding_window_view(b, WINDOW)
    x = x - x.mean(axis=1, keepdims=True)
    y = y - y.mean(axis=1, keepdims=True)
    var = (x * x).sum(axis=1) * (y * y).sum(axis=1)
    ok = var > 1e-18                    # False for nan as well
    out[WINDOW-1:][ok] = (x * y).sum(axis=1)[ok] / np.sqrt(var[ok])
    return out


def recent_fit(measured, aligned):
    """Correlation of the year-to-year changes of the last WINDOW steps, or
    None when there are not enough rings."""
    n = min(len(measured), len(aligned))
    if n <= WINDOW:
        return None
    r = _running_r(_changes(measured[n-WINDOW-1:n]),
                   _changes(aligned[n-WINDOW-1:n]))[-1]
    return None if math.isnan(r) else float(r)


def shift_notice(measured, reference, offset=0, reverse=False):
    """(MISSED or DOUBLE, index of the ring where the better fit begins), or
    None. Looks at the state after the last ring; depends on nothing else, so
    it is right after an edit too.

    The notice comes when a moved position fits better by MARGIN for IN_A_ROW
    rings, and stays until the present position fits at least as well again.
    """
    n = len(measured)
    if n < WINDOW + 1:
        return None
    a = _changes(measured)
    b = {lag: _changes(align(reference, offset + lag, reverse, 0, n))
         for lag in (0, MISSED, DOUBLE)}
    r = {lag: _running_r(a, b[lag]) for lag in b}
    here = r[0]
    state, run, seen = None, 0, None
    for i in range(WINDOW - 1, n - 1):
        if math.isnan(here[i]):
            state, run, seen = None, 0, None
            continue
        if state is not None and not r[state][i] > here[i]:
            state = None
        fits = [(r[lag][i], lag) for lag in (MISSED, DOUBLE)
                if not math.isnan(r[lag][i])]
        best, lag = max(fits, default=(-1.0, None))
        if best > LEAST_FIT and best > here[i] + MARGIN:
            run = run + 1 if lag == seen else 1
            seen = lag
            if run >= IN_A_ROW:
                state = lag
        else:
            run, seen = 0, None
    if state is None:
        return None
    where = _where(a, b[0], b[state])
    joined = np.concatenate((b[0][:where-1], b[state][where-1:]))
    ok = ~np.isnan(joined) & ~np.isnan(a)
    if ok.sum() < WINDOW or not _r(a[ok], joined[ok]) >= WHOLE_FIT:
        return None
    return state, where


def _where(a, here, moved):
    """Index of the ring from which `moved` explains the changes `a` better
    than `here`: the split with the least total error."""
    low = max(0, len(a) - 4 * WINDOW)
    a, here, moved = a[low:], here[low:], moved[low:]
    gain = (a - here) ** 2 - (a - moved) ** 2
    gain[np.isnan(gain)] = 0.0
    # most gain from the split to the end; change k leads to ring k + 1
    tail = np.cumsum(gain[::-1])[::-1]
    return low + int(np.argmax(tail)) + 1
