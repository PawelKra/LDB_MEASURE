"""Keeps the unsaved sample in the recovery file and offers it after a crash."""
import datetime
import logging

from PyQt6.QtCore import QCoreApplication, QTimer
from PyQt6.QtWidgets import QLabel, QMessageBox

import classes
import dialogs
import recovery
import theme
from respath import user_config_dir

logger = logging.getLogger(__name__)

translate = QCoreApplication.translate

RESTORE, DISCARD, LATER = 'restore', 'discard', 'later'


def ask(parent, summary):
    '''What to do with the work of a program that did not end normally.
    Escape decides nothing.'''
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(translate('PanelRecovery', 'Unsaved series found'))
    box.setText(translate(
        'PanelRecovery',
        'The program ended without saving these measurements.'))
    box.setInformativeText(summary)
    role = QMessageBox.ButtonRole
    restore = box.addButton(translate('PanelRecovery', 'Restore'),
                            role.AcceptRole)
    discard = box.addButton(translate('PanelRecovery', 'Discard'),
                            role.DestructiveRole)
    later = box.addButton(translate('PanelRecovery', 'Decide later'),
                          role.RejectRole)
    box.setDefaultButton(restore)
    box.setEscapeButton(later)
    box.exec()
    return {restore: RESTORE, discard: DISCARD}.get(box.clickedButton(),
                                                    LATER)


