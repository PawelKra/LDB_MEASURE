"""``PanelDevice`` - the device-panel side: ``setup_device`` gatekeeping,
sapwood marking, and the "clean the panel" helpers.
"""
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

import classes


def _measure(win, qtbot, fake_counter, *values):
    fake_counter.feed(*values)
    for _ in values:
        qtbot.mouseClick(win.ui.pushButton_read_measure, Qt.MouseButton.LeftButton)


def test_setup_device_zeros_a_present_counter(main_window, fake_counter):
    assert main_window.setup_device() is True
    assert fake_counter.zeroed == 1


def test_setup_device_refuses_when_counter_absent(main_window, fake_counter,
                                                  no_modals, mocker):
    fake_counter.status = 0
    box = mocker.patch.object(QMessageBox, "setText")

    assert main_window.setup_device() is False
    assert 'no device found' in box.call_args[0][0].lower()


def test_new_sequence_blocked_when_counter_absent(main_window, qtbot,
                                                  fake_counter, no_modals):
    fake_counter.status = 0

    qtbot.mouseClick(main_window.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)

    assert main_window.opened is False
    assert main_window.order == []


def test_setup_device_skipped_entirely_in_testrun(main_window, fake_counter):
    main_window.testrun = True
    fake_counter.status = 0                 # would normally block

    assert main_window.setup_device() is True
    assert fake_counter.zeroed == 0         # not touched


def test_set_sapwood_marks_ring_and_end_stores_a_ring_count(
        main_window, qtbot, fake_counter):
    qtbot.mouseClick(main_window.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)

    _measure(main_window, qtbot, fake_counter, 10, 11, 12, 13, 14, 15)
    qtbot.mouseClick(main_window.ui.pushButton_sapwood_beg,
                     Qt.MouseButton.LeftButton)          # ring 6 = first sapwood
    # the field shows the last heartwood ring, counted from the start
    assert main_window.ui.lineEdit_sapwood.text() == '5'
    assert main_window.sapwood_beg == 6

    _measure(main_window, qtbot, fake_counter, 16, 17, 18, 19)   # -> 10 rings
    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    # rings 6..10 are sapwood -> count 5
    assert main_window.stack['s']['R1'].SapWood() == 5
    assert main_window.sapwood_beg == 0                  # reset for next session


def test_end_sequence_shows_the_sapwood_index_in_the_measurements_table(
        main_window, qtbot, fake_counter):
    qtbot.mouseClick(main_window.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)
    _measure(main_window, qtbot, fake_counter, 10, 11, 12)
    qtbot.mouseClick(main_window.ui.pushButton_sapwood_beg,
                     Qt.MouseButton.LeftButton)          # ring 3 = first sapwood
    _measure(main_window, qtbot, fake_counter, 13, 14, 15, 16, 17, 18, 19)

    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    # 10 rings, rings 3..10 sapwood (count 8) -> last heartwood ring 2;
    # column 4 is SapWood in def_sample_headers; save_sample re-reads it
    assert main_window.stack['s']['R1'].SapWood() == 8
    assert main_window.ui.tableWidget_meas.item(0, 4).text() == '2'


def test_typed_sapwood_is_the_last_heartwood_ring(
        main_window, qtbot, fake_counter):
    qtbot.mouseClick(main_window.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)
    _measure(main_window, qtbot, fake_counter, 10, 11, 12, 13, 14)

    main_window.ui.lineEdit_sapwood.setText('3')         # rings 4, 5 sapwood
    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    assert main_window.stack['s']['R1'].SapWood() == 2
    assert main_window.stack['s']['R1'].sapwood_index() == 3


@pytest.mark.parametrize("typed, count", [('5', 0), ('0', 5), ('', 0)])
def test_typed_sapwood_edge_values(main_window, qtbot, fake_counter,
                                   typed, count):
    # == Length -> no sapwood; 0 -> whole series sapwood; empty -> none
    qtbot.mouseClick(main_window.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)
    _measure(main_window, qtbot, fake_counter, 10, 11, 12, 13, 14)
    main_window.ui.lineEdit_sapwood.setText(typed)
    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    assert main_window.opened is False
    assert main_window.stack['s']['R1'].SapWood() == count


@pytest.mark.parametrize("typed", ['6', 'abc', '-1'])
def test_bad_typed_sapwood_keeps_session_open_with_a_message(
        main_window, qtbot, fake_counter, mocker, typed):
    box = mocker.patch.object(QMessageBox, "setText")
    qtbot.mouseClick(main_window.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)
    _measure(main_window, qtbot, fake_counter, 10, 11, 12, 13, 14)
    main_window.ui.lineEdit_sapwood.setText(typed)

    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    assert 'Sapwood' in box.call_args[0][0]
    assert main_window.opened is not False           # user can fix the value
    assert main_window.stack['s']['R1'].SapWood() == 0


def test_end_sequence_clears_the_device_panel(main_window, qtbot, fake_counter):
    qtbot.mouseClick(main_window.ui.pushButton_new_sequence,
                     Qt.MouseButton.LeftButton)
    fake_counter.feed(120, 130)
    for _ in range(2):
        qtbot.mouseClick(main_window.ui.pushButton_read_measure,
                         Qt.MouseButton.LeftButton)
    main_window.ui.lineEdit_sapwood.setText('2')

    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    assert main_window.ui.textEdit_meas.toPlainText() == ''
    assert main_window.ui.lineEdit_sapwood.text() == ''


def _continue_130_with_10_sapwood(win, qtbot, select_rows):
    seq = classes.Sequence({'KeyCode': 'S', 'DateBegin': 1671,
                            'measurements': [100] * 130, 'SapWoodRings': 10})
    win.add_meas_to_tWMeas(seq)                       # -> R1
    select_rows(win.ui.tableWidget_meas, 0)
    qtbot.mouseClick(win.ui.pushButton_continue_sequence,
                     Qt.MouseButton.LeftButton)
    return seq


def test_continue_keeps_sapwood_anchored_to_the_series_start(
        main_window, qtbot, fake_counter, select_rows):
    seq = _continue_130_with_10_sapwood(main_window, qtbot, select_rows)
    assert main_window.ui.lineEdit_sapwood.text() == '120'   # pre-filled

    _measure(main_window, qtbot, fake_counter, 1, 2, 3, 4, 5)   # outer rings
    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    assert seq.Length() == 135
    assert seq.sapwood_index() == 120
    assert seq.SapWood() == 15
    assert main_window.ui.tableWidget_meas.item(0, 4).text() == '120'


def test_continue_delete_last_measure_keeps_the_heartwood_ring(
        main_window, qtbot, fake_counter, select_rows):
    seq = _continue_130_with_10_sapwood(main_window, qtbot, select_rows)
    qtbot.mouseClick(main_window.ui.pushButton_delete_measure,
                     Qt.MouseButton.LeftButton)
    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    assert (seq.Length(), seq.sapwood_index(), seq.SapWood()) == (129, 120, 9)


def test_continue_with_cleared_field_means_no_sapwood(
        main_window, qtbot, fake_counter, select_rows):
    seq = _continue_130_with_10_sapwood(main_window, qtbot, select_rows)
    main_window.ui.lineEdit_sapwood.setText('')
    qtbot.mouseClick(main_window.ui.pushButton_end_measures,
                     Qt.MouseButton.LeftButton)

    assert seq.SapWood() == 0
