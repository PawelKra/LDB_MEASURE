"""Nothing the user measured may disappear or change without a word: closing,
saving, loading, a dead counter, undo, and the keys of a measuring session."""
import os

import minimalmodbus
import pytest
import serial
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QMessageBox

import classes

Button = QMessageBox.StandardButton


def click(button):
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)


def measure(win, *widths):
    """Start a series and read `widths` with the button."""
    click(win.ui.pushButton_new_sequence)
    more(win, *widths)
    return win.opened


def more(win, *widths):
    win.dev.feed(*widths)
    for _ in widths:
        click(win.ui.pushButton_read_measure)


def end(win):
    click(win.ui.pushButton_end_measures)


def save_to(win, folder, name='x'):
    win.ui.lineEdit_cat_samples.setText(str(folder))
    win.ui.lineEdit_cat_means.setText(str(folder))
    win.ui.tableWidget_attr.item(0, 0).setText(name)


@pytest.fixture
def messages(no_modals, monkeypatch):
    """Texts of the message boxes shown."""
    texts = []
    monkeypatch.setattr(QMessageBox, 'exec',
                        lambda self, *a: texts.append(self.text()) or Button.Ok)
    return texts


# --- closing the window ------------------------------------------------

def test_window_stays_open_while_a_series_is_measured(main_window, messages):
    measure(main_window, 100, 110)

    assert main_window.close() is False
    assert main_window.opened.measurements() == [100, 110]
    assert 'End series' in messages[-1]


@pytest.mark.parametrize('answer, closed', [
    (Button.Cancel, False), (Button.Discard, True),
    (Button.Save, False)])              # Save fails: the sample has no name
def test_closing_with_unsaved_series_asks(main_window, no_modals, answer,
                                          closed):
    measure(main_window, 100, 110)
    end(main_window)
    no_modals.question_answer = answer

    assert main_window.close() is closed
    assert 'R1' in no_modals.questions[-1]


def test_closing_a_saved_sample_does_not_ask(main_window, no_modals, tmp_path):
    measure(main_window, 100, 110)
    end(main_window)
    save_to(main_window, tmp_path)
    click(main_window.ui.pushButton_save_sample)
    no_modals.questions.clear()

    assert main_window.close() is True
    assert no_modals.questions == []


@pytest.mark.parametrize('change', [
    lambda w: QTest.keyClick(w, Qt.Key.Key_F4),
    lambda w: w.ui.tableWidget_meas.item(0, 1).setText('1500'),
    lambda w: w.ui.tableWidget_meas.item(0, 7).setText('a note'),
    lambda w: w.ui.tableWidget_attr.item(1, 0).setText('Quercus'),
], ids=['F4', 'date', 'note', 'attribute'])
def test_every_change_counts_as_unsaved(main_window, change):
    measure(main_window, 100, 110)
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)
    main_window.saved = True

    change(main_window)

    assert main_window.saved is False


# --- saving ----------------------------------------------------------------

def test_failed_save_is_reported_and_keeps_the_series(main_window, messages):
    measure(main_window, 100, 110)
    end(main_window)
    save_to(main_window, '/no/such/folder')

    click(main_window.ui.pushButton_save_sample)

    assert 'could not be written' in messages[-1]
    assert main_window.saved is False
    assert main_window.stack['s']['R1'].measurements() == [100, 110]


def test_ring_too_wide_for_avr_leaves_the_old_files(main_window, messages,
                                                    tmp_path):
    (tmp_path / 'x_R1.avr').write_bytes(b'old')
    measure(main_window, 100)
    end(main_window)
    measure(main_window, 13000)             # over 127.99 mm does not fit
    end(main_window)
    save_to(main_window, tmp_path)
    main_window.ui.comboBox_format.setCurrentText('*.avr')

    click(main_window.ui.pushButton_save_sample)

    assert main_window.saved is False
    assert (tmp_path / 'x_R1.avr').read_bytes() == b'old'
    assert os.listdir(tmp_path) == ['x_R1.avr']         # no leftovers


def test_text_in_bark_is_saved(main_window, tmp_path):
    measure(main_window, 100, 110)
    end(main_window)
    save_to(main_window, tmp_path)
    main_window.ui.tableWidget_meas.item(0, 5).setText('wk')

    click(main_window.ui.pushButton_save_sample)

    assert 'Bark=wk' in (tmp_path / 'x_R.fh').read_text().splitlines()