class PanelRecovery:
    _saved = True
    recovery = None
    # the file a restored sample came from, until this copy has its own
    _restored_from = None

    def init_recovery(self):
        self.recovery = recovery.RecoveryFile(user_config_dir())
        self._recovery_timer = QTimer(self)
        self._recovery_timer.setSingleShot(True)
        self._recovery_timer.timeout.connect(self.write_recovery)
        self._recovery_label = QLabel()
        theme.set_role(self._recovery_label, warn=True)
        self._recovery_label.setText(translate(
            'PanelRecovery', 'No backup copy: save more often'))
        self.ui.statusbar.addPermanentWidget(self._recovery_label)
        self._recovery_label.hide()

    @property
    def saved(self):
        '''True when nothing would be lost by closing the sample.'''
        return self._saved

    @saved.setter
    def saved(self, value):
        self._saved = value
        self.recovery_later()

    def recovery_later(self, *args):
        '''Write the recovery file as soon as the present change is
        complete.'''
        if self.recovery is not None:
            self._recovery_timer.start(0)

    def write_recovery(self):
        '''Bring the recovery file up to date now. False when the present
        state is not on disk; that never stops the work.'''
        if self.recovery is None:
            return False
        self._recovery_timer.stop()
        try:
            done = (self.recovery.clear() if self.saved
                    else self.recovery.write(self.recovery_state()))
        except Exception:
            logger.exception("recovery file")
            done, failed = False, True
        else:
            # a file that cannot be removed is no danger to unsaved work
            failed = self.recovery.error is not None and not self.saved
            if done and self._restored_from is not None:
                self._restored_from.discard()
                self._restored_from = None
        if done or failed:
            self._recovery_label.setVisible(failed)
            self._recovery_label.setToolTip(translate(
                'PanelRecovery',
                'The recovery file cannot be written: %s') % (
                    self.recovery.error or '') if failed else '')
        return done

    def close_recovery(self):
        '''Normal end: the sample is saved or the user gave it up.'''
        self._recovery_timer.stop()
        self.recovery.clear()
        self.recovery.close()
        if self._restored_from is not None:
            self._restored_from.discard()
            self._restored_from = None

    def recovery_state(self):
        '''The whole sample as plain data.'''
        tw = self.ui.tableWidget_meas
        series = []
        for row, name in enumerate(self.order):
            seq = self.stack.get('s', name)
            if seq is None:
                continue
            series.append({
                'fields': dict(seq.sample),
                'header_order': list(seq.header_order),
                'user_fields': sorted(seq.user_fields),
                'file_begin': seq.file_begin,
                # these two are taken from the table when the sample is saved
                'Refs': tw.item(row, 6).text() if tw.item(row, 6) else None,
                'LabNotes': (tw.item(row, 7).text() if tw.item(row, 7)
                             else None),
            })
        return {
            'time': datetime.datetime.now().isoformat(timespec='seconds'),
            'attributes': self.attributes(self.setts.headers),
            'series': series,
            'measuring': self.opened.KeyCode() if self.opened else None,
            'sapwood': self.ui.lineEdit_sapwood.text(),
            'folders': [self.ui.lineEdit_cat_means.text(),
                        self.ui.lineEdit_cat_samples.text()],
            'format': self.ui.comboBox_format.currentIndex(),
        }

    # --- at the start -----------------------------------------------------

    def offer_recovery(self):
        '''Show what copies of the program that are gone have left behind,
        until one is restored.'''
        damaged = []
        for orphan in recovery.orphans(user_config_dir(), self.recovery.path,
                                       damaged):
            try:
                answer = ask(self, self.recovery_summary(orphan.state))
            except Exception:
                logger.exception("cannot read %s", orphan.path)
                damaged.append(orphan.path)
                orphan.keep()
                continue
            if answer == RESTORE:
                if self.restore(orphan):
                    break
            elif answer == DISCARD and dialogs.confirm(
                    self, translate('PanelRecovery', 'Discard the series'),
                    translate('PanelRecovery',
                              'Delete these unsaved measurements for good?')):
                orphan.discard()
            else:
                orphan.keep()
        if damaged:
            dialogs.warn(
                self, translate('PanelRecovery', 'Unsaved series found'),
                translate('PanelRecovery',
                          'These recovery files are damaged and could not be '
                          'opened. They stay where they are:\n%s')
                % '\n'.join(damaged))

    def recovery_summary(self, state):
        lines = [translate('PanelRecovery', 'Sample: %s')
                 % state['attributes'].get('KeyCode', '---')]
        names = []
        for series in state['series']:
            fields = series['fields']
            text = translate('PanelRecovery', '%s: rings %d') % (
                fields['KeyCode'], len(fields['measurements']))
            if fields['KeyCode'] == state['measuring']:
                text += ' ' + translate('PanelRecovery', '(being measured)')
            names.append(text)
        lines += [translate('PanelRecovery', 'Series:')] + names
        when = datetime.datetime.fromisoformat(state['time'])
        lines.append(translate('PanelRecovery', 'Last change: %s')
                     % when.strftime('%Y-%m-%d %H:%M'))
        return '\n'.join(lines)

    def restore(self, orphan):
        '''Put the sample back as it was, without starting to measure. The
        old file goes only when the new one of this copy is on disk.'''
        try:
            seqs = [self._restored_series(rec)
                    for rec in orphan.state['series']]
        except Exception as err:
            logger.exception("cannot restore %s", orphan.path)
            orphan.keep()
            dialogs.warn(
                self, translate('PanelRecovery', 'Unsaved series found'),
                translate('PanelRecovery',
                          'The series could not be restored. The file stays '
                          'where it is:\n%s\n\n%s') % (orphan.path, err))
            return False
        state = orphan.state
        # an attribute that is no longer in Settings keeps its value too
        self.setts.headers += [
            key for key, text in state['attributes'].items()
            if text and key not in self.setts.headers]
        self.reset_tW_attr(keep=state['attributes'])
        self.reset_tW_meas()
        self.stack.clear()
        self.order = []
        for seq in seqs:
            self.order.append(seq.KeyCode())
            self.stack['s'][seq.KeyCode()] = seq
            self.add_meas_to_tWMeas(seq)
        means, samples = state['folders']
        self.ui.lineEdit_cat_means.setText(means)
        self.ui.lineEdit_cat_samples.setText(samples)
        self.ui.comboBox_format.setCurrentIndex(state['format'])

        seq = self.stack.get('s', state['measuring'])
        text = translate('PanelRecovery', 'Sample restored')
        bad_sapwood = False
        if seq is not None:
            try:
                seq.set_sapwood_index(state['sapwood'])
            except ValueError:
                bad_sapwood = True
            self.edges_of = seq.KeyCode()
            text = translate(
                'PanelRecovery',
                '%s restored. To go on, move the crank to the end of ring '
                '%d, select the series and press Continue') % (
                    seq.KeyCode(), seq.Length())
        self.saved = not self.order
        self.sync_db_to_twmeas()
        self.update_session_state()
        self.ui.statusbar.showMessage(text)
        # stays locked and on disk until this copy has written its own file
        self._restored_from = orphan
        self.write_recovery()
        if bad_sapwood:
            dialogs.warn(
                self, translate('PanelRecovery', 'Sapwood'),
                translate('PanelRecovery',
                          'The sapwood field of %s held "%s", which is not a '
                          'ring of this series. Check the sapwood in the '
                          'table.') % (seq.KeyCode(), state['sapwood']))
        return True

    @staticmethod
    def _restored_series(rec):
        seq = classes.Sequence()
        fields = dict(rec['fields'])
        if not isinstance(fields['KeyCode'], str) or not all(
                isinstance(w, (int, float)) for w in fields['measurements']):
            raise ValueError('unexpected content')
        int(fields['DateBegin'])
        for key in ('Refs', 'LabNotes'):
            if rec[key] is not None:
                fields.pop(key, None)
                if rec[key]:
                    fields[key] = rec[key]
        seq.sample = fields
        seq.header_order = list(rec['header_order'])
        seq.user_fields = set(rec['user_fields'])
        seq.file_begin = rec['file_begin']
        return seq
