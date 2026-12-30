import logging

from PyQt6.QtWidgets import QTableWidgetItem
from PyQt6.QtCore import Qt, QCoreApplication
from user_decorators import UserDecorators
from ccres_window import Results
import classes
import dialogs
import theme

logger = logging.getLogger(__name__)

translate = QCoreApplication.translate


class PanelMeasurements:
    @UserDecorators.should_be_closed
    @UserDecorators.select_measure_button
    def new_sequence(self):
        '''Open connection to device, set counter to null and prepare all
        structures to store measures from user, set state opened as True
        '''
        if not self.setup_device():
            return

        seq = classes.Sequence()
        self.add_meas_to_tWMeas(seq)

        self.opened = seq  # set current seq to update mesures later
        self.saved = False
        self.start_session()

    @UserDecorators.should_be_closed
    @UserDecorators.select_measure_button
    def continue_sequence(self):
        '''setup currently selected sequence to continue measures
        '''
        selected, rows = self.selected_twmeas_rows()
        if selected != 1:
            dialogs.message(
                self, translate('PanelMeasurements', 'Continue a series'),
                translate('PanelMeasurements',
                          'Select one sample in the Measurements table first.'))
            return

        # get object with selected sequence
        name = self.ui.tableWidget_meas.item(rows[0], 0).text()
        seq = self.stack.get('s', name)
        if seq is None:
            dialogs.warn(
                self, translate('PanelMeasurements', 'Continue a series'),
                translate('PanelMeasurements',
                          'Sequence "%s" is not in the database.') % name)
            return

        # check if we have attached any device on port
        if not self.setup_device():
            return

        self.opened = seq  # set current seq to update measures later
        self.update_textedit_meas()
        # pre-fill the last heartwood ring so end_sequence re-anchors the
        # sapwood to the series start (rings added now are sapwood)
        self.ui.lineEdit_sapwood.setText(seq.sapwood_index_text())
        self.saved = False
        self.start_session()

    @UserDecorators.should_be_closed
    def delete_sequences(self):
        '''deletes selected sequences from tableWidget_meas, and from database
        it cant be undone
        '''
        selected, rows = self.selected_twmeas_rows()
        if not rows:
            return
        if not dialogs.confirm(
                self, translate('PanelMeasurements', 'Delete series'),
                translate('PanelMeasurements',
                          'Delete %s from this sample? This cannot be undone. '
                          'Files already saved stay on the disk.')
                % ', '.join(self.order[i] for i in rows)):
            return
        rows.reverse()  # reverse rows to delete from backward

        self.ui.tableWidget_meas.blockSignals(True)
        for i in rows:
            name = self.ui.tableWidget_meas.item(i, 0).text()
            if self.stack.del_seq('s', [name]):
                self.ui.tableWidget_meas.removeRow(i)
                self.order.remove(name)
                self.forget_edits(name)
                self.forget_compared(name)
        self.ui.tableWidget_meas.blockSignals(False)
        # another series may get the name of a deleted one
        self.select_edges()
        self.mark_unsaved()
        self.redraw_chart()

    @UserDecorators.should_be_closed
    def correlate_sequences(self):
        '''correlate selected sequences from tableWidget_meas, shows new
        windows with stats, where user can see infos
        '''

        try:
            corw = Results(self.stack, self)
            corw.choose_cc_job(allcc=True)
            corw.crossdate()
            corw.load_result()
            corw.exec()
            if corw.changed:
                self.mark_unsaved()
            self.sync_db_to_twmeas()
        except (KeyError, ValueError) as err:
            logger.exception("crossdating failed")
            dialogs.warn(
                self, translate('PanelMeasurements', 'Crossdating'),
                translate('PanelMeasurements', 'Crossdating could not run: %s')
                % err)

    @UserDecorators.should_be_closed
    def create_mean(self):
        '''calculate mean from selected samples from tableWidget_meas and
        adds new sequence to database
        '''
        selected, rows = self.selected_twmeas_rows()
        # a mean of a single sample is allowed on purpose: it is saved to
        # the means catalogue, apart from the samples
        if selected < 1:
            dialogs.message(
                self, translate('PanelMeasurements', 'Mean'),
                translate('PanelMeasurements',
                          'Select at least one sample to average.'))
            return
        names = [self.ui.tableWidget_meas.item(i, 0).text() for i in rows]
        mean = self.stack.calculate_mean('s', names)
        mean.set_meta('KeyCode', 'M'+str(self.nextM()))
        self.order.append(mean.KeyCode())
        self.stack.add_seq('s', {1: mean})

        self.add_meas_to_tWMeas(mean)
        gaps = sum(1 for width in mean.measurements() if width == 0.01)
        if gaps:
            dialogs.warn(
                self, translate('PanelMeasurements', 'Mean with a gap'),
                translate('PanelMeasurements',
                          'The selected series do not overlap: %s has years '
                          'without any ring (%d). A saved .fh file with such '
                          'a mean cannot be opened again.')
                % (mean.KeyCode(), gaps))

    def nextR(self):
        '''return next int to add to R sample
        '''
        try:
            val = max([int(x[1:]) for x in self.order if x[0] == 'R'])
        except ValueError:
            return '1'
        return str(val + 1)

    def nextM(self):
        '''return next int to add to M mean
        '''
        try:
            val = max([int(x[1:]) for x in self.order if x[0] == 'M'])
        except ValueError:
            return '1'
        return str(val + 1)

    def add_meas_to_tWMeas(self, mseq):
        '''Method adds new meas to tableWidget_meas, adds name to order
        list and adds meas to database.
        Redraw chart
        mseq - Sequence object
        '''
        # if this is readed Sequence, set new name to it
        # and add it to all structures; its own KeyCode may be the same as a
        # name already on the list, so compare the objects
        if self.stack.get('s', mseq.KeyCode()) is not mseq:
            # the name it had, before the notes it brings along
            name = str(mseq.KeyCode())
            note = str(mseq.export_meta('LabNotes')).strip()
            if note and note != name:
                name = (note if name == 'Unknown'
                        or note.startswith(name + ' | ')
                        else name + ' | ' + note)
            mseq.set_meta('LabNotes', name)
            mseq.set_meta('KeyCode', 'R'+self.nextR())
            self.order.append(mseq.KeyCode())
            self.stack.add_seq('s', {mseq.KeyCode(): mseq})

        tw = self.ui.tableWidget_meas
        tw.blockSignals(True)
        row = self.order.index(mseq.KeyCode())
        tw.setRowCount(len(self.order))

        cols = [
            str(mseq.KeyCode()),
            str(mseq.DateBegin()),
            str(mseq.DateEnd()),
            str(mseq.Length()),
            mseq.sapwood_index_text(),
            mseq.bark_text(),
            str(mseq.export_meta('Refs')),
            str(mseq.export_meta('LabNotes')),
        ]
        for j, val in enumerate(cols):
            tw.setItem(row, j, self.meas_cell(j, val if val != 'Unknown'
                                              else ''))
        tw.blockSignals(False)
        tw.resizeColumnsToContents()
        theme.stretch_last(tw)
        self.redraw_chart()
        self.saved = False

    @staticmethod
    def cell_alignment(col):
        '''Numbers to the right, text to the left.'''
        return (Qt.AlignmentFlag.AlignVCenter
                | (Qt.AlignmentFlag.AlignRight if 1 <= col <= 4
                   else Qt.AlignmentFlag.AlignLeft))

    def meas_cell(self, col, text):
        '''A cell of tableWidget_meas; the name and the length are not for
        editing.'''
        cell = QTableWidgetItem(text)
        cell.setTextAlignment(self.cell_alignment(col))
        if col in (0, 3):
            cell.setFlags(Qt.ItemFlag.ItemIsEnabled
                          | Qt.ItemFlag.ItemIsSelectable)
        return cell

    def selected_twmeas_rows(self):
        '''Returns int of all selected rows in tableWidget_meas, and
        numbers of rows
        returns cnt_rows, [list of ints]
        '''
        rng = self.ui.tableWidget_meas.selectedRanges()
        rows = []
        for bb in [list(range(x.topRow(), x.bottomRow()+1)) for x in rng]:
            rows += bb

        rows = sorted(set(rows))      # overlapping ranges count a row once
        return len(rows), rows

    def sync_twmeas_to_db(self, row=-1, col=-1):
        '''called when user changed something in tableWidget_meas, and it
        needs to be synced with database. Work both sides
        write = writes from tw to db (def)
        read = puts db values to tw
        '''
        # check if dateb or datee is valid, put it in database or write proper
        # one from db
        twi = False
        seq = self.stack.base['s'][self.order[row]]
        txt = self.ui.tableWidget_meas.item(row, col).text()
        if col in (1, 2):
            if classes._intlike(txt):        # a minus is a year BC
                if col == 1:
                    seq.setDateBegin(int(txt))
                else:
                    seq.setDateEnd(int(txt))
                self.sync_db_to_twmeas([self.order[row]])
            else:
                twi = str(seq.DateBegin() if col == 1 else seq.DateEnd())

        if col == 4:
            # shown / edited as the last heartwood ring number, stored as a
            # sapwood ring count
            try:
                seq.set_sapwood_index(txt)
                if seq is self.opened:
                    # end_sequence stores what the measuring panel shows
                    self.ui.lineEdit_sapwood.setText(seq.sapwood_index_text())
                self.redraw_chart()          # bold sapwood trace moved
            except ValueError:
                dialogs.warn(
                    self, translate('PanelMeasurements', 'Sapwood'),
                    translate(
                        'PanelMeasurements',
                        'Sapwood: "%s" is not a ring number between 0 and %d '
                        '(the last heartwood ring, counted from the start of '
                        'the series).') % (txt, seq.Length()))
            # normalised value (or the old one back after bad input)
            twi = seq.sapwood_index_text()
        if col == 5:
            seq.set_bark_text(txt)
            if self.edge_series() is seq:
                self.show_edges(seq)
        self.mark_unsaved()

        if twi is not False:
            self.ui.tableWidget_meas.blockSignals(True)
            self.ui.tableWidget_meas.setItem(row, col,
                                             self.meas_cell(col, twi))
            self.ui.tableWidget_meas.blockSignals(False)
        else:
            self.redraw_chart()

    def sync_db_to_twmeas(self, rows=[]):
        '''called when something was changed in sample (added new meas) and it
        should be shown to user. Updates tw_meas all samples and redraws chart.
        rows - list with names of samples to refresh from db, if empty ref. all
        '''
        self.ui.tableWidget_meas.blockSignals(True)
        st = self.stack.base['s']
        if len(rows) == 0:
            rows = self.order
        for smp in rows:
            for col, val in ((1, st[smp].DateBegin()), (2, st[smp].DateEnd()),
                             (3, st[smp].Length()),
                             (4, st[smp].sapwood_index_text())):
                self.ui.tableWidget_meas.setItem(
                    self.order.index(smp), col, self.meas_cell(col, str(val)))

        self.ui.tableWidget_meas.blockSignals(False)
        self.redraw_chart()

    def show_bark(self, seq):
        '''Refresh the Bark cell of one series.'''
        tw = self.ui.tableWidget_meas
        tw.blockSignals(True)
        tw.setItem(self.order.index(seq.KeyCode()), 5,
                   self.meas_cell(5, seq.bark_text()))
        tw.blockSignals(False)

    def keyPressEvent(self, e):
        key = e.key()

        # a held key must not cut a ring into pieces while the crank turns
        if key == Qt.Key.Key_Space and not e.isAutoRepeat():
            self.read_measure()

        if key in (Qt.Key.Key_F3, Qt.Key.Key_F4):
            step = -1 if key == Qt.Key.Key_F3 else 1
            sel, rows = self.selected_twmeas_rows()
            for row in rows:
                seq = self.stack.base['s'][self.order[row]]
                seq.setDateBegin(classes.shift_year(seq.DateBegin(), step))
            if rows:
                self.mark_unsaved()
            self.sync_db_to_twmeas()

        if key == Qt.Key.Key_Up:
            self.offset += 1
            self.redraw_chart()

        if key == Qt.Key.Key_Down:
            if self.offset > 0:
                self.offset -= 1
                self.redraw_chart()
