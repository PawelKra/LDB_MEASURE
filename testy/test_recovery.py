"""The recovery file: what is on disk while measuring, and what a start after
a crash gives back. The killed programs are real processes."""
import json
import os
import pathlib
import signal
import subprocess
import sys
import textwrap
import threading
import time

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

import classes
import panel_recovery
import recovery

REPO = pathlib.Path(__file__).resolve().parent.parent


def click(qtbot, button):
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def files(folder):
    return sorted(pathlib.Path(folder).glob("recovery-*.json"))


def on_disk(folder):
    path, = files(folder)
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def measuring(main_window, qtbot, fake_counter, _isolated_user_config):
    """A sample KOS-1 with rings 100, 110, 120 of R1, still open."""
    win = main_window
    win.ui.tableWidget_attr.item(0, 0).setText("KOS-1")
    win.ui.tableWidget_attr.item(1, 0).setText("Quercus")
    click(qtbot, win.ui.pushButton_new_sequence)
    fake_counter.feed(100, 110, 120)
    for _ in range(3):
        qtbot.keyClick(win.ui.pushButton_read_measure, Qt.Key.Key_Space)
    return win


# --- what is on disk -------------------------------------------------------

def test_every_ring_is_on_disk_at_once(measuring, fake_counter, qtbot,
                                       _isolated_user_config):
    assert on_disk(_isolated_user_config)["series"][0]["fields"][
        "measurements"] == [100, 110, 120]
    fake_counter.feed(130)
    qtbot.keyClick(measuring.ui.pushButton_read_measure, Qt.Key.Key_Space)
    # no event loop in between
    state = on_disk(_isolated_user_config)
    assert state["series"][0]["fields"]["measurements"][-1] == 130
    assert state["attributes"]["KeyCode"] == "KOS-1"
    assert state["measuring"] == "R1"


def test_other_edits_follow(measuring, qtbot, _isolated_user_config):
    folder = _isolated_user_config
    click(qtbot, measuring.ui.pushButton_delete_measure)
    assert on_disk(folder)["series"][0]["fields"]["measurements"] == [100, 110]

    measuring.ui.lineEdit_sapwood.setText("1")
    measuring.ui.tableWidget_meas.item(0, 1).setText("-3")
    measuring.ui.tableWidget_meas.item(0, 7).setText("a note")

    def written():
        state = on_disk(folder)
        assert state["sapwood"] == "1"
        assert state["series"][0]["fields"]["DateBegin"] == -3
        assert state["series"][0]["LabNotes"] == "a note"
    qtbot.waitUntil(lambda: written() is None)


def test_save_and_a_normal_end_leave_no_file(measuring, qtbot, tmp_path,
                                             _isolated_user_config):
    win = measuring
    click(qtbot, win.ui.pushButton_end_measures)
    assert files(_isolated_user_config)
    for line in (win.ui.lineEdit_cat_samples, win.ui.lineEdit_cat_means):
        line.setText(str(tmp_path))
    click(qtbot, win.ui.pushButton_save_sample)
    qtbot.waitUntil(lambda: not files(_isolated_user_config))

    win.ui.tableWidget_attr.item(1, 0).setText("Pinus")
    qtbot.waitUntil(lambda: len(files(_isolated_user_config)) == 1)
    win.close()                         # the answer is "discard"
    assert not list(pathlib.Path(_isolated_user_config).glob("recovery-*"))


def test_nothing_is_written_without_series(main_window, qtbot,
                                           _isolated_user_config):
    main_window.ui.tableWidget_attr.item(0, 0).setText("KOS-1")
    qtbot.wait(20)
    assert not files(_isolated_user_config)


def test_disk_that_refuses_never_stops_a_reading(
        measuring, fake_counter, qtbot, monkeypatch, _isolated_user_config):
    def full(*args):
        raise OSError(28, "No space left on device")
    good = recovery._replace
    monkeypatch.setattr(recovery, "_replace", full)
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box))
    fake_counter.feed(130, 140)
    for _ in range(2):
        qtbot.keyClick(measuring.ui.pushButton_read_measure, Qt.Key.Key_Space)
    assert measuring.opened.measurements() == [100, 110, 120, 130, 140]
    assert shown == []                  # a dialog would take the next Space
    assert measuring._recovery_label.isVisible()
    # the last good state is still there
    assert on_disk(_isolated_user_config)["series"][0]["fields"][
        "measurements"] == [100, 110, 120]

    monkeypatch.setattr(recovery, "_replace", good)
    fake_counter.feed(150)
    qtbot.keyClick(measuring.ui.pushButton_read_measure, Qt.Key.Key_Space)
    assert not measuring._recovery_label.isVisible()


def test_disk_that_hangs_delays_one_reading_only(tmp_path, monkeypatch):
    go = threading.Event()
    good = recovery._replace
    monkeypatch.setattr(recovery, "_replace",
                        lambda *args: (go.wait(5), good(*args)))
    file = recovery.RecoveryFile(str(tmp_path))
    start = time.monotonic()
    for n in range(50):
        assert not file.write({"n": n})
    assert time.monotonic() - start < 1
    go.set()
    file.close()
    assert on_disk(tmp_path)["n"] == 49     # the newest state wins


