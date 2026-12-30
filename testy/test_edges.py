"""Pith, waney edge, bark and unmeasured rings, and the other header fields of
a .fh file: nothing gets lost, nothing is written twice, widths and dates stay
as they are."""
import pathlib
import subprocess
import sys

import pytest
from PyQt6.QtCore import Qt

import classes
import edges

SISTER = pathlib.Path(__file__).resolve().parents[2] / "ldb_analysis"

TSAP = """HEADER:
DataFormat=HalfChrono
SapWoodRings=2
Pith=-
Bark=-
MissingRingsBefore=7
WaldKante=WKE
Species=QUSP
Client=A = B
Length=4
DateBegin=1700
DateEnd=1703
KeyCode=X1
Unit=1/100 mm
DATA:Tree
   100   110   120   130     0     0     0     0     0     0
"""


def fields(path, block=0):
    """[(name, value), ...] of one header, in the order of the file."""
    text = path.read_text().split("HEADER:\n")[block + 1]
    return [tuple(line.split("=", 1)) for line in text.split("DATA:")[0]
            .splitlines()]


@pytest.fixture
def tsap(tmp_path):
    path = tmp_path / "in.fh"
    path.write_text(TSAP)
    return path


@pytest.fixture
def window(main_window, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    main_window.ui.tableWidget_attr.item(0, 0).setText("KOS")
    for line in (main_window.ui.lineEdit_cat_samples,
                 main_window.ui.lineEdit_cat_means):
        line.setText(str(out))
    main_window.out = out
    return main_window


def load(win, *paths):
    win.test_samples = [str(p) for p in paths]
    win.load_samples()
    win.test_samples = []


def click(qtbot, button):
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def save(win, qtbot, kind="*.fh"):
    win.ui.comboBox_format.setCurrentText(kind)
    click(qtbot, win.ui.pushButton_save_sample)


# --- the values ------------------------------------------------------------

def seq(**sample):
    return classes.Sequence(dict(
        {"KeyCode": "A", "DateBegin": 5, "measurements": [10, 20, 30]},
        **sample))


@pytest.mark.parametrize("key, name, raw, state", [
    ("Pith", "pith", "-", edges.NO), ("Pith", "pith", "P", edges.YES),
    ("Pith", "pith", "", None), ("Bark", "bark", "-", edges.NO),
    ("Bark", "bark", "wk", edges.YES), ("WaldKante", "waney", "---", edges.NO),
    ("WaldKante", "waney", "WKE", edges.YES),
    ("WaldKante", "waney", "WKF", edges.YES),
    ("WaldKante", "waney", "WKL", edges.YES),
    ("WaldKante", "waney", "WK", edges.YES),
    ("WaldKante", "waney", "WK?", edges.UNSURE),
    ("WaldKante", "waney", "+10", None),
    ("WaldKante", "waney", "A", None)])
def test_states_read_from_files(key, name, raw, state):
    assert edges.read(seq(**{key: raw}))[name] == state


def test_choosing_the_same_state_keeps_the_code_of_the_file():
    s = seq(WaldKante="WKE")
    assert not edges.store(s, "waney", edges.YES)
    assert s.sample["WaldKante"] == "WKE"
    edges.store(s, "waney", edges.NO)
    edges.store(s, "waney", edges.YES)
    assert s.sample["WaldKante"] == "WKE"
    s = seq()
    edges.store(s, "waney", edges.YES)
    assert s.sample["WaldKante"] == "WKX"


@pytest.mark.parametrize("pith, inner, to_pith, before, own", [
    (edges.YES, 3, None, 3, None),      # counted to the pith
    (edges.NO, 3, None, None, 3),       # three seen, distance not known
    (edges.NO, None, 10, 10, None),     # estimated
    (edges.NO, 3, 10, 13, 3),           # both: the total is the distance
    (None, None, 0, 0, None)])
def test_rings_before_the_first_one(pith, inner, to_pith, before, own):
    s = seq()
    for name, value in (("inner", inner), ("to_pith", to_pith),
                        ("pith", pith)):
        edges.store(s, name, value)
    assert s.sample.get("MissingRingsBefore") == before
    assert s.sample.get("UnmeasuredRingsBefore") == own
    values = edges.read(s)
    assert (values["pith"], values["inner"], values["to_pith"]) == (
        pith, inner, to_pith)


def test_edges_change_neither_widths_nor_dates():
    s = seq(SapWoodRings=1)
    before = (list(s.measurements()), s.DateBegin(), s.DateEnd(), s.Length(),
              s.SapWood())
    for name, value in (("pith", edges.YES), ("inner", 4), ("outer", 9),
                        ("pith", edges.NO), ("to_pith", 12),
                        ("to_pith_error", 3), ("waney", edges.UNSURE),
                        ("bark", edges.YES)):
        assert edges.store(s, name, value)
        assert before == (list(s.measurements()), s.DateBegin(), s.DateEnd(),
                          s.Length(), s.SapWood())


def test_numbers_come_back_with_the_pith():
    s = seq(MissingRingsBefore="10", DeltaMissingRingsBefore="3")
    before = dict(s.sample)
    edges.store(s, "pith", edges.YES)
    assert "MissingRingsBefore" not in s.sample     # it was an estimate
    edges.store(s, "pith", None)
    assert s.sample == before


def test_error_survives_a_retyped_estimate():
    s = seq(MissingRingsBefore="10", DeltaMissingRingsBefore="3")
    edges.store(s, "to_pith", None)
    assert "DeltaMissingRingsBefore" not in s.sample
    edges.store(s, "to_pith", 12)
    assert edges.read(s)["to_pith_error"] == 3


def test_estimate_in_words_is_not_deleted():
    s = seq(MissingRingsBefore="ca. 10", DeltaMissingRingsBefore="3")
    edges.store(s, "inner", 2)
    assert s.sample["MissingRingsBefore"] == "ca. 10"
    assert s.sample["DeltaMissingRingsBefore"] == "3"


# --- the form --------------------------------------------------------------

def test_recorded_after_the_end_and_edited_later(window, qtbot, fake_counter):
    win, ui = window, window.ui
    assert ui.stackedWidget_device.currentWidget() is ui.page_measure
    click(qtbot, ui.pushButton_new_sequence)
    fake_counter.feed(100, 110)
    for _ in range(2):
        qtbot.keyClick(ui.pushButton_read_measure, Qt.Key.Key_Space)
    assert ui.stackedWidget_device.currentWidget() is ui.page_measure
    click(qtbot, ui.pushButton_end_measures)
    assert ui.stackedWidget_device.currentWidget() is ui.page_edges
    assert "R1" in ui.label_edges.text()

    qtbot.keyClicks(ui.lineEdit_outer, "12")
    qtbot.keyClicks(ui.lineEdit_to_pith, "8")
    qtbot.keyClicks(ui.lineEdit_to_pith_error, "2")
    qtbot.keyClick(ui.comboBox_waney, Qt.Key.Key_End)       # uncertain
    qtbot.keyClick(ui.comboBox_bark, Qt.Key.Key_Down)       # present
    sample = win.stack["s"]["R1"].sample
    assert (sample["MissingRingsAfter"], sample["MissingRingsBefore"],
            sample["DeltaMissingRingsBefore"], sample["WaldKante"],
            sample["Bark"]) == (12, 8, 2, "WK?", "B")
    assert ui.tableWidget_meas.item(0, 5).text() == "B"
    assert win.saved is False

    # nobody has to look at it: the next series starts as always
    click(qtbot, ui.pushButton_new_sequence)
    assert ui.stackedWidget_device.currentWidget() is ui.page_measure
    fake_counter.feed(50)
    qtbot.keyClick(ui.pushButton_read_measure, Qt.Key.Key_Space)
    click(qtbot, ui.pushButton_end_measures)

    ui.tableWidget_meas.selectRow(0)
    assert ui.lineEdit_outer.text() == "12"
    qtbot.keyClick(ui.lineEdit_outer, Qt.Key.Key_Backspace)
    assert win.stack["s"]["R1"].sample["MissingRingsAfter"] == 1
    ui.lineEdit_outer.clear()
    qtbot.keyClicks(ui.lineEdit_outer, " x-3")
    assert win.stack["s"]["R1"].sample["MissingRingsAfter"] == 3
    assert "MissingRingsAfter" not in win.stack["s"]["R2"].sample


def test_round_trip_through_the_sister_program(window, qtbot, fake_counter):
    if not (SISTER / "ldb" / "io.py").exists():
        pytest.skip("ldb_analysis is not beside this repository")
    win, ui = window, window.ui
    click(qtbot, ui.pushButton_new_sequence)
    fake_counter.feed(100, 110, 120)
    for _ in range(3):
        qtbot.keyClick(ui.pushButton_read_measure, Qt.Key.Key_Space)
    click(qtbot, ui.pushButton_end_measures)
    ui.tableWidget_meas.item(0, 1).setText("-2")
    for name, value in (("pith", edges.NO), ("inner", 3), ("to_pith", 10),
                        ("waney", edges.YES), ("outer", 4)):
        win.store_edge(name, value)
    save(win, qtbot)

    code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
            "from ldb.io import read_fh, write_fh\n"
            "write_fh(sys.argv[3], read_fh([sys.argv[2]]))\n")
    again = win.out / "again.fh"
    subprocess.run([sys.executable, "-B", "-c", code, str(SISTER),
                    str(win.out / "KOS_R.fh"), str(again)], check=True)
    back = classes.read_fh([str(again)])["KOS_R1"]
    assert back.measurements() == [100, 110, 120]
    assert (back.DateBegin(), back.DateEnd()) == (-2, 1)
    assert edges.read(back) == {
        "pith": edges.NO, "waney": edges.YES, "bark": None, "inner": 3,
        "to_pith": 10, "to_pith_error": None, "outer": 4}


