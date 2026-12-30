from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QDialog, QTableWidgetItem, QInputDialog, \
    QFileDialog
from ui_LDB_Settings import Ui_Dialog
import dialogs
import i18n
import theme

translate = QCoreApplication.translate


class SettWindow(QDialog):
    def __init__(self, setts, parent=None):
        super().__init__(parent)

        self.overwritten = False
        self.ui = Ui_Dialog()
        self.ui.setupUi(self)
        self.setts = setts  # settings readed file in config class

        # set values from config
        self.ui.g_sample_lineEdit.setText(self.setts.def_cat)
        self.ui.lineEdit_com.setText(self.setts.port)
        self.ui.lineEdit_imp.setText(str(self.setts.impulses))
        if self.setts.dev == 'wo':
            self.ui.comboBox_device.setCurrentIndex(0)
        elif self.setts.dev == 'pi':
            self.ui.comboBox_device.setCurrentIndex(1)
        else:                           # not chosen yet
            self.ui.comboBox_device.setPlaceholderText(
                translate('SettWindow', 'Choose the counter'))
            self.ui.comboBox_device.setCurrentIndex(-1)

        # language: 'auto' first, then every shipped language by its own name
        cb = self.ui.comboBox_lang
        cb.addItem(translate('SettWindow', 'System default'),
                   i18n.AUTO)
        for code, label in i18n.LANGUAGES:
            cb.addItem(label, code)
        cb.setCurrentIndex(max(0, cb.findData(self.setts.lang)))

        self.update_tw_header()

        self.ui.pushButton_defdir.clicked.connect(self.choose_dir)
        self.ui.pushButton_ok.clicked.connect(self.write_changes)
        self.ui.pushButton_cancel.clicked.connect(self.close)
        self.ui.g_addDefPol.clicked.connect(self.add_definition)
        self.ui.g_delDefPol.clicked.connect(self.del_definition)
        self.ui.g_upDefPol.clicked.connect(self.move_one_up)
        self.ui.g_downDefPol.clicked.connect(self.move_one_down)
        self.ui.g_lastDefPol.clicked.connect(self.move_to_bottom)
        self.ui.g_firstDefPol.clicked.connect(self.move_to_top)

        theme.prepare(self)
        theme.muted(self.ui.label_lang)
        theme.muted(self.ui.label_hdr)

    def update_tw_header(self):
        # syncs tw_headers with setts.def_headers
        self.ui.tableWidget_headers.blockSignals(True)
        self.ui.tableWidget_headers.clear()
        self.ui.tableWidget_headers.setColumnCount(1)
        self.ui.tableWidget_headers.setHorizontalHeaderLabels(
            [translate('SettWindow', 'Attribute')])
        self.ui.tableWidget_headers.setRowCount(len(self.setts.headers)-2)
        self.ui.tableWidget_headers.horizontalHeader().setStretchLastSection(
            True)
        self.ui.tableWidget_headers.verticalHeader().hide()

        for i, it in enumerate(self.setts.headers[2:]):
            twi = QTableWidgetItem(it)
            self.ui.tableWidget_headers.setItem(i, 0, twi)

        self.ui.tableWidget_headers.blockSignals(False)

    def add_definition(self, text=False):
        if text is False:
            qtext, ok = QInputDialog.getText(
                self, translate('SettWindow', 'Value'),
                translate('SettWindow', 'Attribute Name:'))
            text = str(qtext)
        if text != '':
            rowcnt = self.ui.tableWidget_headers.rowCount()
            self.ui.tableWidget_headers.blockSignals(True)
            twi = QTableWidgetItem(text)
            self.ui.tableWidget_headers.setRowCount(rowcnt+1)
            self.ui.tableWidget_headers.setItem(rowcnt, 0, twi)
            self.ui.tableWidget_headers.blockSignals(False)

    def del_definition(self, text=False):
        rowcnt = self.ui.tableWidget_headers.rowCount()
        self.ui.tableWidget_headers.blockSignals(True)
        removed = 0
        itr = [x for x in range(0, rowcnt)]
        itr.reverse()

        for i in itr:
            it = self.ui.tableWidget_headers.item(i, 0)
            if it.isSelected() or it.text() == text:
                self.ui.tableWidget_headers.removeRow(i)
                removed += 1

        self.ui.tableWidget_headers.setRowCount(rowcnt-removed)
        self.ui.tableWidget_headers.blockSignals(False)

    def move_one_up(self, text=False):
        rowcnt = self.ui.tableWidget_headers.rowCount()
        self.ui.tableWidget_headers.blockSignals(True)
        for i in range(1, rowcnt):
            it = self.ui.tableWidget_headers.item(i, 0)
            if it.isSelected() or it.text() == text:
                txt0 = self.ui.tableWidget_headers.item(i-1, 0).text()
                twi = QTableWidgetItem(it.text())
                self.ui.tableWidget_headers.setItem(i-1, 0, twi)
                twi = QTableWidgetItem(txt0)
                self.ui.tableWidget_headers.setItem(i, 0, twi)

        self.ui.tableWidget_headers.blockSignals(False)

    def move_one_down(self, text=False):
        rowcnt = self.ui.tableWidget_headers.rowCount()
        self.ui.tableWidget_headers.blockSignals(True)
        for i in range(0, rowcnt-1):
            it = self.ui.tableWidget_headers.item(i, 0)
            if it.isSelected() or it.text() == text:
                txt0 = self.ui.tableWidget_headers.item(i+1, 0).text()
                twi = QTableWidgetItem(it.text())
                self.ui.tableWidget_headers.setItem(i+1, 0, twi)
                twi = QTableWidgetItem(txt0)
                self.ui.tableWidget_headers.setItem(i, 0, twi)

        self.ui.tableWidget_headers.blockSignals(False)

    def move_to_top(self, text=''):
        rowcnt = self.ui.tableWidget_headers.rowCount()
        self.ui.tableWidget_headers.blockSignals(True)
        for i in range(1, rowcnt):
            it = self.ui.tableWidget_headers.item(i, 0)
            if it.isSelected() or it.text() == text:
                txt0 = self.ui.tableWidget_headers.item(0, 0).text()
                twi = QTableWidgetItem(it.text())
                self.ui.tableWidget_headers.setItem(0, 0, twi)
                twi = QTableWidgetItem(txt0)
                self.ui.tableWidget_headers.setItem(i, 0, twi)

        self.ui.tableWidget_headers.blockSignals(False)

    def move_to_bottom(self, text=''):
        rowcnt = self.ui.tableWidget_headers.rowCount()
        self.ui.tableWidget_headers.blockSignals(True)
        for i in range(0, rowcnt-1):
            it = self.ui.tableWidget_headers.item(i, 0)
            if it.isSelected() or it.text() == text:
                txt0 = self.ui.tableWidget_headers.item(rowcnt-1, 0).text()
                twi = QTableWidgetItem(it.text())
                self.ui.tableWidget_headers.setItem(rowcnt-1, 0, twi)
                twi = QTableWidgetItem(txt0)
                self.ui.tableWidget_headers.setItem(i, 0, twi)
        self.ui.tableWidget_headers.blockSignals(False)

    def write_changes(self, trun=False):
        impulses = self.ui.lineEdit_imp.text().strip()
        if not impulses.isdigit() or int(impulses) == 0:
            dialogs.warn(
                self, translate('SettWindow', 'Impulses per mm'),
                translate('SettWindow',
                          'Impulses per mm: "%s" is not a whole number '
                          'greater than zero.') % impulses)
            self.ui.lineEdit_imp.setFocus()
            return
        if self.ui.comboBox_device.currentIndex() >= 0:
            self.setts.dev = self.ui.comboBox_device.currentText()[:2]
        self.setts.port = self.ui.lineEdit_com.text().strip()
        self.setts.impulses = int(impulses)
        self.setts.def_cat = str(self.ui.g_sample_lineEdit.text())
        old_lang = self.setts.lang
        self.setts.lang = self.ui.comboBox_lang.currentData()

        rowcnt = self.ui.tableWidget_headers.rowCount()
        htemp = []
        for i in range(rowcnt):
            it = self.ui.tableWidget_headers.item(i, 0).text()
            if it != '':
                htemp.append(it)

        self.setts.headers = self.setts.headers[:2] + htemp
        if trun is False:
            self.setts.write_config()

            self.overwritten = True
            if self.setts.lang != old_lang:
                dialogs.message(
                    self, translate('SettWindow', 'Interface language'),
                    translate('SettWindow',
                              'The new language will be used after '
                              'LDB_Measure is restarted.'))
        self.close()

    def choose_dir(self):
        dir = str(QFileDialog.getExistingDirectory(
            self,
            translate('SettWindow', 'Choose Directory:'),
            self.setts.def_cat,
            QFileDialog.Option.ShowDirsOnly
            | QFileDialog.Option.DontResolveSymlinks
        ))
        if dir not in ['None', '', 'NULL']:
            self.ui.g_sample_lineEdit.setText(dir)

    def close(self):
        '''Hide window and abbandon all changes'''
        self.hide()