def test_sample_without_means_leaves_the_means_file(main_window, no_modals,
                                                    tmp_path):
    means = tmp_path / 'x.fh'
    classes.write_fh(means, {1: classes.Sequence(
        {'KeyCode': 'x', 'measurements': [1, 2, 3]})})
    before = means.read_bytes()
    measure(main_window, 100, 110)
    end(main_window)
    save_to(main_window, tmp_path)

    click(main_window.ui.pushButton_save_sample)

    assert (tmp_path / 'x_R.fh').exists()
    assert means.read_bytes() == before
    assert no_modals.questions == []        # x.fh is not replaced: no question


def test_empty_name_is_refused(main_window, messages, tmp_path):
    measure(main_window, 100)
    end(main_window)
    save_to(main_window, tmp_path, name='')

    click(main_window.ui.pushButton_save_sample)

    assert 'no name' in messages[-1]
    assert os.listdir(tmp_path) == []


# --- loading ---------------------------------------------------------------

def _avr(path, *widths, name='T1'):
    path.parent.mkdir(exist_ok=True)
    classes.write_r(path, classes.Sequence(
        {'KeyCode': name, 'measurements': list(widths)}))
    return str(path)


def test_file_named_like_a_series_on_the_list(main_window, no_modals,
                                              tmp_path):
    measure(main_window, 100, 110)
    end(main_window)
    no_modals.open_files = [_avr(tmp_path / 'R1.avr', 55, 56, 57)]

    click(main_window.ui.pushButton_load_sample)

    assert main_window.order == ['R1', 'R2']
    assert main_window.stack['s']['R1'].measurements() == [100, 110]
    assert main_window.stack['s']['R2'].measurements() == [55, 56, 57]


def test_two_files_with_one_name_are_both_loaded(main_window, no_modals,
                                                 tmp_path):
    fh = []
    for folder, width in (('a', 97), ('b', 98)):
        (tmp_path / folder).mkdir()
        fh.append(str(tmp_path / folder / 'T1.fh'))
        classes.write_fh(fh[-1], {1: classes.Sequence(
            {'KeyCode': 'T1', 'measurements': [width] * 3})})
    no_modals.open_files = [_avr(tmp_path / 'a' / 'T1.avr', 55),
                            _avr(tmp_path / 'b' / 'T1.avr', 56)] + fh

    click(main_window.ui.pushButton_load_sample)

    assert [main_window.stack['s'][n].measurements()[0]
            for n in main_window.order] == [55, 56, 97, 98]


def test_damaged_file_does_not_stop_the_others(main_window, no_modals,
                                               messages, tmp_path):
    bad = tmp_path / 'bad.fh'
    bad.write_text('HEADER:\nKeyCode\nDATA:Tree\n 12 x\n')
    no_modals.open_files = [str(bad), 'dane_test/deska1_3.fh']

    click(main_window.ui.pushButton_load_sample)

    assert main_window.order == ['R1']
    assert 'bad.fh' in messages[-1]


def test_cancelled_open_changes_nothing(main_window, no_modals):
    no_modals.open_files = []
    click(main_window.ui.pushButton_load_sample)
    assert main_window.saved is True


def test_fh_with_only_dateend_keeps_its_date(tmp_path):
    block = ('HEADER:\nKeyCode=%s\nDateEnd=1900\nDATA:Tree\n'
             '    10    11    12     0     0     0     0     0     0     0\n')
    path = tmp_path / 'two.fh'
    path.write_text(block % 'a' + block % 'b')

    seqs = classes.read_fh([str(path)])

    assert [s.years() for s in seqs.values()] == [[1898, 1899, 1900]] * 2


# --- a counter that fails ------------------------------------------------

def test_missed_answer_keeps_the_session_and_can_be_repeated(
        main_window, messages, fake_counter):
    seq = measure(main_window, 100)
    fake_counter.error = minimalmodbus.NoResponseError('no answer')

    click(main_window.ui.pushButton_read_measure)

    assert 'not recorded' in messages[-1]
    assert main_window.session_state() == 'lost'
    assert main_window.opened is seq and seq.measurements() == [100]

    discarded = fake_counter.discarded
    more(main_window, 77)
    assert fake_counter.discarded == discarded + 1  # a late answer is dropped
    assert seq.measurements() == [100, 77]
    assert main_window.session_state() == 'measuring'


