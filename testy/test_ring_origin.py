"""Where a ring begins on the counter: after "Delete last ring", after chart
edits and after a lost connection a width is never measured from the wrong
place. Real ``devices.Device`` drivers against a simulated port, real buttons
and keys."""
import pytest
import serial
from PyQt6.QtCore import Qt

import classes
import devices
import panel_device

PER_MM = 800


class Crank:
    """The measuring stage: where it stands, and what the counter shows."""

    def __init__(self):
        self.steps = 0
        self.zero = 0
        self.gone = False
        self.silent = 0

    def turn(self, mm):
        self.steps += round(mm * PER_MM)

    @property
    def shown(self):
        return self.steps - self.zero

    def check(self):
        if self.gone:
            raise serial.SerialException("device disconnected")


class ModbusPort:
    """minimalmodbus.Instrument of a WoBIT counter."""

    def __init__(self, crank):
        self.crank = crank
        self.serial = type("Port", (), {"close": lambda self: None})()

    def read_register(self, number, *args):
        self.crank.check()
        if self.crank.silent:
            self.crank.silent -= 1
            raise devices.mm.NoResponseError("no answer")
        value = self.crank.shown % 2**32
        return value >> 16 if number else value & 0xffff

    def write_bit(self, *args):
        self.crank.check()
        self.crank.zero = self.crank.steps


class SerialPort:
    """serial.Serial of an AGH counter: seven digits, no sign."""

    def __init__(self, crank):
        self.crank = crank
        self.answer = b""

    def open(self):
        self.crank.check()

    def close(self):
        pass

    def reset_input_buffer(self):
        self.answer = b""

    def write(self, command):
        self.crank.check()
        if self.crank.silent:
            self.crank.silent -= 1
            self.answer = b""
            return
        if command == b"<d>":
            self.crank.zero = self.crank.steps
        self.answer = b"<c>%07d\r\n" % abs(self.crank.shown)

    def readline(self):
        self.crank.check()
        answer, self.answer = self.answer, b""
        return answer


@pytest.fixture(params=["wo", "pi"])
def stage(request, monkeypatch, main_window, qtbot):
    """A window with a real driver; .turn(mm), .key(), .press(button)."""
    crank = Crank()

    def modbus(*args):
        crank.check()
        return ModbusPort(crank)

    def port(*args):
        crank.check()
        return SerialPort(crank)

    monkeypatch.setattr(devices.mm, "Instrument", modbus)
    monkeypatch.setattr(devices.serial, "Serial", port)
    win = main_window
    win.setts.dev, win.setts.port = request.param, "X"
    win.setts.impulses = PER_MM
    win.dev = devices.Device(win.setts)

    class Stage:
        pass

    st = Stage()
    st.win, st.crank, st.turn = win, crank, crank.turn

    def press(name):
        button = getattr(win.ui, "pushButton_" + name)
        assert button.isVisible() and button.isEnabled(), name
        qtbot.mouseClick(button, Qt.MouseButton.LeftButton)

    def read(mm):
        crank.turn(mm)
        qtbot.keyClick(win.focusWidget() or win, Qt.Key.Key_Space)

    st.press, st.read = press, read
    st.rings = lambda: win.opened.measurements()
    return st


def _chart_event(mpl_event, year):
    return mpl_event(xdata=float(year))


def test_ring_read_too_early_gets_its_full_width(stage):
    stage.press("new_sequence")
    stage.read(2.00)
    stage.read(1.00)                    # too early
    stage.press("delete_measure")
    stage.read(1.00)                    # on to the real boundary
    assert stage.rings() == [200, 200]
    stage.read(1.50)
    assert stage.rings() == [200, 200, 150]


def test_several_rings_deleted_in_a_row(stage):
    stage.press("new_sequence")
    for mm in (2.00, 1.00, 0.50, 0.25):
        stage.read(mm)
    for _ in range(3):
        stage.press("delete_measure")
    assert stage.rings() == [200]
    stage.read(0.25)
    assert stage.rings() == [200, 200]


def test_every_ring_deleted_starts_at_the_beginning(stage):
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(1.00)
    for _ in range(3):                  # once more than there are rings
        stage.press("delete_measure")
    stage.read(1.00)
    assert stage.rings() == [300]


