"""Live comparison with a reference: the calculation and the controls."""
import random

import pytest
from PyQt6.QtCore import Qt

import classes
import live_check


def widths(name):
    return list(classes.read_fh(
        ["testy/data/%s.fh" % name]).values())[0].measurements()


@pytest.fixture(scope="module")
def pair():
    """Two radii of one tree, both starting with the same ring."""
    return widths("MIL-U11-2-2-g"), widths("MIL-U11-2-2-d")


def first_notice(measured, reference, **place):
    for n in range(1, len(measured) + 1):
        notice = live_check.shift_notice(measured[:n], reference, **place)
        if notice:
            return n, notice
    return None


def merged(series, k):
    return series[:k] + [series[k] + series[k + 1]] + series[k + 2:]


def split(series, k):
    return series[:k] + [series[k] // 2, series[k] - series[k] // 2
                         ] + series[k + 1:]


# --- the calculation -------------------------------------------------------

def test_align():
    ref = [1, 2, 3, 4]
    assert live_check.align(ref, 0, False, 0, 5) == [1, 2, 3, 4, None]
    assert live_check.align(ref, 1, False, 0, 4) == [2, 3, 4, None]
    assert live_check.align(ref, -1, False, 0, 3) == [None, 1, 2]
    assert live_check.align(ref, 0, True, 1, 3) == [3, 2]


def test_intervals():
    assert live_check.intervals([1, 2, 2, 1, 0, 3], [5, 6, 7, 8, 9, 9]) == [
        (1, 1), (2, 0.5), (3, 0)]


def test_true_radii_give_no_notice(pair):
    a, b = pair
    assert first_notice(a, b) is None
    assert first_notice(b, a) is None


@pytest.mark.parametrize("fault, kind", [(merged, live_check.MISSED),
                                         (split, live_check.DOUBLE)])
def test_fault_is_found_in_the_right_direction(pair, fault, kind):
    a, b = pair
    n, (found, ring) = first_notice(fault(a, 60), b)
    assert found == kind
    assert 60 < n < 95
    assert abs(ring - 60) <= 5


def test_notice_goes_when_the_ring_is_put_back(pair):
    a, b = pair
    wrong = merged(a, 60)[:90]
    assert live_check.shift_notice(wrong, b)
    assert live_check.shift_notice(a[:91], b) is None


def test_notice_works_with_a_reversed_reference(pair):
    a, b = pair
    n = min(len(a), len(b))
    a, b = a[:n], b[:n]
    found = first_notice(merged(a, 60), list(reversed(b)), reverse=True)
    assert found and found[1][0] == live_check.MISSED


@pytest.mark.parametrize("measured", [[], [5], [5] * 60, [0, 0, 7] * 20])
def test_series_without_information(measured):
    ref = [random.Random(1).randint(50, 300) for _ in range(80)]
    assert live_check.shift_notice(measured, ref) is None
    assert live_check.shift_notice(ref, measured) is None
    live_check.recent_fit(measured, ref)


# --- in the window ---------------------------------------------------------

@pytest.fixture
def session(main_window, qtbot, fake_counter, pair):
    """R1 is the second radius; R2 is being measured."""
    win = main_window
    win.add_meas_to_tWMeas(classes.Sequence(
        {"KeyCode": "x", "measurements": list(pair[1])}))
    qtbot.mouseClick(win.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)

    def measure(values):
        fake_counter.feed(*values)
        for _ in values:
            qtbot.keyClick(win.focusWidget() or win, Qt.Key.Key_Space)
    win.measure = measure
    return win


def choose(win, name):
    combo = win.ui.comboBox_compare
    combo.setCurrentIndex(combo.findData(name))
    combo.activated.emit(combo.currentIndex())


def artists(win, gid):
    ax = win.ui.widget.canvas.ax
    return [a for a in ax.get_children() if a.get_gid() == gid]


def test_nothing_chosen_nothing_shown(session, pair):
    session.measure(pair[0][:20])
    assert session.compare_with == ""
    assert artists(session, "reference") == []
    assert session.ui.frame_compare.isHidden()
    assert session.ui.widget.canvas.ax.get_ylim()[0] == 0


def test_reference_lies_ring_by_ring_under_the_curve(session, pair):
    choose(session, "R1")
    session.measure(pair[0][:20])
    line, = artists(session, "reference")
    assert list(line.get_xdata()[:3]) == [1, 2, 3]
    assert list(line.get_ydata()[:20]) == pair[1][:20]
    assert "20" not in session.ui.label_compare_offset.text()
    assert "19 steps" in session.ui.label_compare_info.text()
    # the reference stays where it is on the list
    assert session.stack["s"]["R1"].DateBegin() == 1


