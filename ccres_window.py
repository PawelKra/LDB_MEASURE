import datetime

from matplotlib.transforms import Affine2D, ScaledTranslation
from PyQt6.QtCore import Qt, QCoreApplication
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QAbstractItemView, QDialog, QFileDialog, \
    QHBoxLayout, QSizePolicy, QTableWidgetItem

import classes
import dialogs
import plotstyle
import theme
from ccopt_window import Options
from era_axis import crosses_era, squeeze_year_zero
from ui_LDB_Ccresults import Ui_Dialog

translate = QCoreApplication.translate

# names of the Options dialog's grouping choices, by index. The saved report
# stays in English whatever the UI language, so it does not read them back
# from the (translated) combo box.
GROUPING_NAMES = ('All Samples & Reference', 'Sample & All Reference',
                  'Sample & Reference')


# columns of the table of positions
USE, SAMPLE, REF, BEGIN, END, CDI, GLK, GSL, TBP, TH, T, CC, OVL = range(13)
MIN_RINGS = 30                      # shorter series are not compared


def _points_from_corner(ax):
    """Points right of and above the upper left corner of the axes."""
    return Affine2D().scale(1 / 72) + ax.figure.dpi_scale_trans \
        + ScaledTranslation(0, 1, ax.transAxes)


class Results(QDialog):
    def __init__(self, stack, parent=None):
        super().__init__(parent)
        self.ui = Ui_Dialog()
        self.ui.setupUi(self)
        self.stack = stack  # DataBase object
        self.selected = {}  # dict with names of selected smp on stacks
        self.changed = False  # flag set to true if any seq is modified

        self.out_dict = {}  # dict with formated and sorted calculations
        self.groups = {}  # the same results raw, as classes.corellate rows
        self.rows = []  # the raw result of every row of the table
        self.skipped = []  # names of series too short to be compared
        self.year_cursor = None
        self.result = []  # lines of the text report

        # crosscorellation options
        self.sst = ''  # name of stack with samples
        self.rst = ''  # name of stack with refs
        self.grp = 0  # grouping of results, default (all samps & ref)
        self.crl = 15  # corellation per set (sample&ref)

        # setup start time
        self.dt0 = datetime.datetime.now()

        # signals
        self.ui.pushButton_ok.clicked.connect(self.make_permanent)
        self.ui.pushButton_cancel.clicked.connect(self.cancel)
        self.ui.pushButton_save.clicked.connect(self.save_txt)
        self.ui.tableWidget_results.itemSelectionChanged.connect(self.redraw)
        self.ui.tableWidget_results.cellDoubleClicked.connect(
                                                self.user_doubleclick)
        self.ui.tableWidget_results.itemChanged.connect(self.mark_changed)

        twr = self.ui.tableWidget_results
        twr.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        twr.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        twr.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        twr.verticalHeader().hide()
        # the chart's own tools stand above it, beside the hint, which leaves
        # the height to the curves
        tools = QHBoxLayout()
        self.ui.verticalLayout.removeWidget(self.ui.label_hint)
        tools.addWidget(self.ui.label_hint, 1)
        tools.addWidget(self.ui.widget.ntb)
        self.ui.widget.ntb.setSizePolicy(QSizePolicy.Policy.Maximum,
                                         QSizePolicy.Policy.Preferred)
        self.ui.verticalLayout.addLayout(tools)
        # it stands on the page here, not on the white card of the chart
        self.ui.widget.ntb.setStyleSheet('QToolBar { background: transparent; }')
        # the chart is below the table: years need the width. It also takes
        # the larger share of the height, now and when the window grows
        self.ui.splitter.setStretchFactor(0, 2)
        self.ui.splitter.setStretchFactor(1, 3)
        self.ui.splitter.setSizes([280, 420])
        theme.prepare(self)
        theme.muted(self.ui.label_summary)
        theme.muted(self.ui.label_hint)
        self.update_marks()

    def set_selected(self, selected={}):
        '''option for passing names of selected samples from stacks
        selected={'s': ['s1', 's2', ...], }
        '''
        self.selected = selected

    def choose_cc_job(self, allcc=False):
        '''Shows dialog to user for selecting crossdate options
        all - option for correlating all samples from one stack (onlyone stack
            should be defined in stack (True/False)
        '''

        # update selected dict to be compatible with stack keys
        for key in self.stack.base.keys():
            if key not in self.selected:
                self.selected[key] = [x for x in self.stack.base[key].keys()]

        # setup dialog, will be needed later
        self.frm = Options()
        self.frm.ui.comboBox_samps.clear()
        self.frm.ui.comboBox_samps.addItems(
            sorted(list([x for x in self.stack.base.keys()])))
        self.frm.ui.comboBox_refs.clear()
        self.frm.ui.comboBox_refs.addItems(
            sorted(list([x for x in self.stack.base.keys()])))

        # if there is only one stack in db
        if allcc and len(self.stack.base.keys()) == 1:
            self.rst = self.sst = [x for x in self.stack.base.keys()][0]
            self.grp = 0
            return

        else:
            # self.frm.show()
            self.frm.exec()

            self.sst = self.frm.ui.comboBox_samps.currentText()
            self.rst = self.frm.ui.comboBox_refs.currentText()
            self.crl = int(self.frm.ui.label_2.text())
            self.grp = self.frm.ui.comboBox_opt.currentIndex()

    def position(self, row):
        '''(first, last) year the sample of a raw result row would get.'''
        ref = self.stack.base[self.rst][row[-1]]
        begin = classes.shift_year(ref.DateBegin(), row[7])
        length = self.stack.base[self.sst][row[-2]].Length()
        return begin, classes.year_span(begin, length)[-1]

    def marked(self):
        '''Rows ticked by the user.'''
        twr = self.ui.tableWidget_results
        return [i for i in range(twr.rowCount()) if twr.item(i, USE)
                .checkState() == Qt.CheckState.Checked]

    def make_permanent(self):
        '''User confirm that selected options should be updated to base data
        '''
        # all years first: a sample may be the reference of another one
        dates = [(self.rows[i][-2], self.position(self.rows[i])[0])
                 for i in self.marked()]
        for sname, begin in dates:
            self.stack.get(self.sst, sname).setDateBegin(begin)
            self.changed = True
        self.cancel()

    def cancel(self):
        self.hide()

    def save_txt(self, p2f=''):
        '''saves txt in file pointed by user'''
        testrun = False
        if p2f in [False, '']:
            p2f = QFileDialog.getSaveFileName(
                self, translate('Results', 'Save Report as:'), '')[0]
        else:
            testrun = True

        if p2f in '':
            return

        try:
            with open(p2f, 'w') as fl:
                fl.write('\n'.join(self.result))
        except (OSError, ValueError) as err:
            dialogs.warn(
                self, translate('Results', 'Save report'),
                translate('Results', 'The report could not be saved:\n%s')
                % err)
            return

        if not testrun:
            dialogs.message(self, translate('Results', 'Save report'),
                            translate('Results', 'Report saved!'))

    def user_doubleclick(self, row, col):
        '''tick the row, or take the tick away'''
        item = self.ui.tableWidget_results.item(row, USE)
        if col == USE:
            return                      # the box itself has just been clicked
        checked = item.checkState() == Qt.CheckState.Checked
        item.setCheckState(Qt.CheckState.Unchecked if checked
                           else Qt.CheckState.Checked)

    def mark_changed(self, item):
        '''A box was ticked or cleared. A sample can have one date only, so a
        new tick clears the other one of the same sample. It also clears rows
        in which this sample is the reference, or its reference is moved:
        their years count from the present date of the reference.'''
        if item.column() != USE:
            return
        twr = self.ui.tableWidget_results
        if item.checkState() == Qt.CheckState.Checked:
            sample, ref = self.rows[item.row()][-2:]
            twr.blockSignals(True)
            for i in self.marked():
                if i != item.row() and (self.rows[i][-2] in (sample, ref)
                                        or self.rows[i][-1] == sample):
                    twr.item(i, USE).setCheckState(Qt.CheckState.Unchecked)
            twr.blockSignals(False)
        self.update_marks()

    def update_marks(self):
        '''Tint the ticked rows and count them on the button.'''
        twr = self.ui.tableWidget_results
        marked = self.marked()
        twr.blockSignals(True)
        for i in range(twr.rowCount()):
            for col in range(twr.columnCount()):
                twr.item(i, col).setBackground(QColor(
                    theme.GOOD_TINT if i in marked else theme.SURFACE))
        twr.blockSignals(False)
        ok = self.ui.pushButton_ok
        ok.setEnabled(bool(marked))
        ok.setText(translate('Results', 'Set dates (%d)') % len(marked)
                   if marked else translate('Results', 'Set dates'))

    def crossdate(self):
        '''Crossdate samples with refs provided by user, creating result list.

        res_dict = {'s1': {'s2': [corr_result], 's3': []},
                    's2': {'s1': [], ...}, ...   }
        '''
        # create list of samples and references from selected items
        refs = [val for val in self.stack.seq_from_stack(
            self.rst, self.selected[self.rst]).values()
            if val.Length() >= MIN_RINGS
        ]
        smps = [val for val in self.stack.seq_from_stack(
            self.sst, self.selected[self.sst]).values()
            if val.Length() >= MIN_RINGS
        ]

        kept = {seq.KeyCode() for seq in refs + smps}
        self.skipped = sorted({
            name for stack in {self.rst, self.sst}
            for name in self.selected[stack] if name not in kept})
        self.refs = refs
        self.smps = smps
        self.res_dict = classes.crossdate_pairs(refs, smps, self.crl)

    def load_result(self):
        '''Loads formated results to tableWidget for user convinience'''
        self.out_dict, self.groups = {}, {}
        if self.grp == 0:
            self.group_by_ref()
        elif self.grp == 1:
            self.group_by_samp()
        else:
            self.group_by_none()

        result = []
        for key in sorted(self.out_dict.keys()):
            result += ['']
            result += [''.join(row) for row in self.out_dict[key]]

        result += [] + [''+10*'-'+'[ End Report ]'+10*'-']

        dd = datetime.datetime.now() - self.dt0
        result_head = [
            10*'-'+'[ CrossDate Report ]'+10*'-',
            'Date/Time: '+self.dt0.isoformat()[:-7],
            'Job time: '+str(dd.seconds)+' seconds',
            'Minimu Left|Right ovl = 25',
            'Grouping: '+GROUPING_NAMES[self.grp],
        ]

        result = result_head + result
        self.result = result

        self.fill_table()

    def fill_table(self):
        '''The positions of all groups, in the order of the report.'''
        twr = self.ui.tableWidget_results
        self.rows = [row for key in sorted(self.groups)
                     for row in self.groups[key]]
        twr.blockSignals(True)
        twr.clear()
        heads = [
            translate('Results', 'Use'), translate('Results', 'Sample'),
            translate('Results', 'Reference'), translate('Results', 'Begin'),
            translate('Results', 'End'), 'CDI', 'GLK %', 'GSL', 'TBP', 'TH',
            'T', 'CC', translate('Results', 'Overlap')]
        right = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        left = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        texts = (USE, SAMPLE, REF, GSL)
        twr.setColumnCount(len(heads))
        twr.setHorizontalHeaderLabels(heads)
        for col in range(len(heads)):
            twr.horizontalHeaderItem(col).setTextAlignment(
                left if col in texts else right)
        twr.setRowCount(len(self.rows))
        for i, row in enumerate(self.rows):
            begin, end = self.position(row)
            # a GLK of 0.00001 stands for "no agreement"
            values = ['', row[-2], row[-1], begin, end, row[6],
                      int(round(row[4])), row[5], row[1], row[2], row[3],
                      '%.2f' % row[0], row[8]]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(left if col in texts else right)
                if col == USE:
                    item.setFlags(Qt.ItemFlag.ItemIsSelectable
                                  | Qt.ItemFlag.ItemIsEnabled
                                  | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Unchecked)
                twr.setItem(i, col, item)
        twr.blockSignals(False)
        twr.resizeColumnsToContents()
        for col in range(BEGIN, len(heads)):
            twr.setColumnWidth(col, twr.columnWidth(col) + 8)

        compared = len({name for row in self.rows for name in row[-2:]})
        text = (translate('Results', 'Series compared: %d. Positions: %d.')
                % (compared, len(self.rows)) if self.rows else
                translate('Results', 'Nothing to compare: it takes two series '
                                     'of at least %d rings.') % MIN_RINGS)
        if self.skipped:
            text += '  ' + translate(
                'Results', 'Left out, shorter than %d rings: %s.') % (
                    MIN_RINGS, ', '.join(self.skipped))
        self.ui.label_summary.setText(text)
        self.ui.label_summary.setWordWrap(True)
        self.ui.pushButton_save.setEnabled(bool(self.rows))
        self.update_marks()
        if self.rows:
            twr.selectRow(0)
        else:
            self.ui.widget.canvas.ax.set_axis_off()

    def extract_flat(self, di):
        """Extracts from dic correlation tables"""

        corrlist = []
        for y in di.values():
            corrlist += y
        return corrlist

    def group_by_ref(self):
        for ref in self.refs:
            rname = ref.KeyCode()
            tlist = sorted(self.extract_flat(self.res_dict.get(rname, {})),
                           key=lambda x: x[6],
                           reverse=True)[:self.crl]
            if tlist:
                self.groups[rname] = tlist
                self.out_dict[rname] = self.format_lines(tlist)

    def group_by_samp(self):
        for smpl in self.smps:
            sname = smpl.KeyCode()
            tlist = sorted(self.extract_flat(self.res_dict.get(sname, {})),
                           key=lambda x: x[6],
                           reverse=True)[:self.crl]
            if tlist:
                self.groups[sname] = tlist
                self.out_dict[sname] = self.format_lines(tlist)

    def group_by_none(self):
        for smpl in self.smps:
            sname = smpl.KeyCode()
            for ref, val in self.res_dict.get(sname, {}).items():
                if not val:
                    continue
                if sname not in self.out_dict:
                    self.out_dict[sname] = []
                    self.groups[sname] = []
                self.groups[sname] += val
                self.out_dict[sname] += self.format_lines(val)

    def format_lines(self, tlist):
        lout = []
        cc = classes.format_text_spaces
        ltmp = max([len(x[-2]) for x in tlist]) + 1
        len_smp_name = ltmp if ltmp > 7 else 7
        ltmp = max([len(x[-1]) for x in tlist]) + 1
        len_ref_name = ltmp if ltmp > 6 else 6
        lout = [[''], [cc('Sample', len_smp_name),
                       cc('Ref.', len_ref_name),
                       cc('Ovl'),
                       cc('Glk'),
                       cc('GSL'),
                       cc('CC'),
                       cc('T'),
                       cc('TH'),
                       cc('TBP'),
                       cc('CDI'),
                       cc('DateB'),
                       cc('DateE'),
                       ]]

        for row in tlist:
            lout += [[
                cc(row[-2], len_smp_name),  # smpl
                cc(row[-1], len_ref_name),  # ref
                cc(str(row[8])),  # OVL
                cc(str(row[4])),  # GLK
                cc(str(row[5])),  # GSL
                cc(str(row[0])),  # cc
                cc(str(row[3])),  # t
                cc(str(row[2])),  # tH
                cc(str(row[1])),  # tBP
                cc(str(row[6])),  # CDI
                cc(str(self.position(row)[0])),
                cc(str(self.position(row)[1])),
            ]]
        return lout

    def redraw(self):
        '''redraws chart with data selected by user.
        Triggered after user chose one of rows in tw_results,
        draw sample and ref in position from correlation
        '''
        rows = self.ui.tableWidget_results.selectionModel().selectedRows()
        if not rows:
            return
        row = self.rows[rows[0].row()]
        sname, rname = row[-2], row[-1]
        smpl = self.stack.get(self.sst, sname)
        ref = self.stack.get(self.rst, rname)

        # get Sequence objects
        if smpl is None or ref is None:
            return
        dbeg, dend = self.position(row)

        canvas = self.ui.widget.canvas
        ax = canvas.ax
        if self.year_cursor is not None:
            self.year_cursor.close()
        ax.clear()
        min_year = min([dbeg, ref.DateBegin()]) - 2  # min year on chart
        # max year on chart
        max_year = max([dend, ref.DateEnd()]) + 2
        if crosses_era(min_year, max_year):
            squeeze_year_zero(ax)
        plotstyle.style_axes(ax, ygrid=True)

        curves = (
            (ref, ref.years(), plotstyle.REFERENCE, 1.2),
            (smpl, classes.year_span(dbeg, smpl.Length()),
             plotstyle.SAMPLE, 2))           # sample at the trial date
        for seq, years, colour, lwd in curves:
            ax.plot(years, seq.measurements(), linewidth=lwd, color=colour,
                    label=(translate('Results', '%s (reference)')
                           if seq is ref else '%s') % seq.KeyCode())
        ax.set_xlim(min_year, max_year)
        ax.set_ylim(0, 1.08 * max(ref.measurements() + smpl.measurements()))
        plotstyle.style_year_axis(ax, translate('Results', 'Year'))
        ax.set_ylabel(translate('Results', 'Ring width (1/100 mm)'))
        ax.annotate(translate('Results', '%s on %s, %d to %d')
                    % (sname, rname, dbeg, dend), (0, 1), xytext=(-38, 26),
                    xycoords='axes fraction', textcoords='offset points',
                    fontsize=11, fontweight='bold')
        # in points from the corner of the axes, under the title: a share of
        # the width would run out of a wide chart
        ax.legend(loc='lower left', bbox_to_anchor=(-42, 0), ncols=2,
                  bbox_transform=_points_from_corner(ax), borderaxespad=0.2)

        def width(seq, years, year):
            # the sample is read at its trial date, not at the stored one
            if not years or not years[0] <= year <= years[-1]:
                return '\N{EN DASH}'
            return '%.2f' % (seq.measurements()[years.index(year)] / 100)

        def readout(year):
            return translate('Results', '%d: %s and %s mm') % (
                year, width(smpl, curves[1][1], year),
                width(ref, curves[0][1], year))

        self.year_cursor = plotstyle.YearCursor(canvas, [ax], readout)
        canvas.MARGINS = (58, 20, 64, 46)
        canvas.fit_margins()
        canvas.draw()