def test_deleting_and_turning_back(stage):
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(3.00)                    # one boundary passed over
    stage.press("delete_measure")
    stage.read(-1.00)
    stage.read(1.00)
    assert stage.rings() == [100, 200, 100]


def test_reading_without_movement_changes_nothing(stage):
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(0)
    stage.press("delete_measure")
    stage.read(0.50)
    assert stage.rings() == [150]


def test_erase_all_starts_a_new_origin(stage):
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(1.00)
    stage.press("delete_measure")
    stage.press("clean")
    stage.read(0.70)
    assert stage.rings() == [70]


def test_continued_series_asks_for_the_position(stage, select_rows, mocker):
    stage.press("new_sequence")
    for mm in (1.00, 2.00, 3.00):
        stage.read(mm)
    stage.press("end_measures")
    select_rows(stage.win.ui.tableWidget_meas, 0)
    stage.press("continue_sequence")
    stage.read(4.00)
    stage.press("delete_measure")       # the start of ring 4 is known
    stage.read(0.50)
    assert stage.rings() == [100, 200, 300, 450]

    stage.press("delete_measure")
    stage.press("delete_measure")       # the start of ring 3 is not
    assert stage.win.session_state() == "position"
    warn = mocker.patch("dialogs.warn")
    stage.read(1.00)                    # Space out of habit
    assert stage.rings() == [100, 200]
    assert warn.call_count == 1 and "ring 2" in warn.call_args[0][2]

    stage.turn(-8.50)                   # back to the end of ring 2
    stage.press("position")
    assert stage.win.session_state() == "measuring"
    stage.read(3.00)
    assert stage.rings() == [100, 200, 300]


def test_space_never_presses_another_button(stage, select_rows):
    """After Delete last the read button may be hidden. The keyboard must not
    stay on Delete last then."""
    win = stage.win
    win.add_meas_to_tWMeas(classes.Sequence(
        {"KeyCode": "x", "measurements": [10, 20, 30, 40]}))
    select_rows(win.ui.tableWidget_meas, 0)
    stage.press("continue_sequence")
    win.ui.pushButton_delete_measure.setFocus()
    stage.press("delete_measure")
    for _ in range(3):
        stage.read(1.00)
    assert stage.rings() == [10, 20, 30]


@pytest.mark.parametrize("year, left", [(3, [100, 200]), (1, [200, 300])])
def test_ring_deleted_on_the_chart_and_undone(stage, select_rows, mpl_event,
                                              year, left):
    win = stage.win
    stage.press("new_sequence")
    for mm in (1.00, 2.00, 3.00):
        stage.read(mm)
    select_rows(win.ui.tableWidget_meas, 0)
    win.delete_slot(_chart_event(mpl_event, year))
    assert stage.rings() == left
    win.undo_edit()
    stage.read(0.50)
    assert stage.rings() == [100, 200, 300, 50]


def test_last_ring_deleted_on_the_chart(stage, select_rows, mpl_event):
    win = stage.win
    stage.press("new_sequence")
    for mm in (1.00, 2.00, 3.00):
        stage.read(mm)
    select_rows(win.ui.tableWidget_meas, 0)
    win.delete_slot(_chart_event(mpl_event, 3))
    stage.read(0.50)
    assert stage.rings() == [100, 200, 350]


def test_undo_after_the_counter_was_zeroed(stage, select_rows, mpl_event):
    win = stage.win
    stage.press("new_sequence")
    for mm in (1.00, 1.00, 1.00):
        stage.read(mm)
    select_rows(win.ui.tableWidget_meas, 0)
    win.delete_slot(_chart_event(mpl_event, 3))
    stage.crank.gone = True
    stage.read(0)
    stage.crank.gone = False
    stage.press("reconnect")
    stage.turn(-1.00)
    stage.press("position")
    win.undo_edit()                     # ring 3 is back, its end is not known
    assert win.session_state() == "position"
    stage.read(1.00)
    assert stage.rings() == [100, 100, 100]


# --- the connection is lost in the middle of a series ----------------------