def test_moving_and_reversing(session, pair, qtbot):
    choose(session, "R1")
    session.measure(pair[0][:20])
    qtbot.mouseClick(session.ui.pushButton_compare_left,
                     Qt.MouseButton.LeftButton)
    line, = artists(session, "reference")
    assert line.get_ydata()[0] == pair[1][1]
    for _ in range(2):
        session.move_reference(-1)
    line, = artists(session, "reference")
    assert (line.get_xdata()[0], line.get_ydata()[0]) == (2, pair[1][0])
    session.move_reference(1)
    session.ui.checkBox_compare_reverse.click()
    line, = artists(session, "reference")
    assert line.get_ydata()[0] == pair[1][-1]
    # the reading goes on as before, with the same keys
    before = session.opened.Length()
    session.measure([77])
    assert session.opened.measurements()[before:] == [77]


def test_keys_move_the_reference(session, pair, qtbot):
    choose(session, "R1")
    session.measure(pair[0][:5])
    qtbot.keyClick(session, Qt.Key.Key_Right,
                   Qt.KeyboardModifier.ControlModifier)
    assert session.compare_place() == (-1, False)
    qtbot.keyClick(session, Qt.Key.Key_Left,
                   Qt.KeyboardModifier.ControlModifier)
    assert session.compare_place() == (0, False)


def test_growing_end_stays_in_view(session, pair):
    choose(session, "R1")
    session.measure(pair[0][:100])
    low, high = session.ui.widget.canvas.ax.get_xlim()
    assert low > 20 and high > 100
    assert high - low < 90


def test_notice_beside_the_chart(session, pair, qtbot, monkeypatch):
    import dialogs
    shown = []
    monkeypatch.setattr(dialogs, "message", lambda *a: shown.append(a))
    choose(session, "R1")
    wrong = merged(pair[0], 60)
    n, (_, ring) = first_notice(wrong, pair[1])
    session.measure(wrong[:n - 1])
    ui = session.ui
    assert ui.pushButton_notice_hide.isHidden()
    session.measure(wrong[n - 1:n])
    assert "one ring more" in ui.label_compare_info.text()
    assert "ring %d " % (ring + 1) in ui.label_compare_info.text()
    assert artists(session, "notice")
    assert session.opened.measurements() == wrong[:n]       # nothing edited

    ui.checkBox_compare_notice.click()                      # off and on
    assert ui.pushButton_notice_hide.isHidden()
    ui.checkBox_compare_notice.click()
    assert not ui.pushButton_notice_hide.isHidden()

    qtbot.mouseClick(ui.pushButton_notice_hide, Qt.MouseButton.LeftButton)
    session.measure(wrong[n:n + 3])
    assert ui.pushButton_notice_hide.isHidden()
    assert not artists(session, "notice")
    assert shown == []


def test_dated_series_start_at_their_dates(session, pair, qtbot, select_rows):
    win = session
    win.measure(pair[0][:10])
    qtbot.mouseClick(win.ui.pushButton_end_measures, Qt.MouseButton.LeftButton)
    win.stack["s"]["R1"].setDateBegin(-5)
    win.stack["s"]["R2"].setDateBegin(-2)
    win.sync_db_to_twmeas()
    select_rows(win.ui.tableWidget_meas, 1)
    choose(win, "R1")
    qtbot.mouseClick(win.ui.pushButton_continue_sequence,
                     Qt.MouseButton.LeftButton)
    assert win.compare_place() == (3, False)
    line, = artists(win, "reference")
    assert 0 not in line.get_xdata()


def test_reference_that_disappears(session, pair):
    choose(session, "R1")
    session.measure(pair[0][:20])
    session.stack.del_seq("s", ["R1"])
    session.order.remove("R1")
    session.redraw_chart()
    assert session.compare_with == ""
    session.measure([50])
    assert session.opened.Length() == 21


def test_new_sample_forgets_the_reference(session, pair, qtbot):
    choose(session, "R1")
    qtbot.mouseClick(session.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)
    session.saved = True
    qtbot.mouseClick(session.ui.pushButton_new_sample,
                     Qt.MouseButton.LeftButton)
    assert session.compare_with == ""
    assert session.ui.comboBox_compare.count() == 1
