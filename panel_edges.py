"""The page of the measuring panel for what lies beyond the measured rings.

It shows after End series, and for a series selected in the table, whenever
nothing is being measured. Every change is stored at once.
"""
from PyQt6.QtCore import QCoreApplication, QEvent, QObject
from PyQt6.QtGui import QIntValidator

import edges
import theme

translate = QCoreApplication.translate

STATES = (None, edges.YES, edges.NO, edges.UNSURE)
COMBOS = {'pith': 'comboBox_pith', 'waney': 'comboBox_waney',
          'bark': 'comboBox_bark'}
NUMBERS = {'inner': 'lineEdit_inner', 'to_pith': 'lineEdit_to_pith',
           'to_pith_error': 'lineEdit_to_pith_error',
           'outer': 'lineEdit_outer'}


class WheelStop(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)


class PanelEdges:
    # name of the series just measured or selected
    edges_of = None

    def init_edges(self):
        ui = self.ui
        names = {None: '\N{EN DASH}',
                 edges.YES: translate('PanelEdges', 'present'),
                 edges.NO: translate('PanelEdges', 'absent'),
                 edges.UNSURE: translate('PanelEdges', 'uncertain')}
        for field, name in COMBOS.items():
            combo = getattr(ui, name)
            for state in STATES:
                if state != edges.UNSURE or field == 'waney':
                    combo.addItem(names[state], state)
            combo.activated.connect(
                lambda _, field=field, combo=combo:
                self.store_edge(field, combo.currentData()))
        for field, name in NUMBERS.items():
            line = getattr(ui, name)
            line.setPlaceholderText('\N{EN DASH}')
            line.setValidator(QIntValidator(0, 9999, line))
            line.textEdited.connect(
                lambda text, field=field: self.store_edge(
                    field, int(text) if text.isdecimal() else None))
        # the wheel must not change what is only passed over
        self._wheel_stop = WheelStop(self)
        for name in (*COMBOS.values(), 'comboBox_compare'):
            getattr(ui, name).installEventFilter(self._wheel_stop)
        theme.muted(ui.label_edges_hint)
        ui.tableWidget_meas.itemSelectionChanged.connect(self.select_edges)

    def select_edges(self):
        '''One selected series: its page. None or several: no page.'''
        count, rows = self.selected_twmeas_rows()
        self.edges_of = self.order[rows[0]] if count == 1 else None
        self.choose_device_page()

    def edge_series(self):
        if self.opened or self.edges_of is None:
            return None
        return self.stack.get('s', self.edges_of)

    def choose_device_page(self):
        '''The measuring controls, or the edges while nothing is measured.'''
        ui = self.ui
        seq = self.edge_series()
        if seq is None:
            ui.stackedWidget_device.setCurrentWidget(ui.page_measure)
            return
        ui.label_edges.setText(
            translate('PanelEdges', 'What is beyond the measured rings of %s?')
            % seq.KeyCode())
        self.show_edges(seq)
        ui.stackedWidget_device.setCurrentWidget(ui.page_edges)

    def show_edges(self, seq):
        ui, values = self.ui, edges.read(seq)
        for field, name in COMBOS.items():
            combo = getattr(ui, name)
            combo.setCurrentIndex(max(0, combo.findData(values[field])))
        for field, name in NUMBERS.items():
            line = getattr(ui, name)
            text = '' if values[field] is None else str(values[field])
            if line.text() != text:     # the cursor stays while typing
                line.setText(text)
        guess = values['pith'] != edges.YES
        for widget in (ui.lineEdit_to_pith, ui.label_to_pith):
            widget.setEnabled(guess)
        for widget in (ui.lineEdit_to_pith_error, ui.label_to_pith_error):
            widget.setEnabled(guess and values['to_pith'] is not None)

    def store_edge(self, field, value):
        seq = self.edge_series()
        if seq is None or not edges.store(seq, field, value):
            return
        self.mark_unsaved()
        if field == 'bark':
            self.show_bark(seq)
        self.show_edges(seq)
