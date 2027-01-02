"""Tests of the Qt widget, with a real window."""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock, patch

import pytest
from qtpy.QtCore import QCoreApplication, QEvent, QPoint, QPointF, QRect, Qt, QThread, Signal
from qtpy.QtGui import (
    QColor,
    QMouseEvent,
    QOffscreenSurface,
    QOpenGLContext,
    QPalette,
    QSurfaceFormat,
    QWheelEvent,
)
from qtpy.QtTest import QTest
from typing_extensions import override

import composeui_cad
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget
from composeui_cad.viewer import FaceGroup, Pick, ViewerInvalidError
from tests.approx import approx
from tests.images import count_red, find_top_dot
from tests.mouse import check_upright, move_mouse, project, rest_mouse
from tests.native_context import NATIVE_CONTEXT, get_native_context
from tests.preload import add_shim

if TYPE_CHECKING:
    from collections.abc import Callable

    from pytestqt.qtbot import QtBot
    from qtpy.QtGui import QImage

    from composeui_cad import CadModel
    from composeui_cad._up_axis import UpAxis
    from composeui_cad.viewer import Vector


SCREW_STEP_FILE = Path(__file__).parent / "data" / "step" / "screw.step"
ASSEMBLY_STEP_FILE = Path(__file__).parent / "data" / "step" / "assembly.step"
LINKRODS_STEP_FILE = Path(__file__).parent / "data" / "step" / "linkrods.step"
ANTENNA_STEP_FILE = Path(__file__).parent / "data" / "step" / "antenna.step"
LOOSE_EDGE_STEP_FILE = Path(__file__).parent / "data" / "step" / "loose_edge.step"
FLAT_FACE_STEP_FILE = Path(__file__).parent / "data" / "step" / "flat_face.step"
LINUX_ONLY = pytest.mark.skipif(sys.platform != "linux", reason="Uses EGL or LD_PRELOAD")


def _click_model(widget: QtCadWidget) -> QPoint:
    """Click the widget until the click finds a face, and return the place."""
    picks: list[Pick] = []
    widget.clicked.connect(picks.append)
    try:
        for x in range(40, widget.width(), 60):
            for y in range(30, widget.height(), 45):
                QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
                if picks:
                    return QPoint(x, y)
    finally:
        widget.clicked.disconnect(picks.append)
    pytest.fail("No click found the model")


@LINUX_ONLY
@pytest.mark.skipif(
    os.environ.get("QT_QPA_PLATFORM") == "wayland", reason="Checks Qt platforms that need X11"
)
@pytest.mark.parametrize(
    ("platform", "integration", "problem"),
    [
        # The widget module selects EGL when the application does not choose.
        ("xcb", "", ""),
        ("xcb", "xcb_glx", "did not provide one"),
        ("xcb", "none", "could not create an OpenGL context"),
        # Qt recreates the context while it shows this widget.
        ("offscreen", "", "did not provide one"),
    ],
)
def test_unusable_context_is_reported_once_per_attempt(
    platform: str, integration: str, problem: str
) -> None:
    script = """
import os, sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
platform, integration, problem = sys.argv[2:]
os.environ.pop("QT_XCB_GL_INTEGRATION", None)
if integration:
    os.environ["QT_XCB_GL_INTEGRATION"] = integration
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])
widget = QtCadWidget()
errors = []
widget.initialization_failed.connect(errors.append)
widget.resize(400, 300)

def paint():
    widget.show()
    assert QTest.qWaitForWindowExposed(widget, 5000)
    widget.repaint()
    app.processEvents()
    # The offscreen platform calls paintGL() only for an explicit framebuffer request.
    widget.grabFramebuffer()

paint()
if not problem:
    assert errors == [], errors
    assert widget.initialization_error is None
    assert widget._viewer is not None
else:
    assert len(errors) == 1, errors
    message = errors[0]
    assert f"Qt's {platform} platform {problem}" in message, message
    named = f"QT_XCB_GL_INTEGRATION is {integration!r}"
    assert (named in message) is (platform == "xcb"), message
    assert widget.initialization_error == message
    widget.retry_initialization()
    paint()
    assert errors == [message] * 2, errors
    widget.close()
    assert widget.initialization_error is None
    paint()
    assert errors == [message] * 3, errors
widget.close()
"""
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = platform
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Qt selects its integration once per process.
        [sys.executable, "-c", script, package_root, platform, integration, problem],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@LINUX_ONLY
@pytest.mark.skipif(
    os.environ.get("QT_QPA_PLATFORM") == "wayland", reason="Checks Qt's xcb platform"
)
@pytest.mark.parametrize("imported", ["before_application", "after_application", "too_late"])
def test_widget_module_must_be_imported_before_other_opengl_widgets(imported: str) -> None:
    script = """
import os, sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
imported = sys.argv[2]
# An empty value must not prevent the use of EGL.
os.environ["QT_XCB_GL_INTEGRATION"] = ""
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QMainWindow
if imported == "before_application":
    import composeui_cad.qtcadwidget

app = QApplication([])
if imported == "after_application":
    import composeui_cad.qtcadwidget
window = QMainWindow()
window.resize(400, 300)
QOpenGLWidget(window).hide()
window.show()
assert QTest.qWaitForWindowExposed(window, 5000)

from composeui_cad.qtcadwidget import QtCadWidget
widget = QtCadWidget()
window.setCentralWidget(widget)
app.processEvents()
widget.grabFramebuffer()
error = widget.initialization_error
if imported == "too_late":
    assert error is not None
    assert "did not provide one. Import composeui_cad.qtcadwidget before" in error, error
else:
    assert error is None, error
    assert widget._viewer is not None
window.close()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Qt selects its integration once per process.
        [sys.executable, "-c", script, package_root, imported],
        env={**os.environ, "QT_QPA_PLATFORM": "xcb"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="Only Qt for Windows has its own OpenGL")
def test_software_opengl_of_qt_is_reported() -> None:
    # Qt loads another library than OCCT, which then finds no context.
    script = """
import sys
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad import QtCadWidget, read_step

