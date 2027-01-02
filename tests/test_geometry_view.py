"""Check the view for ComposeUI in real windows."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from unittest.mock import patch

import attrs
import composeui as cui
import pytest
from qtpy.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt
from qtpy.QtGui import QColor, QImage, QMouseEvent
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QFileDialog, QLabel, QToolButton, QWidget

import composeui_cad
from composeui_cad import DistanceLabel, Label, measure_distance, read_step
from composeui_cad.app import GeometryPick, GeometryView
from composeui_cad.qtcadwidget import QtCadWidget
from tests.approx import approx
from tests.images import count_red, find_top_dot
from tests.mouse import check_upright, project, rest_mouse

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

    from composeui_cad.viewer import Vector

DATA = Path(__file__).parent / "data" / "step"
SCREW_STEP_FILE = DATA / "screw.step"
ASSEMBLY_STEP_FILE = DATA / "assembly.step"
LINKRODS_STEP_FILE = DATA / "linkrods.step"
ANTENNA_STEP_FILE = DATA / "antenna.step"
LOOSE_EDGE_STEP_FILE = DATA / "loose_edge.step"
# Import the tested package, not the editable one that a finder can add.
FIND_PACKAGE = """
import sys
sys.path.insert(0, sys.argv[1])
sys.meta_path[:] = [
    finder for finder in sys.meta_path
    if type(finder).__module__ != "_editable_skbc_composeui_cad"
]
"""
# PySide has no `QTest.qWaitFor`.
WAIT_FOR = """
import time
from qtpy.QtTest import QTest

def wait_for(condition):
    deadline = time.monotonic() + 5
    while not condition() and time.monotonic() < deadline:
        QTest.qWait(10)
    return condition()
