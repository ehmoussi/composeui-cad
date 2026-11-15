"""Check model lifetime when a Qt viewer is destroyed."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_model_released_after_failed_load_and_widget_destruction(tmp_path: Path) -> None:
    step_file = Path(__file__).parent / "data" / "step" / "screw.step"
    script = """
import sys

from qtpy.QtCore import QCoreApplication, QEvent, QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

from composeui_cad import check_step_path
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])

def run():
    model = check_step_path(sys.argv[1])
    widget = QtCadWidget()
    widget.resize(800, 600)
    widget.set_model(model)
    changes = []
    widget.selection_changed.connect(changes.append)
    widget.show()
    assert QTest.qWaitForWindowExposed(widget, 5000)

    try:
        widget.set_model(check_step_path(sys.argv[2]))
    except ValueError:
        pass
    else:
        raise AssertionError("Missing STEP file did not raise ValueError")

    for x in range(80, 800, 80):
        for y in range(60, 600, 60):
            QTest.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(x, y))
            if changes:
                break
        if changes:
            break
    assert changes == [model], "The original model was not selected"

    destroyed = []
    widget.destroyed.connect(lambda: destroyed.append(True))
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert destroyed, "The Qt widget was not destroyed"

run()
"""
    result = subprocess.run(  # noqa: S603  # Fixed script and interpreter; paths are arguments.
        [sys.executable, "-c", script, str(step_file), str(tmp_path / "missing.step")],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "nanobind: leaked" not in result.stderr, result.stderr