app = QApplication([])
widget = QtCadWidget()
errors = []
widget.initialization_failed.connect(errors.append)
widget.set_model(read_step(sys.argv[1]))
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
widget.grabFramebuffer()
assert len(errors) == 1, errors
assert "requires a WGL context" in errors[0], errors
assert "QT_OPENGL" in errors[0], errors
widget.close()
"""
    result = subprocess.run(  # noqa: S603  # Qt selects its OpenGL library once per process.
        [sys.executable, "-c", script, str(SCREW_STEP_FILE)],
        env={**os.environ, "QT_OPENGL": "software"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_model_can_be_clicked_after_close_and_reopen(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    places: list[QPoint] = []
    for _ in range(2):
        with qtbot.wait_exposed(widget):
            widget.show()
        places.append(_click_model(widget))
        widget.close()
    assert places[0] == places[1]


def _drawn_model(widget: QtCadWidget) -> tuple[QImage, QRect]:
    """Return the rendered image and the bounds of the pixels that differ from the background."""
    image = widget.grabFramebuffer()
    background = image.pixel(0, 0)
    points = [
        (x, y)
        for x in range(0, image.width(), 2)
        for y in range(0, image.height(), 2)
        if image.pixel(x, y) != background
    ]
    assert points
    columns, rows = zip(*points)
    return image, QRect(QPoint(min(columns), min(rows)), QPoint(max(columns), max(rows)))


class _Loader(QThread):
    loaded = Signal(object)

    @override
    def run(self) -> None:
        self.loaded.emit(read_step(SCREW_STEP_FILE))


def test_model_read_on_a_thread_is_displayed(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    with qtbot.wait_exposed(widget):
        widget.show()
    loader = _Loader()
    loader.loaded.connect(widget.set_model)
    with qtbot.waitSignal(loader.loaded, timeout=10_000) as loaded:
        loader.start()
    assert loader.wait(10_000)
    assert loaded.signal_triggered
    _click_model(widget)


def test_incomplete_model_is_displayed(qtbot: QtBot, tmp_path: Path) -> None:
    face = "#14 = ADVANCED_FACE('',(#15),#49,.F.);"
    content = SCREW_STEP_FILE.read_text()
    assert face in content
    path = tmp_path / "incomplete.step"
    path.write_text(content.replace(face, face.replace("#49", "#9999")))
    model = read_step(path)
    assert model.missing_shapes == {"face": 1}

    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()

    _drawn_model(widget)
    assert widget.viewer_error is None


def _palette(background: str) -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Base, QColor(background))
    return palette


def test_colors_follow_the_palette(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.set_edges(is_shown=False)
    widget.set_model(read_step(SCREW_STEP_FILE))
    widget.setPalette(_palette("#fafafa"))
    with qtbot.wait_exposed(widget):
        widget.show()

    # The part's own color bounds its colors: a wrong conversion makes them brighter or darker.
    for background, model_color in (("#fafafa", "#3a6ea5"), ("#1e1e1e", "#5b8fd0")):
        widget.setPalette(_palette(background))
        image, bounds = _drawn_model(widget)
        assert image.pixelColor(0, 0).name() == background
        blues = [
            image.pixelColor(x, y).blue()
            for x in range(bounds.left() + 4, bounds.right() - 4, 3)
            for y in range(bounds.top() + 4, bounds.bottom() - 4, 3)
            if image.pixelColor(x, y).name() != background
        ]
        # Smoothing mixes the outline with a light background, so look at the usual colors.
        brightest = sorted(blues)[int(len(blues) * 0.9)]
        full = QColor(model_color).blue()
        assert 0.8 * full < brightest <= full + 2


@pytest.mark.parametrize("profile", ["CompatibilityProfile", "CoreProfile"])
def test_edges_have_their_width_and_color(qtbot: QtBot, profile: str) -> None:
    previous = QSurfaceFormat.defaultFormat()
    default = QSurfaceFormat(previous)
    default.setVersion(3, 2)
    default.setProfile(getattr(QSurfaceFormat.OpenGLContextProfile, profile))
    QSurfaceFormat.setDefaultFormat(default)
    try:
        widget = QtCadWidget()
        qtbot.addWidget(widget)
        widget.set_model(read_step(SCREW_STEP_FILE))
        widget.set_edges(is_shown=True, color="#ff0000")  # The viewer does not exist yet.
        with qtbot.wait_exposed(widget):
            widget.show()
    finally:
        QSurfaceFormat.setDefaultFormat(previous)
    thin = count_red(widget.grabFramebuffer())
    widget.set_edges(is_shown=True, width=4, color="#ff0000")
    thick = count_red(widget.grabFramebuffer())
    widget.set_edges(is_shown=False, width=4, color="#ff0000")
    assert 0 < thin < thick / 2
    assert count_red(widget.grabFramebuffer()) == 0
    with pytest.raises(ValueError, match="positive"):
        widget.set_edges(is_shown=True, width=0)


def test_hide_and_show_keeps_the_view(qtbot: QtBot) -> None:
    model = read_step(SCREW_STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()
    fitted = widget.grabFramebuffer()
    center = QPointF(400, 300)
    wheel = QWheelEvent(
        center,
        center,
        QPoint(),
        QPoint(0, 480),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    QCoreApplication.sendEvent(widget, wheel)
    zoomed = widget.grabFramebuffer()
    assert zoomed != fitted

    widget.hide()
    with qtbot.wait_exposed(widget):
        widget.show()

    assert widget.grabFramebuffer() == zoomed
    _click_model(widget)


def test_invalid_zoom_is_rejected_and_keeps_the_viewer(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    before = widget.grabFramebuffer()
    viewer = widget._viewer  # noqa: SLF001  # The widget never sends an invalid factor.
    assert viewer is not None
    widget.makeCurrent()
    try:
        with pytest.raises(ValueError, match="Zoom factor must be positive"):
            viewer.zoom(0)
    finally:
        widget.doneCurrent()
    assert viewer.is_valid
    assert widget.grabFramebuffer() == before


def test_click_gives_the_face_and_the_point_under_the_mouse(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    model = read_step(SCREW_STEP_FILE)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()
    widget.set_side((1, -1, 1), (0, 0, 1))
    _drag(widget, Qt.MouseButton.LeftButton, QPoint(300, 300), QPoint(340, 320))
    picks: list[Pick] = []
    widget.clicked.connect(picks.append)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(1, 1))
    QTest.mouseClick(widget, Qt.MouseButton.RightButton, pos=QPoint(400, 300))
    assert picks == []

    faces: set[int] = set()
    for x in range(40, 800, 60):
        for y in range(30, 600, 45):
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
            if picks:
                pick = picks.pop()
                assert picks == []
                # The edge of a triangle can take the click a few pixels away.
                assert project(widget, pick.point) == approx((x, y), abs=4)
                faces.add(pick.item.index)
                assert pick.part == model.parts[0]
    count = SCREW_STEP_FILE.read_text().count("ADVANCED_FACE(")
    assert len(faces) > 1
    assert faces <= set(range(count))

    QTest.keyClick(widget, Qt.Key.Key_Return)
    QTest.keyClick(widget, Qt.Key.Key_Space)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(400, 300))
    assert len(picks) == 2  # noqa: PLR2004  # Enter picks at the center, as the click does.
    assert picks[0] == picks[1]
    assert widget.focusPolicy() & Qt.FocusPolicy.TabFocus  # Else Enter never comes.


def test_click_finds_the_faces_of_the_model_on_the_screen(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    with qtbot.wait_exposed(widget):
        widget.show()
    empty = widget.grabFramebuffer()
    picks: list[Pick] = []
    widget.set_model(read_step(SCREW_STEP_FILE))
    place = _click_model(widget)
    widget.set_model(read_step(LINKRODS_STEP_FILE))
    _click_model(widget)

    widget.clicked.connect(picks.append)
    widget.set_model(read_step(SCREW_STEP_FILE))
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
    widget.set_model(read_step(SCREW_STEP_FILE))
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
    assert len(picks) == 2  # noqa: PLR2004
    assert picks[0].item.index == picks[1].item.index

    with patch.object(widget, "update", wraps=widget.update) as update:
        widget.clear_model()
    update.assert_called()  # The next line draws in any case.
    assert widget.grabFramebuffer() == empty
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
    assert len(picks) == 2  # noqa: PLR2004


def _invalidate(widget: QtCadWidget) -> None:
    viewer = widget._viewer  # noqa: SLF001  # No real event invalidates it alone.
    assert viewer is not None
    viewer.invalidate()
    widget.grabFramebuffer()


_CHANGES_UNDER_THE_MOUSE: dict[str, Callable[[QtCadWidget], object]] = {
    "move": lambda widget: move_mouse(widget, QPoint(1, 1)),
    "leave": lambda widget: QCoreApplication.sendEvent(widget, QEvent(QEvent.Type.Leave)),
    "wheel": lambda widget: _send_wheel(widget, 120),
    "press": lambda widget: _send_mouse(
        widget, QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton, QPoint(400, 300)
    ),
    "model": lambda widget: widget.set_model(read_step(LINKRODS_STEP_FILE)),
    "clear": lambda widget: widget.clear_model(),
    "groups": lambda widget: widget.set_groups(
        [FaceGroup([], "#ff0000", "#ff0000")], other_opacity=0
    ),
    "pickable": lambda widget: widget.set_pickable(edges=True),
    "side": lambda widget: widget.set_side((0, 0, 1), (0, 1, 0)),
    "fit": lambda widget: widget.fit_all(),
    "resize": lambda widget: widget.resize(640, 480),
    "hide": lambda widget: widget.hide(),
    "disable": lambda widget: widget.setEnabled(False),
    "invalid": _invalidate,
    "close": lambda widget: widget.close(),
}


@pytest.mark.parametrize("change", _CHANGES_UNDER_THE_MOUSE)
def test_rest_of_the_mouse_gives_the_face_until_a_change(qtbot: QtBot, change: str) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    place = _click_model(widget)
    clicks: list[Pick] = []
    hovers: list[Pick | None] = []
    widget.clicked.connect(clicks.append)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
    move_mouse(widget, QPoint(1, 1))
    move_mouse(widget, place)
    assert widget.hovered_pick is None  # Only a rest gives the face.
    widget.hovered.connect(hovers.append)
    rest_mouse(qtbot, widget, place)
    assert hovers[-1:] == clicks
    hovers.clear()

    move_mouse(widget, place + QPoint(1, 1))  # the tremble of a hand
    assert hovers == []
    _CHANGES_UNDER_THE_MOUSE[change](widget)
    qtbot.waitUntil(lambda: hovers != [])
    assert hovers == [None]


def _count_groups(widget: QtCadWidget) -> dict[str, int]:
    """Count the pixels of the model by hue, which neither the light nor the smoothing changes."""
    image = widget.grabFramebuffer()
    background = image.pixel(0, 0)
    names = {0: "red", 120: "green"}
    counts = {"red": 0, "green": 0, "other": 0}
    for x in range(0, image.width(), 2):
        for y in range(0, image.height(), 2):
            if image.pixel(x, y) != background:
                counts[names.get(image.pixelColor(x, y).hslHue(), "other")] += 1
    return counts


def test_groups_color_and_hide_the_faces_that_a_click_gives(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.setPalette(_palette("#ffffff"))
    widget.set_edges(is_shown=False)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    plain = widget.grabFramebuffer()
    picks: list[Pick] = []
    widget.clicked.connect(picks.append)
    place = _click_model(widget)
    face = picks[-1].item
    assert isinstance(face, composeui_cad.Face)
    red = FaceGroup([face], "#ff0000", "#00ff00")

    widget.set_groups([red])
    opaque = _count_groups(widget)
    assert opaque["red"] > 0
    assert opaque["green"] == 0
    scale = widget.devicePixelRatioF()
    color = widget.grabFramebuffer().pixelColor(round(place.x() * scale), round(place.y() * scale))
    assert color.red() > 0
    assert color.green() == color.blue() == 0

    # The last group of a face wins, and a dark theme has its own color.
    widget.set_groups([red, FaceGroup([face], "#00ff00", "#ff0000")])
    assert _count_groups(widget)["red"] == 0
    assert _count_groups(widget)["green"] == opaque["red"]
    widget.setPalette(_palette("#1e1e1e"))
    assert _count_groups(widget)["red"] == opaque["red"]
    widget.setPalette(_palette("#ffffff"))

    # The hidden faces leave the group alone, which then fits the view and takes the clicks alone.
    widget.set_groups([red], other_opacity=0)
    alone = _count_groups(widget)
    assert alone["other"] == 0
    assert alone["red"] > opaque["red"]
    picks.clear()
    for x in range(20, 800, 40):
        for y in range(20, 600, 40):
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
    assert {pick.item for pick in picks} == {face}

    widget.set_groups([FaceGroup([], "#ff0000", "#ff0000")], other_opacity=0)
    assert _count_groups(widget) == {"red": 0, "green": 0, "other": 0}
    widget.set_groups([])
    assert widget.grabFramebuffer() == plain


def test_model_has_the_colors_of_its_file(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.setPalette(_palette("#ffffff"))
    widget.set_edges(is_shown=False)
    widget.set_side((0, 0, 1), (0, 1, 0))
    assembly = read_step(ASSEMBLY_STEP_FILE)
    widget.set_model(assembly)
    with qtbot.wait_exposed(widget):
        widget.show()

    def color_at(x: float, y: float) -> QColor:
        """Return the color at a place of the model, in millimeters. The view shows 130 x 60."""
        image = widget.grabFramebuffer()
        # The outline of the model
        columns = [
            i
            for i in range(image.width())
            if image.pixelColor(i, image.height() // 2) != QColor("white")
        ]
        scale = (columns[-1] - columns[0]) / 130
        return image.pixelColor(
            round(columns[0] + x * scale), round(image.height() / 2 - (y - 30) * scale)
        )

    top, bolt, plain = (80, 10), (22, 25), (120, 30)
    yellow, red, blue = (color_at(*place) for place in (top, bolt, plain))
    assert yellow.red() == yellow.green() > 0 == yellow.blue()
    assert red.red() > 2 * red.green() == 2 * red.blue()
    assert blue.blue() > blue.red()

    # The edges between the frame and its bolts, not those of the part without a color
    widget.set_edges(is_shown=True, color="#ff00ff")
    image = widget.grabFramebuffer()
    left = [
        image.pixelColor(i, j) for i in range(image.width() // 2) for j in range(image.height())
    ]
    assert QColor("#ff00ff") in left
    widget.set_edges(is_shown=False)

    widget.set_file_colors(is_shown=False)
    assert color_at(*top).blue() > color_at(*top).red()
    widget.set_file_colors(is_shown=True)
    widget.set_groups([FaceGroup([assembly.faces[5]], "#ff0000", "#ff0000")])
    assert color_at(*top).green() == 0
    assert color_at(*bolt).red() == color_at(*bolt).blue()  # Gray, as without colors in the file
    widget.set_groups([])
    assert color_at(*top) == yellow

    widget.close()  # A new viewer takes the same colors.
    with qtbot.wait_exposed(widget):
        widget.show()
    assert color_at(*top) == yellow

    # The next model and the next viewer do not take these colors.
    widget.set_model(read_step(SCREW_STEP_FILE))
    screw = widget.grabFramebuffer()
    widget.set_file_colors(is_shown=False)
    assert widget.grabFramebuffer() == screw
    widget.set_model(read_step(ASSEMBLY_STEP_FILE))
    widget.close()
    with qtbot.wait_exposed(widget):
        widget.show()
    assert color_at(*top).blue() > color_at(*top).red()


def test_new_model_of_an_operation_is_displayed(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(400, 300)
    widget.set_edges(is_shown=False)
    with qtbot.wait_exposed(widget):
        widget.show()

    def draw(model: composeui_cad.CadModel) -> QImage:
        widget.set_model(model)
        # The fit depends on the faces inside the model.
        widget.set_camera((60, 30, 400), (60, 30, 0), (0, 1, 0))
        return widget.grabFramebuffer()

    model = read_step(ASSEMBLY_STEP_FILE)
    before = draw(model)
    widget.clear_model()
    assert widget.grabFramebuffer() != before
    # The parts have the same surfaces and colors from outside.
    changed = (
        composeui_cad.split_parts(model),
        composeui_cad.fuse_parts(model, {"all": model.parts}),
    )
    for image in map(draw, changed):
        different = [
            (x, y)
            for x in range(image.width())
            for y in range(image.height())
            if image.pixel(x, y) != before.pixel(x, y)
        ]
        # The rounding can move the side of a bolt, which the camera sees as a line.
        assert len(different) < image.height()
    _click_model(widget)


def test_transparent_faces_show_the_group_behind_them(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(400, 300)
    widget.setPalette(_palette("#ffffff"))
    widget.set_edges(is_shown=True, color="#ff0000")
    model = read_step(SCREW_STEP_FILE)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()
    widget.set_groups([FaceGroup([], "#00ff00", "#00ff00")])
    grey = widget.grabFramebuffer()
    assert count_red(grey) == 0  # The other faces have no edges.
    widget.set_groups([FaceGroup(model.faces, "#00ff00", "#00ff00")])
    assert count_red(widget.grabFramebuffer()) > 0  # Those of a group keep their color.
    widget.set_groups([FaceGroup([], "#00ff00", "#00ff00")], other_opacity=0.2)
    clear = widget.grabFramebuffer()
    center = QPoint(clear.width() // 2, clear.height() // 2)
    assert clear.pixelColor(center).lightness() > grey.pixelColor(center).lightness()
    assert clear.pixelColor(center) != clear.pixelColor(0, 0)
    for opacity in (-0.1, 1.1):
        with pytest.raises(ValueError, match="opacity"):
            widget.set_groups([], other_opacity=opacity)


def test_click_on_a_shared_face_gives_its_first_part(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(400, 300)
    split = composeui_cad.split_parts(read_step(ASSEMBLY_STEP_FILE))
    frame, bolt = split.parts[:2]
    (shared,) = set(frame.faces) & set(bolt.faces)
    widget.set_side((0, 0, 1), (0, 1, 0))
    widget.set_groups([FaceGroup([shared], "#ff0000", "#ff0000")], other_opacity=0)
    widget.set_model(split)
    with qtbot.wait_exposed(widget):
        widget.show()
    picks: list[Pick] = []
    widget.clicked.connect(picks.append)
    _click_model(widget)
    assert [(pick.item, pick.part) for pick in picks] == [(shared, frame)]


def test_groups_color_only_the_faces_of_their_model(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(400, 300)
    widget.set_edges(is_shown=False)
    screw, rods = read_step(SCREW_STEP_FILE), read_step(LINKRODS_STEP_FILE)
    widget.set_groups([FaceGroup(screw.faces, "#ff0000", "#ff0000")])  # before its model
    for _ in range(2):
        widget.set_model(screw)
        with qtbot.wait_exposed(widget):
            widget.show()
        counts = _count_groups(widget)
        assert counts["red"] > 0
        assert counts["other"] == 0
        # The numbers of these faces are also those of other faces of the next model.
        widget.set_model(rods)
        assert _count_groups(widget)["red"] == 0
        widget.set_groups([FaceGroup(screw.faces, "#ff0000", "#ff0000")])
        assert _count_groups(widget)["red"] == 0
        widget.set_model(screw)
        assert _count_groups(widget) == counts
        widget.close()  # A new viewer takes the same groups.


def test_input_before_initialization_keeps_model_available(qtbot: QtBot) -> None:
    model = read_step(SCREW_STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    widget.fit_all()

    position = QPointF(100, 100)
    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        position,
        position,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        position,
        position,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    wheel = QWheelEvent(
        position,
        position,
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    for event in (press, move, wheel):
        QCoreApplication.sendEvent(widget, event)

    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()
    _click_model(widget)


def test_resize_updates_framebuffer_and_keeps_model_selectable(qtbot: QtBot) -> None:
    model = read_step(SCREW_STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()

    width, height = 640, 480
    widget.resize(width, height)
    qtbot.waitUntil(lambda: widget.width() == width and widget.height() == height)
    image = widget.grabFramebuffer()
    assert not image.isNull()
    assert image.width() == round(widget.width() * widget.devicePixelRatioF())
    assert image.height() == round(widget.height() * widget.devicePixelRatioF())

    _click_model(widget)


def test_picking_matches_the_drawn_model_after_resize(qtbot: QtBot) -> None:
    model = read_step(SCREW_STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()
    _drawn_model(widget)

    # Another aspect ratio: a viewer that keeps the old size picks elsewhere than it draws.
    widget.resize(400, 600)
    qtbot.waitUntil(lambda: (widget.width(), widget.height()) == (400, 600))
    image, _ = _drawn_model(widget)
    background = image.pixel(0, 0)
    scale = widget.devicePixelRatioF()
    picked = {True: 0, False: 0}
    picks: list[Pick] = []
    widget.clicked.connect(picks.append)
    for x in range(20, 400, 20):
        for y in range(20, 600, 20):
            drawn = {
                image.pixel(round((x + dx) * scale), round((y + dy) * scale)) != background
                for dx in range(-8, 9, 4)
                for dy in range(-8, 9, 4)
            }
            if len(drawn) == 2:  # noqa: PLR2004  # The point is too close to the model's edge.
                continue
            picks.clear()
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
            expected = drawn.pop()
            assert bool(picks) is expected, (x, y)
            picked[expected] += 1
    assert picked[True]
    assert picked[False]


def _send_wheel(widget: QtCadWidget, delta: int) -> None:
    center = QPointF(widget.width() / 2, widget.height() / 2)
    event = QWheelEvent(
        center,
        center,
        QPoint(),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    QCoreApplication.sendEvent(widget, event)


def _drag(widget: QtCadWidget, button: Qt.MouseButton, start: QPoint, end: QPoint) -> None:
    for event_type, position, changed, held in (
        (QEvent.Type.MouseButtonPress, start, button, button),
        (QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton, button),
        (QEvent.Type.MouseButtonRelease, end, button, Qt.MouseButton.NoButton),
    ):
        event = QMouseEvent(
            event_type,
            QPointF(position),
            QPointF(position),
            changed,
            held,
            Qt.KeyboardModifier.NoModifier,
        )
        QCoreApplication.sendEvent(widget, event)


def test_view_controls_follow_the_pointer(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    scale = widget.devicePixelRatioF()
    _, fitted = _drawn_model(widget)

    # Zoom out first, so that the next steps do not push the model out of the view.
    _send_wheel(widget, -960)
    _, small = _drawn_model(widget)
    assert small.width() < fitted.width() / 1.5
    _send_wheel(widget, 120)
    _, larger = _drawn_model(widget)
    assert larger.width() / small.width() == approx(1.1, abs=0.05)

    _drag(widget, Qt.MouseButton.MiddleButton, QPoint(400, 300), QPoint(460, 340))
    _, moved = _drawn_model(widget)
    assert moved.center().x() - larger.center().x() == approx(60 * scale, abs=4)
    assert moved.center().y() - larger.center().y() == approx(40 * scale, abs=4)

    # A rotated image has no simple expected result: check what the native viewer receives.
    viewer = widget._viewer  # noqa: SLF001
    assert viewer is not None
    with patch.object(widget, "_viewer", Mock(wraps=viewer)) as spy:
        _drag(widget, Qt.MouseButton.LeftButton, QPoint(100, 120), QPoint(130, 170))
    spy.start_rotation.assert_called_once_with(int(100 * scale), int(120 * scale), (0, 0, 1))
    spy.rotate.assert_called_once_with(int(130 * scale), int(170 * scale))


def _send_mouse(
    widget: QtCadWidget, event_type: QEvent.Type, button: Qt.MouseButton, position: QPoint
) -> None:
    is_move = event_type == QEvent.Type.MouseMove
    is_release = event_type == QEvent.Type.MouseButtonRelease
    event = QMouseEvent(
        event_type,
        QPointF(position),
        QPointF(position),
        Qt.MouseButton.NoButton if is_move else button,
        Qt.MouseButton.NoButton if is_release else button,
        Qt.KeyboardModifier.NoModifier,
    )
    QCoreApplication.sendEvent(widget, event)


def test_model_fits_each_size_until_the_user_moves_the_camera(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()

    def share() -> float:
        """Return the largest share of the width or the height that the model takes."""
        image, bounds = _drawn_model(widget)
        return max(bounds.width() / image.width(), bounds.height() / image.height())

    shares: list[float] = []
    for width, height in ((800, 600), (200, 600)):
        widget.resize(width, height)
        assert (widget.width(), widget.height()) == (width, height)
        shares.append(share())
    # The center of gravity is in the middle: the model can leave more space on one side.
    assert all(0.6 < value <= 0.95 for value in shares)  # noqa: PLR2004

    assert widget.camera is None
    _send_wheel(widget, -240)
    camera = widget.camera
    assert camera is not None
    widget.resize(800, 600)
    qtbot.waitUntil(lambda: (widget.width(), widget.height()) == (800, 600))
    assert share() < shares[0] - 0.05
    assert widget.camera == camera
    # The camera shows the same height at each width.
    heights: list[int] = []
    for width in (800, 400):
        widget.resize(width, 600)
        qtbot.waitUntil(lambda width=width: widget.width() == width)
        heights.append(_drawn_model(widget)[1].height())
    assert heights[0] == approx(heights[1], abs=4)


def test_camera_moves_only_past_the_tremble_of_a_hand(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    fitted = widget.grabFramebuffer()
    moves: list[object] = []
    widget.camera_moved.connect(lambda: moves.append(widget.camera))

    _drag(widget, Qt.MouseButton.LeftButton, QPoint(400, 300), QPoint(402, 300))
    assert widget.grabFramebuffer() == fitted
    assert moves == []
    _drag(widget, Qt.MouseButton.LeftButton, QPoint(400, 300), QPoint(460, 300))
    assert widget.grabFramebuffer() != fitted
    assert moves == [widget.camera]
    assert widget.camera is not None


def _get_reach(widget: QtCadWidget) -> float:
    """Return how far the model goes from the center of the view, 1 being the side of the view."""
    image, bounds = _drawn_model(widget)
    width, height = image.width() / 2, image.height() / 2
    return max(
        (width - bounds.left()) / width,
        (bounds.right() - width) / width,
        (height - bounds.top()) / height,
        (bounds.bottom() - height) / height,
    )


def _get_direction(widget: QtCadWidget) -> tuple[float, ...]:
    """Return the direction from the model to the camera."""
    camera = widget.camera
    assert camera is not None
    gap = [eye - at for eye, at in zip(camera.position, camera.focal_point)]
    return tuple(part / math.hypot(*gap) for part in gap)


def test_fit_looks_from_its_side(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(400, 300)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    _send_wheel(widget, 120)  # The widget then gives its camera.
    third = 1 / math.sqrt(3)
    assert _get_direction(widget) == approx((third, -third, third))
    widget.set_side((0, 0, 1), (0, 1, 0))
    _send_wheel(widget, 120)
    assert _get_direction(widget) == approx((0, 0, 1))
    assert widget.camera is not None
    assert widget.camera.view_up == approx((0, 1, 0))


@pytest.mark.parametrize("change", ["none", "resize", "groups", "wheel", "other button"])
def test_move_goes_on_through_another_event(qtbot: QtBot, change: str) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    moves: list[object] = []
    widget.camera_moved.connect(lambda: moves.append(widget.camera))
    left, middle = Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton
    _send_mouse(widget, QEvent.Type.MouseButtonPress, left, QPoint(400, 300))
    _send_mouse(widget, QEvent.Type.MouseMove, left, QPoint(500, 300))
    moved = widget.grabFramebuffer()
    if change == "resize":
        widget.resize(700, 600)
        qtbot.waitUntil(lambda: widget.width() == 700)  # noqa: PLR2004
        widget.grabFramebuffer()
        widget.resize(800, 600)
        qtbot.waitUntil(lambda: widget.width() == 800)  # noqa: PLR2004
        assert widget.grabFramebuffer() == moved
    elif change == "groups":
        widget.set_groups([FaceGroup([], "#ff0000", "#ff0000")], other_opacity=0)
        widget.set_groups([])
        assert widget.grabFramebuffer() == moved
    elif change == "wheel":
        _send_wheel(widget, 120)
    elif change == "other button":
        _send_mouse(widget, QEvent.Type.MouseButtonRelease, middle, QPoint(500, 300))
        assert widget.grabFramebuffer() == moved
    assert moves == []
    # One more pixel hardly changes the image, unless the move restarts from a wrong camera.
    before = _drawn_model(widget)[1].center()
    _send_mouse(widget, QEvent.Type.MouseMove, left, QPoint(501, 300))
    gap = _drawn_model(widget)[1].center() - before
    assert gap.manhattanLength() < 10  # noqa: PLR2004
    _send_mouse(widget, QEvent.Type.MouseButtonRelease, left, QPoint(501, 300))
    assert moves == [widget.camera]


def test_move_ends_when_its_button_is_up(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    moves: list[object] = []
    widget.camera_moved.connect(lambda: moves.append(widget.camera))
    left = Qt.MouseButton.LeftButton
    _send_mouse(widget, QEvent.Type.MouseButtonPress, left, QPoint(400, 300))
    _send_mouse(widget, QEvent.Type.MouseMove, left, QPoint(460, 300))
    moved = widget.grabFramebuffer()
    move_mouse(widget, QPoint(600, 400))  # A dialog took the release.
    assert widget.grabFramebuffer() == moved
    assert moves == [widget.camera]


def test_new_model_ends_a_move_and_fits(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    with qtbot.wait_exposed(widget):
        widget.show()
    left = Qt.MouseButton.LeftButton
    # Moves over an empty view do not count either.
    _send_wheel(widget, 480)
    _drag(widget, left, QPoint(400, 300), QPoint(460, 300))
    assert widget.camera is None
    widget.set_model(read_step(LINKRODS_STEP_FILE))
    fitted = widget.grabFramebuffer()

    widget.set_model(read_step(SCREW_STEP_FILE))
    _send_mouse(widget, QEvent.Type.MouseButtonPress, left, QPoint(400, 300))
    _send_mouse(widget, QEvent.Type.MouseMove, left, QPoint(460, 300))
    widget.set_model(read_step(LINKRODS_STEP_FILE))
    _send_mouse(widget, QEvent.Type.MouseMove, left, QPoint(500, 300))
    _send_mouse(widget, QEvent.Type.MouseButtonRelease, left, QPoint(500, 300))
    assert widget.grabFramebuffer() == fitted
    assert widget.camera is None

    # A camera that the user kept gives its side to the fit, also in the next viewer.
    _send_wheel(widget, 480)
    widget.set_model(read_step(LINKRODS_STEP_FILE))
    assert widget.camera is None
    shown = widget.grabFramebuffer()
    assert _drawn_model(widget)[1].width() < widget.width()
    widget.close()
    with qtbot.wait_exposed(widget):
        widget.show()
    assert widget.grabFramebuffer() == shown


def test_pan_through_the_corner_does_not_jump(qtbot: QtBot) -> None:
    images: list[QPoint] = []
    for places in ((QPoint(0, 0), QPoint(420, 310)), (QPoint(420, 310),)):
        widget = QtCadWidget()
        qtbot.addWidget(widget)
        widget.resize(800, 600)
        widget.set_model(read_step(SCREW_STEP_FILE))
        with qtbot.wait_exposed(widget):
            widget.show()
        button = Qt.MouseButton.MiddleButton
        _send_mouse(widget, QEvent.Type.MouseButtonPress, button, QPoint(400, 300))
        for place in places:
            _send_mouse(widget, QEvent.Type.MouseMove, button, place)
        images.append(_drawn_model(widget)[1].center())
        widget.close()
    assert (images[0] - images[1]).manhattanLength() < 5  # noqa: PLR2004


@pytest.mark.parametrize("interruption", ["hide", "disable"])
def test_interrupted_move_puts_the_camera_back(qtbot: QtBot, interruption: str) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    fitted = widget.grabFramebuffer()
    moves: list[object] = []
    widget.camera_moved.connect(lambda: moves.append(widget.camera))

    start, end = QPoint(400, 300), QPoint(460, 340)
    _send_mouse(widget, QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton, start)
    _send_mouse(widget, QEvent.Type.MouseMove, Qt.MouseButton.LeftButton, end)
    assert widget.grabFramebuffer() != fitted
    if interruption == "hide":
        widget.hide()
        with qtbot.wait_exposed(widget):
            widget.show()
    else:
        widget.setEnabled(False)
        widget.setEnabled(True)
    _send_mouse(widget, QEvent.Type.MouseMove, Qt.MouseButton.LeftButton, QPoint(500, 340))
    _send_mouse(widget, QEvent.Type.MouseButtonRelease, Qt.MouseButton.LeftButton, end)

    assert widget.grabFramebuffer() == fitted
    assert moves == []


def test_move_of_the_user_wins_over_a_new_side(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    start, end = QPoint(400, 300), QPoint(460, 340)
    _send_mouse(widget, QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton, start)
    _send_mouse(widget, QEvent.Type.MouseMove, Qt.MouseButton.LeftButton, end)
    moved = widget.grabFramebuffer()
    widget.set_side((0, 0, 1), (0, 1, 0))
    assert widget.grabFramebuffer() == moved
    _send_mouse(widget, QEvent.Type.MouseButtonRelease, Qt.MouseButton.LeftButton, end)
    assert widget.grabFramebuffer() == moved
    assert widget.camera is not None


def test_camera_stays_in_a_new_viewer(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    fitted = widget.grabFramebuffer()
    _drag(widget, Qt.MouseButton.LeftButton, QPoint(400, 300), QPoint(460, 340))
    camera = widget.camera
    assert camera is not None
    widget.fit_all()
    assert widget.camera is None
    widget.set_camera(*camera)
    moved = widget.grabFramebuffer()
    assert moved != fitted

    widget.close()  # It releases the viewer.
    with qtbot.wait_exposed(widget):
        widget.show()
    assert widget.grabFramebuffer() == moved
    assert widget.camera == camera


def test_camera_without_a_direction_up_is_rejected(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    before = widget.grabFramebuffer()
    with pytest.raises(ValueError, match="across"):
        widget.set_side((0, 0, 1), (0, 0, 2))
    with pytest.raises(ValueError, match="across"):
        widget.set_camera((1, 1, 1), (1, 1, 1), (0, 0, 1))
    viewer = widget._viewer  # noqa: SLF001  # The widget checks the directions first.
    assert viewer is not None
    widget.makeCurrent()
    try:
        with pytest.raises(ValueError, match="across"):
            viewer.fit((0, 0, 1), (0, 0, 2))
        with pytest.raises(ValueError, match="across"):
            viewer.set_camera(((1, 1, 1), (1, 1, 1), (0, 0, 1)))
    finally:
        widget.doneCurrent()
    assert viewer.is_valid
    assert widget.grabFramebuffer() == before


def _find_place(widget: QtCadWidget, *, on_model: bool) -> QPoint:
    """Return the lowest place on the model or beside it, below the center."""
    image = widget.grabFramebuffer()
    scale = widget.devicePixelRatioF()
    for y in range(widget.height() - 30, widget.height() // 2 + 10, -10):
        for x in range(40, widget.width(), 20):
            around = {
                image.pixel(round((x + dx) * scale), round((y + dy) * scale)) != image.pixel(0, 0)
                for dx, dy in ((0, 0), (8, 0), (-8, 0), (0, 8), (0, -8))
            }
            if around == {on_model}:
                return QPoint(x, y)
    pytest.fail("No such place")


# The sum of area x height, over the area. The center of the box around the model is at 90.
ANTENNA_GRAVITY_CENTER = (0.0, 0.0, (6400 * -10 + 802 * 100) / (6400 + 802))


def _fit_with_camera(widget: QtCadWidget) -> None:
    """Fit the model, and move the wheel both ways: the widget then gives its camera."""
    widget.fit_all()
    _send_wheel(widget, 120)
    _send_wheel(widget, -120)


@pytest.mark.parametrize(
    ("file", "center", "side", "reach"),
    [
        (ANTENNA_STEP_FILE, ANTENNA_GRAVITY_CENTER, ((1, -1, 1), (0, 0, 1)), 0.9),
        (ANTENNA_STEP_FILE, ANTENNA_GRAVITY_CENTER, ((0, -1, 0), (0, 0, 1)), 0.9),
        (ANTENNA_STEP_FILE, ANTENNA_GRAVITY_CENTER, ((0, -1, 0), (1, 0, 0)), 0.9),
        # The antenna points to the eye, which stays 20 mm away from it and 220 mm from the box.
        (ANTENNA_STEP_FILE, ANTENNA_GRAVITY_CENTER, ((0, 0, 1), (0, 1, 0)), 0.34),
        # These parts do not move the center of the box. A box around the whole model fits, so that
        # its corner goes further than the parts.
        (LOOSE_EDGE_STEP_FILE, (0, 0, -10), ((0, -1, 0), (1, 0, 2)), 0.84),
        (FLAT_FACE_STEP_FILE, (0, 0, -10), ((0, -1, 0), (1, 0, 2)), 0.84),
    ],
    ids=["corner", "front", "lying", "top", "loose edge", "flat face"],
)
def test_fit_shows_the_whole_model_around_its_center_of_gravity(
    qtbot: QtBot, file: Path, center: Vector, side: tuple[Vector, Vector], reach: float
) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(file))
    widget.set_side(*side)
    with qtbot.wait_exposed(widget):
        widget.show()
    assert _get_reach(widget) == approx(reach, abs=0.015)
    _fit_with_camera(widget)
    assert project(widget, center) == approx((400, 300), abs=0.5)


def test_fit_shows_an_edge_without_a_face(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(LOOSE_EDGE_STEP_FILE))
    widget.set_groups([FaceGroup([], "#ff0000", "#ff0000")], other_opacity=0)  # hides the box
    widget.set_side((0, -1, 0), (1, 0, 2))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert 0.6 < _get_reach(widget) < 0.95  # noqa: PLR2004


@pytest.mark.parametrize("on_model", [True, False])
def test_whole_model_turns_around_its_center_of_gravity(qtbot: QtBot, *, on_model: bool) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_edges(is_shown=False)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    # The next model must not turn around the center of this one.
    _drag(widget, Qt.MouseButton.LeftButton, QPoint(400, 300), QPoint(430, 310))
    widget.set_model(read_step(ANTENNA_STEP_FILE))
    widget.set_side((1, -1, 1), (0, 0, 1))
    for end in (QPoint(80, 30), QPoint(-50, -90)):
        _fit_with_camera(widget)
        # The model stays whole, away from the center of the camera.
        _send_wheel(widget, -360)
        _drag(widget, Qt.MouseButton.MiddleButton, QPoint(400, 300), QPoint(460, 340))
        before = widget.camera
        center = project(widget, ANTENNA_GRAVITY_CENTER)
        assert center == approx((460, 340), abs=1)
        place = _find_place(widget, on_model=on_model)
        _drag(widget, Qt.MouseButton.LeftButton, place, place + end)
        assert widget.camera != before
        assert project(widget, ANTENNA_GRAVITY_CENTER) == approx(center, abs=0.5)


@pytest.mark.parametrize("other_opacity", [1, 0], ids=["all faces", "hidden faces"])
def test_turns_keep_the_center_until_the_user_zooms(qtbot: QtBot, other_opacity: float) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_edges(is_shown=False)
    model = read_step(ANTENNA_STEP_FILE)
    widget.set_model(model)
    # All but the end of the antenna in the box, too small to move the center
    faces = [*model.faces[:6], *model.faces[7:]]
    widget.set_groups([FaceGroup(faces, "#0000ff", "#0000ff")], other_opacity=other_opacity)
    widget.set_side((0, 0, 1), (0, 1, 0))
    with qtbot.wait_exposed(widget):
        widget.show()
    picks: list[Pick] = []
    widget.clicked.connect(picks.append)

    def turn_from_model(end: QPoint) -> tuple[Vector, tuple[float, float]]:
        place = _find_place(widget, on_model=True)
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
        point = picks[-1].point
        before = project(widget, point)
        _drag(widget, Qt.MouseButton.LeftButton, place, place + end)
        return point, before

    def is_cut() -> bool:
        x, y = project(widget, (0, 0, 200))
        return not (0 < x < widget.width() and 0 < y < widget.height())

    # Seen from its end, the antenna is short. It leaves the view when it turns, without any zoom.
    _drag(widget, Qt.MouseButton.LeftButton, QPoint(400, 300), QPoint(400, 50))
    assert is_cut()
    # A new color, as after a click, and a saved image
    widget.set_groups([FaceGroup(faces, "#ff0000", "#ff0000")], other_opacity=other_opacity)
    widget.image(2)
    for end in (QPoint(70, 20), QPoint(-90, -30)):
        turn_from_model(end)
        assert project(widget, ANTENNA_GRAVITY_CENTER) == approx((400, 300), abs=0.5)

    # The center leaves the view, at the same distance.
    _drag(widget, Qt.MouseButton.MiddleButton, QPoint(400, 300), QPoint(860, 300))
    point, place = turn_from_model(QPoint(40, 20))
    assert project(widget, point) == approx(place, abs=0.5)

    _fit_with_camera(widget)
    _drag(widget, Qt.MouseButton.LeftButton, QPoint(400, 300), QPoint(410, 300))
    _send_wheel(widget, 600)
    point, place = turn_from_model(QPoint(40, 20))
    assert project(widget, point) == approx(place, abs=0.5)


def test_hidden_faces_do_not_change_the_center_of_the_rotation(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    model = read_step(ANTENNA_STEP_FILE)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()

    def check_center(center: Vector) -> None:
        widget.set_side((0, -1, 0), (0, 0, 1))
        _fit_with_camera(widget)
        before, place = widget.camera, project(widget, center)
        assert place == approx((400, 300), abs=0.5)
        x, y = project(widget, (0, 0, 30))  # on the antenna, away from the center
        start = QPoint(round(x), round(y))
        _drag(widget, Qt.MouseButton.LeftButton, start, start + QPoint(20, 60))
        assert widget.camera != before
        assert project(widget, center) == approx(place, abs=0.5)

    check_center(ANTENNA_GRAVITY_CENTER)
    # The faces of the antenna come after the six of the box, which is then outside the view.
    widget.set_groups([FaceGroup(model.faces[6:12], "#ff0000", "#ff0000")], other_opacity=0)
    check_center((0, 0, 100))
    widget.set_side((0, -1, 0), (0, 0, 1))
    assert _get_reach(widget) == approx(0.9, abs=0.015)
    widget.set_groups([])
    check_center(ANTENNA_GRAVITY_CENTER)
    shown = widget.grabFramebuffer()

    # Without any face, there is no center of gravity.
    camera = widget.camera
    assert camera is not None
    widget.set_groups([FaceGroup([], "#ff0000", "#ff0000")], other_opacity=0)
    _drag(widget, Qt.MouseButton.LeftButton, QPoint(400, 300), QPoint(460, 300))
    assert widget.camera is not None
    assert all(math.isfinite(part) for vector in widget.camera for part in vector)
    widget.set_groups([])
    widget.set_camera(*camera)
    assert widget.grabFramebuffer() == shown


@pytest.mark.parametrize(
    ("view_up", "is_across"), [((0, 0, 1), False), ((1, 0, 0), True)], ids=["top", "side"]
)
def test_zoomed_model_turns_around_the_point_under_the_mouse(
    qtbot: QtBot, view_up: Vector, *, is_across: bool
) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_edges(is_shown=False)
    widget.set_model(read_step(ANTENNA_STEP_FILE))
    widget.set_side((0, -1, 0), view_up)
    with qtbot.wait_exposed(widget):
        widget.show()
    _send_wheel(widget, 600)
    # The end of the antenna leaves the view by one side only.
    x, y = project(widget, (0, 0, 200))
    assert (0 < x < widget.width(), 0 < y < widget.height()) == (not is_across, is_across)

    def check_turn(point: Vector, start: QPoint, error: float) -> None:
        before, place = widget.camera, project(widget, point)
        _drag(widget, Qt.MouseButton.LeftButton, start, start + QPoint(20, 60))
        assert widget.camera != before
        assert project(widget, point) == approx(place, abs=error)

    picks: list[Pick] = []
    widget.clicked.connect(picks.append)
    place = _find_place(widget, on_model=True)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
    point = picks[-1].point
    check_turn(point, place, 0.5)

    # The camera is closer after the wheel, and nothing paints it before the drag.
    widget.grabFramebuffer()
    _send_wheel(widget, 240)
    x, y = project(widget, point)
    check_turn(point, QPoint(round(x), round(y)), 2)

    # Beside the model, there is no such point.
    check_turn(ANTENNA_GRAVITY_CENTER, _find_place(widget, on_model=False), 0.5)


@pytest.mark.parametrize(
    ("start", "end", "direction"),
    [
        (QPoint(200, 300), QPoint(600, 300), (-1, 0, 0)),
        (QPoint(400, 200), QPoint(400, 350), (0, -math.sqrt(0.5), math.sqrt(0.5))),
    ],
)
def test_drag_across_the_view_is_half_a_turn(
    qtbot: QtBot, start: QPoint, end: QPoint, direction: Vector
) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(ANTENNA_STEP_FILE))
    widget.set_side((0, -1, 0), (0, 0, 1))
    with qtbot.wait_exposed(widget):
        widget.show()
    _drag(widget, Qt.MouseButton.LeftButton, start, end)
    assert _get_direction(widget) == approx(direction, abs=0.01)


def _turn(widget: QtCadWidget, x: int, y: int) -> None:
    """Drag from the middle with the left button, by this distance."""
    start = QPoint(400, 300)
    _drag(widget, Qt.MouseButton.LeftButton, start, start + QPoint(x, y))


def _show_antenna(qtbot: QtBot, side: tuple[Vector, Vector], up: UpAxis = "z") -> QtCadWidget:
    """Show the antenna from a side, with an axis up, and turn it only as the user does."""
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_orientation_axes(is_shown=False, up=up)
    widget.set_model(read_step(ANTENNA_STEP_FILE))
    widget.set_side(*side)
    with qtbot.wait_exposed(widget):
        widget.show()
    return widget


@pytest.mark.parametrize(
    ("up", "vertical", "direction"),
    [("x", (1, 0, 0), (1, 1, -1)), ("y", (0, 1, 0), (1, 1, 1)), ("z", (0, 0, 1), (1, -1, 1))],
)
def test_model_stays_upright_when_it_turns(
    qtbot: QtBot, up: UpAxis, vertical: Vector, direction: Vector
) -> None:
    widget = _show_antenna(qtbot, (direction, vertical), up)
    for x, y in ((200, 0), (200, 90), (-100, -250), (-300, 160)):
        _turn(widget, x, y)
        check_upright(widget, vertical)


@pytest.mark.parametrize(
    "side",
    [((0, -1, 0), (1, 0, 0)), ((0, -1, 1), (0, -1, -1)), ((0, -1, -1), (0, 1, -1))],
    ids=["lying", "upside down from above", "upside down from below"],
)
def test_drag_straightens_a_model_that_leans(qtbot: QtBot, side: tuple[Vector, Vector]) -> None:
    widget = _show_antenna(qtbot, side)
    _turn(widget, 0, 10)
    check_upright(widget, (0, 0, 1))
    # Only the drag changes the height of the camera: by 3 degrees, half a turn for 600 pixels.
    (_, y, z), _view_up = side
    height = math.atan2(z, -y) + math.radians(3)
    assert _get_direction(widget) == approx((0, -math.cos(height), math.sin(height)), abs=1e-6)


@pytest.mark.parametrize(("distance", "height"), [(320, 1), (-320, -1)], ids=["above", "below"])
def test_camera_stops_above_and_below_the_model(qtbot: QtBot, distance: int, height: int) -> None:
    widget = _show_antenna(qtbot, ((1, -1, 0), (0, 0, 1)))
    for _ in range(2):
        _turn(widget, 0, distance)
        assert _get_direction(widget) == approx((0, 0, height), abs=1e-6)
    # There, a drag to the side turns the model on the screen: 200 pixels of 800 are 45 degrees.
    _turn(widget, 200, 0)
    camera = widget.camera
    assert camera is not None
    assert _get_direction(widget) == approx((0, 0, height), abs=1e-6)
    assert camera.view_up == approx((0, height, 0), abs=1e-6)
    _turn(widget, 0, -distance)
    assert _get_direction(widget)[2] == approx(-height * math.sin(math.radians(6)), abs=1e-3)


def test_new_size_does_not_change_the_turn_already_made(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(ANTENNA_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    left = Qt.MouseButton.LeftButton
    directions: list[tuple[float, ...]] = []
    for width in (800, 400):
        widget.fit_all()
        widget.set_side((1, -1, 1), (0, 0, 1))
        _send_mouse(widget, QEvent.Type.MouseButtonPress, left, QPoint(200, 300))
        _send_mouse(widget, QEvent.Type.MouseMove, left, QPoint(300, 300))
        widget.resize(width, 600)
        qtbot.waitUntil(lambda width=width: widget.width() == width)  # type: ignore[misc]
        widget.grabFramebuffer()
        _send_mouse(widget, QEvent.Type.MouseMove, left, QPoint(301, 300))
        _send_mouse(widget, QEvent.Type.MouseButtonRelease, left, QPoint(301, 300))
        directions.append(_get_direction(widget))
    assert directions[0] == approx(directions[1])


def test_click_on_an_axis_looks_from_its_end(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    fitted = widget.grabFramebuffer()
    moves: list[object] = []
    widget.camera_moved.connect(lambda: moves.append(widget.camera))
    blue = "#60a5fa"
    assert find_top_dot(widget, blue) is None
    widget.set_orientation_axes(is_shown=True)
    dot = find_top_dot(widget, blue)
    assert dot is not None

    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(400, 300))
    assert moves == []
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=dot)
    camera = widget.camera
    assert camera is not None
    assert moves == [camera]
    # From the end of z, which was the highest, with y up
    assert camera.position[:2] == approx(camera.focal_point[:2])
    assert camera.position[2] > camera.focal_point[2]
    assert camera.view_up == approx((0, 1, 0))
    assert widget.grabFramebuffer() != fitted

    # Now y points up on the screen: from its end, z is up again.
    dot = find_top_dot(widget, "#4ade80")
    assert dot is not None
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=dot)
    camera = widget.camera
    assert camera is not None
    assert camera.position[1] > camera.focal_point[1]
    assert camera.view_up == approx((0, 0, 1))

    widget.set_orientation_axes(is_shown=False)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=dot)
    assert widget.camera == camera


def test_click_without_a_viewer_does_nothing(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    widget.set_orientation_axes(is_shown=True)
    picks: list[object] = []
    widget.clicked.connect(picks.append)
    widget.camera_moved.connect(lambda: picks.append(None))
    with (
        patch("composeui_cad.qtcadwidget.Viewer", side_effect=RuntimeError("no viewer")),
        qtbot.wait_exposed(widget),
    ):
        widget.show()
        assert find_top_dot(widget, "#60a5fa") is None
        QTest.keyClick(widget, Qt.Key.Key_Return)
        move_mouse(widget, QPoint(400, 300))
        qtbot.waitUntil(lambda: not widget._rest_timer.isActive())  # noqa: SLF001  # It rested.
    assert widget.hovered_pick is None
    assert widget.initialization_error == "no viewer"
    assert picks == []

    widget.retry_initialization()
    dot = find_top_dot(widget, "#60a5fa")
    assert dot is not None
    viewer = widget._viewer  # noqa: SLF001  # No real event invalidates it alone.
    assert viewer is not None
    viewer.invalidate()
    widget.grabFramebuffer()
    assert widget.viewer_error is not None
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=dot)
    QTest.keyClick(widget, Qt.Key.Key_Return)
    assert picks == []


def test_image_is_larger_and_light_and_keeps_the_screen(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(400, 300)
    widget.setPalette(_palette("#1e1e1e"))
    widget.set_edges(is_shown=True, color="#ff0000")
    widget.set_model(read_step(SCREW_STEP_FILE))
    with pytest.raises(RuntimeError, match="no viewer"):
        widget.image()
    with qtbot.wait_exposed(widget):
        widget.show()
    screen = widget.grabFramebuffer()

    image = widget.image(2)
    assert (image.width(), image.height()) == (screen.width() * 2, screen.height() * 2)
    assert image.pixelColor(0, 0).name() == "#ffffff"
    # The edges are twice as long and twice as wide.
    assert count_red(image) > 3 * count_red(screen)
    assert widget.grabFramebuffer() == screen


def test_zero_sized_widget_does_not_render(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()
    widget.resize(0, 0)
    assert widget.width() == 0
    assert widget.height() == 0

    class UnexpectedViewer:
        def resize(self, _width: int, _height: int) -> None:
            pytest.fail("A zero-sized widget must not resize the viewer")

        def redraw(self) -> None:
            pytest.fail("A zero-sized widget must not redraw the viewer")

    # Qt normally suppresses paint callbacks at zero size; exercise the defensive callback.
    with patch.object(widget, "_viewer", UnexpectedViewer()):
        widget.paintGL()


def test_fit_all_restores_view_after_zoom(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    original = widget.grabFramebuffer()
    assert not original.isNull()

    position = QPointF(350, 250)
    no_scroll = QWheelEvent(
        position,
        position,
        QPoint(),
        QPoint(),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    QCoreApplication.sendEvent(widget, no_scroll)
    assert widget.grabFramebuffer() == original

    wheel = QWheelEvent(
        position,
        position,
        QPoint(),
        QPoint(0, 480),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,  # noqa: FBT003  # Qt requires this positional argument.
    )
    QCoreApplication.sendEvent(widget, wheel)
    zoomed = widget.grabFramebuffer()
    assert zoomed != original
    widget.fit_all()
    fitted = widget.grabFramebuffer()
    assert fitted != zoomed


def test_existing_current_context_remains_current(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()

    widget.makeCurrent()
    try:
        context = widget.context()
        assert QOpenGLContext.currentContext() == context
        widget.fit_all()
        assert QOpenGLContext.currentContext() == context
    finally:
        widget.doneCurrent()


def test_previous_context_is_restored(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        native = get_native_context()
        assert native[0]  # The other values can be empty: Qt can have no surface here.
        widget.fit_all()
        assert QOpenGLContext.currentContext() == other
        assert other.surface() == surface
        assert get_native_context() == native
        # Without the help of Qt, which also gives the context back
        viewer = widget._viewer  # noqa: SLF001
        assert viewer is not None
        viewer.redraw()
        assert get_native_context() == native
        with (
            patch.object(widget, "makeCurrent"),
            pytest.raises(RuntimeError, match="Could not make the widget's OpenGL context current"),
        ):
            widget.fit_all()
        assert QOpenGLContext.currentContext() == other
        assert other.surface() == surface
    finally:
        other.doneCurrent()


@pytest.mark.parametrize("restore_fails", [False, pytest.param(True, marks=LINUX_ONLY)])
def test_native_redraw_restores_no_current_context(tmp_path: Path, *, restore_fails: bool) -> None:
    env = os.environ.copy()
    if restore_fails:
        compiler = shutil.which("cc")
        assert compiler is not None
        shim = tmp_path / "egl_failure_shim.so"
        subprocess.run(  # noqa: S603  # Compile the fixed test shim.
            [
                compiler,
                "-shared",
                "-fPIC",
                str(Path(__file__).with_name("egl_failure_shim.c")),
                "-ldl",
                "-o",
                str(shim),
            ],
            check=True,
            timeout=30,
        )
        add_shim(env, shim)
    script = """