"""


def _run_child(script: str, *arguments: str, **env: str) -> None:
    """Run a script in a process: Qt selects its OpenGL integration once per process."""
    package_root = str(Path(composeui_cad.__file__).absolute().parent.parent)
    child_env = {**os.environ, **env}
    if "QT_XCB_GL_INTEGRATION" not in env:
        # The import of the widget in this process set it. The child must select EGL itself.
        child_env.pop("QT_XCB_GL_INTEGRATION", None)
    result = subprocess.run(  # noqa: S603  # Interpreter and script are fixed.
        [sys.executable, "-c", FIND_PACKAGE + script, package_root, *arguments],
        env=child_env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@cui.define_view
class _MainView(cui.MainView):
    geometry: GeometryView = cui.child(GeometryView)


@cui.define_view
class _FilledMainView(cui.MainView):
    geometry: GeometryView = cui.field(GeometryView, fill=True)


def _show(qtbot: QtBot, main_view: cui.MainView) -> tuple[QWidget, QtCadWidget]:
    main_view.render(cui.RendererType.QT)
    window = main_view.renderer.qt_object  # type: ignore[union-attr]
    assert isinstance(window, QWidget)
    qtbot.addWidget(window)
    window.resize(700, 700)
    with qtbot.waitExposed(window):
        window.show()
    widget = window.findChild(QtCadWidget)
    assert isinstance(widget, QtCadWidget)
    return window, widget


def _click_model(view: GeometryView, widget: QtCadWidget) -> QPoint:
    """Click the view until the click finds a face, and return the place."""
    picks: list[GeometryPick] = []
    view.clicked.connect(picks.append)
    for x in range(20, widget.width(), 25):
        for y in range(20, widget.height(), 25):
            QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(x, y))
            if picks:
                return QPoint(x, y)
    pytest.fail("No click found the model")


def _hover_text(window: QWidget) -> str | None:
    """Return the visible text on the CAD widget."""
    widget = window.findChild(QtCadWidget)
    assert isinstance(widget, QtCadWidget)
    labels = [label.text() for label in widget.findChildren(QLabel) if label.isVisible()]
    return labels[0] if labels else None


def test_view_follows_its_model(qtbot: QtBot) -> None:
    main_view = _MainView()
    view = main_view.geometry
    _window, widget = _show(qtbot, main_view)
    empty = widget.grabFramebuffer()

    view.cad_model = read_step(SCREW_STEP_FILE)
    screw = widget.grabFramebuffer()
    view.cad_model = read_step(LINKRODS_STEP_FILE)
    linkrods = widget.grabFramebuffer()
    view.cad_model = None

    assert empty not in (screw, linkrods)
    assert screw != linkrods
    assert widget.grabFramebuffer() == empty


def test_view_shows_a_model_set_before_its_widget_exists(qtbot: QtBot) -> None:
    main_view = _MainView()
    main_view.geometry.cad_model = read_step(SCREW_STEP_FILE)
    _window, widget = _show(qtbot, main_view)
    shown = widget.grabFramebuffer()
    main_view.geometry.cad_model = None
    assert shown != widget.grabFramebuffer()


def test_view_draws_its_edges(qtbot: QtBot) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.edge_color = "#ff0000"
    view.cad_model = read_step(SCREW_STEP_FILE)
    _window, widget = _show(qtbot, main_view)

    thin = count_red(widget.grabFramebuffer())
    view.edge_width = 4
    assert 0 < thin < count_red(widget.grabFramebuffer()) / 2
    view.edge_color = "#00ff00"
    assert count_red(widget.grabFramebuffer()) == 0
    view.edge_color = "#ff0000"
    view.edges = False
    assert count_red(widget.grabFramebuffer()) == 0


def _drag(widget: QtCadWidget) -> None:
    start, end = QPoint(200, 200), QPoint(260, 230)
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=start)
    # `qtbot.mouseMove` sends no button.
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(end),
        QPointF(end),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QCoreApplication.sendEvent(widget, event)
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=end)


def test_study_keeps_the_camera_of_the_user(qtbot: QtBot, tmp_path: Path) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(SCREW_STEP_FILE)
    _window, widget = _show(qtbot, main_view)
    changes: list[object] = []
    view.camera_changed.connect(lambda: changes.append(view.camera))
    _drag(widget)
    assert isinstance(view.camera, cui.MeshCamera)
    assert changes == [view.camera]
    moved = widget.grabFramebuffer()
    main_view.save_state(tmp_path / "study.json")

    opened = _MainView()
    opened.load_state(tmp_path / "study.json")
    assert opened.geometry.camera == view.camera
    opened.geometry.cad_model = read_step(SCREW_STEP_FILE)
    _window, opened_widget = _show(qtbot, opened)
    assert opened_widget.grabFramebuffer() == moved
    opened.geometry.cad_model = read_step(SCREW_STEP_FILE)  # A new model keeps the camera too.
    assert opened_widget.grabFramebuffer() == moved

    opened.geometry.fit_camera()
    assert opened.geometry.camera == view.camera.side()
    assert opened_widget.grabFramebuffer() != moved
    opened.geometry.fit_camera()  # Without a camera of the user, there is nothing to change.
    assert opened.geometry.camera == view.camera.side()


def test_presets_look_from_their_sides(qtbot: QtBot) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(SCREW_STEP_FILE)
    _window, widget = _show(qtbot, main_view)
    default = widget.grabFramebuffer()
    images: list[QImage] = []
    for preset in (cui.CameraPreset.TOP, cui.CameraPreset.FRONT):
        view.camera = preset
        images.append(widget.grabFramebuffer())
    assert images[0] != images[1]
    view.camera = cui.CameraSide(direction=(0, -1, 0))
    assert widget.grabFramebuffer() == images[1]
    view.camera = None
    assert widget.grabFramebuffer() == default


@pytest.mark.parametrize(
    ("up", "sides"),
    [
        # From the right, the front, and the top; from the front; from the top
        ("x", [((1, 1, -1), (1, 0, 0)), ((0, 0, -1), (1, 0, 0)), ((1, 0, 0), (0, 0, 1))]),
        ("y", [((1, 1, 1), (0, 1, 0)), ((0, 0, 1), (0, 1, 0)), ((0, 1, 0), (0, 0, -1))]),
    ],
)
def test_presets_follow_the_axis_that_points_up(
    qtbot: QtBot,
    up: Literal["x", "y"],
    sides: list[tuple[tuple[int, int, int], tuple[int, int, int]]],
) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(ANTENNA_STEP_FILE)
    _window, widget = _show(qtbot, main_view)
    presets = (None, cui.CameraPreset.FRONT, cui.CameraPreset.TOP)
    turned = widget.grabFramebuffer()
    for preset, (direction, view_up) in zip(presets, sides):
        view.up = "z"
        view.camera = preset
        with_z_up = widget.grabFramebuffer()
        view.up = up
        turned = widget.grabFramebuffer()
        assert turned != with_z_up
        view.camera = cui.CameraSide(direction=direction, view_up=view_up)
        assert widget.grabFramebuffer() == turned
        view.up = "z"  # A side has its own direction up.
        assert widget.grabFramebuffer() == turned

    _drag(widget)
    moved = view.camera
    assert isinstance(moved, cui.MeshCamera)
    image = widget.grabFramebuffer()
    view.up = up
    assert view.camera == moved
    assert widget.grabFramebuffer() == image
    # The next preset and the next model follow the axis too.
    view.camera = presets[-1]
    assert widget.grabFramebuffer() == turned
    view.cad_model = read_step(ANTENNA_STEP_FILE)
    assert widget.grabFramebuffer() == turned


@pytest.mark.parametrize(("up", "vertical"), [("x", (1, 0, 0)), ("y", (0, 1, 0))])
def test_drag_keeps_the_axis_that_points_up(
    qtbot: QtBot, up: Literal["x", "y"], vertical: Vector
) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(ANTENNA_STEP_FILE)
    view.up = up
    _window, widget = _show(qtbot, main_view)
    _drag(widget)
    check_upright(widget, vertical)


def test_labels_follow_the_language(qtbot: QtBot, tmp_path: Path) -> None:
    (tmp_path / "fr.json").write_text('{"Base": "Socle", "Gap": "Jeu"}', encoding="utf-8")

    @cui.define_view
    class TranslatedView(_MainView):
        translations_dir = tmp_path

    main_view = TranslatedView()
    view = main_view.geometry
    model = read_step(ASSEMBLY_STEP_FILE)
    view.cad_model = model
    gap = measure_distance(model.parts[0], model.parts[-1])
    _window, widget = _show(qtbot, main_view)
    plain = widget.grab().toImage()
    view.labels = [
        Label(cui.T("Base"), at=model.parts[0]),
        Label("fixed", at=model.parts[1]),
        DistanceLabel(gap, text=cui.T("Gap")),
        DistanceLabel(gap),
    ]
    english = widget.grab().toImage()
    assert english != plain
    main_view.set_language("fr")
    assert [label.text for label in view.labels] == ["Socle", "fixed", "Jeu", None]
    assert widget.grab().toImage() != english
    main_view.set_language("en")
    assert widget.grab().toImage() == english
    view.labels = []
    assert widget.grab().toImage() == plain


@pytest.mark.parametrize("changes_later", [False, True])
def test_click_on_an_axis_follows_the_axis_that_points_up(
    qtbot: QtBot, *, changes_later: bool
) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(ANTENNA_STEP_FILE)
    green, blue = "#4ade80", "#60a5fa"
    if changes_later:
        _window, widget = _show(qtbot, main_view)
        view.up = "x"
        assert find_top_dot(widget, green) is None  # The axes stay hidden.
        view.orientation_axes = True
        view.up = "y"
    else:
        view.up = "y"
        view.orientation_axes = True
        _window, widget = _show(qtbot, main_view)
    # The end of y is the highest. From there, -z points up, and from the end of -z, y does.
    for color, direction, view_up in (
        (green, (0, 1, 0), (0, 0, -1)),
        (blue, (0, 0, -1), (0, 1, 0)),
    ):
        dot = find_top_dot(widget, color)
        assert dot is not None
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=dot)
        assert isinstance(view.camera, cui.MeshCamera)
        assert view.camera.side().direction == approx(direction)
        assert view.camera.view_up == approx(view_up)


def test_unknown_axis_up_is_rejected() -> None:
    view = GeometryView()
    with pytest.raises(ValueError, match="up"):
        view.up = "-y"  # type: ignore[assignment]
    assert view.up == "z"


def test_view_shows_the_parts_and_colors_of_the_file(qtbot: QtBot) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(ASSEMBLY_STEP_FILE)
    view.camera = cui.CameraPreset.TOP
    window, widget = _show(qtbot, main_view)
    colored = widget.grabFramebuffer()
    picks: list[GeometryPick] = []
    view.clicked.connect(picks.append)
    center = widget.rect().center()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=center)
    assert [(pick.item, pick.part) for pick in picks] == [
        (view.cad_model.faces[17], view.cad_model.parts[2])
    ]
    view.hover_texts = {"part": "{name}"}
    rest_mouse(qtbot, widget, center)
    assert _hover_text(window) == "bolt"

    view.file_colors = False
    plain = widget.grabFramebuffer()
    middle = QPoint(plain.width() // 2, plain.height() // 2)
    assert colored.pixelColor(middle).red() > colored.pixelColor(middle).blue()
    assert plain.pixelColor(middle).red() < plain.pixelColor(middle).blue()


def test_part_without_a_name_has_no_text_at_the_mouse(qtbot: QtBot, tmp_path: Path) -> None:
    content = ASSEMBLY_STEP_FILE.read_text(encoding="utf-8")
    path = tmp_path / "unnamed.step"
    for name in ("bolt", "pair", "machine"):
        content = content.replace(f"PRODUCT('{name}','{name}'", "PRODUCT('',''")
    for use in ("bolts", "right bolt"):
        content = content.replace(f"'{use}'", "''")
    path.write_text(content, encoding="utf-8")
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(path)
    # The left bolt still has the name of its use.
    assert [part.name for part in view.cad_model.parts[1:3]] == ["left bolt", None]
    view.camera = cui.CameraPreset.TOP
    view.hover_texts = {"part": "{name}", "face": "{number}"}
    window, widget = _show(qtbot, main_view)
    rest_mouse(qtbot, widget, widget.rect().center())
    assert _hover_text(window) == "17"


def test_view_gives_the_clicked_face_and_writes_it_at_the_mouse(qtbot: QtBot) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(SCREW_STEP_FILE)
    window, widget = _show(qtbot, main_view)
    place = _click_model(view, widget)
    picks: list[GeometryPick] = []
    view.clicked.connect(picks.append)
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
    pick = picks[0]
    assert _hover_text(window) is None

    rest_mouse(qtbot, widget, place)
    x, y, z = (f"{value:.6g}" for value in pick.point)
    lines = ("Part: the product name", f"Face: {pick.item.index}", f"Point: {x}, {y}, {z}")
    assert _hover_text(window) == "\n".join(lines)
    label = next(label for label in widget.findChildren(QLabel) if label.isVisible())
    assert widget.rect().contains(label.geometry())
    assert not label.geometry().contains(place)

    # Code changes the model while ComposeUI blocks the signals of the widget.
    view.cad_model = None
    assert _hover_text(window) is None

    view.hover_texts = {"face": "Side {number}"}
    view.cad_model = read_step(SCREW_STEP_FILE)
    rest_mouse(qtbot, widget, place)
    assert _hover_text(window) == f"Side {pick.item.index}"
    view.hover_texts = {}
    assert _hover_text(window) is None
    assert len(picks) == 1


def test_view_shows_its_groups_and_names_them_in_a_click(qtbot: QtBot, tmp_path: Path) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.edges = False
    view.cad_model = read_step(SCREW_STEP_FILE)
    _window, widget = _show(qtbot, main_view)
    plain = widget.grabFramebuffer()
    picks: list[GeometryPick] = []
    view.clicked.connect(picks.append)
    place = _click_model(view, widget)

    def click() -> GeometryPick:
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
        return picks[-1]

    face = picks[-1].item
    view.groups = {"head": [face], "all": view.cad_model.faces, "none": []}
    assert widget.grabFramebuffer() == plain
    pick = click()
    assert (pick.item, pick.group, pick.groups) == (face, None, ("head", "all"))

    images = [plain]
    for names in (["head"], ["all", "head"], ["none", "all"], ["missing"]):
        view.shown_groups = names
        images.append(widget.grabFramebuffer())
    assert all(image not in images[:index] for index, image in enumerate(images))
    view.shown_groups = ["all", "head"]
    assert click().group == "head"
    view.shown_groups = ["head", "all"]
    assert click().group == "all"

    view.shown_groups = ["missing"]
    view.other_faces = cui.OtherCells.SHOWN
    assert widget.grabFramebuffer() not in images
    view.other_faces = cui.OtherCells.HIDDEN
    view.cad_model, shown = None, widget.grabFramebuffer()
    assert widget.grabFramebuffer() == shown  # Nothing was drawn.

    main_view.save_state(tmp_path / "study.json")
    opened = _MainView()
    opened.load_state(tmp_path / "study.json")
    assert opened.geometry.shown_groups == ["missing"]
    assert opened.geometry.other_faces is cui.OtherCells.HIDDEN


def test_view_gives_and_colors_edges_and_vertices(qtbot: QtBot) -> None:
    main_view = _MainView()
    view = main_view.geometry
    model = view.cad_model = read_step(LOOSE_EDGE_STEP_FILE)
    view.camera = cui.MeshCamera(position=(5, -3, 150), focal_point=(5, -3, 0), view_up=(0, 1, 0))
    window, widget = _show(qtbot, main_view)
    picks: list[GeometryPick] = []
    view.clicked.connect(picks.append)

    def click(x: float, y: float) -> GeometryPick:
        place = QPoint(*(round(at) for at in project(widget, (x, y, 0))))
        QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=place)
        rest_mouse(qtbot, widget, place)
        return picks[-1]

    assert isinstance(click(10, -19.5).item, composeui_cad.Face)
    view.pickable = ["edges", "vertices"]
    count = len(picks)
    edge, vertex = click(10, -20).item, click(-20, -20).item
    assert (type(edge), type(vertex)) == (composeui_cad.Edge, composeui_cad.Vertex)
    assert _hover_text(window) is not None
    assert f"Vertex: {vertex.index}\n" in str(_hover_text(window))
    click(10, -20)
    assert f"Edge: {edge.index}\n" in str(_hover_text(window))
    assert picks[count].part == model.parts[0]

    plain = widget.grabFramebuffer()
    view.groups = {"ends": [vertex], "all": [edge, vertex, *model.faces]}
    view.shown_groups = ["ends"]
    marked = widget.grabFramebuffer()
    assert marked != plain
    assert marked.pixel(widget.rect().center()) == plain.pixel(widget.rect().center())
    assert click(-20, -20).group == "ends"
    assert picks[-1].groups == ("ends", "all")
    view.groups = {"side": [edge]}
    view.shown_groups = ["side"]
    x, y = (round(at) for at in project(widget, (10, -20, 0)))
    assert widget.grabFramebuffer().pixel(x, y) != plain.pixel(x, y)
    view.groups = {"ends": [vertex], "all": [edge, vertex, *model.faces]}
    view.shown_groups = ["ends", "all"]  # The first color is the one of the model.
    assert widget.grabFramebuffer().pixel(widget.rect().center()) != plain.pixel(
        widget.rect().center()
    )


def test_unknown_pickable_is_rejected() -> None:
    with pytest.raises(ValueError, match="pickable"):
        GeometryView(pickable=["face"])  # type: ignore[list-item]


def test_text_at_the_mouse_stays_inside_the_view(qtbot: QtBot) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.cad_model = read_step(SCREW_STEP_FILE)
    window, widget = _show(qtbot, main_view)
    view.hover_texts = {"face": "A long text " * 4 + "{number}"}
    # Close to the model, which then fills the view
    corner = QPoint(widget.width() - 5, widget.height() - 5)
    _drag(widget)
    camera = view.camera
    assert isinstance(camera, cui.MeshCamera)
    x, y, z = (at + (eye - at) / 50 for eye, at in zip(camera.position, camera.focal_point))
    view.camera = attrs.evolve(camera, position=(x, y, z))
    rest_mouse(qtbot, widget, corner)
    assert _hover_text(window) is not None
    label = next(label for label in widget.findChildren(QLabel) if label.isVisible())
    assert widget.rect().contains(label.geometry())
    assert not label.geometry().contains(corner)


@pytest.mark.parametrize(
    "texts", [{"faces": "{number}"}, {"face": "{x}"}, {"point": "{x"}, {"point": "{x.a}"}]
)
def test_wrong_hover_text_is_rejected(texts: dict[str, str]) -> None:
    view = GeometryView()
    with pytest.raises(ValueError, match="text"):
        view.hover_texts = texts


@pytest.mark.parametrize("is_growing", [True, False])
def test_view_reports_a_viewer_lost_in_a_paint(
    qtbot: QtBot, caplog: pytest.LogCaptureFixture, *, is_growing: bool
) -> None:
    main_view = _MainView()
    view = main_view.geometry
    messages: list[str] = []
    view.failed.connect(messages.append)
    _window, widget = _show(qtbot, main_view)
    view.cad_model = read_step(SCREW_STEP_FILE)
    height = view.height
    shown = widget.grabFramebuffer()

    assert widget._viewer is not None  # noqa: SLF001  # No real event invalidates it alone.
    widget._viewer.invalidate()  # noqa: SLF001
    if is_growing:
        # Qt can paint the taller widget at once, while ComposeUI blocks the widget's signals.
        view.height += 50
    else:
        widget.update()
    qtbot.waitUntil(lambda: len(messages) == 1)
    assert messages[0] in caplog.text

    view.height = height
    view.cad_model = read_step(SCREW_STEP_FILE)
    qtbot.waitUntil(lambda: widget.grabFramebuffer() == shown)
    assert len(messages) == 1


@pytest.mark.parametrize("has_next_model", [True, False])
def test_view_does_not_draw_a_model_that_it_could_not_remove(
    qtbot: QtBot, *, has_next_model: bool
) -> None:
    main_view = _MainView()
    view = main_view.geometry
    messages: list[str] = []
    view.failed.connect(messages.append)
    _window, widget = _show(qtbot, main_view)
    empty = widget.grabFramebuffer()
    first = read_step(SCREW_STEP_FILE)
    view.cad_model = first
    shown = widget.grabFramebuffer()

    widget.doneCurrent()
    with patch.object(widget, "makeCurrent"):  # The context is not available.
        view.cad_model = read_step(LINKRODS_STEP_FILE) if has_next_model else None
        # The viewer is now invalid and cannot be released. Only the last failure is reported.
        view.cad_model = None if has_next_model else read_step(LINKRODS_STEP_FILE)
    qtbot.waitUntil(lambda: len(messages) == 1)
    assert "context current" in messages[0]
    widget.retry_rendering()
    assert widget.grabFramebuffer() == empty

    view.cad_model = first
    assert widget.grabFramebuffer() == shown
    assert len(messages) == 1


def test_view_can_be_declared_with_a_model() -> None:
    # ComposeUI keeps each class of views, so this model lives until the process ends. In the
    # process of the tests, nanobind would sometimes report it as a leak.
    script = """
