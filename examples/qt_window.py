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
model = check_step_path("tests/data/step/linkrods.step")
widget.set_model(model)

print("Qt platform:", app.platformName())
print("Native window ID:", int(widget.winId()))

sys.exit(app.exec())
