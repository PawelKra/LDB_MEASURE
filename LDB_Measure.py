import logging
import os
import sys
from PyQt6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QMainWindow, QApplication

from ui_LDB_Measure import Ui_MainWindow
import classes
from config import ReadConfig
from respath import resource_path, user_config_file
from devices import Device
from user_decorators import UserDecorators
from panel_sample import PanelSample
from panel_places import PanelPlaces
from panel_attributes import PanelAttributes
from panel_measurements import PanelMeasurements
from panel_device import PanelDevice
from panel_chart import PanelChart
from panel_compare import PanelCompare
from panel_edges import PanelEdges
from panel_recovery import PanelRecovery
from sett_window import SettWindow
import crash_guard
import dialogs
import i18n
import theme

translate = QCoreApplication.translate


class LDB_Form(QMainWindow,
               UserDecorators,
               PanelSample,
               PanelPlaces,
               PanelAttributes,
               PanelMeasurements,
               PanelDevice,
               PanelChart,
               PanelCompare,
               PanelEdges,
               PanelRecovery,
               ):

    def __init__(self):
        super().__init__()

        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        # init simple database to store Sequence objects
        self.stack = classes.DataBase('s')
        # show stats of selected sample to others on chart
        self.show_stats = False
        # check if device is up, running and we can connect to it
        self.connected = False
        # trigger for knowing if device is open and user is measuring sample
        # if False all device panel is disabled
        self.opened = False
        # ring no. the user marked as the first sapwood ring in this session
        # (0 = not marked); lineEdit_sapwood shows the ring before it (the
        # last heartwood ring), which end_sequence turns into a ring count
        self.sapwood_beg = 0
        # is current sample is saved, and when close program, loose data
        self.saved = True
        # settings read from the user's writable config dir (see respath.py);
        # absent on a fresh install -> ReadConfig falls back to safe defaults
        self.setts = ReadConfig(user_config_file())
        # list with order of samples in tableWidget_measures
        self.order = []
        # list with path to test case sample files
        self.test_samples = []  # using only on testing
        self.testrun = False  # trigger for testing, exceptions are ommited
        # offset to add to sample measurements to avoid crossing on chart
        self.offset = 1
        # set default catalogs for start
        self.ui.lineEdit_cat_means.setText(self.setts.def_cat)
        self.ui.lineEdit_cat_samples.setText(self.setts.def_cat)

        # setup counter device
        self.dev = Device(self.setts)

        self.ui.pushButton_new_sample.clicked.connect(self.new_sample)
        self.ui.pushButton_load_sample.clicked.connect(self.load_samples)
        self.ui.pushButton_save_sample.clicked.connect(self.save_sample)
        self.ui.tableWidget_meas.itemSelectionChanged.connect(
                                                self.redraw_chart)
        self.ui.pushButton_choose_dir.clicked.connect(self.choose_dir)
        self.ui.pushButton_settings.clicked.connect(self.show_settings)

        self.ui.pushButton_new_sequence.clicked.connect(self.new_sequence)
        self.ui.pushButton_continue_sequence.clicked.connect(
                                                self.continue_sequence)
        self.ui.pushButton_delete_sequence.clicked.connect(
                                                self.delete_sequences)
        self.ui.pushButton_cor_selected.clicked.connect(
                                                self.correlate_sequences)
        self.ui.pushButton_mean_selected.clicked.connect(self.create_mean)
        self.ui.pushButton_read_measure.clicked.connect(self.read_measure)
        self.ui.pushButton_sapwood_beg.clicked.connect(self.set_sapwood)
        self.ui.pushButton_delete_measure.clicked.connect(
                                                self.delete_last_measure)
        self.ui.pushButton_end_measures.clicked.connect(self.end_sequence)
        self.ui.pushButton_clean.clicked.connect(self.clean)
        self.ui.pushButton_reconnect.clicked.connect(self.reconnect_counter)
        self.ui.pushButton_position.clicked.connect(self.confirm_position)

        self.ui.tableWidget_meas.cellChanged.connect(self.sync_twmeas_to_db)
        self.ui.widget.canvas.mpl_connect(
                                        'button_press_event', self.mouseClick)
        self.ui.tableWidget_attr.cellChanged.connect(self.mark_unsaved)
        self.ui.lineEdit_sapwood.textChanged.connect(self.recovery_later)
        self.ui.lineEdit_sapwood.returnPressed.connect(
            self.ui.pushButton_read_measure.setFocus)
        for widget in (self.ui.pushButton_read_measure,
                       self.ui.tableWidget_meas, self.ui.tableWidget_attr,
                       self.ui.lineEdit_sapwood):
            widget.installEventFilter(self)

        theme.prepare(self)
        theme.muted(self.ui.label_unit)
        self.init_edges()
        self.init_compare()
        self.init_recovery()
        # the rows are named R1, M1, ...; the names of the attributes are
        self.ui.tableWidget_meas.verticalHeader().hide()
        # not hide(): a hidden header does not stretch its column
        self.ui.tableWidget_attr.horizontalHeader().setFixedHeight(0)
        self.ui.textEdit_meas.setFont(theme.tabular(theme.base_font()))

        # initialize all structures and set program ready to go
        self.new_sample()
        if self.setts.loaded:
            self.ui.statusbar.showMessage(
                translate('LDB_Form', 'Ready to work!'))
        else:
            # fresh install: no counter port / device type set yet
            self.ui.statusbar.showMessage(translate(
                'LDB_Form',
                'No settings found - open Settings to set the counter '
                'port / device type'))

    # PanelMeasurements.keyPressEvent sits after QWidget in the MRO, so it never
    # runs on its own; bind it here so the F3/F4/Space/arrow shortcuts work.
    keyPressEvent = PanelMeasurements.keyPressEvent

    def eventFilter(self, obj, event):
        '''Keep the keys of a measuring session working when the focus sits
        in a table, in the sapwood field or on the read button: there Space
        would open a cell editor or type a space, and the ring would be
        added to the next one.'''
        if event.type() != QEvent.Type.KeyPress or not self.opened:
            return super().eventFilter(obj, event)
        read_button = obj is self.ui.pushButton_read_measure
        if event.key() == Qt.Key.Key_Space and not read_button:
            if not event.isAutoRepeat():
                self.read_measure()
            return True
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down) and read_button:
            self.keyPressEvent(event)
            return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        if self.opened:
            dialogs.warn(
                self, translate('LDB_Form', 'Series not finished'),
                translate('LDB_Form',
                          'The series %s is still being measured. Press End '
                          'series first, then close the program.')
                % self.opened.KeyCode())
            event.ignore()
        elif self.may_drop_sample():
            self.close_recovery()
            event.accept()
        else:
            event.ignore()

    @UserDecorators.should_be_closed
    def show_settings(self):
        '''Show setting window where user can edit default dir, choose
        counter device, and set impulse/mm acordingly. There is also option
        to set headers for fh attributes if there is need to put some attribs
        in this file. Attributes can be saved only in fh file, other formats
        dont support metadata
        '''
        old = (self.setts.dev, self.setts.port)
        old_cat, old_headers = self.setts.def_cat, list(self.setts.headers)
        settwnd = SettWindow(self.setts, self)
        settwnd.exec()
        if not settwnd.overwritten:
            return
        # the series on the list stay; only what changed is taken over
        if self.setts.def_cat != old_cat:
            self.ui.lineEdit_cat_means.setText(self.setts.def_cat)
            self.ui.lineEdit_cat_samples.setText(self.setts.def_cat)
        if self.setts.headers != old_headers:
            self.reset_tW_attr(keep=self.attributes(old_headers))
        if (self.setts.dev, self.setts.port) != old or self.dev.status == 0:
            self.connect_counter()
        self.ui.statusbar.showMessage(
            translate('LDB_Form', 'New settings applied. The counter port is '
                                  'open.')
            if self.dev.status else
            translate('LDB_Form', 'New settings applied. The counter port '
                                  'could not be opened.'))


if __name__ == "__main__":
    # must be first: a frozen build re-executes this file in every
    # crossdate worker process (classes.crossdate_pairs) and without this it
    # would relaunch the whole GUI instead
    import multiprocessing
    multiprocessing.freeze_support()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = QApplication(sys.argv)
    app.setOrganizationName('LDB')
    app.setApplicationName('LDB_Measure')
    app.setWindowIcon(QIcon(resource_path('ikonki/app.png')))
    theme.apply(app)
    # before any window exists: widgets take their texts when built
    i18n.install(app, ReadConfig(user_config_file()).lang)

    # ship our own monospace so the crossdate report renders the same on a
    # machine that has no "Monospace" family installed
    font_file = resource_path('Monospace.ttf')
    if os.path.isfile(font_file):
        from PyQt6.QtGui import QFontDatabase
        QFontDatabase.addApplicationFont(font_file)

    crash_guard.install()
    form = LDB_Form()
    form.show()
    QTimer.singleShot(0, form.offer_recovery)
    app.exec()
    sys.exit(0)
