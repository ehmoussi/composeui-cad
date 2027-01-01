"""Check the labels of the 3D view: where they point, and what the user sees of them."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from qtpy.QtCore import QPoint, Qt
from qtpy.QtGui import QColor
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QWidget

import composeui_cad as cad
from composeui_cad import _core
from composeui_cad._labels import Box, Projection, Shape, make_mark, place_labels
from composeui_cad._measures import describe
from tests.approx import approx
from tests.mouse import project

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot
    from qtpy.QtGui import QImage

    from composeui_cad._labels import Mark, PlacedLabel
    from composeui_cad.viewer import Vector

STEP_FILES = Path(__file__).parent / "data" / "step"
COLOR = "#ff00ff"
SIZE = (800, 600)


@pytest.fixture
def blocks() -> cad.CadModel:
    """Give cubes of 10 mm, at x = 0, 5, and 15. The third one touches the second one."""
    return cad.read_step(STEP_FILES / "blocks.step")


@pytest.fixture
def ring() -> cad.CadModel:
    """Give a ring of 5 mm, with the radii 10 and 3 mm, around a pin with a radius of 2 mm."""
    return cad.read_step(STEP_FILES / "ring.step")


@pytest.fixture
def assembly() -> cad.CadModel:
    """Give a frame of 100 x 60 x 10 mm, two bolts on it, and a part that is 10 mm away."""
    return cad.read_step(STEP_FILES / "assembly.step")


def _show(qtbot: QtBot, model: cad.CadModel, side: Vector = (1, -2, 2)) -> cad.QtCadWidget:
    widget = cad.QtCadWidget()
    qtbot.addWidget(widget)
    widget.resize(*SIZE)
    widget.set_model(model)
    widget.set_side(side, (0, 0, 1))
    with qtbot.waitExposed(widget):
        widget.show()
    widget.grab()
    # `project` needs a camera, which the widget gives only once it no longer fits the model.
    viewer = widget._viewer  # noqa: SLF001
    assert viewer is not None
    widget.set_camera(*viewer.camera())
    return widget


def _find_color(image: QImage, place: tuple[float, float]) -> str:
    """Return the color of a picture at a place of the widget."""
    scale = image.width() / SIZE[0]
    return image.pixelColor(round(place[0] * scale), round(place[1] * scale)).name()


def _grab(widget: cad.QtCadWidget) -> QImage:
    return widget.grab().toImage()


def _list_colored(image: QImage) -> list[QPoint]:
    color = QColor(COLOR).rgb()
    return [
        QPoint(x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixel(x, y) == color
    ]


def _find_points(item: cad.Part | cad.Face | cad.Edge | cad.Vertex) -> list[list[float]]:
    return _core.list_label_points(item.model, describe(item))


# What the labels point at


@pytest.mark.parametrize("is_vertex", [False, True], ids=["point", "vertex"])
def test_label_follows_its_point(qtbot: QtBot, blocks: cad.CadModel, *, is_vertex: bool) -> None:
    model = cad.remove_parts(blocks, blocks.parts[1:])
    widget = _show(qtbot, model)
    point = (10.0, 0.0, 10.0)
    vertex = next(vertex for vertex in model.list_vertices() if vertex.get_point() == point)
    widget.set_labels([cad.Label("corner", at=vertex if is_vertex else point, color=COLOR)])
    places: list[tuple[float, float]] = []
    for camera in (
        ((30, -40, 40), (5, 5, 5)),
        ((60, -30, 30), (5, 5, 5)),
        ((30, -40, 40), (9, 0, 5)),
    ):
        widget.set_camera(*camera, (0, 0, 1))
        places.append(project(widget, point))
        assert _find_color(_grab(widget), places[-1]) == COLOR
    assert len(set(places)) == len(places)


def test_points_of_a_face_are_not_in_its_hole(ring: cad.CadModel) -> None:
    (top,) = (
        face
        for face in ring.faces
        if isinstance(face.get_surface(), cad.Plane)
        and len(face.list_loops()) == 2  # noqa: PLR2004  # the outline and the hole
        and all(vertex.get_point()[2] > 0 for vertex in face.list_vertices())
    )
    points = _find_points(top)
    assert len(points) > 1
    for x, y, _z in points:
        # A chord of the drawn circle is a little inside it.
        assert 2.9 < math.hypot(x, y) < 10  # noqa: PLR2004


def test_point_of_an_edge_is_the_middle_of_its_length(blocks: cad.CadModel) -> None:
    for edge in blocks.list_edges()[:4]:
        start, end = (vertex.get_point() for vertex in edge.list_vertices())
        middle = [(a + b) / 2 for a, b in zip(start, end)]
        assert _find_points(edge)[0] == approx(middle)


def test_part_that_the_view_cannot_draw_has_no_label(qtbot: QtBot) -> None:
    model = cad.read_step(STEP_FILES / "flat_face.step")
    (flat,) = (part for part in model.parts if len(part.faces) == 1)  # a face without an area
    widget = _show(qtbot, model)
    before = _grab(widget)
    widget.set_labels([cad.Label("flat", at=flat)])
    assert _grab(widget) == before
    assert widget.rendering_error is None


# What the user sees


def test_label_is_pale_only_behind_an_opaque_part(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks, (1, -2, 2))
    inside = (2.0, 5.0, 5.0)
    widget.set_labels([cad.Label("inside", at=inside, color=COLOR)])
    place = project(widget, inside)
    color = QColor(_find_color(_grab(widget), place))
    assert color.name() != COLOR
    assert color.red() > color.green() + 50  # It still shows.
    widget.set_groups(
        [cad.FaceGroup(blocks.parts[2].faces, "#00ff00", "#00ff00")], other_opacity=0.2
    )
    assert _find_color(_grab(widget), place) == COLOR
    widget.set_groups([])
    assert _find_color(_grab(widget), place) != COLOR


def test_label_of_a_part_goes_to_a_face_that_the_camera_sees(
    qtbot: QtBot, blocks: cad.CadModel
) -> None:
    widget = _show(qtbot, blocks)
    widget.set_labels([cad.Label("first", at=blocks.parts[0], color=COLOR)])
    for side in ((1, -2, 2), (-1, 2, 2), (-1, -2, -2)):
        widget.set_side(side, (0, 0, 1))
        # A pale label has no pixel of its own color.
        assert _list_colored(_grab(widget))


def test_label_shows_a_part_of_a_face_that_another_part_leaves_visible(
    qtbot: QtBot, blocks: cad.CadModel
) -> None:
    first, _second, third = blocks.parts
    corner = [
        min(vertex.get_point()[axis] for face in third.faces for vertex in face.list_vertices())
        for axis in range(3)
    ]
    # Above the middle of the top of the first cube, but not above its left side
    x, y, z = (place - at for place, at in zip((4, 0, 12), corner))
    model = cad.move_parts(blocks, [third], offset=(x, y, z))
    top = next(
        face
        for face in model.find_parts(first.key)[0].faces
        if all(vertex.get_point()[2] == approx(10) for vertex in face.list_vertices())
    )
    widget = _show(qtbot, model, (-1, 0, 3))
    widget.set_labels([cad.Label("top", at=top, color=COLOR)])
    assert _list_colored(_grab(widget))
    # The middle itself is hidden.
    widget.set_labels([cad.Label("middle", at=(5.0, 5.0, 10.0), color=COLOR)])
    assert not _list_colored(_grab(widget))


def test_mouse_goes_through_a_label(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks)
    front = blocks.parts[0].faces
    widget.set_labels([cad.Label("front", at=blocks.parts[0], color=COLOR)])
    picks: list[cad.Pick] = []
    widget.clicked.connect(picks.append)
    colored = _list_colored(_grab(widget))
    scale = widget.devicePixelRatioF()
    window = widget.windowHandle()
    assert window is not None
    for pixel in colored[:: max(1, len(colored) // 20)]:
        place = QPoint(round(pixel.x() / scale), round(pixel.y() / scale))
        # Qt gives a click that a child ignores to its parent, but not a move without a button.
        assert widget.childAt(place) is None
        # The window finds the widget under the mouse, as for a real click.
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=place)
    assert any(pick.item in front for pick in picks)


def test_saved_image_has_the_labels_at_its_scale(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks)
    point = (0.0, 0.0, 10.0)
    plain = widget.image(1), widget.image(2)
    widget.set_labels([cad.Label("corner", at=point, color=COLOR)])
    images = widget.image(1), widget.image(2)
    assert _find_color(images[1], project(widget, point)) == COLOR
    widths: list[int] = []
    for before, after in zip(plain, images):
        assert after.size() == before.size()
        columns = [
            x
            for x in range(after.width())
            if any(after.pixel(x, y) != before.pixel(x, y) for y in range(0, after.height(), 3))
        ]
        widths.append(columns[-1] - columns[0])
    assert widths[1] == approx(2 * widths[0], rel=0.1)


def test_labels_of_another_model_are_ignored(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks)
    plain = _grab(widget)
    other = cad.read_step(STEP_FILES / "blocks.step")
    widget.set_labels([cad.Label("other", at=other.parts[0], color=COLOR)])
    assert _grab(widget) == plain
    camera = widget.camera
    assert camera is not None
    widget.set_model(other)
    widget.set_camera(*camera)
    assert _list_colored(_grab(widget))
    widget.set_labels([])
    assert _grab(widget) == plain


def test_model_without_its_labels_is_released_by_a_hidden_widget(
    qtbot: QtBot, blocks: cad.CadModel
) -> None:
    widget = _show(qtbot, blocks)
    widget.set_labels([cad.Label("first", at=blocks.parts[0])])
    widget.grab()
    widget.hide()
    widget.set_labels([])
    scene = widget._label_layer._scene  # noqa: SLF001  # Nothing paints it again.
    assert scene is not None
    assert all(mark.model is None for mark in scene.marks)


def test_destroyed_widget_keeps_no_model(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks)
    widget.set_model(cad.read_step(STEP_FILES / "ring.step"))
    count = sys.getrefcount(blocks)
    widget.set_labels([cad.Label("first", at=blocks.parts[0])])
    assert sys.getrefcount(blocks) > count
    # The program can keep the Python object of a widget that Qt destroyed.
    with qtbot.waitSignal(widget.destroyed):
        widget.deleteLater()
    assert sys.getrefcount(blocks) == count


# The lines of the distances


def test_line_of_a_distance_joins_its_points_over_the_model(
    qtbot: QtBot, assembly: cad.CadModel
) -> None:
    gap = cad.measure_distance(assembly.parts[0], assembly.parts[-1])
    assert gap.value > 0
    widget = _show(qtbot, assembly)
    widget.set_labels([cad.DistanceLabel(gap, color=COLOR)])
    for side in ((1, -2, 2), (-1, 2, 2)):  # The model hides the points from one of them.
        widget.set_side(side, (0, 0, 1))
        widget.grab()
        viewer = widget._viewer  # noqa: SLF001
        assert viewer is not None
        widget.set_camera(*viewer.camera())
        image = _grab(widget)
        for point in gap.points:
            assert _find_color(image, project(widget, point)) == COLOR
    assert widget.rendering_error is None


def test_arrows_of_a_short_distance_are_outside_of_its_line(
    qtbot: QtBot, blocks: cad.CadModel
) -> None:
    widget = _show(qtbot, blocks, (0, -1, 0))
    counts: list[int] = []
    for length in (0.5, 12.0):
        ends = ((0.0, 0.0, 5.0), (length, 0.0, 5.0))
        widget.set_labels([cad.DistanceLabel(cad.Distance(length, ends), text="", color=COLOR)])
        left = project(widget, ends[0])[0] * widget.devicePixelRatioF()
        # The dot has a radius of less than 5 pixels.
        counts.append(sum(place.x() < left - 8 for place in _list_colored(_grab(widget))))
    assert counts[0] > 0
    assert counts[1] == 0


def test_distance_seen_from_its_end_keeps_its_value(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks)
    ends = ((5.0, -30.0, 5.0), (5.0, -10.0, 5.0))
    widget.set_labels([cad.DistanceLabel(cad.Distance(20, ends), color=COLOR)])
    widget.set_camera((5, -80, 5), (5, 0, 5), (0, 0, 1))
    assert _list_colored(_grab(widget))
    assert widget.rendering_error is None


def test_distance_leaves_only_the_faces_that_the_view_shows(
    qtbot: QtBot, blocks: cad.CadModel
) -> None:
    gap = cad.Distance(10, ((0, 0, 10), (10, 0, 10)))
    camera = ((8.0, -60.0, 40.0), (8.0, 5.0, 5.0), (0.0, 0.0, 1.0))
    group = cad.FaceGroup(blocks.parts[0].faces, "#00ff00", "#00ff00")
    pictures: list[QImage] = []
    for is_drawn_before in (True, False):
        widget = _show(qtbot, blocks)
        widget.set_camera(*camera)
        widget.set_labels([cad.DistanceLabel(gap, color=COLOR)])
        if is_drawn_before:
            shown = _grab(widget)
            assert _list_colored(shown)
        widget.set_groups([group], other_opacity=0)
        pictures.append(_grab(widget))
    assert pictures[0] == pictures[1]


# The life of the widget


def test_window_without_a_size_opens_at_the_one_of_qt(qtbot: QtBot) -> None:
    widget = cad.QtCadWidget()
    qtbot.addWidget(widget)
    with qtbot.waitExposed(widget):
        widget.show()
    assert widget.size() == QWidget().size()


def test_label_at_the_camera_does_not_stop_the_view(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks)
    camera = widget.camera
    assert camera is not None
    plain = _grab(widget)
    widget.set_labels([cad.Label("here", at=camera.position, color=COLOR)])
    assert _grab(widget) == plain
    assert widget.rendering_error is None
    assert widget.viewer_error is None


def test_view_that_cannot_draw_shows_no_old_label(qtbot: QtBot, blocks: cad.CadModel) -> None:
    widget = _show(qtbot, blocks)
    widget.set_labels([cad.Label("first", at=blocks.parts[0], color=COLOR)])
    assert _list_colored(_grab(widget))

    class Viewer:
        def redraw(self) -> None:
            msg = "redraw failed"
            raise RuntimeError(msg)

    with patch.object(widget, "_viewer", Viewer()):
        widget.update()
        qtbot.waitUntil(lambda: widget.rendering_error is not None)
        assert not _list_colored(_grab(widget))
    widget.retry_rendering()
    assert _list_colored(_grab(widget))


@pytest.mark.parametrize(
    ("value", "text"),
    [(82, "82 mm"), (12.346, "12.35 mm"), (1.5, "1.5 mm"), (0.01234, "0.0123 mm"), (0, "0 mm")],
)
def test_distance_gives_its_value(value: float, text: str) -> None:
    mark = make_mark(cad.DistanceLabel(cad.Distance(value, ((0, 0, 0), (value, 0, 0)))))
    assert mark is not None
    assert mark.text == text


@pytest.mark.parametrize("color", ["red", "#fff", "#12345g"])
def test_color_that_is_not_rrggbb_is_refused(color: str) -> None:
    gap = cad.Distance(1, ((0, 0, 0), (1, 0, 0)))
    with pytest.raises(ValueError, match="rrggbb"):
        cad.Label("a", at=(0, 0, 0), color=color)
    with pytest.raises(ValueError, match="rrggbb"):
        cad.DistanceLabel(gap, color=color)


# The places of the texts. Only numbers go in and out: a picture cannot tell two texts apart.


PROJECTION = Projection(((0, -100, 0), (0, 0, 0), (0, 0, 1)), SIZE)
SHAPE = Shape((-10, -10, -10), (10, 10, 10))
TEXT_SIZE = (70.0, 22.0)


def _place(
    *labels: cad.Label | cad.DistanceLabel, shape: Shape | None = SHAPE
) -> list[PlacedLabel]:
    marks = [mark for mark in map(make_mark, labels) if mark is not None]
    assert len(marks) == len(labels)

    def give_size(mark: Mark) -> tuple[Mark, tuple[float, float], bool]:
        return mark, TEXT_SIZE, False

    return place_labels([give_size(mark) for mark in marks], PROJECTION, shape)


def _make_distance(start: Vector, end: Vector) -> cad.DistanceLabel:
    return cad.DistanceLabel(cad.Distance(math.dist(start, end), (start, end)))


def _touch(first: Box, second: Box) -> bool:
    return (
        first.left < second.left + second.width
        and second.left < first.left + first.width
        and first.top < second.top + second.height
        and second.top < first.top + first.height
    )


def test_texts_do_not_cover_each_other() -> None:
    gap = _make_distance((-8, -10, -8), (8, -10, -8))
    points = [(x, -10.0, z) for x in (-6.0, 0.0, 6.0) for z in (-6.0, 0.0, 6.0)]
    placed = _place(gap, *(cad.Label("part", at=point) for point in points))
    assert len(placed) == len(points) + 1
    boxes = [label.box for label in placed]
    for index, box in enumerate(boxes):
        assert not any(_touch(box, other) for other in boxes[index + 1 :])
        assert box.left >= 0
        assert box.top >= 0
        assert box.left + box.width <= SIZE[0]
        assert box.top + box.height <= SIZE[1]


def test_label_out_of_the_view_is_left_out() -> None:
    behind, beside = (0.0, -200.0, 0.0), (500.0, 0.0, 0.0)
    assert _place(cad.Label("a", at=behind), cad.Label("b", at=beside)) == []
    assert _place(_make_distance((0, 0, 0), behind)) == []


def test_short_distance_has_its_arrows_outside_and_its_text_beside() -> None:
    (long,) = _place(_make_distance((-8, -10, 0), (8, -10, 0)))
    (short,) = _place(_make_distance((0, -10, 0), (1, -10, 0)))
    assert long.dimension is not None
    assert short.dimension is not None
    assert (long.dimension.has_outer_arrows, short.dimension.has_outer_arrows) == (False, True)
    start, end = long.dimension.line
    assert long.box.center == approx(((start[0] + end[0]) / 2, (start[1] + end[1]) / 2))
    assert long.source is None
    assert short.source is not None
    assert not _touch(short.box, Box(*short.source, 0, 0))


def test_zero_distance_is_a_dot_with_its_text() -> None:
    (label,) = _place(_make_distance((0, -10, 0), (0, -10, 0)))
    assert label.dimension is None
    assert label.source == approx((400, 300))


def test_line_of_a_distance_is_beside_the_model() -> None:
    (label,) = _place(_make_distance((-4, -10, 0), (4, -10, 0)))
    assert label.dimension is not None
    assert len(label.dimension.extensions) == 2  # noqa: PLR2004  # one from each point
    corners = [
        place
        for x in (-10.0, 10.0)
        for y in (-10.0, 10.0)
        for z in (-10.0, 10.0)
        if (place := PROJECTION.find_place((x, y, z))) is not None
    ]
    heights = [height for _x, height in corners]
    for _x, height in label.dimension.line:
        assert not min(heights) <= height <= max(heights)


@pytest.mark.parametrize(
    ("size", "has_extensions"), [(50.0, True), (500.0, False)], ids=["nearer", "between"]
)
def test_line_of_a_distance_comes_back_into_the_view(size: float, *, has_extensions: bool) -> None:
    # The view shows 24 mm on each side of the center: the sides of the model are not there.
    large = Shape((-20, -10, -size), (20, 10, size))
    (label,) = _place(_make_distance((-8, -10, 0), (8, -10, 0)), shape=large)
    assert label.dimension is not None
    assert bool(label.dimension.extensions) == has_extensions
    for x, y in label.dimension.line:
        assert 0 <= x <= SIZE[0]
        assert 0 <= y <= SIZE[1]


@pytest.mark.parametrize("ends", [(-200.0, 200.0), (0.0, 200.0)], ids=["both", "one"])
def test_value_stays_in_the_view_when_the_ends_leave_it(ends: tuple[float, float]) -> None:
    low, high = ends
    (label,) = _place(_make_distance((low, -10, 0), (high, -10, 0)), shape=None)
    x, y = label.box.center
    assert 0 < x < SIZE[0]
    assert y == approx(SIZE[1] / 2)


def test_distance_out_of_the_view_is_left_out() -> None:
    # Its line passes near a corner of the view, outside.
    assert _place(_make_distance((20, -10, 40), (50, -10, 10)), shape=None) == []


def test_texts_without_room_all_show() -> None:
    labels = [cad.Label("same", at=(0.0, -10.0, 0.0)) for _ in range(120)]
    assert len(_place(*labels)) == len(labels)
