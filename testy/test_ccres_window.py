"""The crossdating result window (``ccres_window.Results``) and its little
options dialog (``ccopt_window.Options``).

Complements ``test_cc_window.py`` - here: the grouping modes, the chart
redraw on row click, the colour toggle, applying a pick, and cancelling.
"""
import os

import pytest
from PyQt6.QtCore import Qt

import classes
from ccopt_window import Options
from ccres_window import Results

FILES = ['dane_test/proba_a.fh', 'dane_test/proba_b.fh', 'dane_test/deska1_3.fh']


@pytest.fixture
def crossdated(qtbot, no_modals):
    """A ``Results`` window with the three fixture samples already crossdated."""
    st = classes.DataBase(['s'])
    f1 = classes.read_fh(FILES)
    f1['proba_a'].setDateBegin(1688)
    st.add_seq('s', f1)

    win = Results(st)
    qtbot.addWidget(win)
    win.choose_cc_job(allcc=True)
    win.crossdate()
    return win


# --- Options dialog ------------------------------------------------

def test_options_ok_clears_cancel_flag(qtbot, no_modals):
    opt = Options()
    qtbot.addWidget(opt)
    assert opt.cancel is True

    opt.ok()

    assert opt.cancel is False


def test_options_cancel_keeps_cancel_flag(qtbot, no_modals):
    opt = Options()
    qtbot.addWidget(opt)

    opt.cancelm()

    assert opt.cancel is True


# --- grouping modes ---------------------------------------------

def test_group_by_reference_is_the_default(crossdated):
    crossdated.grp = 0
    crossdated.load_result()
    assert 'proba_a' in crossdated.out_dict            # keyed by reference


def test_group_by_sample(crossdated):
    crossdated.grp = 1
    crossdated.load_result()
    # every key is a sample name, every value a formatted block
    assert crossdated.out_dict
    assert all(isinstance(v, list) and v for v in crossdated.out_dict.values())


def test_group_by_none(crossdated):
    crossdated.grp = 2
    crossdated.load_result()
    assert crossdated.out_dict


def test_load_result_fills_the_table(crossdated):
    crossdated.load_result()
    tw = crossdated.ui.tableWidget_results
    # three series, each a reference once, 15 positions each
    assert tw.rowCount() == len(crossdated.rows) == 45
    assert crossdated.result[0].startswith('----------')


# --- chart redraw on selection --------------------------------

def test_redraw_plots_reference_and_sample(crossdated):
    crossdated.load_result()
    crossdated.ui.tableWidget_results.selectRow(8)

    # reference, sample and the line under the pointer
    assert len(crossdated.ui.widget.canvas.ax.lines) == 3


def test_redraw_without_selection_is_a_noop(crossdated):
    crossdated.load_result()
    crossdated.ui.tableWidget_results.clearSelection()
    crossdated.ui.widget.canvas.ax.clear()
    crossdated.redraw()                       # nothing selected -> IndexError guard
    assert len(crossdated.ui.widget.canvas.ax.lines) == 0


# --- colour toggle on double click --------------------------

def test_double_click_toggles_row_highlight(crossdated):
    crossdated.load_result()
    tw = crossdated.ui.tableWidget_results
    ok = crossdated.ui.pushButton_ok
    assert not ok.isEnabled()                      # nothing to set yet

    tw.cellDoubleClicked.emit(8, 1)
    assert tw.item(8, 0).checkState() == Qt.CheckState.Checked
    assert ok.isEnabled() and '1' in ok.text()

    tw.cellDoubleClicked.emit(8, 1)
    assert tw.item(8, 0).checkState() == Qt.CheckState.Unchecked
    assert not ok.isEnabled()


def test_a_sample_can_have_only_one_new_date(crossdated):
    crossdated.load_result()
    tw = crossdated.ui.tableWidget_results
    assert tw.item(0, 1).text() == tw.item(1, 1).text() == 'proba_a'

    tw.item(0, 0).setCheckState(Qt.CheckState.Checked)
    tw.item(1, 0).setCheckState(Qt.CheckState.Checked)

    assert crossdated.marked() == [1]


# --- applying a pick / cancelling --------------------------

def test_make_permanent_writes_back_the_new_datebegin(crossdated):
    crossdated.load_result()
    tw = crossdated.ui.tableWidget_results

    tw.cellDoubleClicked.emit(8, 1)
    sname, begin, end = (tw.item(8, col).text() for col in (1, 3, 4))
    before = crossdated.stack.get('s', sname).DateBegin()

    crossdated.ui.pushButton_ok.click()

    seq = crossdated.stack.get('s', sname)
    assert seq.DateBegin() != before
    # the sample gets exactly the years the table and the report show
    assert (str(seq.DateBegin()), str(seq.DateEnd())) == (begin, end)
    assert crossdated.changed is True