# --- the other header fields -----------------------------------------------

def test_header_survives_load_and_save(window, qtbot, tsap):
    load(window, tsap)
    window.ui.tableWidget_attr.item(1, 0).setText("QURO")
    save(window, qtbot)
    out = fields(window.out / "KOS_R.fh")
    names = [name for name, _ in out]
    assert len({n.lower() for n in names}) == len(names)
    original = [name for name, _ in fields(tsap)]
    assert [n for n in names if n in original] == original
    values = dict(out)
    assert values["Client"] == "A = B"
    assert values["Unit"] == "1/100 mm"
    assert values["WaldKante"] == "WKE"
    assert values["MissingRingsBefore"] == "7"
    assert values["SapWoodRings"] == "2"
    assert values["Pith"] == values["Bark"] == "-"
    assert values["DataFormat"] == "Tree"       # what the data block is
    assert values["Species"] == "QURO"          # the attribute of the sample
    assert (values["DateBegin"], values["DateEnd"], values["Length"]) == (
        "1700", "1703", "4")
    assert values["LabNotes"] == "X1"
    back = classes.read_fh([str(window.out / "KOS_R.fh")])["KOS_R1"]
    assert back.measurements() == [100, 110, 120, 130]


def test_fields_stay_with_their_own_series(window, qtbot, tsap):
    other = tsap.with_name("other.fh")
    other.write_text(TSAP.replace("X1", "X2").replace("QUSP", "PISY")
                     .replace("Client=A = B\n", ""))
    load(window, tsap, other)
    save(window, qtbot)
    first = dict(fields(window.out / "KOS_R.fh", 0))
    second = dict(fields(window.out / "KOS_R.fh", 1))
    assert (first["Species"], second["Species"]) == ("QUSP", "PISY")
    assert "Client" in first and "Client" not in second


