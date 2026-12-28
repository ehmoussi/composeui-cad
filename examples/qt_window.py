"""Display STEP files. Press Space to switch the model and F to fit it in the view."""

from __future__ import annotations

import sys
from pathlib import Path

from qtpy.QtCore import QThread, Signal
from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import QApplication
from typing_extensions import override

from composeui_cad import CadModel, read_step
from composeui_cad.qtcadwidget import QtCadWidget

STEP_FILES = Path(__file__).resolve().parents[1] / "tests/data/step"


class Loader(QThread):
    """Read a STEP file on a thread, so that the window does not freeze."""

    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, path: Path) -> None:
        """Keep the path of the file to read."""
        super().__init__()
        self._path = path

    @override
    def run(self) -> None:
        """Read the file and send the model or the error to the thread of the window."""
        try:
            self.loaded.emit(read_step(self._path))
        except ValueError as error:
            self.failed.emit(str(error))


app = QApplication(sys.argv)
widget = QtCadWidget()
fit_shortcut = QShortcut(QKeySequence("F"), widget)
fit_shortcut.activated.connect(widget.fit_all)
widget.setWindowTitle("CAD viewer")
widget.resize(800, 600)
widget.selection_changed.connect(lambda selected_model: print("Selected model:", selected_model))  # noqa: T201
widget.show()

print("Qt platform:", app.platformName())  # noqa: T201

cad_models: list[CadModel] = []


def add_model(cad_model: CadModel) -> None:
    """Display the first model. Keep the others for the Space key."""
    cad_models.append(cad_model)
    if len(cad_models) == 1:
        widget.set_model(cad_model)


def switch_model() -> None:
    """Display the next model that is loaded."""
    if cad_models:
        cad_models.append(cad_models.pop(0))
        widget.set_model(cad_models[0])


switch_shortcut = QShortcut(QKeySequence("Space"), widget)
switch_shortcut.activated.connect(switch_model)

loaders = [Loader(STEP_FILES / name) for name in ("screw.step", "linkrods.step")]
for loader in loaders:
    loader.loaded.connect(add_model)
    loader.failed.connect(lambda message: print("Error:", message))  # noqa: T201
    loader.start()

exit_code = app.exec()
for loader in loaders:
    loader.wait()  # Qt aborts when a running thread is destroyed.
sys.exit(exit_code)
