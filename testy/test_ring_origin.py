"""Where a ring begins on the counter: after "Delete last ring", after chart
edits, after a lost connection and after a zeroing command that was not heard
a width is never measured from the wrong place. Real ``devices.Device`` drivers against a simulated port, real buttons
and keys."""
import json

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
        self.silent = 0         # commands that get no answer
        self.deaf = 0           # zeroing commands without effect
        self.drift = 0          # mm turned right after a zeroing command
        self.zeroings = 0       # zeroing commands sent
        self.reads = 0          # positions asked for

    def turn(self, mm):
        self.steps += round(mm * PER_MM)

    @property
    def shown(self):
        return self.steps - self.zero

    def set_zero(self):
        """False when the command had no effect."""
        self.zeroings += 1
        heard = not self.deaf
        if heard:
            self.zero = self.steps
        else:
            self.deaf -= 1
        self.turn(self.drift)
        return heard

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
        self.crank.reads += number == 0
        if self.crank.silent:
            self.crank.silent -= 1
            raise devices.mm.NoResponseError("no answer")
        value = self.crank.shown % 2**32
        return value >> 16 if number else value & 0xffff

    def write_bit(self, *args):
        self.crank.check()
        self.crank.set_zero()


class SerialPort:
    """serial.Serial of an AGH counter: seven digits, no sign."""

    def __init__(self, crank):
        self.crank = crank
        self.lines = []
        self.stale = []         # come just before the answer to a <c>

    def open(self):
        self.crank.check()

    def close(self):
        pass

    def reset_input_buffer(self):
        self.lines = []

    def write(self, command):
        self.crank.check()
        if self.crank.silent:
            self.crank.silent -= 1
            return
        if command == b"<d>":
            if not self.crank.set_zero():
                return
        else:
            self.crank.reads += 1
            self.lines += self.stale
            self.stale = []
        self.lines.append(b"<c>%07d\r\n" % abs(self.crank.shown))

    def readline(self):
        self.crank.check()
        return self.lines.pop(0) if self.lines else b""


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
    stage.crank.deaf = 2
    if stage.win.setts.dev == "wo":     # this one reports the missing answer
        stage.win.dev.inst.write_bit = mocker.Mock(
            side_effect=devices.mm.NoResponseError("no answer"))
    stage.press("position")
    assert warn.called
    assert stage.win.session_state() != "measuring"
    stage.crank.deaf = 0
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


# --- the counter is read once after it was told to go to zero --------------

@pytest.fixture(params=["new_sequence", "continue_sequence", "clean",
                        "position"])
def zeroing(request, stage, select_rows, mocker):
    """A button that zeroes the counter, about to be pressed while the
    counter stands at 6.00 mm. .begin() presses it, .before are the rings the
    series has then."""
    stage.press("new_sequence")
    stage.read(1.00)
    stage.read(5.00)
    stage.name, stage.before = request.param, [100, 500]
    if stage.name in ("new_sequence", "continue_sequence"):
        stage.press("end_measures")
        select_rows(stage.win.ui.tableWidget_meas, 0)
    if stage.name in ("new_sequence", "clean"):
        stage.before = []
    if stage.name == "position":
        stage.crank.gone = True
        stage.read(0)
        stage.crank.gone = False
        stage.press("reconnect")
    stage.warn = mocker.patch("dialogs.warn")
    stage.crank.zeroings = stage.crank.reads = 0
    stage.begin = lambda: stage.press(stage.name)
    return stage


def _assert_not_started(stage):
    """Nothing is measured, and nothing that was measured is gone."""
    win = stage.win
    assert stage.warn.call_count == 1
    assert win.order == ["R1"]
    assert win.stack["s"]["R1"].measurements() == [100, 500]
    if stage.name in ("new_sequence", "continue_sequence"):
        assert win.opened is False
        assert win.session_state() in ("stopped", "no_counter")
    else:
        assert win.session_state() in ("position", "lost")
    rings = [list(s.measurements()) for s in win.stack["s"].values()]
    stage.crank.turn(1.00)
    win.read_measure()                  # what Space does
    assert [list(s.measurements())
            for s in win.stack["s"].values()] == rings
    stage.crank.turn(-1.00)


def _begin_again(stage):
    if stage.win.session_state() == "lost":
        stage.press("reconnect")
    stage.warn.reset_mock()
    stage.begin()
    assert not stage.warn.called


def _assert_measures(stage):
    assert stage.win.session_state() == "measuring"
    stage.read(0.70)
    stage.read(0.30)
    assert stage.rings() == stage.before + [70, 30]
    stage.press("delete_measure")
    stage.press("delete_measure")       # the start of the first one is known
    stage.read(0.70)
    assert stage.rings() == stage.before + [170]


def test_zero_confirmed_by_one_reading(zeroing):
    zeroing.begin()
    assert (zeroing.crank.zeroings, zeroing.crank.reads) == (1, 1)
    assert not zeroing.warn.called
    _assert_measures(zeroing)


def test_zeroing_lost_once_is_repeated(zeroing):
    zeroing.crank.deaf = 1
    zeroing.begin()
    assert zeroing.crank.zeroings == 2
    assert not zeroing.warn.called
    _assert_measures(zeroing)


