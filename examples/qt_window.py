"""Display STEP files. Press Space to switch the model, F to fit it, and click a face."""

from __future__ import annotations

import sys
from pathlib import Path

from qtpy.QtCore import QThread, Signal
from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import QApplication
from typing_extensions import override

import composeui_cad as cad

ROOT = Path(__file__).resolve().parents[1]
STEP_FILES = [
    ROOT / "examples/shaft_support.step",
    ROOT / "tests/data/step/screw.step",
    ROOT / "tests/data/step/linkrods.step",
]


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
            self.loaded.emit(cad.read_step(self._path))
        except ValueError as error:
            self.failed.emit(str(error))


def print_pick(pick: cad.Pick) -> None:
    """Tell where the user clicked."""
    print("Clicked", pick.item, "at", pick.point)  # noqa: T201


def print_error(message: str) -> None:
    """Tell why a file cannot be read."""
    print("Error:", message)  # noqa: T201


app = QApplication(sys.argv)
widget = cad.QtCadWidget()
fit_shortcut = QShortcut(QKeySequence("F"), widget)
fit_shortcut.activated.connect(widget.fit_all)
widget.setWindowTitle("CAD viewer")
widget.resize(800, 600)
widget.clicked.connect(print_pick)
widget.show()

print("Qt platform:", app.platformName())  # noqa: T201

cad_models: list[cad.CadModel] = []


def add_model(cad_model: cad.CadModel) -> None:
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

loaders = [Loader(path) for path in STEP_FILES]
for loader in loaders:
    loader.loaded.connect(add_model)
    loader.failed.connect(print_error)
    loader.start()

exit_code = app.exec()
for loader in loaders:
    loader.wait()  # Qt aborts when a running thread is destroyed.
# PySide keeps the class `Loader`, and so the variables of this file, until Python ends. The models
# must go before that: nanobind reports those that are left as leaks.
cad_models.clear()
sys.exit(exit_code)
