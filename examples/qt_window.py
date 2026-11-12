"""Simple cad viewer."""

import sys

from qtpy.QtWidgets import QApplication, QWidget

from composeui_cad import Viewer

app = QApplication(sys.argv)

widget = QWidget()
widget.setWindowTitle("CAD viewer")
widget.resize(800, 600)
widget.show()

viewer = Viewer(widget.winId())
viewer.redraw()

print("Qt platform:", app.platformName())
print("Native window ID:", int(widget.winId()))

sys.exit(app.exec())
