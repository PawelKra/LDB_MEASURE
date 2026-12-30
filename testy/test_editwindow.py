"""``editWindow`` - the standalone ring-editor dialog. Not wired into the
running app, but ported to PyQt6 and to the current ``classes.Sequence`` API,
so it builds and its editing operations work.
"""
import pytest
from PyQt6.QtWidgets import QTableWidgetItem

import classes


@pytest.fixture
def editor(qtbot, no_modals):
    """An ``edycja_proby`` dialog over a 12-ring sample."""
    from editWindow import edycja_proby
    seq = classes.Sequence({'KeyCode': 'X', 'DateBegin': 100,
                            'measurements': [10, 11, 12, 13, 14, 15,
                                             16, 17, 18, 19, 20, 21]})
    dlg = edycja_proby(seq)
    qtbot.addWidget(dlg)
    return dlg


def test_module_imports():
    import editWindow
    assert hasattr(editWindow, "edycja_proby")
    assert hasattr(editWindow, "okno_podzialu")


def test_okno_podzialu_slider_bounds(qtbot):
    from editWindow import okno_podzialu

    dlg = okno_podzialu(value=50)
    qtbot.addWidget(dlg)

    assert dlg.s.minimum() == 1
    assert dlg.s.maximum() == 50


def test_okno_podzialu_split_updates_labels(qtbot):
    from editWindow import okno_podzialu

    dlg = okno_podzialu(value=50)
    qtbot.addWidget(dlg)

    dlg.s.setValue(20)                 # fires valueChanged -> uaktualnij()

    assert dlg.wart1.text() == "20"
    assert dlg.wart2.text() == "30"


def test_okno_podzialu_accept_records_both_halves(qtbot):
    from editWindow import okno_podzialu

    dlg = okno_podzialu(value=50)
    qtbot.addWidget(dlg)
    dlg.s.setValue(18)

    dlg.akceptuj()

    assert (dlg.val0, dlg.val1) == (18, 32)
    assert dlg.isHidden()


def test_mplcanvas_builds_with_axes(qtbot):
    from mplwidget import MplCanvas

    canvas = MplCanvas()
    qtbot.addWidget(canvas)

    canvas.ax.plot([0, 1, 2], [2, 0, 1])
    canvas.draw()


def test_edycja_proby_builds_over_a_modern_sequence(editor):
    assert editor.newName == 'X'
    assert editor.sample.measurements() == [10, 11, 12, 13, 14, 15,
                                            16, 17, 18, 19, 20, 21]
    # 12 rings -> a 2-row 10-column grid
    assert editor.p_dane.rowCount() == 2
    assert len(editor.qmc.ax.lines) >= 1        # the sample curve is drawn


def test_editor_header_table_shows_metadata(editor):
    labels = [editor.p_naglowek.verticalHeaderItem(i).text()
              for i in range(editor.p_naglowek.rowCount())]
    assert 'KeyCode' in labels and 'DateBegin' in labels
    kc_row = labels.index('KeyCode')
    assert editor.p_naglowek.item(kc_row, 0).text() == 'X'


def test_editor_add_ring_at_selected_cell(editor, no_modals):
    no_modals.text_value = '999'
    editor.p_dane.item(0, 0).setSelected(True)

    editor.dodaj_wartosc()

    assert editor.sample.measurements()[0] == 999
    assert editor.sample.Length() == 13


def test_editor_delete_selected_ring(editor):
    editor.selected = [0]

    editor.usun_wartosc()

    assert editor.sample.measurements()[0] == 11        # the 10 is gone
    assert editor.sample.Length() == 11


def test_editor_divide_splits_a_ring(editor, no_modals, mocker):
    class FakeSplit:
        def __init__(self, value=0, parent=None):
            self.val0, self.val1 = 4, value - 4

        def exec(self):
            return 0

    mocker.patch('editWindow.okno_podzialu', FakeSplit)
    editor.selected = [0]

    editor.podziel_wartosc()

    assert editor.sample.measurements()[:2] == [4, 6]      # 10 -> 4 + 6
    assert editor.sample.Length() == 13


def test_sapwood_row_shows_and_takes_the_last_heartwood_ring(qtbot, no_modals):
    from editWindow import edycja_proby
    seq = classes.Sequence({'KeyCode': 'X', 'DateBegin': 100,
                            'measurements': list(range(10, 22)),
                            'SapWoodRings': 4})            # 12 rings
    dlg = edycja_proby(seq)
    qtbot.addWidget(dlg)
    assert 'SapWoodRings' not in dlg.headers           # one sapwood row only
    row = dlg.headers.index('SapWood')
    dlg.updateHeaderTable()
    assert dlg.p_naglowek.item(row, 0).text() == '8'

    dlg.p_naglowek.item(row, 0).setText('10')
    dlg.odczytaj_dane(origin='org')

    assert seq.SapWood() == 2


def _ew_12_rings_4_sapwood(qtbot):
    from editWindow import edycja_proby
    seq = classes.Sequence({'KeyCode': 'X', 'DateBegin': 100,
                            'measurements': list(range(10, 22)),
                            'SapWoodRings': 4})
    dlg = edycja_proby(seq)
    qtbot.addWidget(dlg)
    return dlg


def test_deleting_a_heartwood_ring_keeps_the_sapwood_count(qtbot, no_modals):
    dlg = _ew_12_rings_4_sapwood(qtbot)
    dlg.selected = [0]
    dlg.usun_wartosc()
    assert (dlg.sample.Length(), dlg.sample.SapWood()) == (11, 4)


def test_inserting_a_ring_keeps_the_sapwood_count(qtbot, no_modals):
    dlg = _ew_12_rings_4_sapwood(qtbot)
    m = dlg.sample.measurements()
    m.insert(0, 50)
    dlg.sample.update_measurements(m)
    dlg.wpisz_pomiary()
    dlg.przerysuj_wykres()
    assert (dlg.sample.Length(), dlg.sample.SapWood()) == (13, 4)


def test_editor_join_keeps_the_first_ring(editor):
    editor.selected = [0, 1]

    editor.polacz.click()

    assert editor.sample.measurements()[:2] == [21, 12]        # 10 + 11
    assert editor.sample.Length() == 11


def test_editor_divide_can_be_cancelled(editor):
    before = list(editor.sample.measurements())
    editor.p_dane.item(0, 1).setSelected(True)

    editor.podziel.click()                 # the stubbed dialog is never OK

    assert editor.sample.measurements() == before


def test_editor_add_ignores_text(editor, no_modals):
    before = list(editor.sample.measurements())
    no_modals.text_value = 'abc'
    editor.p_dane.item(0, 0).setSelected(True)

    editor.dodaj.click()

    assert editor.sample.measurements() == before


def test_editor_survives_deleting_every_ring(editor):
    editor.p_dane.selectAll()

    editor.usun.click()

    assert editor.sample.measurements() == []


def test_editor_shows_derived_dates_and_ignores_a_bad_one(editor):
    row = editor.headers.index('DateEnd')
    assert editor.p_naglowek.item(row, 0).text() == '111'

    editor.p_naglowek.setCurrentCell(row, 0)
    editor.p_naglowek.setItem(row, 0, QTableWidgetItem('abc'))

    assert editor.sample.DateEnd() == 111
    assert editor.p_naglowek.item(row, 0).text() == '111'