import composeui as cui
from qtpy.QtWidgets import QApplication
from composeui_cad import QtCadWidget, read_step
from composeui_cad.app import GeometryView

cad_model = read_step(sys.argv[2])

@cui.define_view
class MainView(cui.MainView):
    # ComposeUI copies the arguments of `child`.
    geometry: GeometryView = cui.child(GeometryView, cad_model=cad_model)

app = QApplication([])
main_view = MainView()
assert main_view.geometry.cad_model is cad_model
main_view.render(cui.RendererType.QT)
window = main_view.renderer.qt_object
window.show()
assert QTest.qWaitForWindowExposed(window, 5000)
widget = window.findChild(QtCadWidget)
shown = widget.grabFramebuffer()
main_view.geometry.cad_model = None
assert widget.grabFramebuffer() != shown
"""
    _run_child(WAIT_FOR + script, str(SCREW_STEP_FILE))


def test_saved_study_omits_the_view_state(tmp_path: Path) -> None:
    main_view = _MainView()
    unchanged = main_view.file_data()
    main_view.geometry.cad_model = read_step(SCREW_STEP_FILE)
    main_view.geometry.height = 250
    assert main_view.file_data() == unchanged
    main_view.save_state(tmp_path / "study.json")


def test_view_keeps_its_height(qtbot: QtBot) -> None:
    main_view = _MainView()
    first, second = 250, 300
    main_view.geometry.height = first
    _window, widget = _show(qtbot, main_view)
    assert widget.height() == first
    main_view.geometry.height = second
    qtbot.waitUntil(lambda: widget.height() == second)


def test_view_fills_its_column(qtbot: QtBot) -> None:
    main_view = _FilledMainView()
    window, widget = _show(qtbot, main_view)
    height = widget.height()
    assert height > main_view.geometry.height
    main_view.geometry.height = 250  # The column decides.
    window.resize(700, 900)
    qtbot.waitUntil(lambda: widget.height() > height)


def test_view_can_take_the_whole_window(qtbot: QtBot) -> None:
    main_view = _MainView()
    main_view.geometry.can_enlarge = True
    window, widget = _show(qtbot, main_view)
    button = next(
        button
        for button in window.findChildren(QToolButton)
        if button.text() == main_view.geometry.enlarge_text
    )
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: widget.height() > main_view.geometry.height)
    enlarged = widget.height()
    main_view.geometry.height = 300
    assert (widget.minimumHeight(), widget.height()) == (400, enlarged)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: widget.height() == main_view.geometry.height)


def test_filled_view_can_take_the_whole_window(qtbot: QtBot) -> None:
    main_view = _FilledMainView()
    main_view.geometry.can_enlarge = True
    window, widget = _show(qtbot, main_view)
    button = next(
        button
        for button in window.findChildren(QToolButton)
        if button.text() == main_view.geometry.enlarge_text
    )
    height = widget.height()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: button.text() == main_view.geometry.restore_text)
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: widget.height() == height)


def test_view_saves_its_image(
    qtbot: QtBot, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    main_view = _MainView()
    view = main_view.geometry
    view.title = "Screw: M8"
    view.description = "A screw with a slotted head"
    view.save_image_text = "Export"
    view.orientation_axes = True
    view.cad_model = read_step(SCREW_STEP_FILE)
    window, widget = _show(qtbot, main_view)
    assert widget.accessibleName() == view.title
    assert widget.accessibleDescription() == view.description
    button = next(
        button for button in window.findChildren(QToolButton) if button.text() == "Export"
    )

    def save(path: str) -> str:
        """Click the button, choose the path, and return the name that the dialog suggests."""
        with patch.object(QFileDialog, "getSaveFileName", return_value=(path, "")) as dialog:
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        name = dialog.call_args.args[2]
        assert isinstance(name, str)
        return name

    assert save(str(tmp_path / "screw")) == "Screw_ M8.png"
    image = QImage(str(tmp_path / "screw.png"))
    model = widget.image(2)
    assert image.width() == widget.width() * 2
    # The title is above the model.
    top = image.height() - widget.height() * 2
    assert image.copy(0, top, image.width(), widget.height() * 2) == model.convertToFormat(
        image.format()
    )
    title = image.copy(0, 0, image.width(), top)
    white = QImage(title.size(), title.format())
    white.fill(QColor("white"))
    assert title != white

    view.title = ""
    assert save("") == "model.png"  # The user cancels.
    assert [path.name for path in tmp_path.iterdir()] == ["screw.png"]
    assert caplog.messages == []
    save(str(tmp_path / "missing" / "screw.png"))
    assert "Cannot save" in caplog.messages[-1]
    with patch.object(QtCadWidget, "image", side_effect=RuntimeError("no viewer")):
        save(str(tmp_path / "other.png"))
    assert "no viewer" in caplog.messages[-1]
    assert not (tmp_path / "other.png").exists()


@pytest.mark.parametrize("mesh_page", ["same page", "first tab", "none"])
def test_application_shows_a_mesh_and_a_cad_model(mesh_page: str) -> None:
    # A mesh shown first makes Qt select its OpenGL integration before the CAD widget exists.
    # Without a mesh, only the CAD view makes ComposeUI prepare the window for OpenGL.
    script = """