def test_pulled_cable_stops_reading_until_the_position_is_set(
        main_window, messages, fake_counter, monkeypatch):
    seq = measure(main_window, 100, 110)
    fake_counter.error = serial.SerialException('gone')
    click(main_window.ui.pushButton_read_measure)
    # plugged in again, the counter starts from zero: its next answer is not
    # a ring width
    reads = fake_counter.reads
    more(main_window, 4321)
    assert fake_counter.reads == reads
    assert seq.measurements() == [100, 110]
    assert 'confirm the position' in messages[-1]

    end(main_window)
    import panel_device
    fresh = type(fake_counter)([120])
    monkeypatch.setattr(panel_device, 'Device', lambda setts: fresh)
    main_window.ui.tableWidget_meas.selectRow(0)
    click(main_window.ui.pushButton_continue_sequence)
    click(main_window.ui.pushButton_read_measure)

    assert fresh.zeroed == 1
    assert seq.measurements() == [100, 110, 120]


def test_counter_dead_at_the_start_is_reported(main_window, messages,
                                               fake_counter, monkeypatch):
    def dead():
        raise serial.SerialException('gone')
    monkeypatch.setattr(fake_counter, 'set_zeros', dead)

    click(main_window.ui.pushButton_new_sequence)

    assert main_window.opened is False and main_window.order == []
    assert main_window.session_state() == 'no_counter'
    assert 'No device found' in messages[-1]


def test_uncaught_error_does_not_end_the_program(main_window, messages):
    import crash_guard
    try:
        raise RuntimeError('boom')
    except RuntimeError as err:
        crash_guard.handle(RuntimeError, err, err.__traceback__)
    assert 'still running' in messages[-1]


# --- keys of a running session --------------------------------------------

@pytest.mark.parametrize('name', ['tableWidget_meas', 'tableWidget_attr',
                                  'lineEdit_sapwood', 'textEdit_meas'])
def test_space_reads_a_ring_wherever_the_focus_is(main_window, qtbot,
                                                  fake_counter, name):
    seq = measure(main_window, 100)
    widget = getattr(main_window.ui, name)
    if name.startswith('table'):
        widget.setCurrentCell(0, 1 if name == 'tableWidget_meas' else 0)
    fake_counter.feed(77)
    if name == 'textEdit_meas':             # a click must not take the focus
        click(widget.viewport())
    else:
        widget.setFocus()

    QTest.keyClick(main_window.focusWidget(), Qt.Key.Key_Space)

    assert seq.measurements() == [100, 77]
    assert main_window.ui.lineEdit_sapwood.text() == ''


def test_arrow_does_not_leave_the_read_button(main_window, fake_counter):
    seq = measure(main_window, 100, 110)
    offset = main_window.offset
    button = main_window.ui.pushButton_read_measure

    QTest.keyClick(button, Qt.Key.Key_Down)
    fake_counter.feed(120)
    QTest.keyClick(main_window.focusWidget(), Qt.Key.Key_Space)

    assert seq.measurements() == [100, 110, 120]
    assert main_window.offset == offset - 1


def test_space_after_the_end_does_not_start_a_series(main_window):
    measure(main_window, 100)
    end(main_window)

    QTest.keyClick(main_window.focusWidget() or main_window,
                   Qt.Key.Key_Space)

    assert main_window.order == ['R1'] and main_window.opened is False


@pytest.mark.parametrize('answer, left', [(Button.No, [100, 110]),
                                          (Button.Yes, [])])
def test_erase_all_asks_first(main_window, no_modals, answer, left):
    seq = measure(main_window, 100, 110)
    no_modals.question_answer = answer

    click(main_window.ui.pushButton_clean)

    assert seq.measurements() == left
    assert main_window.opened is seq


def test_delete_series_asks_first(main_window, no_modals):
    measure(main_window, 100, 110)
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)
    no_modals.question_answer = Button.No

    click(main_window.ui.pushButton_delete_sequence)

    assert main_window.order == ['R1']


# --- ring edits, undo and sapwood ----------------------------------------

def _delete_ring(win, mpl_event, year):
    win.mouseClick(mpl_event(button=3, xdata=float(year)))
    next(a for a in win.menu.actions() if a.text() == 'Delete ring').trigger()


