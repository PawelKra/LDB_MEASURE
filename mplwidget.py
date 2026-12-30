from PyQt6.QtWidgets import QWidget, QVBoxLayout, QSizePolicy
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.backends.backend_qtagg import NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure


class MplCanvas(FigureCanvas):
    """Class to represent the FigureCanvas widget"""

    # room around the axes for labels, in pixels: left, right, top, bottom
    MARGINS = (58, 46, 20, 46)

    def __init__(self):
        self.fig = Figure()
        self.ax = self.fig.add_subplot(111)
        FigureCanvas.__init__(self, self.fig)
        FigureCanvas.setSizePolicy(self,
                                   QSizePolicy.Policy.Expanding,
                                   QSizePolicy.Policy.Expanding)
        FigureCanvas.updateGeometry(self)
        self.mpl_connect('resize_event', lambda event: self.fit_margins())

    def fit_margins(self):
        """Keep the margins the same size in pixels, so labels are neither
        cut in a small window nor lost in a large one."""
        width, height = self.fig.get_size_inches() * 100
        left, right, top, bottom = self.MARGINS
        if width > left + right + 20 and height > top + bottom + 20:
            self.ax.set_position([
                left / width, bottom / height,
                1 - (left + right) / width, 1 - (top + bottom) / height])


class MplWidget(QWidget):
    """Widget defined in Qt Designer"""
    def __init__(self, parent=None):
        QWidget.__init__(self, parent)
        self.canvas = MplCanvas()
        self.vbl = QVBoxLayout()
        self.vbl.setContentsMargins(0, 0, 0, 0)
        self.vbl.setSpacing(0)
        self.ntb = NavigationToolbar(self.canvas, self, coordinates=False)
        self.vbl.addWidget(self.canvas)
        self.vbl.addWidget(self.ntb)
        self.setLayout(self.vbl)
