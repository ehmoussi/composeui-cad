"""Simple cad viewer."""

from __future__ import annotations

import sys

from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import QApplication

from composeui_cad import check_step_path
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication(sys.argv)


widget = QtCadWidget()
fit_shortcut = QShortcut(QKeySequence("F"), widget)
fit_shortcut.activated.connect(widget.fit_all)
widget.setWindowTitle("CAD viewer")
widget.resize(800, 600)
widget.selection_changed.connect(lambda selected_model: print("Selected model:", selected_model))
widget.show()
screw_model = check_step_path("tests/data/step/screw.step")
linkrods_model = check_step_path("tests/data/step/linkrods.step")
widget.set_model(screw_model)

print("Qt platform:", app.platformName())
print("Native window ID:", int(widget.winId()))


def switch_model() -> None:
    global current_model
    current_model = linkrods_model if current_model is screw_model else screw_model
    widget.set_model(current_model)


current_model = screw_model
switch_shortcut = QShortcut(QKeySequence("Space"), widget)
switch_shortcut.activated.connect(switch_model)


sys.exit(app.exec())
