from PyQt6.QtWidgets import QMenu, QInputDialog
from PyQt6.QtGui import QCursor, QAction
from PyQt6.QtCore import QCoreApplication
from matplotlib.ticker import NullLocator

import classes
import plotstyle
import theme
from era_axis import crosses_era, squeeze_year_zero
from plotstyle import YearCursor

translate = QCoreApplication.translate


class PanelChart:
    # line and readout under the pointer, made anew with every redraw
    year_cursor = None
    # how many ring-edit steps the undo / redo stacks keep
    _UNDO_LIMIT = 50

    def redraw_chart(self):
        '''redraw chart on data derived from database
        '''
        canvas = self.ui.widget.canvas
        ax = canvas.ax
        if self.year_cursor is not None:
            self.year_cursor.close()
        ax.clear()
        selected, selrows = self.selected_twmeas_rows()
        self.update_compare_controls()
        reference = self.reference()

        # one entry for every series that has rings; each next one is drawn
        # higher so that the curves do not cross; the one being measured
        # stays at its true height
        curves = []
        for i, name in enumerate(self.order):
            smpl = self.stack.get('s', name)
            if smpl is reference and smpl is not None:
                continue                # drawn beside the open series
            if smpl is not None and smpl.Length() > 0:
                shift = 0 if smpl is self.opened else i * 100 * self.offset
                curves.append((i, name, smpl, shift))

        # calculate int values
        min_year = min([c[2].DateBegin() for c in curves], default=1) - 1
        max_year = max([c[2].DateEnd() for c in curves], default=68) + 2
        if self.opened and self.opened.Length() > 0:
            # keep the series under the microscope readable whatever the
            # others are dated to
            min_year = self.opened.DateBegin() - 1
            max_year = max(self.opened.DateEnd() + 2, min_year + 40)
        if reference is not None:
            first, last = self.compare_window()
            begin = self.opened.DateBegin()
            min_year = classes._year_at_offset(begin, first) - 1
            max_year = classes._year_at_offset(begin, last) + 1
        if crosses_era(min_year, max_year):
            squeeze_year_zero(ax)
        plotstyle.style_axes(ax)

        focus = None                    # the series the cursor reads
        top = 0
        for i, name, smpl, shift in curves:
            yrs = smpl.years()              # calendar years, never contains 0
            widths = [x + shift for x in smpl.measurements()]
            active = smpl is self.opened or (not self.opened and i in selrows)
            if active:
                focus = smpl
            colour = (plotstyle.SAMPLE if active else
                      plotstyle.CATEGORY[i % len(plotstyle.CATEGORY)])
            sapwood = self.sapwood_shown(smpl)
            if sapwood > 0:
                # thick only the last `SapWood` rings (a ring count), clamped
                # so it never runs past the start of the curve
                sw = min(sapwood, smpl.Length())
                ax.plot(yrs[-sw:], widths[-sw:], linewidth=6,
                        color=plotstyle.CONTEXT, gid='sapwood',
                        solid_capstyle='butt')
            ax.plot(yrs, widths, color=colour, gid=name,
                    linewidth=2 if active else 1,
                    marker='o' if len(yrs) == 1 else None, markersize=4)
            if min_year <= yrs[-1] <= max_year:
                ax.annotate(name, (yrs[-1], widths[-1]), xytext=(5, 0),
                            textcoords='offset points', va='center',
                            color=colour, annotation_clip=False,
                            fontweight='bold' if active else 'normal')
            top = max([top] + [w for y, w in zip(yrs, widths)
                               if min_year <= y <= max_year])

        if reference is not None:
            top = self.draw_reference(ax, top)
        ax.set_xlim(min_year, max_year)
        # below zero there is room for the strip of agreement
        ax.set_ylim(0 if reference is None else -0.1 * (top or 100),
                    top * 1.08 or 100)
        # after the limits: the ticks follow them
        plotstyle.style_year_axis(ax, translate('PanelChart', 'Year'))
        ax.set_ylabel(
            translate('PanelChart', 'Ring width (1/100 mm)')
            if reference is None else translate('PanelChart', '1/100 mm'))
        if not curves:
            ax.yaxis.set_major_locator(NullLocator())
        elif any(shift and smpl.DateBegin() <= max_year
                 and smpl.DateEnd() >= min_year
                 for _, _, smpl, shift in curves):
            ax.text(0, 1.01, translate(
                'PanelChart', 'Each next curve is raised by %d (Up and Down '
                              'keys change it)') % (100 * self.offset),
                transform=ax.transAxes, va='bottom', fontsize=8,
                color=theme.INK2, gid='note')

        self.ui.frame_compare.setVisible(reference is not None)
        if reference is not None:
            self.draw_agreement(ax)

        # show statistics if one sample is selected in stack of measures
        if selected == 1 and len(self.order) > 1:
            self.draw_statistics(ax, self.order[selrows[0]])

        def readout(year):
            width = focus.measure_from_year(year) if focus else False
            if width is False:
                return str(year)
            return translate('PanelChart', '%s, year %d: %.2f mm') % (
                focus.KeyCode(), year, width / 100)

        self.year_cursor = YearCursor(canvas, [ax], readout)
        canvas.fit_margins()
        canvas.draw()

    def sapwood_shown(self, smpl):
        '''Number of sapwood rings to draw. While a series is measured the
        field in the measuring panel counts, not the stored value.'''
        if smpl is not self.opened:
            return smpl.SapWood()
        last = self.ui.lineEdit_sapwood.text().strip()
        return max(0, smpl.Length() - int(last)) if last.isdigit() else 0

    def draw_statistics(self, ax, ref):
        '''How the other series agree with `ref` at their present dates.'''
        lines = ['KEY   CC    TBP   TH    T     GLK   GSL   CDI']
        ref_seq = self.stack.get('s', ref)
        for name in self.order:
            smpl_seq = self.stack.get('s', name)
            if name == ref or smpl_seq is None or ref_seq is None:
                continue
            lines.append(''.join(map(
                classes.format_text_spaces,
                [name] + classes.corellate_position(smpl_seq, ref_seq))))
        ax.text(
            0.995, 0.97, '\n'.join(lines), fontsize=8, gid='statistics',
            bbox=dict(boxstyle='round,pad=0.5,rounding_size=0.3',
                      fc=theme.SURFACE, ec=theme.RING, alpha=0.9),
            verticalalignment='top', horizontalalignment='right',
            multialignment='left',
            fontfamily='monospace', transform=ax.transAxes)

    @staticmethod
    def event_year(event):
        '''Calendar year under the pointer, None beside the chart.'''
        if event.xdata is None:
            return None
        year = int(round(event.xdata))
        if year == 0:                   # there is no year 0
            year = 1 if event.xdata >= 0 else -1
        return year

    def mouseClick(self, event):
        if event.button != 3:
            return

        undo_stack, redo_stack = self._edit_history()
        selrows, others = self.selected_twmeas_rows()
        self.menu = QMenu(self)
        if selrows != 1:
            remiderAction = QAction(translate(
                'PanelChart', 'Select one series in the table to edit its '
                              'rings'), self)
            remiderAction.setEnabled(False)
            self.menu.addAction(remiderAction)
        else:
            year = self.event_year(event)
            smp = self.stack.get('s', self.order[others[0]])
            width = (smp.measure_from_year(year)
                     if smp is not None and year is not None else False)
            title = (translate('PanelChart', '%s has no ring here')
                     % self.order[others[0]] if width is False else
                     translate('PanelChart', '%s, year %d: %.2f mm')
                     % (self.order[others[0]], year, width / 100))
            head = QAction(title, self)
            head.setEnabled(False)
            self.menu.addAction(head)
            for text, slot in (
                    (translate('PanelChart', 'Delete ring'),
                     self.delete_slot),
                    (translate('PanelChart', 'Insert ring before...'),
                     self.add_slot),
                    (translate('PanelChart', 'Change width...'),
                     self.change_slot)):
                action = QAction(text, self)
                action.setEnabled(width is not False)
                action.triggered.connect(lambda _, slot=slot: slot(event))
                self.menu.addAction(action)

        self.menu.addSeparator()
        undoAction = QAction(translate('PanelChart', 'Undo ring edit'), self)
        undoAction.setEnabled(bool(undo_stack))
        undoAction.triggered.connect(self.undo_edit)
        redoAction = QAction(translate('PanelChart', 'Redo ring edit'), self)
        redoAction.setEnabled(bool(redo_stack))
        redoAction.triggered.connect(self.redo_edit)
        self.menu.addAction(undoAction)
        self.menu.addAction(redoAction)

        self.menu.popup(QCursor.pos())

    # --- ring-edit undo / redo -------------------------------------------

    def _edit_history(self):
        '''(undo_stack, redo_stack) for ring edits, created on first use.

        new_sample() clears both so snapshots never outlive the samples they
        point at.
        '''
        if not hasattr(self, '_undo_stack'):
            self._undo_stack = []
            self._redo_stack = []
        return self._undo_stack, self._redo_stack

    def forget_edits(self, name):
        '''Drop the history of one series. A step back restores the whole
        series, so it would take away rings measured since, or overwrite
        another series that got the same name.'''
        for stack in self._edit_history():
            stack[:] = [snap for snap in stack if snap['name'] != name]

    def _snapshot(self, name):
        '''State of one sample that a ring edit can change, or None if the
        sample is gone.'''
        smp = self.stack.get('s', name)
        if smp is None:
            return None
        return {
            'name': name,
            'measurements': list(smp.measurements()),
            'sapwood': smp.SapWood(),
            'field': self.ui.lineEdit_sapwood.text(),
            'positions': (self.zero_count, list(self.ring_ends)),
        }

    def _record_edit(self, before):
        '''Push a pre-edit snapshot onto the undo stack and drop the redo
        stack. Call only once an edit has actually changed the sample.'''
        undo_stack, redo_stack = self._edit_history()
        undo_stack.append(self._mark_result(before))
        del undo_stack[:-self._UNDO_LIMIT]     # keep it bounded
        redo_stack.clear()

    def _mark_result(self, snap):
        '''Note the sapwood after the edit, so that a sapwood value the user
        sets later is not taken back together with the ring.'''
        snap['sapwood_after'] = self.stack.get('s', snap['name']).SapWood()
        snap['field_after'] = self.ui.lineEdit_sapwood.text()
        return snap

    def _restore(self, snap):
        smp = self.stack.get('s', snap['name'])
        if smp is None:
            return False
        smp.update_measurements(list(snap['measurements']))
        if smp.SapWood() == snap['sapwood_after'] != snap['sapwood']:
            smp.set_sapwood(snap['sapwood'])
        if smp is self.opened and (
                self.ui.lineEdit_sapwood.text() == snap['field_after']):
            self.ui.lineEdit_sapwood.setText(snap['field'])
        if smp is self.opened:
            zero_count, ends = snap['positions']
            if zero_count == self.zero_count:
                self.ring_ends = list(ends)
            elif len(self.ring_ends) != smp.Length():
                self.ring_ends = [None] * smp.Length()
            self.measure_from_last_ring()
        self._refresh_after_edit(smp)
        return True

    def _refresh_after_edit(self, smp):
        if smp is self.opened:
            self.update_textedit_meas()
        self.mark_unsaved()
        self.sync_db_to_twmeas()

    def undo_edit(self):
        undo_stack, redo_stack = self._edit_history()
        if not undo_stack:
            self.ui.statusbar.showMessage(
                translate('PanelChart', 'Nothing to undo'))
            return
        snap = undo_stack.pop()
        current = self._snapshot(snap['name'])
        if current is None or not self._restore(snap):
            self.ui.statusbar.showMessage(
                translate('PanelChart', 'Cannot undo: sample %s is gone')
                % snap['name'])
            return
        redo_stack.append(self._mark_result(current))
        self.ui.statusbar.showMessage(
            translate('PanelChart', 'Undid ring edit on %s') % snap['name'])

    def redo_edit(self):
        undo_stack, redo_stack = self._edit_history()
        if not redo_stack:
            self.ui.statusbar.showMessage(
                translate('PanelChart', 'Nothing to redo'))
            return
        snap = redo_stack.pop()
        current = self._snapshot(snap['name'])
        if current is None or not self._restore(snap):
            self.ui.statusbar.showMessage(
                translate('PanelChart', 'Cannot redo: sample %s is gone')
                % snap['name'])
            return
        undo_stack.append(self._mark_result(current))
        self.ui.statusbar.showMessage(
            translate('PanelChart', 'Redid ring edit on %s') % snap['name'])

    def _edit_ring(self, event, mutate, message):
        '''Run ``mutate(smp, year)`` on the one selected sample; if it
        changed the ring list, record an undo snapshot and refresh the UI.
        ``message`` is the status-bar text, with ``%s`` for the sample name
        and ``%d`` for the year.'''
        smp, year = self._ring_under(event)
        if smp is None:
            return
        name = smp.KeyCode()
        before = self._snapshot(name)
        mutate(smp, year)
        if list(smp.measurements()) == before['measurements']:
            return                             # year out of range / no change
        if smp is self.opened:
            self._shift_sapwood_field(
                smp.Length() - len(before['measurements']),
                classes._offset_of_year(year, smp.DateBegin()))
            self._shift_positions(
                smp.Length() - len(before['measurements']),
                classes._offset_of_year(year, smp.DateBegin()))
        self._record_edit(before)
        self._refresh_after_edit(smp)
        self.ui.statusbar.showMessage(message % (name, year))

    def _shift_sapwood_field(self, change, pos):
        '''Keep the last heartwood ring in the measuring panel at the same
        ring when one is inserted (+1) or deleted (-1) at index ``pos``.'''
        text = self.ui.lineEdit_sapwood.text().strip()
        if not text.isdigit() or not change:
            return
        last = int(text)
        if pos < last or (change > 0 and pos == last > 0):
            self.ui.lineEdit_sapwood.setText(str(last + change))

    def _shift_positions(self, change, pos):
        '''Keep the counter positions beside their rings when a ring is
        inserted (+1) or deleted (-1) at index ``pos`` of the open series.'''
        if change > 0:
            self.ring_ends.insert(pos, None)
        elif change < 0:
            del self.ring_ends[pos]
        self.measure_from_last_ring()

    def _ring_under(self, event):
        '''(selected series, year under the pointer), or (None, None) unless
        exactly one series is selected and has a ring there.'''
        sel, rows = self.selected_twmeas_rows()
        year = self.event_year(event)
        if sel != 1 or year is None:
            return None, None
        smp = self.stack.get('s', self.order[rows[0]])
        if smp is None or smp.measure_from_year(year) is False:
            return None, None
        return smp, year

    def _ask_width(self, title, value):
        return QInputDialog.getInt(
            self, title, translate('PanelChart', 'Width in 1/100 mm:'),
            value=int(value), min=1, max=99999, step=1)

    def delete_slot(self, event):
        self._edit_ring(
            event, lambda smp, year: smp.delete_year_measurement(year),
            translate('PanelChart', 'Deleted increment in %s (at year %d)'))

    def add_slot(self, event):
        smp, year = self._ring_under(event)
        if smp is None:
            return
        val, ok = self._ask_width(
            translate('PanelChart', 'Insert a ring before year %d') % year,
            smp.measure_from_year(year))
        if ok and int(val) > 0:
            self._edit_ring(
                event,
                lambda smp, year: smp.add_year_measurement(year, val),
                translate('PanelChart', 'Added increment in %s (at year %d)'))

    def change_slot(self, event):
        smp, year = self._ring_under(event)
        if smp is None:
            return
        val, ok = self._ask_width(
            translate('PanelChart', 'Width of the ring in year %d') % year,
            smp.measure_from_year(year))
        if ok and int(val) > 0:
            self._edit_ring(
                event,
                lambda smp, year: smp.update_year_measurement(year, int(val)),
                translate('PanelChart',
                          'Changed increment in %s (at year %d)'))