@pytest.mark.parametrize("line", ["species=QUSP", "SPECIES=QUSP",
                                  "Species=QUSP\nSpecies=QUSP"])
def test_no_field_twice_whatever_its_spelling(window, qtbot, tsap, line):
    tsap.write_text(TSAP.replace("Species=QUSP", line))
    load(window, tsap)
    window.ui.tableWidget_attr.item(1, 0).setText("QURO")
    save(window, qtbot)
    found = [v for k, v in fields(window.out / "KOS_R.fh")
             if k.lower() == "species"]
    assert found == ["QURO"]


def test_attribute_for_an_edge_does_not_hide_the_series(window, qtbot, tsap):
    """Some laboratories have Pith or WaldKante among their attributes."""
    window.setts.headers += ["Pith", "WaldKante"]
    window.reset_tW_attr(keep={"KeyCode": "KOS", "Pith": "P",
                               "WaldKante": "WKF"})
    load(window, tsap)
    save(window, qtbot)
    values = dict(fields(window.out / "KOS_R.fh"))
    assert values["Pith"] == "P"                # the file only had a dash
    assert values["WaldKante"] == "WKE"


def test_absent_chosen_by_the_user_beats_the_attribute(window, qtbot, tsap):
    window.setts.headers += ["Bark"]
    window.reset_tW_attr(keep={"KeyCode": "KOS", "Bark": "B"})
    tsap.write_text(TSAP.replace("Bark=-", "Bark=B"))
    load(window, tsap)
    window.ui.tableWidget_meas.selectRow(0)
    window.store_edge("bark", edges.NO)
    save(window, qtbot)
    assert dict(fields(window.out / "KOS_R.fh"))["Bark"] == "-"


