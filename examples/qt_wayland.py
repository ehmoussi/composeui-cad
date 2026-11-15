from __future__ import annotations

import sys
from pathlib import Path

from qtpy.QtWidgets import QApplication

from composeui_cad import check_step_path
from composeui_cad.qteglcadwidget import QtEglCadWidget

root = Path(__file__).resolve().parents[1]


app = QApplication(sys.argv)
widget = QtEglCadWidget()
widget.setWindowTitle("Experimental Wayland CAD viewer")
widget.resize(800, 600)
widget.selection_changed.connect(lambda model: print("Selected model:", model))  # noqa: T201

model_path = Path(__file__).resolve().parents[1] / "tests/data/step/screw.step"
widget.set_model(check_step_path(model_path))
widget.show()

sys.exit(app.exec())