def test_lost_counter_and_the_same_series(stage, mocker):
    win = stage.win
    warn = mocker.patch("dialogs.warn")
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(2.00)
    stage.crank.gone = True
    stage.read(3.00)
    assert stage.rings() == [100, 200]
    assert win.session_state() == "lost"
    assert not win.ui.pushButton_read_measure.isVisible()

    stage.press("reconnect")            # the cable is still out
    assert win.session_state() == "lost"
    assert "not found" in warn.call_args[0][2]

    stage.crank.gone = False
    stage.crank.zero = stage.crank.steps + 12345    # it was off
    stage.press("reconnect")
    assert win.session_state() == "position"
    warn.reset_mock()
    stage.read(0.40)                    # nothing without the confirmation
    assert stage.rings() == [100, 200] and warn.called

    stage.turn(-3.40)
    stage.press("position")
    stage.read(3.00)
    assert stage.rings() == [100, 200, 300]
    assert win.opened.KeyCode() == "R1" and win.order == ["R1"]


def test_connection_lost_again_while_confirming(stage):
    win = stage.win
    stage.press("new_sequence")
    stage.read(1.00)
    stage.crank.gone = True
    stage.read(1.00)
    stage.crank.gone = False
    stage.press("reconnect")
    stage.crank.gone = True
    stage.press("position")
    assert win.session_state() == "lost"
    assert win.ui.pushButton_reconnect.isVisible()
    stage.crank.gone = False
    stage.press("reconnect")
    stage.press("position")
    stage.read(0.60)
    assert stage.rings() == [100, 60]


def test_position_is_not_set_when_the_counter_did_not_hear(stage, mocker):
    warn = mocker.patch("dialogs.warn")
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(2.00)
    stage.crank.gone = True
    stage.read(1.00)
    stage.crank.gone = False
    stage.press("reconnect")
    stage.turn(-1.00)
    warn.reset_mock()
    stage.crank.silent = 1
    if stage.win.setts.dev == "wo":     # this one reports the missing answer
        stage.win.dev.inst.write_bit = mocker.Mock(
            side_effect=devices.mm.NoResponseError("no answer"))
    stage.press("position")
    assert warn.called
    assert stage.win.session_state() != "measuring"
    stage.crank.silent = 0
    if stage.win.session_state() == "lost":
        stage.press("reconnect")
    stage.press("position")
    stage.read(0.50)
    assert stage.rings() == [100, 200, 50]


def test_lost_before_the_first_ring(stage):
    stage.press("new_sequence")
    stage.crank.gone = True
    stage.read(1.00)
    stage.crank.gone = False
    stage.press("reconnect")
    assert "first ring" in stage.win.ui.pushButton_position.text()
    stage.press("position")
    stage.read(0.80)
    assert stage.rings() == [80]


def test_missed_answer_keeps_the_origin(stage):
    stage.press("new_sequence")
    stage.read(1.00)
    stage.crank.silent = 1
    stage.read(2.00)
    assert stage.rings() == [100]
    stage.read(0)
    assert stage.rings() == [100, 200]


def test_counter_that_was_off_after_a_missed_answer(stage):
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(2.00)
    stage.crank.silent = 1
    stage.read(1.00)
    stage.crank.zero = stage.crank.steps            # power came back
    stage.read(0.10)
    assert stage.rings() == [100, 200]
    assert stage.win.session_state() == "position"


def test_delete_while_the_counter_is_lost(stage):
    stage.press("new_sequence")
    for mm in (1.00, 1.00, 1.00):
        stage.read(mm)
    stage.crank.gone = True
    stage.read(1.00)
    stage.press("delete_measure")
    stage.crank.gone = False
    stage.press("reconnect")
    assert "ring 2" in stage.win.ui.pushButton_position.text()
    stage.turn(-2.00)
    stage.press("position")
    stage.read(1.00)
    assert stage.rings() == [100, 100, 100]


def test_position_below_zero():
    assert panel_device.signed(2**32 - 800) == -800
    assert panel_device.signed(800) == 800


def test_measuring_backwards_through_zero(stage):
    """A counter that runs below zero (WoBIT) and Delete last."""
    if stage.win.setts.dev != "wo":
        pytest.skip("the AGH counter shows no sign")
    stage.press("new_sequence")
    for mm in (-1.00, -2.00, -0.50):
        stage.read(mm)
    stage.press("delete_measure")
    stage.read(-0.50)
    # ring 1, over zero, comes out 1/100 mm narrower: the driver's constant
    assert stage.rings()[1:] == [200, 100]
