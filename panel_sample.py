import logging
import os
import struct
import tempfile

from user_decorators import UserDecorators
from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QTableWidgetItem, QWidget, QFileDialog, \
    QMessageBox, QTableWidget

import classes
import dialogs
import edges
import theme
from dendro import io as dio

logger = logging.getLogger(__name__)

translate = QCoreApplication.translate


def write_files(jobs):
    '''Write [(path, {name: Sequence}), ...]. Everything goes to temporary
    files first and replaces the old ones only when all are complete, so a
    failure (full disk, unknown character) never damages an older file.'''
    ready = []
    try:
        for path, seqs in jobs:
            path = os.path.realpath(path)       # write through a link
            fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(path)[1],
                                       prefix='.ldb-',
                                       dir=os.path.dirname(path) or '.')
            os.close(fd)
            ready.append((tmp, path))
            dio.write(tmp, seqs)
        umask = os.umask(0)
        os.umask(umask)
        for tmp, path in ready:
            # mkstemp makes files only the owner can read
            os.chmod(tmp, os.stat(path).st_mode & 0o777
                     if os.path.exists(path) else 0o666 & ~umask)
            os.replace(tmp, path)
    finally:
        for tmp, _ in ready:
            if os.path.exists(tmp):
                os.remove(tmp)


def read_files(paths):
    '''Read sample files; unknown extensions are skipped.
    Returns ([Sequence, ...], ["name: reason", ...]) - a damaged file does not
    stop the others.'''
    seqs, errors, fh_files = [], [], []
    for path in paths:
        fmt = dio.format_for(os.path.splitext(path)[1])
        if fmt is None or fmt.reader is None:
            continue
        try:
            read = dio.read(path)
        except Exception as err:
            logger.exception("cannot read %s", path)
            errors.append('%s: %s' % (os.path.basename(path), err))
            continue
        if os.path.splitext(path)[1].lower() == '.fh':
            fh_files.append(path)       # read together: repeated names
        else:
            seqs += read.values()
    if fh_files:
        seqs += classes.read_fh(fh_files).values()
    return seqs, errors


