"""Make the images of the documentation from the example app (`make screenshots`)."""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import composeui as cui
from qtpy.QtCore import QTimer
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

import composeui_cad as cad
from examples import composeui_app

if TYPE_CHECKING:
    from collections.abc import Callable

    from qtpy.QtGui import QImage, QPixmap
    from qtpy.QtWidgets import QWidget

IMAGES = Path(__file__).parent / "images"
MODEL = Path(composeui_app.__file__).with_name("shaft_support.step")
SIZE = (1200, 720)
WAIT_MS = 10
MAX_WAITS = 3000
#: The assembly that the app shows as chosen
CHOSEN = "left bearing"


def wait_until(condition: Callable[[], bool]) -> None:
    """Let the app work until the condition holds."""
    for _ in range(MAX_WAITS):
        if condition():
            return
        QTest.qWait(WAIT_MS)
    msg = "The app did not reach the state of the image"
    raise TimeoutError(msg)


def find_name(view: composeui_app.AppView, node: cui.TreePath) -> str | None:
    """Give the name of the assembly of a node."""
    model = view.geometry.cad_model
    return None if model is None else model.find_assemblies(node[-1])[0].name


def take_app(view: composeui_app.AppView) -> dict[str, QPixmap]:
    """Give the example app as it shows a file, then with an assembly chosen and measured."""
    failures: list[str] = []
    view.geometry.failed.connect(failures.append)
    window: QWidget = cast("Any", view.renderer).qt_object.window()
    window.resize(*SIZE)
    # The files of the repository, without those that a developer downloaded
    names = [path.stem for path in composeui_app.STEP_FILES if "vendors" not in path.parts]
    view.sidebar.files.nodes = [cui.TreeNode(name) for name in names]
    view.sidebar.files.selected = (MODEL.stem,)
    view.load_file((MODEL.stem,))
    wait_until(lambda: view.geometry.cad_model is not None and not view.loader.is_running)
    QTest.qWait(500)
    images = {"composeui-app.png": window.grab()}
    node = next(node for node in view.parts.expanded if find_name(view, node) == CHOSEN)
    view.parts.selected = node
    view.show_parts(node)
    wait_until(lambda: "Volume" in view.status.text)
    QTest.qWait(500)
    images["composeui-app-measure.png"] = window.grab()
    if failures:
        raise RuntimeError(failures[0])
    return images


def take_model() -> dict[str, QImage]:
    """Give the model alone, in the colors of its file."""
    widget = cad.QtCadWidget()
    failures: list[str] = []
    widget.initialization_failed.connect(failures.append)
    widget.rendering_failed.connect(failures.append)
    widget.resize(900, 560)
    widget.show()
    widget.set_model(cad.read_step(MODEL))
    QTest.qWait(500)
    image = widget.grabFramebuffer()
    widget.close()
    if failures:
        raise RuntimeError(failures[0])
    return {"shaft-support.png": image}


def main() -> None:
    """Run the example app, take the images, and write them once all of them are right."""
    views: list[composeui_app.AppView] = []
    images: dict[str, QImage | QPixmap] = {}
    errors: list[BaseException] = []

    def take() -> None:
        try:
            images.update(take_app(views[-1]))
            images.update(take_model())
        except BaseException as error:  # noqa: BLE001  # Do not raise across a Qt callback.
            errors.append(error)
        QApplication.exit(0)

    def build() -> composeui_app.AppView:
        views.append(composeui_app.AppView())
        return views[-1]

    run_application = QApplication.exec

    def run_and_take(*_args: object) -> int:
        QTimer.singleShot(1000, take)  # Qt drops a timer that starts before the application
        return run_application()

    with (
        patch.dict(os.environ, {"COMPOSEUI_BACKEND": "qt"}),
        patch.object(sys, "argv", sys.argv[:1]),
        patch.object(QApplication, "exec", run_and_take),
        patch.object(QApplication, "exec_", run_and_take, create=True),
        contextlib.suppress(SystemExit),
    ):
        cui.run(build_main_view=build, default_backend=cui.RendererType.QT)
    if errors:
        raise errors[0]
    if not images:
        msg = "The app ended before its images"
        raise RuntimeError(msg)
    IMAGES.mkdir(exist_ok=True)
    for name, image in images.items():
        if not image.save(str(IMAGES / name)):
            msg = f"Cannot write {name}"
            raise OSError(msg)


if __name__ == "__main__":
    main()
