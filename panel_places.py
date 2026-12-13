import os

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtWidgets import QFileDialog, QMessageBox

translate = QCoreApplication.translate


class PanelPlaces:
    def choose_dir(self):
        '''choose existing dir from disk to store means in it, update
        lineEdit_cat_means, and asks question to user if there should be
        created /R catalog in in to store measured sequences.
        '''
        d = QFileDialog()
        b = self.setts.def_cat
        dir_m = d.getExistingDirectory(
            self, translate('PanelPlaces', 'Choose directory:'), b, QFileDialog.Option.ShowDirsOnly
        )
        if dir_m in ['', None, 'None', 'NULL', '/']:
            return
        self.ui.lineEdit_cat_means.setText(dir_m)

        answ = QMessageBox.question(
            self, translate('PanelPlaces', 'Set sample dir'),
            translate('PanelPlaces', 'Create/set R catalog in Mean path?'),
            QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No)
        if answ == QMessageBox.StandardButton.Yes:
            dir_r = os.path.join(dir_m, 'R')
            if not os.path.exists(dir_r):
                os.makedirs(dir_r)
            self.ui.lineEdit_cat_samples.setText(dir_r)
        else:
            self.ui.lineEdit_cat_samples.setText(dir_m)

        self.ui.statusbar.showMessage(
            translate('PanelPlaces', 'Setup dirs for work'))