class PanelSample:
    def mark_unsaved(self, *args):
        '''Something that Save writes has changed. A sample without series
        has nothing to lose, so it never asks to be saved.'''
        self.saved = not self.order

    def may_drop_sample(self):
        '''True when the current sample is saved, or the user has just saved
        it or agreed to lose it.'''
        if self.saved:
            return True
        button = QMessageBox.StandardButton
        ret = QMessageBox.question(
            self, translate('PanelSample', 'Unsaved series'),
            translate('PanelSample',
                      'Series not saved: %s. Save them now?')
            % ', '.join(self.order),
            button.Save | button.Discard | button.Cancel, button.Save)
        if ret == button.Save:
            return bool(self.save_sample())
        return ret == button.Discard

    @UserDecorators.should_be_closed
    def new_sample(self):
        '''Clearing all data and sets program to process new sample.
        if previous sample is not set to saved, it asks user for saving
        unsaved
        data.
        '''
        if not self.may_drop_sample():
            return

        self.reset_tW_attr()
        self.reset_tW_meas()

        self.show_stats = False
        self.stack.clear()
        self.order = []
        self.saved = True
        # drop any ring-edit undo / redo history - it points at the samples
        # we just cleared
        self._undo_stack = []
        self._redo_stack = []

        QWidget.setFocus(self.ui.pushButton_new_sequence)
        self.edges_of = None
        self.edges_warned = False
        self.reset_compare()
        self.redraw_chart()
        self.update_session_state()
        self.ui.statusbar.showMessage(translate(
            'PanelSample', 'New sample created, ready for measurements'))

    def attributes(self, headers):
        '''{name: text} of the attribute table.'''
        tw = self.ui.tableWidget_attr
        return {key: tw.item(i, 0).text() for i, key in enumerate(headers)
                if tw.item(i, 0) is not None}

    def reset_tW_attr(self, keep={}):
        '''resets tableWidget_attr to default values of header from sett class
        readed from settings file
        keep - {name: text} of values to put back
        '''
        self.ui.tableWidget_attr.blockSignals(True)
        self.ui.tableWidget_attr.clear()
        self.ui.tableWidget_attr.setColumnCount(1)
        self.ui.tableWidget_attr.setRowCount(len(self.setts.headers))
        self.ui.tableWidget_attr.setHorizontalHeaderLabels(
            [translate('PanelSample', 'Value')])
        self.ui.tableWidget_attr.setVerticalHeaderLabels(self.setts.headers)
        self.ui.tableWidget_attr.setSortingEnabled(False)

        for i, key in enumerate(self.setts.headers):
            if key in ['DateBegin', 'DateEnd', ]:
                t1 = 't'
            elif key == 'KeyCode':
                t1 = '---'
            else:
                t1 = ''
            cell = QTableWidgetItem(keep.get(key, t1))
            self.ui.tableWidget_attr.setItem(i, 0, cell)
        theme.stretch_last(self.ui.tableWidget_attr)
        self.ui.tableWidget_attr.blockSignals(False)

    def reset_tW_meas(self):
        sd = self.ui.tableWidget_meas
        sd.blockSignals(True)
        sd.setColumnCount(8)
        sd.setRowCount(0)
        sd.setHorizontalHeaderLabels(self.setts.def_sample_headers)
        for col, hint in enumerate((
                translate('PanelSample', 'R - measured series, M - mean'),
                translate('PanelSample', 'Year of the first ring; minus '
                                         'means BC'),
                translate('PanelSample', 'Year of the last ring'),
                translate('PanelSample', 'Number of rings'),
                translate('PanelSample', 'Number of the last heartwood ring')
                )):
            sd.horizontalHeaderItem(col).setToolTip(hint)
        for col in range(sd.columnCount()):
            sd.horizontalHeaderItem(col).setTextAlignment(
                self.cell_alignment(col))
        sd.setSortingEnabled(False)
        sd.resizeColumnsToContents()
        theme.stretch_last(sd)
        sd.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        sd.blockSignals(False)

    @staticmethod
    def with_fields(src, univ):
        '''A new Sequence with the header fields of `src` and the attributes
        `univ` of the sample. An attribute with a value replaces the field of
        the series; an edge recorded for the series beats the attribute.
        Without rings: the caller adds those.'''
        own = {}
        if src is not None:
            # the table shows these two and has the last word
            own = {key: val for key, val in src.sample.items()
                   if key not in src.forb_keys
                   and key not in ('Refs', 'LabNotes')}
            if src.file_begin not in (None, src.DateBegin()):
                # "Undated" would contradict the date given here
                own.pop('Dated', None)
        spelling = {key.lower(): key for key in own}
        shared = {}
        for key, val in univ.items():
            key = spelling.get(key.lower(), key)
            if (edges.canonical(key) in edges.KEYS and src is not None
                    and edges.own(src, edges.canonical(key))):
                val = own[edges.canonical(key)]
            shared[key] = val
        if src is not None and src.header_order:
            fields = {**own, **shared}
        else:
            fields = {**shared, **{key: val for key, val in own.items()
                                   if key not in shared}}
        seq = classes.Sequence(fields)
        if src is not None:
            seq.header_order = list(src.header_order)
        return seq

    @UserDecorators.should_be_closed
    def save_sample(self):  # noqa
        '''Saves current sequences and means with attributes to adequate
        catalogs
        '''
        if self.ui.tableWidget_attr.item(0, 0).text().strip() in ('', '---'):
            dialogs.warn(
                self, translate('PanelSample', 'Sample not saved'),
                translate('PanelSample',
                          'The sample has no name. Type it under Attributes, '
                          'in the row KeyCode.'))
            return False

        # create list or R and M sequences
        Mlist = [x for x in self.order if x[0] == 'M']

        # dicts of Sequence obj with all attrs to save to file
        mdict = {}
        rdict = {}

        # universal dict with all attrs
        univ = {}
        for j in range(self.ui.tableWidget_attr.rowCount()):
            val = str(self.ui.tableWidget_attr.item(j, 0).text())
            if val != '':
                univ[self.setts.headers[j]] = val
        mname = univ['KeyCode']

        for i in range(len(self.order)):
            src = self.stack.get(
                's', str(self.ui.tableWidget_meas.item(i, 0).text()))
            stmp = self.with_fields(src, univ)
            for j in range(4, len(self.setts.def_sample_headers)):
                rv = str(self.ui.tableWidget_meas.item(i, j).text())
                if j == 4:
                    # set DateBegin
                    dbeg = str(self.ui.tableWidget_meas.item(i, 1).text())
                    stmp.setDateBegin(dbeg)
                    # set proper KeyCode
                    kc = str(self.ui.tableWidget_meas.item(i, 0).text())
                    stmp.update_measurements(
                        src.measurements() if src is not None else [])
                    adds = '_' + kc
                    if len(Mlist) > 0:
                        if kc == Mlist[0]:
                            adds = ''
                    stmp.set_meta('KeyCode', mname+adds)
                    # column 4 shows the last heartwood ring number and is
                    # authoritative ('' = no sapwood); stored as a count
                    if src is not None and rv == src.sapwood_index_text():
                        # unchanged by the user: keep the exact count (it
                        # may not map back, e.g. a count > Length)
                        stmp.set_sapwood(src.SapWood())
                    else:
                        try:
                            stmp.set_sapwood_index(rv)
                        except ValueError:
                            stmp.set_sapwood(src.SapWood() if src else 0)
                if rv != '' and j > 5:
                    stmp.set_meta(self.setts.def_sample_headers[j], rv)

            if self.order[i][0] == 'R':
                rdict[stmp.KeyCode()] = stmp
            else:
                mdict[stmp.KeyCode()] = stmp

        # generate path to new files, check if exiests
        ext = str(self.ui.comboBox_format.currentText())[1:]
        cat_smpl = str(self.ui.lineEdit_cat_samples.text())
        cat_means = str(self.ui.lineEdit_cat_means.text())

        if ext in ['.txt', '.avr']:
            rpaths = [os.path.join(cat_smpl, x+ext) for x in rdict.keys()]
            mpaths = [os.path.join(cat_means, x+ext) for x in mdict.keys()]
        else:
            # a sample without means (or without series) leaves the other
            # file alone: it may hold means saved earlier
            rpaths = [os.path.join(cat_smpl, mname+'_R'+ext)] if rdict else []
            mpaths = [os.path.join(cat_means, mname+ext)] if mdict else []

        existing = [p for p in rpaths+mpaths if os.path.exists(p)]
        if existing and not dialogs.confirm(
                self, translate('PanelSample', 'Replace files'),
                translate('PanelSample',
                          'These files exist already:\n%s\n\nReplace them?')
                % '\n'.join(existing)):
            return False

        fmt = dio.format_for(ext)
        if fmt is None or fmt.writer is None:
            dialogs.warn(
                self, translate('PanelSample', 'Sample not saved'),
                translate('PanelSample', 'Cannot save to "%s" files.') % ext)
            return False

        if fmt.multi:
            jobs = list(zip(rpaths+mpaths, [d for d in (rdict, mdict) if d]))
        else:
            jobs = list(zip(rpaths+mpaths,
                            [{k: v} for d in (rdict, mdict)
                             for k, v in d.items()]))
        try:
            write_files(jobs)
        except (OSError, ValueError, struct.error) as err:
            logger.exception("saving failed")
            dialogs.warn(
                self, translate('PanelSample', 'Sample not saved'),
                translate('PanelSample',
                          'The files could not be written; the series are '
                          'still here. Choose another folder or format and '
                          'save again.\n\n%s') % err)
            return False

        self.saved = True

        self.ui.statusbar.showMessage(translate('PanelSample', 'Sample saved'))
        # if in testing skip showing measseages
        if len(self.test_samples) > 0:
            return True

        text = (translate('PanelSample', 'Saved: %d means, %d samples')
                % (len(mdict), len(rdict)))
        lost = [name for name in self.order
                if edges.recorded(self.stack.get('s', name))]
        if ext not in ('.fh', '.json') and lost and not self.edges_warned:
            self.edges_warned = True
            text += '\n\n' + translate(
                'PanelSample',
                '%s files cannot hold pith, waney edge, bark and unmeasured '
                'rings, which are recorded for: %s. Save as .fh too to keep '
                'them.') % (ext, ', '.join(lost))
        dialogs.message(
            self, translate('PanelSample', 'Sample saved'), text)
        return True

    @UserDecorators.should_be_closed
    def load_samples(self):
        '''Load samples from disk to stack'''
        if len(self.test_samples) == 0:
            dial = QFileDialog()
            paths, filters = dial.getOpenFileNames(
                self,
                translate('PanelSample', 'Open Files'),
                self.setts.def_cat,
                translate('PanelSample', 'Supported files')
                + ' (*.fh *.av* *.pos *.rwl)'
            )
        else:
            paths = self.test_samples

        if not paths:
            return

        samps, errors = read_files([str(p) for p in paths])

        if len(samps) > 20:
            dialogs.warn(
                self, translate('PanelSample', 'Nothing opened'),
                translate('PanelSample', 'You can open only 20 samples'))
            return

        for val in samps:
            self.add_meas_to_tWMeas(val)

        self.ui.statusbar.showMessage(
            translate('PanelSample', 'Loaded %d samples') % len(samps))
        if errors:
            dialogs.warn(
                self, translate('PanelSample', 'Files not opened'),
                translate('PanelSample',
                          'These files could not be read:\n%s')
                % '\n'.join(errors))
