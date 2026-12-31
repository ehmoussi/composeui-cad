"""Tests of the edges and vertices that the user clicks, and of their colors."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from qtpy.QtCore import QPoint, Qt
from qtpy.QtGui import QColor, QPalette
from qtpy.QtTest import QTest

import composeui_cad as cad
from tests.approx import approx
from tests.mouse import project, rest_mouse

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot
    from qtpy.QtGui import QImage

    from composeui_cad.viewer import Vector

STEP_FILES = Path(__file__).parent / "data" / "step"
RED, GREEN = "#ff0000", "#00ff00"
# Above the top of the box, and beside its axis
ABOVE: tuple[Vector, Vector, Vector] = ((5, -3, 150), (5, -3, 0), (0, 1, 0))
BELOW: tuple[Vector, Vector, Vector] = ((5, -3, -170), (5, -3, 0), (0, 1, 0))


def _palette(background: str) -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Base, QColor(background))
    return palette


class _Window:
    """A widget with a model, and what a click finds at a point of the space."""

    def __init__(self, qtbot: QtBot, model: cad.CadModel) -> None:
        self.widget = cad.QtCadWidget()
        qtbot.add_widget(self.widget)
        self.widget.resize(800, 600)
        self.widget.setPalette(_palette("#ffffff"))
        self.widget.set_model(model)
        with qtbot.wait_exposed(self.widget):
            self.widget.show()
        self.picks: list[cad.Pick] = []
        self.widget.clicked.connect(self.picks.append)

    def find(self, point: Vector) -> list[cad.Pick]:
        """Click a point, and return what the widget gives: nothing, or one pick."""
        self.picks.clear()
        place = QPoint(*(round(at) for at in project(self.widget, point)))
        assert self.widget.rect().contains(place)
        QTest.mouseClick(self.widget, Qt.MouseButton.LeftButton, pos=place)
        return list(self.picks)

    def click(self, point: Vector) -> cad.Pick:
        """Click a point where there must be something."""
        (pick,) = self.find(point)
        return pick

    def color(self, point: Vector, image: QImage | None = None) -> str:
        if image is None:
            image = self.widget.grabFramebuffer()
        scale = image.width() / self.widget.width()
        x, y = project(self.widget, point)
        return image.pixelColor(round(x * scale), round(y * scale)).name()


@pytest.fixture
def box() -> cad.CadModel:
    """Read a box of 40 x 40 x 20 mm under z = 0, and an edge in no face from there to z = 200."""
    return cad.read_step(STEP_FILES / "loose_edge.step")


def _find_edge(model: cad.CadModel, *ends: Vector) -> cad.Edge:
    (edge,) = [
        edge
        for edge in model.list_edges()
        if {vertex.get_point() for vertex in edge.list_vertices()} == set(ends)
    ]
    return edge


def test_vertex_wins_over_an_edge_and_an_edge_over_a_face(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    corner, side, middle = (-20, -20, 0), (10, -20, 0), (10, 10, 0)
    top = _find_edge(box, corner, (20, -20, 0))

    pick = window.click((10, -19.5, 0))
    assert isinstance(pick.item, cad.Face)  # Nobody asked for the edges.

    window.widget.set_pickable(edges=True, vertices=True)
    pick = window.click(corner)
    assert isinstance(pick.item, cad.Vertex)
    assert pick.item.get_point() == pick.point == corner
    assert pick.part == box.parts[0]
    pick = window.click(side)
    assert (pick.item, pick.part) == (top, box.parts[0])
    pick = window.click(middle)
    assert isinstance(pick.item, cad.Face)

    window.widget.set_pickable(faces=False, edges=True)
    pick = window.click(corner)
    assert isinstance(pick.item, cad.Edge)
    assert window.find(middle) == []


def test_click_reaches_an_edge_from_a_few_pixels(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    window.widget.set_pickable(edges=True)
    # A millimeter has 7 pixels there.
    near, far = window.click((10, -19.5, 0)), window.click((10, -19, 0))
    assert near.item == _find_edge(box, (-20, -20, 0), (20, -20, 0))
    assert near.point == approx((10, -20, 0), abs=0.2)
    assert isinstance(far.item, cad.Face)


def test_vertex_wins_only_within_a_few_pixels(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    window.widget.set_pickable(edges=True, vertices=True)
    # On the edge, 3 and 8 pixels from its end
    near, far = window.click((-19.6, -20, 0)), window.click((-18.9, -20, 0))
    assert isinstance(near.item, cad.Vertex)
    assert near.point == (-20, -20, 0)
    assert isinstance(far.item, cad.Edge)


def test_click_finds_the_point_of_an_edge_that_goes_away(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera((-60, -80, 40), (0, 0, 0), (0, 0, 1))
    window.widget.set_pickable(edges=True)
    pick = window.click((-20, 10, 0))
    assert pick.item == _find_edge(box, (-20, -20, 0), (-20, 20, 0))
    assert pick.point == approx((-20, 10, 0), abs=0.5)


def test_face_hides_the_edges_and_vertices_behind_it(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_pickable(edges=True, vertices=True)
    corner, side = (-20, -20, -20), (10, -20, -20)
    bottom = _find_edge(box, corner, (20, -20, -20))
    window.widget.set_camera(*ABOVE)
    for point in (corner, side):
        pick = window.click(point)
        assert isinstance(pick.item, cad.Face)
    window.widget.set_pickable(faces=False, edges=True, vertices=True)
    assert window.find(side) == []  # Faces that the user cannot click still hide it.

    window.widget.set_camera(*BELOW)
    pick = window.click(side)
    assert pick.item == bottom
    # The edge has no face on the screen any more.
    (top,) = [
        face for face in box.faces if face.get_surface() == cad.Plane((-20, -20, 0), (0, 0, 1))
    ]
    window.widget.set_groups([cad.FaceGroup([top], RED, RED)], other_opacity=0)
    assert window.find(side) == []
    assert window.find(corner) == []
    window.widget.set_camera(*ABOVE)
    pick = window.click((10, -20, 0))
    assert isinstance(pick.item, cad.Edge)
    assert top in pick.item.list_faces()


def test_thin_wall_hides_an_edge(qtbot: QtBot, tmp_path: Path) -> None:
    content = (STEP_FILES / "loose_edge.step").read_text(encoding="utf-8")
    # The edge lies under the top of the box, at a tenth of a millimeter.
    for old, new in (
        ("#389 = CARTESIAN_POINT('',(0.,0.,0.))", "#389 = CARTESIAN_POINT('',(0.,0.,-0.1))"),
        ("#391 = DIRECTION('',(0.,0.,1.))", "#391 = DIRECTION('',(1.,0.,0.))"),
        ("PARAMETER_VALUE(200.)", "PARAMETER_VALUE(10.)"),
        ("#392 = CARTESIAN_POINT('',(0.,0.,0.))", "#392 = CARTESIAN_POINT('',(0.,0.,-0.1))"),
        ("#393 = CARTESIAN_POINT('',(0.,0.,200.))", "#393 = CARTESIAN_POINT('',(10.,0.,-0.1))"),
    ):
        assert content.count(old) == 1, old
        content = content.replace(old, new)
    path = tmp_path / "thin.step"
    path.write_text(content, encoding="utf-8")
    model = cad.read_step(path)
    wire = _find_edge(model, (0, 0, -0.1), (10, 0, -0.1))
    window = _Window(qtbot, model)
    window.widget.set_camera(*ABOVE)
    window.widget.set_pickable(edges=True)
    pick = window.click((5, 0, -0.1))
    assert isinstance(pick.item, cad.Face)
    # The edge is there: it takes the click once nothing hides it.
    window.widget.set_groups([cad.FaceGroup([], RED, RED)], other_opacity=0)
    pick = window.click((5, 0, -0.1))
    assert pick.item == wire


def test_edge_of_a_part_that_its_assembly_moves(qtbot: QtBot) -> None:
    model = cad.read_step(STEP_FILES / "assembly.step")
    bolt = model.parts[2]
    corners = [vertex.get_point() for vertex in bolt.list_vertices()]
    height = max(z for _x, _y, z in corners)
    first, *others = [point for point in corners if point[2] == height]
    second = next(point for point in others if point[1] == first[1])
    edge = _find_edge(model, first, second)
    middle = ((first[0] + second[0]) / 2, first[1], height)
    size = abs(second[0] - first[0])
    window = _Window(qtbot, model)
    eye = (middle[0], middle[1], height + 4 * size)
    window.widget.set_camera(eye, middle, (0, 1, 0))
    window.widget.set_pickable(edges=True)
    pick = window.click(middle)
    assert (pick.item, pick.part) == (edge, bolt)
    assert pick.point == approx(middle, abs=size / 50)
    window.widget.set_groups([cad.FaceGroup([], RED, RED, [edge])])
    assert window.color(middle) == RED


def test_new_model_brings_its_own_edges(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, cad.read_step(STEP_FILES / "screw.step"))
    window.widget.set_pickable(edges=True)
    window.widget.fit_all()
    QTest.keyClick(window.widget, Qt.Key.Key_Return)  # It searches the edges of the screw.
    edge = _find_edge(box, (-20, -20, 0), (20, -20, 0))
    window.widget.set_groups([cad.FaceGroup([], RED, RED, [edge])])  # before its model
    window.widget.set_model(box)
    window.widget.set_camera(*ABOVE)
    assert window.color((10, -20, 0)) == RED
    pick = window.click((10, -20, 0))
    assert pick.item == edge


def test_click_without_a_model_finds_nothing(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    window.widget.set_pickable(edges=True, vertices=True)
    point = (10, -20, 0)
    assert window.find(point) != []
    window.widget.clear_model()
    QTest.keyClick(window.widget, Qt.Key.Key_Return)
    place = QPoint(*(round(at) for at in project(window.widget, point)))
    QTest.mouseClick(window.widget, Qt.MouseButton.LeftButton, pos=place)
    assert len(window.picks) == 1  # Only the first click
    assert window.widget.viewer_error is None


def test_edge_that_passes_beside_the_eye_can_be_clicked(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)  # The edge goes 50 mm farther than the eye.
    window.widget.set_pickable(edges=True)
    pick = window.click((0, 0, 100))
    assert pick.item == _find_edge(box, (0, 0, 0), (0, 0, 200))
    assert pick.point == approx((0, 0, 100), abs=1)
    assert pick.part is None


def test_seam_that_the_view_does_not_draw_cannot_be_clicked(qtbot: QtBot) -> None:
    model = cad.read_step(STEP_FILES / "screw.step")
    seams = [
        (face, edge)
        for face in model.faces
        for edge in face.list_edges()
        if isinstance(face.get_surface(), cad.Cylinder)
        and isinstance(edge.get_curve(), cad.Line)
        and edge.list_faces() == (face,)
    ]
    face, seam = max(seams, key=lambda pair: cad.measure_length(pair[1]))
    surface = face.get_surface()
    assert isinstance(surface, cad.Cylinder)
    start, end = (vertex.get_point() for vertex in seam.list_vertices())
    x, y, z = ((a + b) / 2 for a, b in zip(start, end))
    along = sum((at - o) * d for at, o, d in zip((x, y, z), surface.origin, surface.axis))
    out = [at - o - along * d for at, o, d in zip((x, y, z), surface.origin, surface.axis)]
    window = _Window(qtbot, model)
    eye = (x + 20 * out[0], y + 20 * out[1], z + 20 * out[2])
    window.widget.set_camera(eye, (x, y, z), surface.axis)
    window.widget.set_pickable(edges=True)
    pick = window.click((x, y, z))
    assert pick.item == face
    window.widget.set_groups([cad.FaceGroup([], RED, RED, [seam])])  # A group can draw it.
    assert window.color((x, y, z)) == RED
    pick = window.click((x, y, z))
    assert pick.item == seam


def test_visible_part_of_a_circle_can_be_clicked(qtbot: QtBot) -> None:
    model = cad.read_step(STEP_FILES / "screw.step")
    # A full cylinder, and the circle at one of its ends: from the side, half of it is hidden.
    face, edge, circle = max(
        (
            (face, edge, curve)
            for face in model.faces
            if isinstance(face.get_surface(), cad.Cylinder)
            for edge in face.list_edges()
            if isinstance(curve := edge.get_curve(), cad.Circle)
        ),
        key=lambda found: cad.measure_area(found[0]),
    )
    surface = face.get_surface()
    assert isinstance(surface, cad.Cylinder)
    center, radius = circle.center, circle.radius
    # A vertex of the circle is also a point of its drawn polygon.
    point = edge.list_vertices()[0].get_point()
    out = [(at - middle) / radius for at, middle in zip(point, center)]
    window = _Window(qtbot, model)
    window.widget.set_pickable(faces=False, edges=True)
    # The eye is in the plane of the circle, and looks beside it: the two halves are at the same
    # place of the screen, except for the rounding.
    x, y, z = (middle + 12 * radius * way for middle, way in zip(center, out))
    aim_x, aim_y, aim_z = (
        middle + radius * (0.31 * up + 0.17 * way)
        for middle, up, way in zip(center, surface.axis, out)
    )
    window.widget.set_camera((x, y, z), (aim_x, aim_y, aim_z), surface.axis)
    side = (
        out[1] * surface.axis[2] - out[2] * surface.axis[1],
        out[2] * surface.axis[0] - out[0] * surface.axis[2],
        out[0] * surface.axis[1] - out[1] * surface.axis[0],
    )
    (end,) = [other for other in edge.list_faces() if other != face]
    for shown in (face, end):  # Without the cylinder, nothing hides the other half.
        window.widget.set_groups([cad.FaceGroup([shown], RED, RED)], other_opacity=0)
        for turn in (-0.9, -0.5, -0.2, 0.1, 0.4, 0.8):
            x, y, z = (
                middle + radius * (math.cos(turn) * front + math.sin(turn) * aside)
                for middle, front, aside in zip(center, out, side)
            )
            pick = window.click((x, y, z))
            assert pick.item == edge
            # The front half, and not the other one, which is at the same place of the screen
            assert sum((a - m) * way for a, m, way in zip(pick.point, center, out)) > 0


def test_edge_that_comes_out_of_a_face_can_be_clicked(qtbot: QtBot, box: cad.CadModel) -> None:
    # The wire goes up from the top of the box: from below and aside, the box hides its start.
    window = _Window(qtbot, box)
    window.widget.set_pickable(edges=True)
    window.widget.set_camera((150, 0, -60), (0, 0, 20), (0, 0, 1))
    wire = _find_edge(box, (0, 0, 0), (0, 0, 200))
    # The top of the box ends at x = 20, on the screen at the same height as this point of the wire.
    out = 60 * 20 / 130
    pick = window.click((0, 0, out + 3))
    assert pick.item == wire
    pick = window.click((0, 0, out - 3))
    assert pick.item != wire


def test_edge_of_a_group_can_be_clicked_without_its_faces(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    window.widget.set_pickable(edges=True, vertices=True)
    edge = _find_edge(box, (-20, -20, 0), (20, -20, 0))
    (vertex,) = [vertex for vertex in box.list_vertices() if vertex.get_point() == (20, 20, 0)]
    window.widget.set_groups([cad.FaceGroup([], RED, RED)], other_opacity=0)
    assert window.find((10, -20, 0)) == []
    far = [face for face in box.faces if edge not in face.list_edges()][:1]
    window.widget.set_groups(
        [cad.FaceGroup([], RED, RED, [edge], [vertex]), cad.FaceGroup(far, GREEN, GREEN)],
        other_opacity=0,
    )
    for point, item in (((10, -20, 0), edge), ((20, 20, 0), vertex)):
        pick = window.click(point)
        assert pick.item == item


@pytest.mark.parametrize("name", ["edge", "face"])
def test_program_can_color_what_is_under_the_pointer(
    qtbot: QtBot, box: cad.CadModel, name: str
) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    window.widget.set_pickable(edges=True)
    seen: list[cad.Pick | None] = []

    def show(pick: cad.Pick | None) -> None:
        seen.append(pick)
        item = None if pick is None else pick.item
        faces = [item] if isinstance(item, cad.Face) else []
        edges = [item] if isinstance(item, cad.Edge) else []
        window.widget.set_groups([cad.FaceGroup(faces, RED, RED, edges)])

    show(None)  # As after another place: the group is empty, and the model gray.
    window.widget.hovered.connect(show)
    point = {"edge": (10, -20, 0), "face": (10, 10, 0)}[name]
    place = QPoint(*(round(at) for at in project(window.widget, point)))
    rest_mouse(qtbot, window.widget, place)
    # The color does not make the widget forget what is under the pointer.
    assert seen[-1] is not None
    color = QColor(window.color(point))
    assert color.red() > 0
    assert color.green() == color.blue() == 0


def test_groups_color_edges_and_vertices(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    side, corner, middle = (10, -20, 0), (20, 20, 0), (10, 10, 0)
    edge = _find_edge(box, (-20, -20, 0), (20, -20, 0))
    (vertex,) = [vertex for vertex in box.list_vertices() if vertex.get_point() == corner]
    plain = window.widget.grabFramebuffer()

    marked = cad.FaceGroup([], RED, GREEN, edges=[edge], vertices=[vertex])
    window.widget.set_groups([marked], other_opacity=0)
    assert (window.color(side), window.color(corner)) == (RED, RED)
    assert window.color(middle) == window.color(middle, plain)  # The faces stay as they are.
    assert window.color(side, window.widget.image(2)) == RED

    # A mark is wider than the edge under it, and stays without it.
    window.widget.set_edges(is_shown=False, width=4)
    beside = (10, -20.6, 0)  # 4 pixels away
    assert window.color(beside) == RED
    assert window.color(beside, window.widget.image(2)) == RED
    window.widget.set_edges(is_shown=True)
    assert window.color(beside) == window.color(beside, plain)

    # The last group wins, as for a face.
    window.widget.set_groups([marked, cad.FaceGroup([], GREEN, GREEN, [edge])])
    assert (window.color(side), window.color(corner)) == (GREEN, RED)
    window.widget.set_groups([marked, cad.FaceGroup(box.faces[:1], GREEN, GREEN)])
    assert window.color(side) == RED
    assert window.color(middle) != window.color(middle, plain)

    window.widget.set_groups([marked])
    window.widget.close()  # The next viewer takes the groups.
    with qtbot.wait_exposed(window.widget):
        window.widget.show()
    assert window.color(side) == RED
    window.widget.setPalette(_palette("#1e1e1e"))
    assert window.color(side) == GREEN


def test_each_change_of_a_group_shows(qtbot: QtBot, box: cad.CadModel) -> None:
    # The viewer ignores a style that is the same as the previous one.
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    side, corner, middle = (10, -20, 0), (20, 20, 0), (10, 10, 0)
    edge = _find_edge(box, (-20, -20, 0), (20, -20, 0))
    (vertex,) = [vertex for vertex in box.list_vertices() if vertex.get_point() == corner]
    face = window.click(middle).item
    assert isinstance(face, cad.Face)

    window.widget.set_groups([cad.FaceGroup([face], RED, RED)])
    red = window.color(middle)
    window.widget.set_groups([cad.FaceGroup([face], GREEN, GREEN)])
    assert window.color(middle) != red

    window.widget.set_groups([cad.FaceGroup([], RED, RED, vertices=[vertex])])
    assert window.color(side) != RED
    window.widget.set_groups([cad.FaceGroup([], RED, RED, [edge], [vertex])])
    assert window.color(side) == RED
    window.widget.set_groups([cad.FaceGroup([], RED, RED, [edge])])
    assert window.color(corner) != RED
    window.widget.set_groups([cad.FaceGroup([], GREEN, GREEN, [edge])])
    assert window.color(side) == GREEN


def test_groups_ignore_the_edges_of_another_model(qtbot: QtBot, box: cad.CadModel) -> None:
    window = _Window(qtbot, box)
    window.widget.set_camera(*ABOVE)
    plain = window.widget.grabFramebuffer()
    window.widget.set_groups([cad.FaceGroup([], RED, RED, box.list_edges(), box.list_vertices())])
    assert window.widget.grabFramebuffer() != plain
    window.widget.set_model(cad.read_step(STEP_FILES / "loose_edge.step"))
    window.widget.set_camera(*ABOVE)
    assert window.widget.grabFramebuffer() == plain


def test_reach_follows_the_scale_of_the_screen() -> None:
    script = """
import sys

from qtpy.QtCore import QPoint, Qt
from qtpy.QtTest import QTest
from qtpy.QtWidgets import QApplication

import composeui_cad as cad

app = QApplication([])
widget = cad.QtCadWidget()
widget.resize(400, 300)
widget.set_model(cad.read_step(sys.argv[1]))
widget.show()
assert QTest.qWaitForWindowExposed(widget, 5000)
assert widget.devicePixelRatioF() == 2
widget.set_pickable(edges=True)
widget.set_camera((0, -3, 150), (0, -3, 0), (0, 1, 0))
picks = []
widget.clicked.connect(picks.append)
# A millimeter has 3.7 pixels of the widget there: the front of the box is at y = 213.5.
for y in (210, 206):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=QPoint(240, y))
assert [type(pick.item) for pick in picks] == [cad.Edge, cad.Face], picks
widget.close()
"""
    result = subprocess.run(  # noqa: S603  # Fixed script and interpreter; the path is an argument.
        [sys.executable, "-c", script, str(STEP_FILES / "loose_edge.step")],
        env={**os.environ, "QT_SCALE_FACTOR": "2"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
