"""Operations of the widget to measure, which need a display."""

from __future__ import annotations

import functools
import itertools
from pathlib import Path
from typing import TYPE_CHECKING

from qtpy.QtCore import QCoreApplication, QEvent, QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

import composeui_cad as cad
from scripts.measured_operations import Operation, main

if TYPE_CHECKING:
    from collections.abc import Callable

    from composeui_cad.qtcadwidget import QtCadWidget

STEP_FILES = Path(__file__).resolve().parents[1] / "tests/data/step"
SIZES = ((640, 480), (600, 440))
CALLS = 10
STEP = 7
EXPOSURE_TIMEOUT = 5000


def show_widget(model: cad.CadModel) -> QtCadWidget:
    """Show a model in a new widget, and wait for its first image."""
    widget = cad.QtCadWidget()
    widget.resize(*SIZES[0])
    widget.set_model(model)
    widget.show()
    if not QTest.qWaitForWindowExposed(widget, EXPOSURE_TIMEOUT):
        msg = "The display does not show the widget"
        raise RuntimeError(msg)
    widget.grabFramebuffer()
    return widget


def click(widget: QtCadWidget, place: QPoint) -> None:
    """Click a place of the widget."""
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)


def find_place(widget: QtCadWidget) -> QPoint:
    """Return a place where a click gives an item, because a click beside the model does less."""
    picks: list[cad.Pick] = []
    widget.clicked.connect(picks.append)
    places = itertools.product(range(100, 500, STEP), range(100, 400, STEP))
    for x, y in places:
        click(widget, QPoint(x, y))
        if picks:
            widget.clicked.disconnect(picks.append)
            return QPoint(x, y)
    msg = "No click gives an item of the model"
    raise RuntimeError(msg)


def list_operations() -> dict[str, Operation]:
    """Return the operations. Most of them use one widget, which stays open."""
    model = cad.read_step(STEP_FILES / "assembly.step")
    widget = show_widget(model)
    sizes = itertools.cycle(SIZES)
    colors = itertools.cycle(("#ff0000", "#0000ff"))

    def open_and_close() -> None:
        other = show_widget(model)
        other.close()
        other.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    @functools.cache
    def find_item(*, faces: bool, edges: bool) -> QPoint:
        widget.set_pickable(faces=faces, edges=edges)
        return find_place(widget)

    def click_item(*, faces: bool, edges: bool) -> Callable[[], object]:
        place = find_item(faces=faces, edges=edges)
        return lambda: click(widget, place)

    def color_faces() -> None:
        widget.set_groups([cad.FaceGroup(model.faces[:3], next(colors), "#00ff00")])
        widget.grabFramebuffer()

    def resize() -> None:
        widget.resize(*next(sizes))
        QCoreApplication.processEvents()
        widget.grabFramebuffer()

    def repeat(call: Callable[[], object], calls: int = CALLS) -> Operation:
        return Operation(lambda: call, calls)

    return {
        "open and close the widget": repeat(open_and_close, calls=2),
        "draw an image": repeat(widget.grabFramebuffer),
        "click a face": Operation(lambda: click_item(faces=True, edges=False), CALLS),
        "click an edge": Operation(lambda: click_item(faces=False, edges=True), CALLS),
        "color faces": repeat(color_faces),
        "resize the widget": repeat(resize),
    }


if __name__ == "__main__":
    application = QApplication([])
    main(list_operations)
