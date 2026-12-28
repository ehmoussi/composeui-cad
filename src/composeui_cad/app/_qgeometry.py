"""Qt widget of the view: a CAD widget under its title and its buttons. It loads OpenGL."""

from __future__ import annotations

from typing import TYPE_CHECKING

from qtpy.QtCore import QRectF, Qt, Signal
from qtpy.QtGui import QColor, QImage, QPainter, QPalette
from qtpy.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from composeui_cad.qtcadwidget import QtCadWidget

if TYPE_CHECKING:
    from composeui_cad.viewer import FacePick

_MINIMUM_WIDTH = 200
_IMAGE_SCALE = 2
# How far the text is from the pointer, in pixels
_HOVER_GAP = 12


class QGeometry(QWidget):
    """A title and buttons above a ``QtCadWidget``.

    It repeats the signals of the CAD widget, so that ``blockSignals`` blocks them too.
    """

    clicked = Signal(object)
    hovered = Signal(object)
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
        # Not a tool tip: some Wayland compositors leave its window on the screen.
        self._hover_label = QLabel(self.canvas)
        self._hover_label.setTextFormat(Qt.TextFormat.PlainText)
        self._hover_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._hover_label.setFrameShape(QFrame.Shape.Box)
        self._hover_label.setMargin(4)
        self._hover_label.setAutoFillBackground(True)
        self._hover_label.setBackgroundRole(QPalette.ColorRole.ToolTipBase)
        self._hover_label.setForegroundRole(QPalette.ColorRole.ToolTipText)
        self._hover_label.hide()
        self._layout = layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(self.header)
        layout.addWidget(self.canvas)
        layout.addStretch()  # The canvas has its height: the title stays on it.
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.canvas.hovered.connect(self._forget_hover)
        for name in (
            "clicked",
            "hovered",
            "camera_moved",
            "initialization_failed",
            "rendering_failed",
        ):
            getattr(self.canvas, name).connect(getattr(self, name))

    def _forget_hover(self, pick: FacePick | None) -> None:
        # A call: the signals of this widget are blocked while code changes the view.
        if pick is None:
            self._hover_label.hide()

    def show_hover_text(self, text: str) -> None:
        """Show a text beside the pointer, or hide it if it is empty."""
        label, pointer = self._hover_label, self.canvas.pointer
        if text == "" or pointer is None:
            label.hide()
            return
        label.setText(text)
        label.adjustSize()
        room = self.canvas.size() - label.size()
        x, y = (
            # After the pointer, or before it at the far edge
            max(0, int(at + _HOVER_GAP if at + _HOVER_GAP <= space else at - _HOVER_GAP - size))
            for at, space, size in (
                (pointer.x(), room.width(), label.width()),
                (pointer.y(), room.height(), label.height()),
            )
        )
        label.move(x, y)
        label.show()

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