def test_undo_does_not_take_back_rings_measured_since(main_window, mpl_event):
    seq = measure(main_window, 10, 20, 30, 40)
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)
    _delete_ring(main_window, mpl_event, 2)
    click(main_window.ui.pushButton_continue_sequence)
    more(main_window, 7, 8)

    main_window.undo_edit()

    assert seq.measurements() == [10, 30, 40, 7, 8]


def test_undo_does_not_touch_a_new_series_with_the_same_name(main_window,
                                                             mpl_event):
    measure(main_window, 10, 20, 30, 40)
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)
    _delete_ring(main_window, mpl_event, 2)
    click(main_window.ui.pushButton_delete_sequence)
    seq = measure(main_window, 7, 8, 9)
    end(main_window)
    assert seq.KeyCode() == 'R1'

    main_window.undo_edit()

    assert seq.measurements() == [7, 8, 9]


def test_undo_keeps_a_date_set_after_the_edit(main_window, mpl_event):
    seq = measure(main_window, 10, 20, 30, 40)
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)
    _delete_ring(main_window, mpl_event, 2)
    main_window.ui.tableWidget_meas.item(0, 1).setText('1500')

    main_window.undo_edit()

    assert seq.measurements() == [10, 20, 30, 40]
    assert seq.DateBegin() == 1500


@pytest.mark.parametrize('year, count', [(9, 3), (7, 3), (6, 4), (1, 4)])
def test_deleting_a_ring_keeps_the_heartwood_border(main_window, mpl_event,
                                                    year, count):
    """Rings 1-6 heartwood, 7-10 sapwood; width = ring number."""
    seq = measure(main_window, *range(1, 11))
    main_window.ui.lineEdit_sapwood.setText('6')
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)

    _delete_ring(main_window, mpl_event, year)

    assert seq.SapWood() == count
    assert min(seq.measurements()[-count:]) == (8 if year == 7 else 7)

    main_window.undo_edit()
    assert (seq.Length(), seq.SapWood()) == (10, 4)
    main_window.redo_edit()
    assert (seq.Length(), seq.SapWood()) == (9, count)


@pytest.mark.parametrize('year, count', [(9, 5), (7, 4), (2, 4)])
def test_inserting_a_ring_keeps_the_heartwood_border(year, count):
    seq = classes.Sequence({'KeyCode': 'X', 'SapWoodRings': 4,
                            'measurements': list(range(1, 11))})
    seq.add_year_measurement(year, 99)
    assert seq.SapWood() == count


def test_ring_edit_without_sapwood_adds_no_sapwood_key():
    seq = classes.Sequence({'KeyCode': 'X', 'measurements': [1, 2, 3]})
    seq.delete_year_measurement(3)
    seq.add_year_measurement(1, 5)
    assert 'SapWoodRings' not in seq.sample


def test_editing_the_measured_series_updates_the_panel(main_window,
                                                       mpl_event):
    seq = measure(main_window, 100, 110, 120, 130)
    main_window.ui.lineEdit_sapwood.setText('3')        # ring 4 is sapwood
    main_window.ui.tableWidget_meas.selectRow(0)

    _delete_ring(main_window, mpl_event, 1)

    assert main_window.ui.textEdit_meas.toPlainText().split()[1::2] == [
        '1.10', '1.20', '1.30']
    assert main_window.ui.label_ring.text() == 'Ring 3'
    end(main_window)
    assert seq.SapWood() == 1


def test_sapwood_typed_in_the_table_survives_the_end(main_window):
    seq = measure(main_window, *range(1, 10))
    main_window.ui.tableWidget_meas.item(0, 4).setText('6')
    more(main_window, 50)
    end(main_window)
    assert (seq.sapwood_index(), seq.SapWood()) == (6, 4)


def test_right_click_beside_the_chart_offers_no_ring(main_window, mpl_event):
    seq = measure(main_window, 100, 110)
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)
    event = mpl_event(button=3)
    event.xdata = None

    main_window.mouseClick(event)

    assert not any(a.isEnabled() for a in main_window.menu.actions()
                   if not a.isSeparator())
    main_window.delete_slot(event)
    main_window.change_slot(event)
    assert seq.measurements() == [100, 110]


