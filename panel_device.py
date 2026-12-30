import logging

import minimalmodbus
from PyQt6.QtCore import QCoreApplication, QSize
from PyQt6.QtGui import QTextCursor

import dialogs
import theme
from devices import Device
from user_decorators import UserDecorators

logger = logging.getLogger(__name__)

translate = QCoreApplication.translate

# what the user may do only while no series is being measured, and only while
# one is
IDLE_WIDGETS = (
    'pushButton_new_sample', 'pushButton_load_sample',
    'pushButton_save_sample', 'comboBox_format', 'pushButton_settings',
    'pushButton_new_sequence', 'pushButton_continue_sequence',
    'pushButton_delete_sequence', 'pushButton_cor_selected',
    'pushButton_mean_selected',
    # a Space pressed there would go into the path, not to the counter
    'lineEdit_cat_means', 'lineEdit_cat_samples', 'pushButton_choose_dir')
SESSION_WIDGETS = (
    'pushButton_read_measure', 'pushButton_sapwood_beg',
    'pushButton_delete_measure', 'pushButton_end_measures',
    'pushButton_reconnect', 'pushButton_position',
    'pushButton_clean', 'lineEdit_sapwood', 'label_5', 'label_width',
    'label_unit', 'label_ring', 'label_year')


# mm. How far the crank may drift between zeroing the counter and the reading
# that checks it. The drift stays part of the next ring.
ZERO_DRIFT = 0.05
# mm. More than a hand turns the crank between those two moments: a counter
# that stands still farther than this from zero did not get the command.
ZERO_MISSED = 1.0


def port_is_gone(err):
    '''True when the port itself failed (cable pulled, adapter dead), False
    when the counter only did not answer in time or answered nonsense.'''
    if isinstance(err, minimalmodbus.ModbusException):
        return False
    return isinstance(err, OSError) or type(err).__module__ == 'termios'


def signed(position):
    '''A counter position below zero comes as a large 32-bit number.'''
    return position - 2**32 if position > 2**31 else position


