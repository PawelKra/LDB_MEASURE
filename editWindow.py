#!/usr/bin/env python
# -*- coding: utf-8 -*-

import copy

from PyQt6.QtCore import QCoreApplication, QSize, Qt
from PyQt6.QtWidgets import QDialog, QGridLayout, QGroupBox, QHBoxLayout, \
    QInputDialog, QLabel, QPushButton, QSlider, QTableWidget, \
    QTableWidgetItem, QVBoxLayout
from matplotlib.ticker import MaxNLocator

import plotstyle
import theme
from classes import _intlike, is_sapwood_key
from mplwidget import MplWidget

translate = QCoreApplication.translate


class edycja_proby(QDialog):
    def __init__(self, sample, defpol={}, defpol_order=[], parent=None):
        ''' defpol and defpol_order should contains the same values, it will
        not be checked in this class is it valid, pay attention to it'''
        super(edycja_proby, self).__init__(parent)

        self.sample = copy.deepcopy(sample)
        self.sample._edytowany = 'E'
        self.org_sample = sample
        self.newName = self.sample.KeyCode()

        self.setWindowTitle(translate('EditWindow', 'Edit series %s')
                            % self.sample.KeyCode())
        self.resize(1000, 720)
        self.setMinimumSize(QSize(760, 560))

        # Prepare headers
        self.defpol = defpol
        self.defpol_order = defpol_order
        self.prepareDefPol()
        self.selected = []  # list with index of selected ring in sample

        # ustawienie pol z danymi
        self.p_naglowek = QTableWidget()
        self.p_naglowek.setObjectName("p_naglowek")
        self.p_naglowek.setColumnCount(1)
        self.p_naglowek.setRowCount(len(self.headers))
        self.p_naglowek.setHorizontalHeaderLabels(
            [translate('EditWindow', 'Value')])
        self.p_naglowek.setVerticalHeaderLabels(self.headers)
        self.p_naglowek.setSortingEnabled(False)

        self.p_dane = QTableWidget()
        self.p_dane.setObjectName("p_dane")
        self.p_dane.setColumnCount(10)
        self.p_dane.setHorizontalHeaderLabels(
            ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"])

        self.dodaj = QPushButton(translate('EditWindow', 'Insert before'))
        self.dodaj.setObjectName('ring_add')
        self.usun = QPushButton(translate('EditWindow', 'Delete'))
        self.usun.setObjectName('ring_delete')
        self.podziel = QPushButton(translate('EditWindow', 'Divide'))
        self.podziel.setObjectName('ring_divide')
        self.polacz = QPushButton(translate('EditWindow', 'Join'))
        self.polacz.setObjectName('ring_join')
        self.anuluj = QPushButton(translate('EditWindow', 'Cancel'))
        self.wykonaj = QPushButton(translate('EditWindow', 'Apply'))
        self.wykonaj.setObjectName('pushButton_ok')

        self.chart = MplWidget()
        self.qmc = self.chart.canvas

        self.updateHeaderTable()
        self.wpisz_pomiary()
        self.przerysuj_wykres()

        # ustawiamy wyglad okna
        def card(title, *widgets):
            box = QGroupBox(title)
            lay = QVBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            for it in widgets:
                if isinstance(it, QHBoxLayout):
                    lay.addLayout(it)
                else:
                    lay.addWidget(it)
            return box

        ring_buttons = QHBoxLayout()
        for button in (self.dodaj, self.usun, self.podziel, self.polacz):
            ring_buttons.addWidget(button)
        ring_buttons.addStretch(1)
        layout = QGridLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        layout.addWidget(card(translate('EditWindow', 'Description'),
                              self.p_naglowek), 0, 0)
        layout.addWidget(card(translate('EditWindow',
                                        'Ring widths (1/100 mm)'),
                              self.p_dane, ring_buttons), 0, 1)
        layout.addWidget(card(translate('EditWindow', 'Chart'), self.chart),
                         1, 0, 1, 2)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(self.anuluj)
        bottom.addWidget(self.wykonaj)
        layout.addLayout(bottom, 2, 0, 1, 2)
        layout.setColumnStretch(0, 2)
        layout.setColumnStretch(1, 5)
        layout.setRowStretch(0, 5)
        layout.setRowStretch(1, 6)
        self.setLayout(layout)
        self.p_naglowek.horizontalHeader().setFixedHeight(0)
        theme.prepare(self)
        self.p_dane.horizontalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.przerysuj_wykres()

        # Sygnaly
        self.anuluj.clicked.connect(self.schowaj)
        self.wykonaj.clicked.connect(self.wykonaj_odczytanie)
        self.dodaj.clicked.connect(self.dodaj_wartosc)
        self.usun.clicked.connect(self.usun_wartosc)
        self.podziel.clicked.connect(self.podziel_wartosc)
        self.polacz.clicked.connect(self.polacz_wartosc)
        self.p_naglowek.cellChanged.connect(self.edytowana_kom_nagl)
        self.p_dane.itemSelectionChanged.connect(self.przerysuj_wykres)
        self.p_dane.cellChanged.connect(self.przerysuj_wykres)

    def prepareDefPol(self):
        """Prepare Headers for metadata,
        BEAWARE! measurements are delete on the end"""
        self.headers = [
                        'KeyCode',
                        'DateBegin',
                        'DateEnd',
                        'Length',
                        'Gat',
                        'SapWood',
                        'measurements',
                        ]
        add_table = []
        if len(self.defpol_order):
            add_table = self.defpol_order[:]
        elif len(self.defpol.keys()):
            add_table = sorted(list(self.defpol.keys()))
        else:
            add_table = sorted(k for k in self.sample.sample
                               if k not in self.sample.forb_keys)

        for val in add_table:
            # the 'SapWood' row above covers SapWoodRings / legacy SapWood
            if val not in self.headers and not is_sapwood_key(val):
                self.headers.append(val)
        self.headers.remove('measurements')

    def updateHeaderTable(self):
        # Dodaj wartosci wierszow dla tabeli naglowka proby
        self.p_naglowek.blockSignals(True)
        for i, val in enumerate(self.headers):
            if val == 'SapWood':
                # shown as the last heartwood ring number from the start
                idx = self.sample.sapwood_index_text()
                # remembered so odczytaj_dane can tell a user edit from the
                # value computed for the current length
                self._sw_shown = idx if idx else '---'
                komorka = QTableWidgetItem(self._sw_shown)
            elif val in ('DateBegin', 'DateEnd', 'Length'):
                komorka = QTableWidgetItem(str(getattr(self.sample, val)()))
            elif self.sample.export_meta(val):
                komorka = QTableWidgetItem(str(self.sample.export_meta(val)))
            else:
                komorka = QTableWidgetItem('---')

            if val == 'Length':
                komorka.setFlags(Qt.ItemFlag.ItemIsSelectable
                                 | Qt.ItemFlag.ItemIsEnabled)

            self.p_naglowek.setItem(i, 0, komorka)
        theme.stretch_last(self.p_naglowek)
        self.p_naglowek.blockSignals(False)

    def wykonaj_odczytanie(self):
        # spisz cala probe z edytowanych tabel i zapisz ja do zmiennej globalnej
        # daneW
        self.odczytaj_dane(origin='org')
        self.newName = self.org_sample.KeyCode()
        self.hide()

    def przerysuj_wykres(self):
        self.odczytaj_dane()
        self.updateHeaderTable()
        self.chartData = [
                     [],  # X axis - years
                     [],  # Y axis - measurements
                    ]

        self.chartData[1] = self.sample.measurements()
        self.chartData[0] = range(1, self.sample.Length() + 1)

        ax = self.qmc.ax
        ax.clear()
        # draw sample curve
        ax.plot(self.chartData[0], self.chartData[1],
                color=plotstyle.SAMPLE, linewidth=1.6)

        # draw selected years
        Xpoints = []
        Ypoints = []
        self.selected = []
        for i in range(self.sample.Length()):
            row, col = divmod(i, 10)
            item = self.p_dane.item(row, col)
            if item is not None and item.isSelected():
                Xpoints.append(i+1)
                self.selected.append(i)
                Ypoints.append(self.sample.measurements()[i])
        ax.plot(Xpoints, Ypoints, 'o', color=plotstyle.REFERENCE,
                markersize=6)

        plotstyle.style_axes(ax, ygrid=True)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=12, integer=True,
                                               steps=[1, 2, 5, 10]))
        ax.set_xlabel(translate('EditWindow', 'Ring number'))
        ax.set_ylabel(translate('EditWindow', 'Ring width (1/100 mm)'))

        # Prepare axis dimensions
        Xmax = max(40, self.sample.Length() + 2)
        Ymax = max(self.sample.measurements(), default=70) + 30
        ax.axis([0, Xmax, 0, Ymax])
        self.qmc.MARGINS = (58, 16, 12, 46)
        self.qmc.fit_margins()
        self.qmc.draw()

    def odczytaj_dane(self, origin='copy'):
        """update sample - read all metadata and measurements which could be
            altered by user. If origin of sample has to be modified use any
            string in origin
        """
        if origin == 'copy':
            target = self.sample
        else:
            target = self.org_sample

        sapwood = None
        for i, head in enumerate(self.headers):
            ins = self.p_naglowek.item(i, 0).text()
            if head == 'SapWood':
                sapwood = ins            # applied once the length is known
            elif head == 'DateBegin':
                target.setDateBegin(ins)        # keeps the year if not one
            elif head not in ['Length'] and ins not in ['---', 0]:
                target.set_meta(
                    head,
                    ins
                    )

        rowNum = self.p_dane.rowCount()
        colNum = self.p_dane.columnCount()
        measurements = []
        check = 'ok'
        redraw = 0
        for w in range(rowNum):
            for k in range(colNum):
                item = self.p_dane.item(w, k)
                try:
                    if int(item.text()) != 0 and str(item.text()).isdigit:
                        measurements.append(int(item.text()))
                        # if after notOk we find number there is something wrong
                        # and we neef to reread measuremnts to tabel
                        if check == 'notOk':
                            redraw = 1
                except:
                    check = 'notOk'

        target.update_measurements(measurements)
        if target is not self.sample:
            # the working copy already holds the sapwood count (kept in step
            # by przerysuj_wykres); bring it up to date and take it over
            self.odczytaj_dane()
            target.set_sapwood(self.sample.SapWood())
        # only a value the user changed is re-anchored to the new length;
        # otherwise ring edits keep the stored sapwood count
        elif sapwood is not None and sapwood != getattr(self, '_sw_shown',
                                                        sapwood):
            try:
                target.set_sapwood_index('' if sapwood == '---' else sapwood)
            except ValueError:
                pass                     # bad input: keep the stored value
        if redraw == 1:
            self.wpisz_pomiary()

    def dodaj_wartosc(self):
        kk = 0
        self.ile_wierszy = self.p_dane.rowCount()
        self.ile_kol = self.p_dane.columnCount()
        for wiersz in range(self.ile_wierszy):
            for kolumna in range(self.ile_kol):
                item = self.p_dane.item(wiersz, kolumna)
                if item is not None and item.isSelected() and kk == 0:
                    kk = 1
                    text, ok = QInputDialog.getText(
                        self, translate('EditWindow', 'Insert a ring'),
                        translate('EditWindow', 'Width in 1/100 mm:'))
                    if ok and text.strip().isdigit() and int(text) > 0:
                        measurements = self.sample.measurements()
                        measurements.insert((wiersz*10)+kolumna, int(text))
                        self.sample.update_measurements(measurements)
        self.wpisz_pomiary()
        self.przerysuj_wykres()

    def usun_wartosc(self):
        sel = self.selected[:]
        sel.reverse()
        meas = self.sample.measurements()
        for s in sel:
            if 0 <= int(s) < len(meas):
                del meas[int(s)]
        self.sample.update_measurements(meas)
        self.wpisz_pomiary()
        self.przerysuj_wykres()

    def wpisz_pomiary(self):
        # przygotowanie labelek poziomych dla tablicy z pomiarami
        self.w = len(self.sample.measurements()) // 10
        if len(self.sample.measurements()) % 10 > 0:
            self.w += 1
        i = 0
        self.ww = []
        while i < self.w:
            self.ww.append(str(i*10))
            i += 1
        self.p_dane.blockSignals(True)
        self.p_dane.clear()
        self.p_dane.setRowCount(self.w)
        self.p_dane.setVerticalHeaderLabels(self.ww)
        self.p_dane.setSortingEnabled(False)

        # Dodajemy wartosci pomiarow
        i = 0
        j = 0
        k = 0
        measurements = self.sample.measurements()
        while k < len(measurements):
            if j == 10:
                j = 0
                i += 1
            komorka = QTableWidgetItem(str(measurements[k]))
            komorka.setTextAlignment(Qt.AlignmentFlag.AlignRight
                                     | Qt.AlignmentFlag.AlignVCenter)
            self.p_dane.setItem(i, j, komorka)
            j += 1
            k += 1
        # uzupelniamy pozostale pola pustymi wartosciami
        while j % 10 != 0:
            komorka = QTableWidgetItem("")
            self.p_dane.setItem(i, j, komorka)
            j += 1
        self.p_dane.resizeColumnsToContents()
        self.p_dane.blockSignals(False)

    def podziel_wartosc(self):
        if len(self.selected) != 1:
            pass
        else:
            measurements = self.sample.measurements()
            pos = self.selected[0]
            self.divideWindow = okno_podzialu(measurements[pos], self)
            self.divideWindow.exec()
            if self.divideWindow.val0 is None:      # cancelled
                return
            measurements.pop(pos)
            measurements.insert(pos, self.divideWindow.val1)
            measurements.insert(pos, self.divideWindow.val0)
            self.sample.update_measurements(measurements)

            self.wpisz_pomiary()
            self.przerysuj_wykres()

    def polacz_wartosc(self):
        measurements = self.sample.measurements()
        i = len(measurements) - 1
        selectionRange = []
        newMeasurements = []
        while i > -1:
            if i in self.selected:
                selectionRange.append(measurements[i])
            elif i not in self.selected:
                if len(selectionRange) > 0:
                    newMeasurements.append(sum(selectionRange))
                    selectionRange = []
                newMeasurements.append(measurements[i])
            i -= 1
        if len(selectionRange) > 0:
            newMeasurements.append(sum(selectionRange))
        newMeasurements.reverse()
        self.sample.update_measurements(newMeasurements)

        self.wpisz_pomiary()
        self.przerysuj_wykres()

    def schowaj(self):
        self.odczytaj_dane()
        self.hide()

    def edytowana_kom_nagl(self):
        # neccessary to maintain user specific date, otherwise it will be
        # shuflled
        row = self.p_naglowek.currentRow()
        self.p_naglowek.blockSignals(True)
        if self.headers[row] in ['DateBegin', 'DateEnd'] and _intlike(
                self.p_naglowek.item(row, 0).text()):
            head_temp = self.headers[row]
            if head_temp == "DateBegin":
                self.sample.setDateBegin(
                    int(self.p_naglowek.item(row, 0).text()))
                it = QTableWidgetItem(str(self.sample.DateEnd()))
                self.p_naglowek.setItem(self.headers.index("DateEnd"), 0, it)
            if head_temp == "DateEnd":
                self.sample.setDateEnd(
                    int(self.p_naglowek.item(row, 0).text()))
                it = QTableWidgetItem(str(self.sample.DateBegin()))
                self.p_naglowek.setItem(self.headers.index("DateBegin"), 0, it)
        self.p_naglowek.blockSignals(False)
        self.przerysuj_wykres()