def test_year_bc_can_be_typed(main_window):
    seq = measure(main_window, 100, 110)
    end(main_window)
    main_window.ui.tableWidget_meas.item(0, 1).setText('-50')
    assert seq.years() == [-50, -49]


def test_mean_with_a_gap_warns(main_window, messages):
    for begin in ('1', '10'):
        measure(main_window, 100, 110)
        end(main_window)
        row = len(main_window.order) - 1
        main_window.ui.tableWidget_meas.item(row, 1).setText(begin)
    main_window.ui.tableWidget_meas.selectAll()

    click(main_window.ui.pushButton_mean_selected)

    assert 'M1' in messages[-1] and '7' in messages[-1]


# --- settings --------------------------------------------------------------

def _change_settings(monkeypatch, change):
    import LDB_Measure

    def run(self):
        change(self.ui)
        click(self.ui.pushButton_ok)
    monkeypatch.setattr(LDB_Measure.SettWindow, 'exec', run)


def test_settings_keep_the_series_and_attributes(main_window, messages,
                                                 monkeypatch, no_modals):
    seq = measure(main_window, 100, 110)
    end(main_window)
    main_window.ui.tableWidget_attr.item(1, 0).setText('Quercus')
    main_window.ui.lineEdit_cat_samples.setText('/my/folder')
    _change_settings(monkeypatch, lambda ui: ui.comboBox_lang.setCurrentIndex(
        ui.comboBox_lang.findData('pl')))

    click(main_window.ui.pushButton_settings)

    assert main_window.setts.lang == 'pl'
    assert main_window.stack['s']['R1'] is seq
    assert main_window.ui.tableWidget_attr.item(1, 0).text() == 'Quercus'
    assert main_window.ui.lineEdit_cat_samples.text() == '/my/folder'
    assert no_modals.questions == []


def test_new_port_is_opened_at_once(main_window, monkeypatch, fake_counter):
    import panel_device
    opened = []
    fresh = type(fake_counter)()
    monkeypatch.setattr(panel_device, 'Device',
                        lambda setts: opened.append(setts.port) or fresh)
    _change_settings(monkeypatch, lambda ui: ui.lineEdit_com.setText('COM9'))

    click(main_window.ui.pushButton_settings)

    assert opened == ['COM9'] and main_window.dev is fresh


@pytest.mark.parametrize('typed', ['8,5', '0', '', '-800'])
def test_bad_impulses_keep_the_settings_open(qtbot, messages, typed):
    from config import ReadConfig
    from sett_window import SettWindow
    conf = ReadConfig('')
    dlg = SettWindow(conf)
    qtbot.addWidget(dlg)
    dlg.show()
    dlg.ui.lineEdit_imp.setText(typed)

    click(dlg.ui.pushButton_ok)

    assert dlg.isVisible() and dlg.overwritten is False
    assert conf.impulses == 1


def test_counter_not_chosen_stays_not_chosen(qtbot, no_modals):
    from config import ReadConfig
    from sett_window import SettWindow
    conf = ReadConfig('')
    dlg = SettWindow(conf)
    qtbot.addWidget(dlg)
    assert dlg.ui.comboBox_device.currentText() == ''
    dlg.write_changes(trun=True)
    assert conf.dev == 'Absent'


# --- what the user sees -----------------------------------------------------

def test_state_and_last_ring_are_shown(main_window, fake_counter):
    ui = main_window.ui
    assert ui.label_state.text() == 'Not measuring'
    assert ui.pushButton_new_sequence.isEnabled()
    assert not ui.pushButton_read_measure.isEnabled()

    measure(main_window, 135)
    assert ui.label_state.text() == 'MEASURING R1'
    assert (ui.label_width.text(), ui.label_ring.text(),
            ui.label_year.text()) == ('1.35', 'Ring 1', 'Year 1')
    assert ui.pushButton_read_measure.isEnabled()
    assert not ui.pushButton_new_sequence.isEnabled()

    end(main_window)
    assert ui.label_state.text() == 'Not measuring'


def test_generated_ui_modules_are_current():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'build_ui', os.path.join('scripts', 'build_ui.py'))
    build_ui = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_ui)
    assert build_ui.main(['--check']) == 0