def test_folder_that_cannot_be_written(tmp_path, monkeypatch):
    file = recovery.RecoveryFile(str(tmp_path / "missing"))
    assert not file.write({"n": 1})
    assert file.error is not None
    file.close()


# --- two copies ------------------------------------------------------------

def test_file_in_use_is_not_offered(tmp_path):
    mine = recovery.RecoveryFile(str(tmp_path))
    mine.write({"n": 1})
    # another handle to the lock stands for another process
    assert list(recovery.orphans(str(tmp_path))) == []
    mine.close()
    orphan, = recovery.orphans(str(tmp_path))
    assert orphan.state["n"] == 1
    # ... and while one copy asks, the next one does not
    assert list(recovery.orphans(str(tmp_path))) == []
    orphan.keep()
    orphan, = recovery.orphans(str(tmp_path))
    orphan.discard()
    assert list(tmp_path.iterdir()) == []


def test_damaged_file_is_named_and_kept(main_window, monkeypatch, mocker,
                                        _isolated_user_config):
    path = pathlib.Path(_isolated_user_config) / "recovery-0.json"
    path.write_text('{"version": 1, "ser')
    warn = mocker.patch("dialogs.warn")
    monkeypatch.setattr(panel_recovery, "ask", lambda *a: pytest.fail("asked"))
    main_window.offer_recovery()
    assert str(path) in warn.call_args[0][2]
    assert path.exists()


# --- a killed program ------------------------------------------------------

PROGRAM = """
import sys
sys.path.insert(0, {repo!r})
import os
os.chdir({repo!r})
from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
import LDB_Measure, panel_device
from testy.conftest import FakeCounter
counter = FakeCounter()
LDB_Measure.Device = panel_device.Device = lambda setts: counter
app = QApplication(['x'])
app.setApplicationName('LDB_Measure')
win = LDB_Measure.LDB_Form()
win.show()
left = Qt.MouseButton.LeftButton
def press(name):
    QTest.mouseClick(getattr(win.ui, 'pushButton_' + name), left)
def say(text):
    print(text, flush=True)
"""