def test_dated_is_left_out_once_the_date_changes(window, qtbot, tsap):
    tsap.write_text(TSAP.replace("Unit=", "Dated=Undated\nUnit="))
    load(window, tsap)
    save(window, qtbot)
    assert dict(fields(window.out / "KOS_R.fh"))["Dated"] == "Undated"
    window.ui.tableWidget_meas.item(0, 1).setText("1650")
    save(window, qtbot)
    assert "Dated" not in dict(fields(window.out / "KOS_R.fh"))


def test_own_notes_are_kept_behind_the_name(window, qtbot, tsap):
    tsap.write_text(TSAP.replace("Unit=", "LabNotes=crack at 40\nUnit="))
    load(window, tsap)
    assert window.ui.tableWidget_meas.item(0, 7).text() == "X1 | crack at 40"
    save(window, qtbot)
    assert dict(fields(window.out / "KOS_R.fh"))["LabNotes"] == (
        "X1 | crack at 40")


def test_wheel_over_the_form_changes_nothing(window, tsap, qapp):
    from PyQt6.QtCore import QPoint, QPointF
    from PyQt6.QtGui import QWheelEvent
    load(window, tsap)
    window.ui.tableWidget_meas.selectRow(0)
    combo = window.ui.comboBox_waney
    for step in (-120, 120):
        qapp.sendEvent(combo, QWheelEvent(
            QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, step),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False))
    assert window.stack["s"]["R1"].sample["WaldKante"] == "WKE"


def test_page_goes_with_the_deleted_series(window, qtbot, tsap):
    load(window, tsap)
    window.ui.tableWidget_meas.selectRow(0)
    assert (window.ui.stackedWidget_device.currentWidget()
            is window.ui.page_edges)
    click(qtbot, window.ui.pushButton_delete_sequence)
    assert (window.ui.stackedWidget_device.currentWidget()
            is window.ui.page_measure)


# --- the Bark column -------------------------------------------------------

def test_old_file_with_a_number_from_the_bark_column(window, qtbot, tsap):
    tsap.write_text(TSAP.replace("Bark=-\n", "").replace(
        "Unit=", "pith_growth=12\nUnit="))
    load(window, tsap)
    cell = window.ui.tableWidget_meas.item
    assert cell(0, 5).text() == "12"
    save(window, qtbot)                         # untouched: as it was
    values = dict(fields(window.out / "KOS_R.fh"))
    assert values["pith_growth"] == "12" and "Bark" not in values

    cell(0, 5).setText("14")                    # typed anew: Bark
    save(window, qtbot)
    values = dict(fields(window.out / "KOS_R.fh"))
    assert values["Bark"] == "14" and "pith_growth" not in values


def test_bark_text_of_a_file_is_shown(window, tsap):
    tsap.write_text(TSAP.replace("Bark=-", "Bark=wk"))
    load(window, tsap)
    assert window.ui.tableWidget_meas.item(0, 5).text() == "wk"
    window.ui.tableWidget_meas.item(0, 5).setText("")
    assert "Bark" not in window.stack["s"]["R1"].sample


# --- formats that cannot carry them ----------------------------------------

def test_other_formats_say_so_once(window, qtbot, tsap, monkeypatch):
    import dialogs
    texts = []
    monkeypatch.setattr(dialogs, "message",
                        lambda parent, title, text, *a: texts.append(text))
    load(window, tsap)
    save(window, qtbot, "*.fh")
    save(window, qtbot, "*.txt")
    save(window, qtbot, "*.avr")
    assert ["cannot hold" in t for t in texts] == [False, True, False]
    assert ".txt" in texts[1] and "R1" in texts[1]


def test_dashes_of_tsap_are_no_reason_for_a_warning():
    s = seq(Pith="-", Bark="-", WaldKante="---")
    s.header_order = ["Pith", "Bark", "WaldKante"]
    assert not edges.recorded(s)
    edges.store(s, "outer", 0)
    assert edges.recorded(s)


def test_unknown_waney_code_survives_a_change_and_back():
    s = seq(WaldKante="+10")
    edges.store(s, "waney", edges.YES)
    assert s.sample["WaldKante"] == "WKX"
    edges.store(s, "waney", None)
    assert s.sample["WaldKante"] == "+10"