import composeui as cui
from composeui.qtcore.qtapplication import QtApplication
from qtpy.QtCore import QTimer
from qtpy.QtOpenGLWidgets import QOpenGLWidget
from qtpy.QtWidgets import QApplication
from composeui_cad import read_step
from composeui_cad.app import GeometryView

step_file, mesh_page = sys.argv[2:]

@cui.define_view
class MeshTab(cui.TabPage):
    title: str = "Mesh"
    if mesh_page == "none":
        label: cui.LabelView = cui.child(cui.LabelView, text="No mesh")
    else:
        mesh: cui.MeshView = cui.child(cui.MeshView)
    if mesh_page == "same page":
        geometry: GeometryView = cui.child(GeometryView)

@cui.define_view
class CadTab(cui.TabPage):
    title: str = "CAD"
    if mesh_page != "same page":
        geometry: GeometryView = cui.child(GeometryView)

@cui.define_view
class Tabs(cui.TabView):
    mesh: MeshTab = cui.child(MeshTab)
    cad: CadTab = cui.child(CadTab)

@cui.define_view
class MainView(cui.MainView):
    tabs: Tabs = cui.child(Tabs)

def build():
    main_view = MainView()
    if mesh_page != "none":
        main_view.tabs.mesh.mesh.mesh = cui.Mesh(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], {cui.CellType.TETRA: [[0, 1, 2, 3]]}
        )
    return main_view

