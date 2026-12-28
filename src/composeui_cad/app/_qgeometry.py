"""Qt widget of the view: a CAD widget under its title and its buttons. It loads OpenGL."""

from __future__ import annotations

from qtpy.QtCore import QRectF, Qt, Signal
from qtpy.QtGui import QColor, QImage, QPainter
from qtpy.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QToolButton, QVBoxLayout, QWidget

from composeui_cad.qtcadwidget import QtCadWidget

_MINIMUM_WIDTH = 200
_IMAGE_SCALE = 2


class QGeometry(QWidget):
    """A title and buttons above a ``QtCadWidget``.

    It repeats the signals of the CAD widget, so that ``blockSignals`` blocks them too.
    """

    selection_changed = Signal(object)
    camera_moved = Signal()
    initialization_failed = Signal(str)
    rendering_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.save_image_button = QToolButton()
        self.save_image_button.setAutoRaise(True)
        self.header = QHBoxLayout()
        self.header.addWidget(self.title, 1)
        self.header.addWidget(self.save_image_button)
        self.canvas = QtCadWidget()
        self.canvas.setMinimumWidth(_MINIMUM_WIDTH)
        self._layout = layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.header)
        layout.addWidget(self.canvas)
        layout.addStretch()  # The canvas has its height: the title stays on it.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for name in (
            "selection_changed",
            "camera_moved",
            "initialization_failed",
            "rendering_failed",
        ):
            getattr(self.canvas, name).connect(getattr(self, name))

    def set_canvas_height(self, height: int) -> None:
        self.canvas.setFixedHeight(height)
        self._layout.setStretchFactor(self.canvas, 0)

    def fill(self, minimum_height: int) -> None:
        """Give the canvas all the height that the layout leaves."""
        self.canvas.setMinimumHeight(minimum_height)
        self.canvas.setMaximumHeight(16777215)  # Qt's own limit, which PySide does not export
        self._layout.setStretchFactor(self.canvas, 1)  # Before the stretch under it

    def image(self) -> QImage:
        """Return the title and the model on a white background, at twice their size."""
        model = self.canvas.image(_IMAGE_SCALE)
        title = self.title.text()
        margin = 2 * self.title.sizeHint().height() if title else 0
        image = QImage(
            self.canvas.width() * _IMAGE_SCALE,
            margin * _IMAGE_SCALE + self.canvas.height() * _IMAGE_SCALE,
            QImage.Format.Format_RGB32,
        )
        image.fill(QColor("white"))
        painter = QPainter(image)
        painter.scale(_IMAGE_SCALE, _IMAGE_SCALE)
        painter.setFont(self.title.font())
        painter.setPen(QColor("black"))
        text_place = QRectF(0, 0, self.canvas.width(), margin)
        painter.drawText(text_place, Qt.AlignmentFlag.AlignCenter, title)
        painter.drawImage(QRectF(0, margin, self.canvas.width(), self.canvas.height()), model)
        painter.end()
        return image
