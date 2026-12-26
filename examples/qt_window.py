"""Display STEP files. Press Space to switch the model and F to fit it in the view."""

from __future__ import annotations

import sys
from itertools import cycle
from pathlib import Path

from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import QApplication

from composeui_cad import check_step_path
from composeui_cad.qtcadwidget import QtCadWidget

STEP_FILES = Path(__file__).resolve().parents[1] / "tests/data/step"

app = QApplication(sys.argv)
widget = QtCadWidget()
fit_shortcut = QShortcut(QKeySequence("F"), widget)
fit_shortcut.activated.connect(widget.fit_all)
widget.setWindowTitle("CAD viewer")
widget.resize(800, 600)
widget.selection_changed.connect(lambda selected_model: print("Selected model:", selected_model))  # noqa: T201
widget.show()
screw_model = check_step_path(STEP_FILES / "screw.step")
linkrods_model = check_step_path(STEP_FILES / "linkrods.step")
widget.set_model(screw_model)

print("Qt platform:", app.platformName())  # noqa: T201

models = cycle((linkrods_model, screw_model))


def switch_model() -> None:
    widget.set_model(next(models))


switch_shortcut = QShortcut(QKeySequence("Space"), widget)
switch_shortcut.activated.connect(switch_model)


sys.exit(app.exec())