passed = []

def check(main_view):
    try:
        tabs = main_view.tabs
        window = main_view.renderer.qt_object
        assert QTest.qWaitForWindowExposed(window, 5000)
        native_window = window.winId()
        if mesh_page != "none":
            mesh = tabs.mesh.mesh.renderer.qt_object.findChild(QOpenGLWidget)
            assert wait_for(mesh.isValid)
            mesh_image = mesh.grabFramebuffer()
        if mesh_page != "same page":
            assert "composeui_cad._viewer" not in sys.modules, "OCCT's viewer is loaded too early"
            tabs.current_index = 1
        view = (tabs.mesh if mesh_page == "same page" else tabs.cad).geometry
        messages = []
        view.failed.connect(messages.append)
        widget = view.renderer.qt_object.canvas
        assert wait_for(widget.isValid)
        empty = widget.grabFramebuffer()
        view.cad_model = read_step(step_file)
        assert widget.grabFramebuffer() != empty
        assert widget.initialization_error is None, widget.initialization_error
        if mesh_page != "none":
            assert mesh.grabFramebuffer() == mesh_image, "the CAD model changed the mesh"
        assert window.winId() == native_window, "Qt created the window again"
        QApplication.processEvents()
        assert messages == [], messages
        passed.append(True)
    finally:
        QApplication.quit()