class okno_podzialu(QDialog):
    def __init__(self, value=0, parent=None):
        super(okno_podzialu, self).__init__(parent)

        # widths of the two new rings, None until OK is pressed
        self.val0 = self.val1 = None
        self.aa = str(value)
        self.setWindowTitle(translate('EditWindow', 'Divide a ring'))
        self.setMinimumWidth(320)

        self.s = QSlider(Qt.Orientation.Horizontal)
        self.s.setMinimum(1)
        self.s.setMaximum(int(self.aa))
        self.wart1 = QLabel("1")
        self.wart2 = QLabel(str(int(self.aa) - 1))
        self.lab = QLabel(translate(
            'EditWindow', 'Width of the ring: %s (1/100 mm)') % self.aa)
        self.ok = QPushButton(translate('EditWindow', 'OK'))
        self.ok.setObjectName('pushButton_ok')
        self.ok.setEnabled(int(self.aa) > 1)
        self.anuluj = QPushButton(translate('EditWindow', 'Cancel'))

        layout = QGridLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        layout.addWidget(self.lab, 0, 0, 1, 3)
        layout.addWidget(self.wart1, 1, 0)
        layout.addWidget(self.s, 1, 1)
        layout.addWidget(self.wart2, 1, 2)
        layout1 = QHBoxLayout()
        layout1.addStretch(1)
        layout1.addWidget(self.anuluj)
        layout1.addWidget(self.ok)
        layout.addLayout(layout1, 2, 0, 1, 3)
        self.setLayout(layout)
        theme.prepare(self)

        self.s.valueChanged.connect(self.uaktualnij)
        self.anuluj.clicked.connect(self.anulowanie)
        self.ok.clicked.connect(self.akceptuj)

    def uaktualnij(self):
        self.wart1.setText(str(self.s.value()))
        self.wart2.setText(str(int(self.aa) - self.s.value()))
        self.ok.setEnabled(self.s.value() < int(self.aa))

    def akceptuj(self):
        self.val0 = self.s.value()
        self.val1 = int(self.aa) - self.s.value()
        self.hide()

    def anulowanie(self):
        self.close()