class PanelDevice:
    # the last reading failed; a late reply may still be on its way
    read_failed = False
    # the port is gone, so the counter may have started again from zero
    port_lost = False
    # the counter answers, but where the next ring begins is not known: the
    # user has to go to the last boundary and confirm it
    position_needed = False
    # counter position at the end of every ring of the open series and at its
    # start, None where it is not known
    ring_ends = ()
    series_start = None
    # grows each time the counter starts from zero; older positions are void
    zero_count = 0

    # --- state shown to the user -----------------------------------------

    def session_state(self):
        '''"measuring", "lost" (measuring, but the counter does not answer),
        "position" (measuring, but the start of the next ring is not known),
        "stopped" or "no_counter".'''
        failed = self.dev.status == 0 and not self.testrun
        if self.opened:
            if failed or self.read_failed or self.port_lost:
                return 'lost'
            return 'position' if self.position_needed else 'measuring'
        return 'no_counter' if failed else 'stopped'

    def update_session_state(self):
        '''Show the state in words, by an icon and by colour, and leave only
        the controls that work in it.'''
        state = self.session_state()
        icon, colour, text = {
            'measuring': ('ldb-measuring', theme.SURFACE,
                          translate('PanelDevice', 'MEASURING %s')),
            'lost': ('ldb-warning', theme.SURFACE,
                     translate('PanelDevice', 'NO REPLY - %s')),
            'position': ('ldb-warning', theme.WARNING_INK,
                         translate('PanelDevice', 'SET POSITION - %s')),
            'stopped': ('ldb-stopped', theme.INK,
                        translate('PanelDevice', 'Not measuring')),
            'no_counter': ('ldb-warning', theme.WARNING_INK,
                           translate('PanelDevice', 'Counter not connected')),
        }[state]
        ui = self.ui
        if self.opened:
            text = text % self.opened.KeyCode()
        ui.label_state.setText(text)
        ui.label_state_icon.setPixmap(
            theme.icon(icon, colour, 24).pixmap(
                QSize(24, 24), self.devicePixelRatioF()))
        theme.set_role(ui.frame_state, state=state)
        theme.set_role(ui.label_state, state=state)

        for name in IDLE_WIDGETS:
            getattr(ui, name).setEnabled(not self.opened)
        for name in SESSION_WIDGETS:
            getattr(ui, name).setEnabled(bool(self.opened))
        self.choose_big_button(state)
        self.choose_device_page()
        # one filled button: the next thing to do
        theme.set_role(ui.pushButton_read_measure, primary=bool(self.opened))
        theme.set_role(ui.pushButton_new_sequence, primary=not self.opened)
        ui.pushButton_new_sequence.setIcon(theme.icon('plus', theme.SURFACE))
        self.update_readout()

    def choose_big_button(self, state):
        '''"Read ring", or what has to be done before the next ring. The
        other two never take the keyboard: Space is pressed without looking.
        '''
        ui = self.ui
        broken = state == 'lost' and (self.port_lost or self.dev.status == 0)
        rings = self.opened.Length() if self.opened else 0
        ui.pushButton_position.setText(
            translate('PanelDevice', 'Go back to the end of ring %d,\n'
                                     'then press here') % rings if rings else
            translate('PanelDevice', 'Go to the start of the first ring,\n'
                                     'then press here'))
        for button, shown in (
                (ui.pushButton_read_measure,
                 not broken and state != 'position'),
                (ui.pushButton_reconnect, broken),
                (ui.pushButton_position, state == 'position')):
            button.setVisible(shown)
            theme.set_role(button, primary=True)
        if self.opened and ui.pushButton_read_measure.isHidden():
            self.setFocus()

    def focus_reading(self):
        '''Give the keyboard back to the measuring session.'''
        button = self.ui.pushButton_read_measure
        (self if button.isHidden() else button).setFocus()

    def update_readout(self):
        '''The last ring in large type, to be read from the microscope.'''
        ui = self.ui
        ui.label_unit.setVisible(
            bool(self.opened and self.opened.measurements()))
        rings = self.opened.measurements() if self.opened else []
        if rings:
            ui.label_width.setText('%.2f' % (rings[-1] / 100))
            ui.label_ring.setText(
                translate('PanelDevice', 'Ring %d') % len(rings))
            ui.label_year.setText(
                translate('PanelDevice', 'Year %d') % self.opened.DateEnd())
        else:
            ui.label_width.setText('\N{EN DASH}')
            ui.label_ring.setText(
                translate('PanelDevice', 'No rings yet') if self.opened
                else '')
            ui.label_year.setText('')

    # --- where each ring ends on the counter -------------------------------

    def counter_is_zero(self):
        '''The counter was set to zero at the end of the last ring.'''
        rings = self.opened.Length()
        self.zero_count += 1
        self.ring_ends = [None] * rings
        self.series_start = None
        if rings:
            self.ring_ends[-1] = self.dev.origin()
        else:
            self.series_start = self.dev.origin()
        self.read_failed = self.port_lost = self.position_needed = False

    def forget_positions(self):
        '''The counter may have started again from zero: a difference to an
        earlier position would be a false width.'''
        self.zero_count += 1
        self.ring_ends = [None] * self.opened.Length()
        self.series_start = None
        self.position_needed = True

    def measure_from_last_ring(self):
        '''After a ring was taken away or put back: the next reading starts
        where the series now ends. If the counter does not know that place,
        the user has to confirm it.'''
        origin = self.ring_ends[-1] if self.ring_ends else self.series_start
        self.position_needed = origin is None
        if origin is not None and not self.port_lost:
            self.dev.return_to(origin)
        self.update_session_state()

    def counter_position(self):
        '''Where the counter stands now, in impulses.'''
        self.dev.discard_input()
        self.dev.read_measurement()
        return signed(self.dev.origin())

    def zero_counter(self):
        '''Set the counter to zero and read it to see that it is there: a
        lost command would make the next width too large. False when it is
        not at zero, an exception when it does not answer.

        The next ring is measured from zero and not from the position read
        here, so a crank that has already moved a little loses nothing.
        '''
        mm = float(self.setts.impulses)

        def at_zero(position):
            return position is not None and abs(position) <= ZERO_DRIFT * mm

        self.dev.set_zeros()
        try:
            first = self.counter_position()
        except Exception as err:
            if port_is_gone(err):
                raise
            first = None                # one missed answer
        if not at_zero(first):
            # a late reply to an earlier command is not repeated
            position = self.counter_position()
            if not at_zero(position):
                if position != first or abs(position) <= ZERO_MISSED * mm:
                    # perhaps the command was heard and the crank turned
                    # since: zeroing again would cut that off the next ring
                    return False
                self.dev.set_zeros()
                if not at_zero(self.counter_position()):
                    return False
        self.dev.return_to(0)
        return True

    def confirm_position(self):
        '''The user has put the crank at the end of the last ring.'''
        if not self.opened or not self.setup_device():
            return
        self.counter_is_zero()
        self.update_session_state()
        self.focus_reading()
        self.ui.statusbar.showMessage(translate(
            'PanelDevice',
            'Position set. Turn the crank to the end of the next ring, then '
            'press Space'))

    def reconnect_counter(self):
        '''Open the port again in the middle of a series.'''
        self.connect_counter()
        if self.dev.status:
            self.read_failed = self.port_lost = False
            self.forget_positions()
            self.update_session_state()
            self.ui.statusbar.showMessage(translate(
                'PanelDevice', 'The counter is connected again'))
        else:
            dialogs.warn(
                self, translate('PanelDevice', 'No reply from the counter'),
                translate('PanelDevice',
                          'The counter was not found. Check the cable and '
                          'that the counter is switched on, then try again. '
                          'The rings recorded so far stay.'))
        self.focus_reading()

    def start_session(self):
        self.counter_is_zero()
        self.forget_edits(self.opened.KeyCode())
        self.update_textedit_meas()
        self.update_session_state()
        self.redraw_chart()
        self.ui.statusbar.showMessage(translate(
            'PanelDevice',
            'Turn the crank to the end of a ring, then press Space'))

    # --- the counter -------------------------------------------------------

    def connect_counter(self):
        '''Open the counter again with the current settings.'''
        self.dev.release()
        self.dev = Device(self.setts)
        self.update_session_state()

    def counter_failed(self, err, text):
        '''Tell the user that the counter did not answer. ``text`` says what
        happens now; the rings measured so far stay.'''
        logger.error("counter failed: %r", err)
        self.read_failed = True
        if port_is_gone(err):
            self.port_lost = True
            self.dev.status = 0
            self.forget_positions()
        self.update_session_state()
        dialogs.warn(self, translate('PanelDevice', 'No reply from the counter'),
                     text)

    def port_lost_text(self):
        return translate(
            'PanelDevice',
            'The connection to the counter is lost, so this ring was not '
            'recorded. Rings recorded so far: %d.\n\n'
            '1. Check the cable.\n'
            '2. Press Connect the counter again.\n'
            '3. Go back to the end of the last recorded ring and confirm the '
            'position.') % self.opened.Length()

    def ask_for_position(self, reason):
        '''The ring just read was not recorded, for `reason`.'''
        rings = self.opened.Length()
        dialogs.warn(
            self, translate('PanelDevice', 'Position of the crank'),
            reason + '\n\n' + (translate(
                'PanelDevice',
                'Go back to the end of ring %d and press the button that '
                'says so.') % rings if rings else translate(
                'PanelDevice',
                'Go to the start of the first ring and press the button that '
                'says so.')))

    @UserDecorators.should_be_opened
    def read_measure(self):
        '''read current counter state and calculate current measure accordingly
           taking impulses/mm, insert into textEdit_meas value of measurement
        '''
        if self.port_lost:
            # a counter that lost its power counts from zero again: the
            # difference to the last ring would be a false width
            dialogs.warn(
                self, translate('PanelDevice', 'No reply from the counter'),
                self.port_lost_text())
            return
        if self.position_needed:
            self.ask_for_position(translate(
                'PanelDevice',
                'The program does not know where this ring begins, so nothing '
                'was recorded.'))
            return
        origin = self.dev.origin()
        try:
            self.dev.discard_input()
            meas = self.dev.read_measurement()
        except Exception as err:
            self.counter_failed(err, self.port_lost_text()
                                if port_is_gone(err) else (
                translate(
                    'PanelDevice',
                    'The counter did not answer, so this ring was not '
                    'recorded. Rings recorded so far: %d.\n\n'
                    'Leave the crank where it is and press Read ring again.')
                % self.opened.Length()))
            return
        repeated, self.read_failed = self.read_failed, False
        if repeated and (abs(signed(self.dev.origin()))
                         < abs(signed(origin))):
            # nearer to zero than the last boundary, right after a missed
            # answer: the counter was off and began to count anew
            self.forget_positions()
            self.update_session_state()
            self.ask_for_position(translate(
                'PanelDevice',
                'The counter seems to have started again from zero, so this '
                'ring was not recorded.'))
            return
        if repeated:
            self.update_session_state()
        if meas > 0:
            self.opened.add_measurement(meas)
            self.ring_ends.append(self.dev.origin())
            self.forget_edits(self.opened.KeyCode())
            self.mark_unsaved()
            self.write_recovery()       # before anything else can fail
            self.update_textedit_meas()
            self.sync_db_to_twmeas()
            self.ui.statusbar.showMessage(translate(
                'PanelDevice',
                'The counter answers again. Check the width of this ring.')
                if repeated else '')
        else:
            if self.ring_ends:
                self.ring_ends[-1] = self.dev.origin()
            else:
                self.series_start = self.dev.origin()
            self.ui.statusbar.showMessage(translate(
                'PanelDevice',
                'The crank has not moved since the last ring: nothing '
                'recorded'))

    @UserDecorators.should_be_opened
    @UserDecorators.select_measure_button
    def set_sapwood(self):
        '''Mark the ring just measured as the first sapwood ring. The field
        shows the number of the LAST HEARTWOOD ring counted from the start of
        the series (the ring before it); end_sequence turns that into the
        sapwood ring count stored as SapWoodRings.
        '''
        if len(self.opened.measurements()) > 0:
            self.sapwood_beg = self.opened.Length()
            self.ui.lineEdit_sapwood.setText(str(self.sapwood_beg - 1))
            self.redraw_chart()

    @UserDecorators.should_be_opened
    @UserDecorators.select_measure_button
    def delete_last_measure(self):
        '''Take back the last ring. The next reading is measured from the
        end of the ring before it.
        '''
        if not self.opened.measurements():
            return
        self.opened.measurements().pop()
        if self.ring_ends:
            self.ring_ends.pop()
        self.forget_edits(self.opened.KeyCode())
        self.mark_unsaved()
        self.write_recovery()
        self.measure_from_last_ring()
        self.update_textedit_meas()
        self.sync_db_to_twmeas()
        ring = self.opened.Length() + 1
        self.ui.statusbar.showMessage(
            translate('PanelDevice',
                      'Ring %d deleted. Where it began is not known: set the '
                      'position') % ring if self.position_needed else
            translate('PanelDevice',
                      'Ring %d deleted. The next reading is measured from '
                      'where it began') % ring)

    @UserDecorators.should_be_opened
    def end_sequence(self):
        '''ends measuring session, set opened to false
        '''
        seq = self.opened
        txt = self.ui.lineEdit_sapwood.text().strip()
        # the field holds the last-heartwood-ring number (typed, set by the
        # button, or pre-filled by continue_sequence) - one meaning only,
        # stored as a ring count; an empty field means no sapwood
        try:
            seq.set_sapwood_index(txt)
        except ValueError:
            dialogs.warn(
                self, translate('PanelDevice', 'Sapwood'),
                translate(
                    'PanelDevice',
                    'Sapwood: "%s" is not a ring number between 0 and %d '
                    '(the last heartwood ring, counted from the start of '
                    'the series).') % (txt, seq.Length()))
            return
        self.sapwood_beg = 0
        self.opened = False
        # a step back over the end would not know the sapwood just stored
        self.forget_edits(seq.KeyCode())
        if self.read_failed:
            # a late answer may wait in the port; the next series opens it
            # again instead of taking that answer for its own
            self.dev.status = 0
        self.read_failed = self.port_lost = self.position_needed = False
        self.ring_ends, self.series_start = [], None
        self.edges_of = seq.KeyCode()
        self.mark_unsaved()
        self.write_recovery()
        self.clear_device_panel()
        self.update_session_state()
        # not on a button: a Space pressed out of habit must not start
        # another series
        self.setFocus()
        # surface the freshly stored sapwood in the measurements table
        # (and redraw the chart). save_sample re-reads column 4 from that
        # table, so without this the value is lost on the next save.
        self.sync_db_to_twmeas([seq.KeyCode()])
        self.ui.statusbar.showMessage(
            translate('PanelDevice', 'Series %s ended. Rings: %d')
            % (seq.KeyCode(), seq.Length()))

    @UserDecorators.should_be_opened
    @UserDecorators.select_measure_button
    def clean(self):
        '''cleans all data from current measure sessions, delete all measures,
        set counter to 0
        '''
        if self.opened.Length() and not dialogs.confirm(
                self, translate('PanelDevice', 'Erase all rings'),
                translate('PanelDevice',
                          'Erase every ring of %s and start again from zero? '
                          'Rings: %d. This cannot be undone.')
                % (self.opened.KeyCode(), self.opened.Length())):
            return
        if not self.setup_device():
            return
        self.opened.update_measurements([])
        self.forget_edits(self.opened.KeyCode())
        self.mark_unsaved()
        self.clear_device_panel()
        self.sync_db_to_twmeas()
        self.start_session()

    def clear_device_panel(self):
        '''Sets defaluts values to device panel, sets it ready to use, after
        every measure
        '''
        self.ui.textEdit_meas.setText('')
        self.ui.lineEdit_sapwood.setText('')

    def update_textedit_meas(self):
        max_len = len(str(len(self.opened.measurements())))
        out = '\n'.join(
            # a figure space is as wide as a digit
            [str(i+1).rjust(max_len, '\N{FIGURE SPACE}')+'  ' +
             str(x/100)+(2-len(str(x/100).split('.')[-1]))*'0'
             for i, x in enumerate(self.opened.measurements())]
        )
        self.ui.textEdit_meas.setText(out)
        self.ui.textEdit_meas.moveCursor(QTextCursor.MoveOperation.End)
        self.update_readout()

    def setup_device(self):
        '''Set the counter to zero. Opens the port again first when it was
        not found before. False, after a message, when there is no working
        counter or it does not stand at zero.'''
        if self.testrun:
            return True
        if self.dev.status == 0 or self.read_failed:
            self.connect_counter()
        if self.dev.status != 0:
            try:
                at_zero = self.zero_counter()
            except Exception as err:
                logger.error("counter failed: %r", err)
                self.dev.status = 0
                if self.opened:
                    # the driver no longer knows where the last ring ended
                    self.read_failed = self.port_lost = True
                    self.forget_positions()
                self.update_session_state()
            else:
                if not at_zero:
                    self.zero_refused()
                return at_zero
        dialogs.warn(
            self, translate('PanelDevice', 'No reply from the counter'),
            translate('PanelDevice',
                      'No device found. Check the cable and that the counter '
                      'is switched on, then try again. If the port has '
                      'changed, set it in Settings.'))
        return False

    def zero_refused(self):
        '''The counter answers but does not stand at zero.'''
        if self.opened:
            self.read_failed = self.port_lost = False
            self.forget_positions()
            self.update_session_state()
            self.ask_for_position(translate(
                'PanelDevice',
                'The counter did not go to zero, or the crank was turning at '
                'that moment, so the position is not set. The rings recorded '
                'so far stay.'))
            return
        dialogs.warn(
            self, translate('PanelDevice', 'Position of the crank'),
            translate('PanelDevice',
                      'The counter did not go to zero, or the crank was '
                      'turning at that moment, so measuring has not '
                      'started.\n\n'
                      'Put the crank where the next ring begins, keep it '
                      'still and press the button again.'))