def program(body, folder, **kwargs):
    env = dict(os.environ, LDB_MEASURE_CONFIG_DIR=str(folder),
               QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1")
    code = PROGRAM.format(repo=str(REPO)) + textwrap.dedent(body)
    return subprocess.Popen([sys.executable, "-c", code], env=env, text=True,
                            stdout=subprocess.PIPE, **kwargs)


def kill_in_mid_series(folder):
    proc = program("""
        win.test_samples = ['dane_test/proba_a.fh']
        win.load_samples()
        win.test_samples = []
        for i, text in enumerate(('KOS-7', 'Quercus')):
            win.ui.tableWidget_attr.item(i, 0).setText(text)
        press('new_sequence')
        counter.feed(*range(100, 187))
        for _ in range(87):
            QTest.keyClick(win.ui.pushButton_read_measure, Qt.Key.Key_Space)
            if win.opened.Length() == 60:
                press('sapwood_beg')
        app.processEvents()
        say('ready')
        app.exec()
        """, folder)
    try:
        assert proc.stdout.readline().strip() == "ready"
        return proc
    except BaseException:
        proc.kill()
        raise


def test_killed_program_is_restored(main_window, monkeypatch, qtbot,
                                    fake_counter, select_rows,
                                    _isolated_user_config):
    folder, win = _isolated_user_config, main_window
    proc = kill_in_mid_series(folder)
    asked = []

    def answer(parent, summary):
        asked.append(summary)
        return panel_recovery.RESTORE

    monkeypatch.setattr(panel_recovery, "ask", answer)
    try:
        win.offer_recovery()            # that copy still runs
        assert asked == [] and win.order == []
    finally:
        proc.send_signal(getattr(signal, "SIGKILL", signal.SIGTERM))
        proc.wait(10)
        proc.stdout.close()

    win.offer_recovery()

    assert "KOS-7" in asked[0] and "R2: rings 87" in asked[0]
    assert win.opened is False
    assert win.order == ["R1", "R2"]
    original = classes.read_fh([str(REPO / "dane_test/proba_a.fh")])["proba_a"]
    first, second = win.stack["s"]["R1"], win.stack["s"]["R2"]
    assert first.measurements() == original.measurements()
    assert first.DateBegin() == original.DateBegin()
    assert first.header_order == original.header_order
    assert second.measurements() == list(range(100, 187))
    assert second.SapWood() == 28               # rings 60 to 87
    assert win.ui.tableWidget_attr.item(0, 0).text() == "KOS-7"
    assert win.ui.tableWidget_attr.item(1, 0).text() == "Quercus"
    assert win.ui.tableWidget_meas.item(0, 7).text() == "proba_a"
    assert win.saved is False
    # one file again, that of this copy
    assert [str(p) for p in files(folder)] == [win.recovery.path]

    select_rows(win.ui.tableWidget_meas, 1)
    click(qtbot, win.ui.pushButton_continue_sequence)
    fake_counter.feed(300)
    qtbot.keyClick(win.ui.pushButton_read_measure, Qt.Key.Key_Space)
    assert second.measurements()[-2:] == [186, 300]


def left_behind(win, folder, **state):
    gone = recovery.RecoveryFile(str(folder))
    gone.write(dict(win.recovery_state(), **state))
    gone.close()
    return gone


SERIES = [{"fields": {"KeyCode": "R1", "DateBegin": 1,
                      "measurements": [100, 110]},
           "header_order": [], "user_fields": [], "file_begin": None,
           "Refs": "", "LabNotes": ""}]


def test_restored_on_a_slow_disk(main_window, monkeypatch, qtbot,
                                 _isolated_user_config):
    """The old file goes as soon as the new one is there, not before."""
    folder, good = _isolated_user_config, recovery._replace
    old = left_behind(main_window, folder, series=SERIES)
    go = threading.Event()
    monkeypatch.setattr(recovery, "_replace",
                        lambda *args: (go.wait(5), good(*args)))
    monkeypatch.setattr(panel_recovery, "ask",
                        lambda *a: panel_recovery.RESTORE)
    main_window.offer_recovery()
    assert main_window.order == ["R1"]
    assert os.path.exists(old.path)
    assert list(recovery.orphans(str(folder))) == []    # nobody else gets it
    go.set()
    main_window.saved = True            # as after Save
    main_window.close()
    assert files(folder) == []


def test_file_that_cannot_be_removed_is_not_offered(measuring, monkeypatch,
                                                    qtbot, tmp_path,
                                                    _isolated_user_config):
    real = os.remove

    def refuse(path, *args, **kwargs):
        if str(path).endswith(".json"):
            raise PermissionError(13, "in use")
        real(path, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(recovery.os, "remove", refuse)
        click(qtbot, measuring.ui.pushButton_end_measures)
        measuring.saved = True
        measuring.close()
    assert len(files(_isolated_user_config)) == 1
    assert list(recovery.orphans(str(_isolated_user_config))) == []
    assert files(_isolated_user_config) == []


def test_unusable_sapwood_field_is_reported(main_window, monkeypatch, mocker,
                                            _isolated_user_config):
    left_behind(main_window, _isolated_user_config, series=SERIES,
                measuring="R1", sapwood="155")
    warn = mocker.patch("dialogs.warn")
    monkeypatch.setattr(panel_recovery, "ask",
                        lambda *a: panel_recovery.RESTORE)
    main_window.offer_recovery()
    assert '"155"' in warn.call_args[0][2]
    assert main_window.stack["s"]["R1"].measurements() == [100, 110]


@pytest.mark.parametrize("sure, left", [("Yes", 0), ("No", 1)])
def test_discard_asks_once_more(main_window, monkeypatch, no_modals, tmp_path,
                                sure, left, _isolated_user_config):
    gone = recovery.RecoveryFile(str(_isolated_user_config))
    gone.write(main_window.recovery_state())
    gone.close()
    no_modals.question_answer = getattr(QMessageBox.StandardButton, sure)
    monkeypatch.setattr(panel_recovery, "ask",
                        lambda *a: panel_recovery.DISCARD)
    main_window.offer_recovery()
    assert len(files(_isolated_user_config)) == left


def test_the_question_itself(_isolated_user_config):
    """The real dialog in a program of its own: Escape decides nothing, the
    first button restores."""
    body = """
        import panel_recovery
        def key(which):
            box = app.activeModalWidget()
            say(' / '.join(b.text() for b in box.buttons()))
            QTest.keyClick(box, which)
        for which in (Qt.Key.Key_Escape, Qt.Key.Key_Return):
            QTimer.singleShot(200, lambda: key(which))
            say(panel_recovery.ask(win, 'text'))
        """
    out, _ = program(body, _isolated_user_config).communicate(timeout=60)
    lines = out.splitlines()
    assert lines[1::2] == [panel_recovery.LATER, panel_recovery.RESTORE]
    for word in ("Restore", "Discard", "Decide later"):
        assert word in lines[0]


def test_file_that_does_not_fit_is_kept(main_window, monkeypatch, mocker,
                                        _isolated_user_config):
    state = main_window.recovery_state()
    state["series"] = [{"fields": {"KeyCode": "R1", "DateBegin": 1,
                                   "measurements": ["x"]},
                        "header_order": [], "user_fields": [],
                        "file_begin": None, "Refs": "", "LabNotes": ""}]
    gone = recovery.RecoveryFile(str(_isolated_user_config))
    gone.write(state)
    gone.close()
    mocker.patch("dialogs.warn")
    monkeypatch.setattr(panel_recovery, "ask",
                        lambda *a: panel_recovery.RESTORE)
    main_window.offer_recovery()
    assert main_window.order == []
    assert len(files(_isolated_user_config)) == 1