class Application(QtApplication):
    def render(self, backend):
        super().render(backend)
        QTimer.singleShot(0, lambda: check(self.main_view))

sys.argv = sys.argv[:1]
try:
    Application(build_main_view=build).run()
except SystemExit as end:
    assert end.code == 0, end.code
assert passed
"""
    _run_child(WAIT_FOR + script, str(SCREW_STEP_FILE), mesh_page)


@pytest.mark.skipif(
    sys.platform != "linux" or os.environ.get("QT_QPA_PLATFORM") == "wayland",
    reason="Selects GLX, which needs X11",
)
@pytest.mark.parametrize("shows_later", [False, True])
def test_view_reports_a_missing_egl_context_for_each_model(*, shows_later: bool) -> None:
    script = """
import composeui as cui
from qtpy.QtWidgets import QApplication
from composeui_cad import read_step
from composeui_cad.app import GeometryView

@cui.define_view
class MainView(cui.MainView):
    label: cui.LabelView = cui.child(cui.LabelView, text="CAD")
    geometry: GeometryView = cui.child(GeometryView)

app = QApplication([])
main_view = MainView()
view = main_view.geometry
view.is_visible = sys.argv[3] == "False"
messages = []
view.failed.connect(messages.append)
main_view.render(cui.RendererType.QT)
window = main_view.renderer.qt_object
window.show()
assert QTest.qWaitForWindowExposed(window, 5000)
widget = view.renderer.qt_object.canvas
if not view.is_visible:
    app.processEvents()
    assert messages == []
    view.is_visible = True  # Qt can initialize the widget now, while its signals are blocked.
assert wait_for(lambda: len(messages) == 1), messages
assert "EGL context" in messages[0], messages
widget.repaint()
app.processEvents()
assert len(messages) == 1, messages
view.cad_model = read_step(sys.argv[2])
assert wait_for(lambda: len(messages) == 2), messages
"""
    _run_child(
        WAIT_FOR + script, str(SCREW_STEP_FILE), str(shows_later), QT_XCB_GL_INTEGRATION="xcb_glx"
    )


def test_view_is_defined_without_a_toolkit() -> None:
    # A web server or a test can import the view without a display.
    script = """
from composeui_cad.app import GeometryView

GeometryView()
unexpected = {"composeui_cad._viewer", "composeui_cad.qtcadwidget", "qtpy"} & set(sys.modules)
assert not unexpected, unexpected
"""
    _run_child(script)