import ctypes, sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtGui import QOpenGLContext
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad.qtcadwidget import QtCadWidget
from composeui_cad.viewer import ContextRestoreError

app = QApplication([])
widget = QtCadWidget()
widget.resize(400, 300)
widget.show()
# The first paint binds the framebuffer that a direct redraw needs. Wayland paints it later.
assert QTest.qWaitForWindowExposed(widget, 5000)
assert widget.initialization_error is None
widget.doneCurrent()
assert QOpenGLContext.currentContext() is None
assert not any(get_native_context())
try:
    if sys.argv[2] == "yes":
        ctypes.CDLL(None).inject_egl_unbind_failure()
        try:
            widget._viewer.redraw()
        except ContextRestoreError as error:
            assert "previous unbound OpenGL context" in str(error), str(error)
        else:
            raise AssertionError("failed unbind did not report a restoration error")
        assert not widget._viewer.is_valid
    else:
        widget._viewer.redraw()
        assert not any(get_native_context()), "native redraw left a context current"
    assert QOpenGLContext.currentContext() is None
finally:
    widget.close()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Isolate native context state and crash risks.
        [
            sys.executable,
            "-c",
            NATIVE_CONTEXT + script,
            package_root,
            "yes" if restore_fails else "no",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@LINUX_ONLY
def test_viewer_draws_in_a_context_without_a_surface() -> None:
    # Qt 6.12 gives such a context on Wayland, where EGL has no offscreen surface. X11 has one, so
    # only the Wayland suite can fail when the viewer needs it.
    script = """
import ctypes, sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtGui import QOffscreenSurface, QOpenGLContext
from qtpy.QtOpenGL import QOpenGLFramebufferObject
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad import QtCadWidget, Viewer, read_step

app = QApplication([])
widget = QOpenGLWidget()
widget.setFormat(QtCadWidget().format())
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
widget.makeCurrent()
egl = ctypes.CDLL("libEGL.so.1")
egl.eglGetCurrentDisplay.restype = ctypes.c_void_p
egl.eglGetCurrentContext.restype = ctypes.c_void_p
egl.eglGetCurrentSurface.restype = ctypes.c_void_p
egl.eglMakeCurrent.argtypes = [ctypes.c_void_p] * 4
EGL_DRAW = 0x3059
context = egl.eglGetCurrentContext()
assert egl.eglMakeCurrent(egl.eglGetCurrentDisplay(), None, None, context)

viewer = Viewer(100, 100)
viewer.display(read_step(sys.argv[2]))
attachment = QOpenGLFramebufferObject.Attachment.CombinedDepthStencil
buffer = QOpenGLFramebufferObject(400, 300, attachment)
assert buffer.bind()
viewer.resize(400, 300)
assert buffer.isBound(), "the resize left another framebuffer bound"
viewer.fit_all()
viewer.redraw()
assert buffer.isBound(), "the redraw left another framebuffer bound"
image = buffer.toImage()
colors = {image.pixel(x, y) for x in range(0, 400, 5) for y in range(0, 300, 5)}
assert len(colors) > 10, f"the model is not in the image: {len(colors)} colors"
assert egl.eglGetCurrentContext() == context
assert not egl.eglGetCurrentSurface(EGL_DRAW)

# An operation that starts in another context leaves the framebuffer of this one alone.
other = QOpenGLContext()
other.setFormat(widget.format())
assert other.create()
surface = QOffscreenSurface()
surface.setFormat(other.format())
surface.create()
assert other.makeCurrent(surface)
other_buffer = QOpenGLFramebufferObject(10, 10)
assert other_buffer.bind()
viewer.resize(200, 150)
assert other_buffer.isBound(), "the resize changed the framebuffer of another context"
del other_buffer
widget.makeCurrent()
viewer.close()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Isolate native context state and crash risks.
        [sys.executable, "-c", script, package_root, str(SCREW_STEP_FILE)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("destroy", ["parent", "widget", "python"])
@pytest.mark.parametrize("deferred_cleanup", [False, True])
def test_destruction_releases_native_viewer(destroy: str, *, deferred_cleanup: bool) -> None:
    script = """
import gc, sys, weakref
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtCore import QCoreApplication, QEvent
from qtpy.QtWidgets import QApplication, QWidget
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget
from composeui_cad.viewer import FaceGroup

app = QApplication([])
parent = QWidget() if sys.argv[3] == "parent" else None
widget = QtCadWidget(parent)
widget.resize(400, 300)
model = read_step(sys.argv[2])
model_ref = weakref.ref(model)
widget.set_model(model)
widget.set_groups([FaceGroup(model.faces, "#ff0000", "#ff0000")])
del model
if parent is not None:
    parent.resize(400, 300)
    parent.show()
widget.show()
app.processEvents()
assert widget.initialization_error is None
native = widget._viewer
assert native is not None
if sys.argv[4] == "yes":
    widget.doneCurrent()
    with patch.object(widget, "makeCurrent"):
        widget.close()
    assert widget.viewer_error is not None
if sys.argv[3] == "python":
    widget_ref = weakref.ref(widget)
    del widget
    gc.collect()
    assert widget_ref() is None, "context cleanup retained the widget"
else:
    (parent if parent is not None else widget).deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert widget._viewer is None
    assert not widget._pending_viewers
    assert widget._model is None
gc.collect()
assert model_ref() is None, "the destroyed widget kept its model"
assert not native.is_valid, "destroyed widget left its native viewer valid"
# Invalidation alone is insufficient: close without a context succeeds only after release.
native.close()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Bound native destruction and lifetime risks.
        [
            sys.executable,
            "-c",
            script,
            package_root,
            str(SCREW_STEP_FILE.resolve()),
            destroy,
            "yes" if deferred_cleanup else "no",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@LINUX_ONLY
def test_parent_destruction_with_unavailable_context_is_safe(tmp_path: Path) -> None:
    compiler = shutil.which("cc")
    assert compiler is not None
    shim = tmp_path / "egl_failure_shim.so"
    subprocess.run(  # noqa: S603  # Compile the fixed test shim.
        [
            compiler,
            "-shared",
            "-fPIC",
            str(Path(__file__).with_name("egl_failure_shim.c")),
            "-ldl",
            "-o",
            str(shim),
        ],
        check=True,
        timeout=30,
    )
    script = """
import ctypes, sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtCore import QCoreApplication, QEvent
from qtpy.QtWidgets import QApplication, QWidget
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])
parent = QWidget()
widget = QtCadWidget(parent)
parent.resize(400, 300)
widget.resize(400, 300)
parent.show()
app.processEvents()
native = widget._viewer
assert native is not None
context = widget.context()
# Fail only cleanup's acquisition, after Qt's own framebuffer teardown has finished.
cleanup = widget._context_cleanup
context.aboutToBeDestroyed.disconnect(cleanup)
context.aboutToBeDestroyed.connect(lambda: ctypes.CDLL(None).inject_egl_bind_failure())
context.aboutToBeDestroyed.connect(cleanup)
parent.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
assert widget._viewer is None
assert not widget._pending_viewers
assert not native.is_valid
try:
    native.close()
except RuntimeError as error:
    assert "owning OpenGL context" in str(error), str(error)
else:
    raise AssertionError("cleanup ran despite failed context acquisition")
del native
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    env = os.environ.copy()
    add_shim(env, shim)
    result = subprocess.run(  # noqa: S603  # Isolate native quarantine and crash risks.
        [sys.executable, "-c", script, package_root],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "Traceback" not in output, output


def test_context_restoration_failure_is_reported(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    original = read_step(SCREW_STEP_FILE)
    widget.set_model(original)
    with qtbot.wait_exposed(widget):
        widget.show()
    before = widget.grabFramebuffer()
    assert not before.isNull()
    native = widget._viewer  # noqa: SLF001
    assert native is not None

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        with (
            patch.object(other, "makeCurrent", return_value=False),
            pytest.raises(RuntimeError, match="Could not restore the previous OpenGL context"),
        ):
            widget.set_model(read_step(LINKRODS_STEP_FILE))
        assert widget.viewer_error is not None
        assert not native.is_valid
    finally:
        other.doneCurrent()
    widget.retry_initialization()
    assert widget.grabFramebuffer() == before  # The original model is back.


def test_failed_acquisition_reports_failure_to_restore_previous_context(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        with (
            patch.object(widget, "makeCurrent", side_effect=other.doneCurrent),
            patch.object(other, "makeCurrent", return_value=False),
            pytest.raises(RuntimeError, match="Could not restore the previous OpenGL context"),
        ):
            widget.fit_all()
        assert QOpenGLContext.currentContext() is None
    finally:
        other.doneCurrent()


def test_current_context_without_surface_is_rejected(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()

    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    try:
        with (
            patch.object(other, "surface", return_value=None),
            pytest.raises(RuntimeError, match="current OpenGL context has no surface"),
        ):
            widget.fit_all()
        assert QOpenGLContext.currentContext() == other
    finally:
        other.doneCurrent()


def test_context_acquisition_failure_rejects_operation(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()
    widget.doneCurrent()

    with (
        patch.object(widget, "makeCurrent"),
        pytest.raises(RuntimeError, match="Could not make the widget's OpenGL context current"),
    ):
        widget.fit_all()
    assert QOpenGLContext.currentContext() != widget.context()


def test_stale_qt_context_does_not_allow_native_operations() -> None:
    script = """
import ctypes, sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtGui import QOffscreenSurface, QOpenGLContext
from qtpy.QtWidgets import QApplication
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])
widget = QtCadWidget()
widget.resize(400, 300)
widget.set_model(read_step(sys.argv[2]))
widget.show()
app.processEvents()
widget.makeCurrent()
native = widget._viewer
assert native is not None
assert any(get_native_context())
lose_native_context()
assert QOpenGLContext.currentContext() == widget.context()
try:
    with patch.object(widget, "makeCurrent"):
        try:
            widget.fit_all()
        except RuntimeError as error:
            assert "Could not make the widget's OpenGL context current" in str(error), str(error)
        else:
            raise AssertionError("operation ran without the owning native context")
        assert not any(get_native_context())
        assert native.is_valid
        assert widget.viewer_error is None
    widget.makeCurrent()
    other = QOpenGLContext()
    other.setFormat(widget.context().format())
    assert other.create()
    surface = QOffscreenSurface()
    surface.setFormat(other.format())
    surface.create()
    assert surface.isValid()
    assert other.makeCurrent(surface)
    make_widget_current = widget.makeCurrent
    def make_and_lose_current():
        make_widget_current()
        lose_native_context()
    with patch.object(widget, "makeCurrent", side_effect=make_and_lose_current):
        try:
            widget.fit_all()
        except RuntimeError as error:
            assert "Could not make the widget's OpenGL context current" in str(error), str(error)
        else:
            raise AssertionError("operation ran after native context acquisition failed")
        assert QOpenGLContext.currentContext() == other
        assert native.is_valid
        assert widget.viewer_error is None
    other.doneCurrent()
    assert QOpenGLContext.currentContext() is None
    with patch.object(widget, "makeCurrent", side_effect=make_and_lose_current):
        try:
            widget.fit_all()
        except RuntimeError as error:
            assert "Could not make the widget's OpenGL context current" in str(error), str(error)
        else:
            raise AssertionError("operation ran after native context acquisition failed")
        assert QOpenGLContext.currentContext() is None
        assert native.is_valid
