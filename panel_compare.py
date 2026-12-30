"""Live comparison of the series being measured with a reference curve."""
from PyQt6.QtCore import QCoreApplication, Qt
from PyQt6.QtGui import QKeySequence, QShortcut

import classes
import live_check
import plotstyle
import theme

translate = QCoreApplication.translate

BEHIND = 70         # rings shown before the growing end
AHEAD = 10          # ... and after it, where the reference goes on


class PanelCompare:
    # name of the reference, '' for none
    compare_with = ''
    # {(series, reference): (offset, reversed)}; see live_check.align
    compare_places = {}
    # what the user has looked at and rejected: (series, reference, offset,
    # reversed, direction, ring)
    notice_hidden = None
    notice_now = None

    def init_compare(self):
        ui = self.ui
        self.compare_places = {}
        ui.horizontalLayout_compare.insertWidget(0, ui.widget.ntb)
        for button, glyph in ((ui.pushButton_compare_left, 'arrow-left'),
                              (ui.pushButton_compare_right, 'arrow-right')):
            button.setText('')
            button.setIcon(theme.icon(glyph))
            theme.set_role(button, tool=True)
            button.setFixedSize(26, 26)
        ui.comboBox_compare.activated.connect(self.choose_reference)
        ui.pushButton_compare_left.clicked.connect(
            lambda: self.move_reference(1))
        ui.pushButton_compare_right.clicked.connect(
            lambda: self.move_reference(-1))
        ui.checkBox_compare_reverse.toggled.connect(self.reverse_reference)
        ui.checkBox_compare_notice.toggled.connect(
            lambda: self.redraw_chart())
        ui.pushButton_notice_hide.clicked.connect(self.hide_notice)
        for key, step, button in (
                (Qt.Key.Key_Left, 1, ui.pushButton_compare_left),
                (Qt.Key.Key_Right, -1, ui.pushButton_compare_right)):
            keys = QKeySequence(Qt.Modifier.CTRL | key)
            button.setToolTip('%s (%s)' % (button.toolTip(), keys.toString(
                QKeySequence.SequenceFormat.NativeText)))
            shortcut = QShortcut(keys, self)
            shortcut.activated.connect(
                lambda step=step: self.move_reference(step))
        ui.frame_compare.hide()

    # --- the choice -------------------------------------------------------

    def reference(self):
        '''The series to compare with, or None: nothing chosen, nothing
        measured, or the reference is gone.'''
        if not self.opened or not self.compare_with:
            return None
        ref = self.stack.get('s', self.compare_with)
        if ref is None or ref is self.opened or not ref.Length():
            return None
        return ref

    def compare_place(self):
        '''(offset, reversed) of the present pair. Two series with dates that
        overlap start at those dates, any other pair at the first rings.'''
        key = (self.opened.KeyCode(), self.compare_with)
        if key not in self.compare_places:
            ref, offset = self.reference(), 0
            if (self.opened.DateBegin() != 1
                    and ref.DateBegin() <= self.opened.DateEnd()
                    and self.opened.DateBegin() <= ref.DateEnd()):
                offset = classes._offset_of_year(self.opened.DateBegin(),
                                                 ref.DateBegin())
            self.compare_places[key] = (offset, False)
        return self.compare_places[key]

    def choose_reference(self, *args):
        self.compare_with = self.ui.comboBox_compare.currentData() or ''
        self.redraw_chart()

    def move_reference(self, step):
        '''Move the grey curve; `step` is added to the index of the reference
        ring opposite ring 1.'''
        if self.reference() is None:
            return
        offset, reverse = self.compare_place()
        self.compare_places[self.opened.KeyCode(), self.compare_with] = (
            offset + step, reverse)
        self.redraw_chart()

    def reverse_reference(self, reverse):
        if self.reference() is None:
            return
        offset, _ = self.compare_place()
        self.compare_places[self.opened.KeyCode(), self.compare_with] = (
            offset, reverse)
        self.redraw_chart()

    def hide_notice(self):
        self.notice_hidden = self.notice_now
        self.redraw_chart()

    def reset_compare(self):
        self.compare_with, self.compare_places = '', {}
        self.notice_hidden = None

    def forget_compared(self, name):
        '''A series is gone; another one may get its name.'''
        self.compare_places = {pair: place for pair, place
                               in self.compare_places.items()
                               if name not in pair}
        self.notice_hidden = None
        if self.compare_with == name:
            self.compare_with = ''

    def update_compare_controls(self):
        '''Offer the series of the sample and show the present position.'''
        ui, combo = self.ui, self.ui.comboBox_compare
        names = [name for name in self.order
                 if not self.opened or name != self.opened.KeyCode()]
        if self.compare_with not in self.order:
            self.compare_with = ''
        shown = [combo.itemData(i) for i in range(combo.count())]
        if shown != [''] + names:
            combo.clear()
            combo.addItem(translate('PanelCompare', 'nothing'), '')
            for name in names:
                combo.addItem(name, name)
        combo.setCurrentIndex(max(0, combo.findData(self.compare_with)))
        combo.setEnabled(bool(names))
        active = self.reference() is not None
        offset, reverse = self.compare_place() if active else (0, False)
        ui.label_compare_offset.setText(
            '0' if not offset else ('%+d' % -offset).replace('-', '\N{MINUS SIGN}'))
        box = ui.checkBox_compare_reverse
        box.blockSignals(True)
        box.setChecked(reverse)
        box.blockSignals(False)
        for widget in (ui.pushButton_compare_left, ui.pushButton_compare_right,
                       ui.label_compare_offset, box,
                       ui.checkBox_compare_notice):
            widget.setEnabled(active)

    # --- the chart --------------------------------------------------------

    def compare_window(self):
        '''(first, last) ring index to show while comparing: the growing end
        with some of the rings before it, and what the reference has next.'''
        rings = self.opened.Length()
        first = max(0, rings - BEHIND)
        return first, max(rings - 1 + AHEAD, first + 40)

    def draw_reference(self, ax, top):
        '''The reference under the open series and the strip of agreement at
        the bottom. Returns the highest width drawn.'''
        seq, ref = self.opened, self.reference()
        offset, reverse = self.compare_place()
        first, last = self.compare_window()
        begin = seq.DateBegin()
        widths = live_check.align(ref.measurements(), offset, reverse,
                                  first, last + 1)
        points = [(classes._year_at_offset(begin, first + i), w)
                  for i, w in enumerate(widths) if w is not None]
        if points:
            years, heights = zip(*points)
            ax.plot(years, heights, color=plotstyle.REFERENCE, linewidth=1.2,
                    gid='reference', zorder=1.8)
            top = max(top, max(heights))
            ax.annotate(ref.KeyCode(), points[-1], xytext=(5, 0),
                        textcoords='offset points', va='center',
                        color=plotstyle.REFERENCE, annotation_clip=False)
        return top

    def draw_agreement(self, ax):
        '''Strip, numbers and notice; call it after the limits are set.'''
        ui = self.ui
        seq, ref = self.opened, self.reference()
        offset, reverse = self.compare_place()
        measured = seq.measurements()
        aligned = live_check.align(ref.measurements(), offset, reverse, 0,
                                   len(measured))
        scores = live_check.intervals(measured, aligned)
        first = self.compare_window()[0]
        begin = seq.DateBegin()
        plotstyle.glk_strip(
            ax, [(classes._year_at_offset(begin, i), score)
                 for i, score in scores if i > first],
            y=0.045, height=0.08, transform=ax.get_xaxis_transform())

        if scores:
            info = translate(
                'PanelCompare', '%s and %s: same direction in %d %% of %d '
                                'steps') % (
                    seq.KeyCode(), ref.KeyCode(),
                    round(100 * sum(s for _, s in scores) / len(scores)),
                    len(scores))
        else:
            info = translate(
                'PanelCompare', '%s and %s: no rings side by side yet') % (
                    seq.KeyCode(), ref.KeyCode())
        fit = live_check.recent_fit(measured, aligned)
        if fit is not None:
            info += translate('PanelCompare', ', last %d steps: r = %.2f') % (
                live_check.WINDOW, fit)

        self.notice_now = None
        notice = None
        if ui.checkBox_compare_notice.isChecked():
            notice = live_check.shift_notice(measured, ref.measurements(),
                                             offset, reverse)
        if notice:
            kind, ring = notice
            self.notice_now = (seq.KeyCode(), ref.KeyCode(), offset, reverse,
                               kind, ring)
            if self.same_place(self.notice_now, self.notice_hidden):
                notice = None
        if notice:
            text = (translate(
                'PanelCompare',
                'From about ring %d the curves fit better with one ring '
                'more: check for a missed boundary')
                if kind == live_check.MISSED else translate(
                'PanelCompare',
                'From about ring %d the curves fit better with one ring '
                'fewer: check for a double boundary')) % (ring + 1)
            ui.label_compare_info.setText(text)
            ui.label_compare_info.setToolTip(info)
            year = classes._year_at_offset(begin, ring)
            if ax.get_xlim()[0] <= year <= ax.get_xlim()[1]:
                ax.axvspan(year - 1.5, year + 1.5, gid='notice',
                           color=theme.WARNING_TINT, zorder=0.6)
                ax.text(year, 0.98, translate('PanelCompare', 'ring %d?')
                        % (ring + 1), transform=ax.get_xaxis_transform(),
                        ha='center', va='top', color=theme.WARNING_INK,
                        fontsize=9)
        else:
            ui.label_compare_info.setText(info)
            ui.label_compare_info.setToolTip('')
        theme.set_role(ui.label_compare_info, warn=bool(notice))
        ui.pushButton_notice_hide.setVisible(bool(notice))

    @staticmethod
    def same_place(notice, hidden):
        '''The place named wanders by a few rings as the series grows.'''
        return (hidden is not None and notice[:-1] == hidden[:-1]
                and abs(notice[-1] - hidden[-1]) <= live_check.WINDOW)