def test_every_icon_of_the_theme_exists(qapp):
    import theme
    for name in {*theme.GLYPHS.values(), *theme._CHART_GLYPHS.values()}:
        assert not theme.icon(name).isNull()
    assert '@' not in theme.style_sheet()


# --- borders between sessions, series and files -----------------------------

def test_failed_erase_does_not_turn_the_counter_total_into_a_ring(
        main_window, messages, no_modals, mocker):
    """set_zeros() forgets the last position before it asks the counter to
    reset, so when that fails the next answer is the whole distance."""
    import devices
    from config import ReadConfig
    inst = mocker.MagicMock()
    mocker.patch.object(devices.mm, 'Instrument', return_value=inst)
    conf = ReadConfig('')
    conf.dev, conf.impulses = 'wo', 800
    main_window.dev = devices.Device(conf)
    inst.read_register.return_value = 0
    click(main_window.ui.pushButton_new_sequence)
    inst.read_register.side_effect = [800, 0]
    click(main_window.ui.pushButton_read_measure)
    seq = main_window.opened
    inst.write_bit.side_effect = minimalmodbus.NoResponseError('no answer')

    click(main_window.ui.pushButton_clean)
    inst.read_register.side_effect = [14464, 1]             # 80000 impulses
    click(main_window.ui.pushButton_read_measure)

    assert seq.measurements() == [100]
    assert main_window.session_state() == 'lost'


def test_missed_answer_before_the_end_reopens_the_port(
        main_window, messages, fake_counter, monkeypatch):
    """A late answer waiting in the old port would shift every reading of
    the next series by one."""
    import panel_device
    fresh = type(fake_counter)([120])
    monkeypatch.setattr(panel_device, 'Device', lambda setts: fresh)
    measure(main_window, 100)
    fake_counter.error = ValueError('empty answer')
    click(main_window.ui.pushButton_read_measure)
    end(main_window)

    click(main_window.ui.pushButton_new_sequence)

    assert main_window.dev is fresh


def test_undo_after_continue_keeps_the_sapwood(main_window, mpl_event):
    seq = measure(main_window, *range(1, 101))
    main_window.ui.lineEdit_sapwood.setText('90')
    end(main_window)
    main_window.ui.tableWidget_meas.selectRow(0)
    _delete_ring(main_window, mpl_event, 5)
    click(main_window.ui.pushButton_continue_sequence)

    main_window.undo_edit()
    end(main_window)

    assert min(seq.measurements()[-seq.SapWood():]) == 91


def test_undo_after_the_end_keeps_the_sapwood(main_window, mpl_event):
    seq = measure(main_window, *range(1, 11))
    main_window.ui.lineEdit_sapwood.setText('6')
    main_window.ui.tableWidget_meas.selectRow(0)
    _delete_ring(main_window, mpl_event, 9)
    end(main_window)

    main_window.undo_edit()

    assert min(seq.measurements()[-seq.SapWood():]) == 7


def test_date_end_of_a_series_without_rings_is_never_year_zero(main_window):
    seq = measure(main_window)
    main_window.ui.tableWidget_meas.item(0, 2).setText('-1')
    more(main_window, 100, 110)
    assert seq.years() == [-1, 1]


def test_folders_cannot_take_the_space_key_while_measuring(main_window):
    ui = main_window.ui
    widgets = (ui.lineEdit_cat_means, ui.lineEdit_cat_samples,
               ui.pushButton_choose_dir)
    measure(main_window, 100)
    assert not any(w.isEnabled() for w in widgets)
    end(main_window)
    assert all(w.isEnabled() for w in widgets)


def test_fh_series_take_only_their_own_dates(tmp_path):
    rings = '    10    11    12     0     0     0     0     0     0     0\n'
    path = tmp_path / 'mixed.fh'
    path.write_text(''.join(
        'HEADER:\nKeyCode=%s\n%s\nDATA:Tree\n%s' % (name, date, rings)
        for name, date in (('a', 'DateBegin=1800'), ('b', 'DateEnd=1900'),
                           ('b', 'DateEnd=1950'), ('c', 'DateBegin=1700'),
                           ('d', 'DateBegin=1600'))))

    seqs = classes.read_fh([str(path)])

    assert {k: s.DateBegin() for k, s in seqs.items()} == {
        'a': 1800, 'b': 1898, 'b(1)': 1948, 'c': 1700, 'd': 1600}
