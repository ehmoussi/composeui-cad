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

from composeui_cad import Edge, Face, FaceGroup, Label, Vertex, read_step
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])

def run():
    model = read_step(sys.argv[1])
    widget = QtCadWidget()
    widget.resize(800, 600)
    widget.set_model(model)
    picks = []
    widget.clicked.connect(picks.append)
    widget.show()
    assert QTest.qWaitForWindowExposed(widget, 5000)

    try:
        widget.set_model(read_step(sys.argv[2]))
    except ValueError:
        pass
    else:
        raise AssertionError("Missing STEP file did not raise ValueError")

    def click_until_a_pick():
        for x in range(80, 800, 20):
            for y in range(60, 600, 8):
                picks.clear()
                QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
                if picks:
                    return picks[0]
        raise AssertionError("No click found the model")

    kept = [click_until_a_pick()]
    widget.set_groups(
        [FaceGroup([], "#ff0000", "#ff0000", model.list_edges(), model.list_vertices())]
    )
    widget.set_labels([Label("part", at=model.parts[0])])
    for pickable in ({"edges": True}, {"vertices": True}):
        widget.set_pickable(faces=False, **pickable)
        kept.append(click_until_a_pick())
    assert [type(pick.item) for pick in kept] == [Face, Edge, Vertex]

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


def test_qt_example_ends_without_a_leak_message() -> None:
    script = """
import gc
import runpy

from qtpy.QtCore import QThread, QTimer
from qtpy.QtWidgets import QApplication

run_application = QApplication.exec

def close_when_the_files_are_read():
    loaders = [item for item in gc.get_objects() if isinstance(item, QThread)]
    assert loaders
    if all(loader.isFinished() for loader in loaders):
        QApplication.processEvents()  # Give the last model to the window.
        print("The files are read")
        QApplication.quit()

def run_until_the_files_are_read(*_):
    timer = QTimer()
    timer.timeout.connect(close_when_the_files_are_read)
    timer.start(50)
    return run_application()

QApplication.exec = run_until_the_files_are_read
runpy.run_module("examples.qt_window", run_name="__main__")
"""
    result = subprocess.run(  # noqa: S603  # Fixed script and interpreter.
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "The files are read" in result.stdout, result.stdout + result.stderr
    assert "Error:" not in result.stdout, result.stdout
    assert "Traceback" not in result.stderr, result.stderr
    assert "nanobind: leaked" not in result.stderr, result.stderr