def test_zeroing_lost_every_time(zeroing):
    zeroing.crank.deaf = 99
    zeroing.begin()
    assert zeroing.crank.zeroings == 2
    assert "did not go to zero" in zeroing.warn.call_args[0][2]
    _assert_not_started(zeroing)
    zeroing.crank.deaf = 0
    _begin_again(zeroing)
    _assert_measures(zeroing)


def test_no_answer_after_zeroing(zeroing):
    zeroing.crank.silent = 99
    zeroing.begin()
    assert "No device found" in zeroing.warn.call_args[0][2]
    _assert_not_started(zeroing)
    zeroing.crank.silent = 0
    _begin_again(zeroing)
    _assert_measures(zeroing)


def test_one_missed_answer_after_zeroing(zeroing, monkeypatch):
    crank, heard = zeroing.crank, zeroing.crank.set_zero

    def set_zero():
        crank.silent = 1
        return heard()
    monkeypatch.setattr(crank, "set_zero", set_zero)
    zeroing.begin()
    assert crank.zeroings == 1 and not zeroing.warn.called
    _assert_measures(zeroing)


@pytest.mark.parametrize("stage", ["pi"], indirect=True)
def test_zeroing_and_the_next_answer_lost(zeroing):
    """Whether the crank moved in the meantime is not known then. WoBIT
    reports a lost zeroing itself."""
    zeroing.crank.silent = 2
    zeroing.begin()
    _assert_not_started(zeroing)


def test_cable_pulled_while_zeroing(zeroing, monkeypatch):
    crank, heard = zeroing.crank, zeroing.crank.set_zero

    def set_zero():
        crank.gone = True
        return heard()
    monkeypatch.setattr(crank, "set_zero", set_zero)
    zeroing.begin()
    assert "No device found" in zeroing.warn.call_args[0][2]
    assert zeroing.win.stack["s"]["R1"].measurements() == [100, 500]
    assert zeroing.win.order == ["R1"]


@pytest.mark.parametrize("mm", [0.04, -0.04, 0.01])
def test_small_movement_stays_in_the_first_ring(zeroing, mm):
    zeroing.crank.drift = mm
    zeroing.begin()
    zeroing.crank.drift = 0
    assert zeroing.crank.zeroings == 1 and not zeroing.warn.called
    zeroing.read(0.70 - mm)
    assert zeroing.rings() == zeroing.before + [70]


def test_larger_movement_is_never_cut_off(zeroing):
    """0.30 mm: the crank was turned, or an old position. Not guessed."""
    zeroing.crank.drift = 0.30
    zeroing.begin()
    zeroing.crank.drift = 0
    assert zeroing.crank.zeroings == 1
    assert "crank was turning" in zeroing.warn.call_args[0][2]
    _assert_not_started(zeroing)
    zeroing.turn(-0.30)
    _begin_again(zeroing)
    _assert_measures(zeroing)


@pytest.mark.parametrize("stage", ["pi"], indirect=True)
@pytest.mark.parametrize("old, deaf", [
    (b"<c>0004000\r\n", 0), (b"<c>0004000\r\n", 1), (b"0\r\n", 0),
    (b"0\r\n", 1),
    # a late zero together with a lost command could not be told apart
    (b"<c>0000000\r\n", 0)])
def test_late_reply_is_not_the_answer(zeroing, old, deaf):
    """An earlier reply arrives just before the answer, after the input was
    emptied. minimalmodbus checks every reply itself."""
    zeroing.win.dev.ser.stale = [old]
    zeroing.crank.deaf = deaf
    zeroing.begin()
    if zeroing.warn.called:             # the command was lost as well
        assert deaf
        _assert_not_started(zeroing)
        _begin_again(zeroing)
    _assert_measures(zeroing)


@pytest.mark.parametrize("stage", ["pi"], indirect=True)
def test_reply_waiting_in_the_port_is_not_the_answer(zeroing):
    zeroing.win.dev.ser.lines = [b"<c>0000000\r\n"] * 3
    zeroing.crank.deaf = 99
    zeroing.begin()
    _assert_not_started(zeroing)


@pytest.mark.parametrize("stage", ["wo"], indirect=True)
def test_wobit_without_an_acknowledgement(zeroing, mocker):
    write_bit = mocker.patch.object(
        zeroing.win.dev.inst, "write_bit",
        side_effect=devices.mm.NoResponseError("no answer"))
    zeroing.begin()
    assert write_bit.call_count == 1
    _assert_not_started(zeroing)
    mocker.stop(write_bit)
    _begin_again(zeroing)
    _assert_measures(zeroing)


def test_recovery_file_when_the_counter_is_not_at_zero(
        zeroing, _isolated_user_config):
    """It keeps the measured rings, and gets no empty series."""
    win = zeroing.win

    def saved():
        win.write_recovery()
        path, = _isolated_user_config.glob("recovery-*.json")
        state = json.loads(path.read_text(encoding="utf-8"))
        return [s["fields"]["measurements"] for s in state["series"]]
    zeroing.crank.deaf = 99
    zeroing.begin()
    assert saved() == [[100, 500]]
    zeroing.crank.deaf = 0
    zeroing.begin()
    zeroing.read(0.70)
    assert saved()[-1] == zeroing.before + [70]