finally:
    widget.makeCurrent()
    widget.close()
    app.processEvents()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Bound native context failure and crash risks.
        [
            sys.executable,
            "-c",
            NATIVE_CONTEXT + script,
            package_root,
            str(SCREW_STEP_FILE.resolve()),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_missing_context_rejects_operation(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()

    with (
        patch.object(widget, "context", return_value=None),
        pytest.raises(RuntimeError, match="does not have an OpenGL context"),
    ):
        widget.fit_all()


@pytest.mark.parametrize("failure_stage", ["constructor", "display"])
def test_initialization_failure_reports_once_and_can_retry(
    qtbot: QtBot, failure_stage: str
) -> None:
    model = read_step(SCREW_STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(model)
    errors: list[str] = []
    widget.initialization_failed.connect(errors.append)
    released: list[bool] = []

    class FailingViewer:
        set_background = set_style = Mock()

        def _owner_context_is_current(self) -> bool:
            return True

        def display(self, _model: CadModel, _groups: object, _marks: object) -> None:
            msg = "display failed"
            raise RuntimeError(msg)

        def close(self) -> None:
            pass

        def invalidate(self) -> None:
            pass

        def __del__(self) -> None:
            released.append(True)

    def make_viewer(_width: int, _height: int) -> FailingViewer:
        if failure_stage == "constructor":
            msg = "constructor failed"
            raise RuntimeError(msg)
        return FailingViewer()

    message = f"{failure_stage} failed"
    with patch("composeui_cad.qtcadwidget.Viewer", side_effect=make_viewer):
        with qtbot.wait_exposed(widget):
            widget.show()
        qtbot.waitUntil(lambda: errors == [message])
        assert widget.initialization_error == message
        widget.update()
        widget.grabFramebuffer()
        assert errors == [message]
        if failure_stage == "display":
            assert released == [True]

    widget.retry_initialization()
    assert widget.initialization_error is None
    assert not widget.grabFramebuffer().isNull()
    _click_model(widget)


def test_context_released_when_model_display_fails(qtbot: QtBot) -> None:
    original = read_step(SCREW_STEP_FILE)
    replacement = read_step(LINKRODS_STEP_FILE)
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(original)
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()
    widget.doneCurrent()
    assert QOpenGLContext.currentContext() != widget.context()

    class FailingViewer:
        def _owner_context_is_current(self) -> bool:
            return True

        def display(self, _model: CadModel, _groups: object, _marks: object) -> None:
            msg = "display failed"
            raise RuntimeError(msg)

    with (
        patch.object(widget, "_viewer", FailingViewer()),
        pytest.raises(RuntimeError, match="display failed"),
    ):
        widget.set_model(replacement)

    assert QOpenGLContext.currentContext() != widget.context()
    _click_model(widget)


def test_render_failure_is_reported_once_and_can_retry(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    assert not widget.grabFramebuffer().isNull()

    errors: list[str] = []
    widget.rendering_failed.connect(errors.append)

    class Viewer:
        fail = True
        calls = 0

        def redraw(self) -> None:
            self.calls += 1
            if self.fail:
                msg = "redraw failed"
                raise RuntimeError(msg)

    viewer = Viewer()
    with patch.object(widget, "_viewer", viewer):
        widget.update()
        qtbot.waitUntil(lambda: errors == ["redraw failed"])
        assert widget.rendering_error == "redraw failed"
        widget.update()
        widget.grabFramebuffer()
        assert errors == ["redraw failed"]
        viewer.fail = False
        widget.retry_rendering()
        expected_calls = 2
        qtbot.waitUntil(lambda: viewer.calls >= expected_calls)
        assert widget.rendering_error is None
    widget.close()


@pytest.mark.parametrize("control", ["rotate", "pan", "zoom"])
def test_view_controls_change_rendered_image(qtbot: QtBot, control: str) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    before = widget.grabFramebuffer()
    assert not before.isNull()

    start = QPointF(350, 250)
    end = QPointF(500, 350)
    if control == "zoom":
        event = QWheelEvent(
            start,
            start,
            QPoint(),
            QPoint(0, 360),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,  # noqa: FBT003  # Qt requires this positional argument.
        )
        QCoreApplication.sendEvent(widget, event)
    else:
        button = Qt.MouseButton.LeftButton if control == "rotate" else Qt.MouseButton.MiddleButton
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            start,
            start,
            button,
            button,
            Qt.KeyboardModifier.NoModifier,
        )
        move = QMouseEvent(
            QEvent.Type.MouseMove,
            end,
            end,
            Qt.MouseButton.NoButton,
            button,
            Qt.KeyboardModifier.NoModifier,
        )
        release = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            end,
            end,
            button,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        for mouse_event in (press, move, release):
            QCoreApplication.sendEvent(widget, mouse_event)

    after = widget.grabFramebuffer()
    assert not after.isNull()
    assert after != before, f"{control} did not change the rendered image"


def test_reparenting_recreates_context_and_preserves_model() -> None:
    # Isolate native context destruction and recreation in case a driver crashes or hangs.
    script = """
import sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtCore import QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QWidget
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
first = QWidget()
second = QWidget()
first.resize(800, 600)
second.resize(800, 600)
widget = QtCadWidget(first)
widget.resize(800, 600)
model = read_step(sys.argv[2])
widget.set_model(model)
picks = []
widget.clicked.connect(picks.append)

def find_model():
    for x in range(80, 800, 80):
        for y in range(60, 600, 60):
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
            if picks:
                return picks.pop()
    raise AssertionError("no click found the model")

first.show()
widget.show()
assert QTest.qWaitForWindowExposed(first, 5000), "first window was not exposed"
assert not widget.grabFramebuffer().isNull()
before = find_model()
destroyed = []
widget.context().aboutToBeDestroyed.connect(lambda: destroyed.append(True))
second.show()
assert QTest.qWaitForWindowExposed(second, 5000), "second window was not exposed"
widget.setParent(second)
widget.show()
app.processEvents()
assert destroyed, "the original context was not destroyed"
assert not widget.grabFramebuffer().isNull()
assert find_model() == before, "the model changed after reparenting"
widget.close()
first.close()
second.close()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script, package_root, str(SCREW_STEP_FILE.resolve())],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("recover_with", ["retry", "close"])
def test_cleanup_waits_for_context_and_releases_once(qtbot: QtBot, recover_with: str) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    model = read_step(SCREW_STEP_FILE)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()
    _click_model(widget)
    native = widget._viewer  # noqa: SLF001
    assert native is not None
    errors: list[str] = []
    widget.rendering_failed.connect(errors.append)
    widget.doneCurrent()
    with pytest.raises(RuntimeError, match="owning OpenGL context"):
        native.close()
    with patch.object(widget, "makeCurrent"):
        widget.close()
        assert not native.is_valid
        assert widget.viewer_error is not None
        assert len(errors) == 1
        with pytest.raises(ViewerInvalidError):
            widget.set_model(read_step(LINKRODS_STEP_FILE))
        widget.retry_rendering()
        widget.close()
        assert len(errors) == 1
        assert widget._pending_viewers == [native]  # noqa: SLF001
    if recover_with == "retry":
        widget.retry_initialization()
        with qtbot.wait_exposed(widget):
            widget.show()
        assert not widget.grabFramebuffer().isNull()
        _click_model(widget)
    else:
        widget.close()
        widget.close()
    assert widget.viewer_error is None
    assert widget._pending_viewers == []  # noqa: SLF001
    assert not native.is_valid


@pytest.mark.parametrize("callback", ["paint", "input"])
def test_invalid_viewer_blocks_controls_and_recreates_on_retry(qtbot: QtBot, callback: str) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(800, 600)
    model = read_step(SCREW_STEP_FILE)
    widget.set_model(model)
    with qtbot.wait_exposed(widget):
        widget.show()
    _click_model(widget)
    native = widget._viewer  # noqa: SLF001
    assert native is not None
    native.invalidate()
    errors: list[str] = []
    widget.rendering_failed.connect(errors.append)
    if callback == "paint":
        widget.grabFramebuffer()
    else:
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    assert widget.viewer_error is not None
    assert len(errors) == 1
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    widget.mouseMoveEvent(
        QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(100, 100),
            QPointF(100, 100),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    widget.wheelEvent(
        QWheelEvent(
            QPointF(100, 100),
            QPointF(100, 100),
            QPoint(),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,  # noqa: FBT003  # Qt requires this positional argument.
        )
    )
    widget.fit_all()
    widget.grabFramebuffer()
    assert len(errors) == 1
    widget.retry_rendering()

    def fail_retry(_width: int, _height: int) -> None:
        msg = "retry failed"
        raise RuntimeError(msg)

    with patch("composeui_cad.qtcadwidget.Viewer", side_effect=fail_retry):
        widget.grabFramebuffer()
    assert widget.initialization_error == "retry failed"
    widget.retry_initialization()
    assert not widget.grabFramebuffer().isNull()
    assert widget._viewer is not native  # noqa: SLF001
    _click_model(widget)


def test_input_context_acquisition_failure_is_reported_without_invalidating(qtbot: QtBot) -> None:
    widget = QtCadWidget()
    qtbot.add_widget(widget)
    widget.resize(100, 100)
    widget.set_model(read_step(SCREW_STEP_FILE))
    with qtbot.wait_exposed(widget):
        widget.show()
    widget.doneCurrent()
    errors: list[str] = []
    widget.rendering_failed.connect(errors.append)
    with patch.object(widget, "makeCurrent"):
        _send_wheel(widget, 120)
    assert errors == ["Could not make the widget's OpenGL context current"]
    assert widget.viewer_error is None
    widget.retry_rendering()
    assert not widget.grabFramebuffer().isNull()


@LINUX_ONLY
@pytest.mark.parametrize("context_available", [True, False])
def test_deferred_cleanup_during_context_destruction(
    tmp_path: Path, *, context_available: bool
) -> None:
    compiler = shutil.which("cc")
    assert compiler is not None
    shim = tmp_path / "egl_failure_shim.so"
    subprocess.run(  # noqa: S603  # Compile the fixed test shim.
        [
            compiler,
            "-shared",
            "-fPIC",
            str(Path(__file__).with_name("egl_failure_shim.c")),
            "-ldl",
            "-o",
            str(shim),
        ],
        check=True,
        timeout=30,
    )
    script = """
import ctypes, sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtCore import QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication, QWidget
from composeui_cad import read_step
from composeui_cad.qtcadwidget import QtCadWidget

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
first, second = QWidget(), QWidget()
first.resize(800, 600)
second.resize(800, 600)
widget = QtCadWidget(first)
widget.resize(800, 600)
model = read_step(sys.argv[2])
widget.set_model(model)
first.show()
widget.show()
assert QTest.qWaitForWindowExposed(first, 5000)
assert not widget.grabFramebuffer().isNull()
old = widget.context()
widget.doneCurrent()
with patch.object(widget, "makeCurrent"):
    widget.close()
assert widget.viewer_error is not None
assert len(widget._pending_viewers) == 1
old.aboutToBeDestroyed.disconnect(widget._context_cleanup)
destroyed = []
shim = ctypes.CDLL(None)

def cleanup_at_destruction():
    widget.doneCurrent()
    if sys.argv[3] == "yes":
        widget._context_destroyed()
    else:
        with patch.object(widget, "makeCurrent"):
            shim.start_egl_call_watch()
            widget._context_destroyed()
            assert shim.finish_egl_call_watch() == 0, "cleanup attempted to bind an unsafe context"
    assert not widget._pending_viewers
    destroyed.append(True)

old.aboutToBeDestroyed.connect(cleanup_at_destruction)
second.show()
assert QTest.qWaitForWindowExposed(second, 5000)
widget.setParent(second)
assert destroyed == [True]
widget.show()
app.processEvents()
assert widget.viewer_error is None
assert widget.initialization_error is None
assert not widget.grabFramebuffer().isNull()
picks = []
widget.clicked.connect(picks.append)

def find_model():
    for x in range(80, 800, 80):
        for y in range(60, 600, 60):
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
            if picks:
                return picks.pop()
    raise AssertionError("no click found the model")

find_model()  # The committed model is still there.
widget.close()
first.close()
second.close()
"""
    env = os.environ.copy()
    add_shim(env, shim)
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603  # Bound native crash and deadlock risks.
        [
            sys.executable,
            "-c",
            script,
            package_root,
            str(SCREW_STEP_FILE.resolve()),
            "yes" if context_available else "no",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_close_and_reopen_has_no_gl_or_surface_warning() -> None:
    # Capture native output through process shutdown, not just pytest's test-body capture.
    bootstrap = """
import sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
import pytest
sys.exit(pytest.main([
    sys.argv[2], "--no-cov", "-s", "-q",
    "-k", "test_model_can_be_clicked_after_close_and_reopen",
]))
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", bootstrap, package_root, str(Path(__file__).resolve())],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "GL_INVALID_ENUM" not in output, output
    assert "a Window is created without a EGL Surface" not in output, output


@LINUX_ONLY
def test_native_operation_and_context_restoration_failures_are_both_reported(
    tmp_path: Path,
) -> None:
    compiler = shutil.which("cc")
    assert compiler is not None
    shim = tmp_path / "egl_failure_shim.so"
    source = Path(__file__).with_name("egl_failure_shim.c")
    subprocess.run(  # noqa: S603  # Compile the fixed test shim.
        [compiler, "-shared", "-fPIC", str(source), "-ldl", "-o", str(shim)],
        check=True,
        timeout=30,
    )
    script = """
import ctypes, sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication
from composeui_cad.qtcadwidget import QtCadWidget
from composeui_cad.viewer import ContextRestoreError, ViewerInvalidError

app = QApplication([])
widget = QtCadWidget()
widget.resize(100, 100)
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
assert widget.initialization_error is None
widget.makeCurrent()
try:
    ctypes.CDLL(None).inject_egl_restore_failure()
    try:
        widget._viewer.zoom(-1)
    except ContextRestoreError as error:
        assert "Zoom factor must be positive" in str(error), str(error)
        assert "restore the previous OpenGL context and surfaces" in str(error), str(error)
    else:
        raise AssertionError("Expected a context restoration error")
    assert not widget._viewer.is_valid
    try:
        widget.fit_all()
    except ViewerInvalidError:
        pass
    else:
        raise AssertionError("Expected the native viewer to reject reuse")
    assert widget.viewer_error is not None
    widget.retry_rendering()
    widget.grabFramebuffer()
    assert widget.viewer_error is None
    assert widget._viewer.is_valid
finally:
    widget.doneCurrent()
widget.close()
app.processEvents()
"""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    env = os.environ.copy()
    add_shim(env, shim)
    result = subprocess.run(  # noqa: S603  # Run the native failure scenario in isolation.
        [sys.executable, "-c", script, package_root],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