def test_cancel_hides_the_window(crossdated):
    crossdated.show()
    crossdated.cancel()
    assert crossdated.isHidden()


def test_save_txt_writes_report(crossdated, tmp_path):
    crossdated.load_result()
    out = tmp_path / 'report.txt'

    crossdated.save_txt(p2f=str(out))

    assert out.exists() and out.read_text().strip()


def test_save_txt_with_empty_path_does_nothing(crossdated):
    crossdated.load_result()
    crossdated.save_txt(p2f='')          # must not raise


def test_report_and_table_show_the_same_years(crossdated):
    crossdated.load_result()
    line = next(ln for ln in crossdated.result if ln.startswith('proba_a'))
    tw = crossdated.ui.tableWidget_results
    # 114 rings from 167 end in 280
    assert line.split()[-2:] == ['167', '280']
    assert [tw.item(0, 3).text(), tw.item(0, 4).text()] == ['167', '280']


@pytest.mark.parametrize('ref_begin, cut, want', [
    (-60, 70, (11, 50)),            # the reference starts BC, the sample AD
    (20, 70, (90, 129)),            # no era border in between
])
def test_position_skips_the_year_zero(qtbot, no_modals, ref_begin, cut, want):
    ref = classes.read_fh(['dane_test/proba_a.fh'])['proba_a']
    ref.setDateBegin(ref_begin)
    smp = classes.Sequence({'KeyCode': 'cut',
                            'measurements': ref.measurements()[cut:cut+40]})
    st = classes.DataBase(['s'])
    st.add_seq('s', {1: ref, 2: smp})
    win = Results(st)
    qtbot.addWidget(win)
    win.choose_cc_job(allcc=True)
    win.crl = 500                   # every position, not only the best
    win.crossdate()
    win.load_result()

    row = next(r for r in win.rows if r[-2] == 'cut' and r[7] == cut)

    assert win.position(row) == want


def test_position_before_year_one_skips_the_year_zero(qtbot, no_modals):
    seq = classes.read_fh(['dane_test/proba_a.fh'])['proba_a']
    ref = classes.Sequence({'KeyCode': 'late', 'DateBegin': 5,
                            'measurements': seq.measurements()[20:80]})
    st = classes.DataBase(['s'])
    st.add_seq('s', {1: seq, 2: ref})
    win = Results(st)
    qtbot.addWidget(win)
    win.choose_cc_job(allcc=True)
    win.crl = 500
    win.crossdate()
    win.load_result()
    row = next(r for r in win.rows if r[-2] == 'proba_a' and r[7] == -20)

    begin, end = win.position(row)
    seq.setDateBegin(begin)

    assert seq.years()[20] == 5 and end == seq.DateEnd()


def test_nothing_to_compare_is_explained(qtbot, no_modals):
    long = classes.Sequence({'KeyCode': 'long', 'measurements': [100, 120]*20})
    short = classes.Sequence({'KeyCode': 'short', 'measurements': [5, 6]})
    st = classes.DataBase(['s'])
    st.add_seq('s', {1: long, 2: short})
    win = Results(st)
    qtbot.addWidget(win)
    win.choose_cc_job(allcc=True)
    win.crossdate()
    win.load_result()

    text = win.ui.label_summary.text()
    assert 'Nothing to compare' in text and 'short' in text
    assert not win.ui.pushButton_ok.isEnabled()


def test_a_series_is_not_moved_and_used_as_reference_at_once(crossdated):
    """Every position counts from the present date of the reference; if that
    moved too, the two series would not stand as the row says."""
    crossdated.load_result()
    tw = crossdated.ui.tableWidget_results
    pair = [next(i for i, r in enumerate(crossdated.rows)
                 if (r[-2], r[-1]) == names)
            for names in (('proba_a', 'proba_b'), ('proba_b', 'proba_a'))]

    for i in pair:
        tw.item(i, 0).setCheckState(Qt.CheckState.Checked)

    assert crossdated.marked() == [pair[1]]


# --- layout --------------------------------------------------------

@pytest.mark.parametrize('size', [(1000, 650), (1700, 950)])
def test_the_chart_is_below_the_table_and_nothing_is_cut(crossdated, qtbot, size):
    win = crossdated
    win.load_result()
    win.resize(*size)
    win.show()
    qtbot.waitExposed(win)
    win.ui.tableWidget_results.selectRow(0)
    canvas = win.ui.widget.canvas
    canvas.draw()

    assert win.ui.splitter.orientation() == Qt.Orientation.Vertical
    assert win.ui.widget.width() > 0.9 * win.width()
    table, chart = win.ui.splitter.sizes()
    assert chart > table
    legend = canvas.ax.get_legend().get_window_extent()
    assert legend.x0 >= 0 and legend.y1 <= canvas.fig.bbox.y1
