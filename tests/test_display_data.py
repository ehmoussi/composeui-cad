"""Test what the package prepares for a viewer without OCCT, such as the one of a browser."""

from __future__ import annotations

import gc
import math
import struct
import weakref
from array import array
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event
from typing import TYPE_CHECKING, TypeVar, cast

import pytest

import composeui_cad as cad
from composeui_cad import _core
from composeui_cad._display_data import encode_groups, encode_model, name_model
from tests.approx import approx
from tests.curves import INFINITE_LINE, add_curve

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from typing_extensions import TypeAlias

STEP_FILES = Path(__file__).parent / "data" / "step"
LENGTH_OF_ONE = 32767
# The points are 32-bit floats, and the normals 16-bit integers.
PRECISION = 1e-4
Point: TypeAlias = tuple[float, float, float]
# A corner of a triangle: its point, and the normal there
Corner: TypeAlias = tuple[Point, Point]
Item = TypeVar("Item")
GroupItem: TypeAlias = "cad.Face | cad.Edge | cad.Vertex"


class Drawing:
    """What a viewer draws, in the coordinates of the model and by item."""

    def __init__(self, model: cad.CadModel) -> None:
        """Read what the package prepares for ``model``."""
        data = _core.make_display_data(model)
        x, y, z = data.middle

        def read_points(view: memoryview) -> list[Point]:
            points = cast("list[Point]", view.tolist())
            return [(point[0] + x, point[1] + y, point[2] + z) for point in points]

        points = read_points(data.points)
        normals = [
            (normal[0] / LENGTH_OF_ONE, normal[1] / LENGTH_OF_ONE, normal[2] / LENGTH_OF_ONE)
            for normal in cast("list[Point]", data.normals.tolist())
        ]
        corners = list(zip(points, normals))
        triangles = [
            tuple(corners[place] for place in triangle)
            for triangle in cast("list[tuple[int, int, int]]", data.triangles.tolist())
        ]
        self.faces = _cut(triangles, data.face_starts.tolist())
        self.edges = _cut(read_points(data.edge_points), data.edge_starts.tolist())
        self.smooth_edges = data.smooth_edges.tolist()
        self.edge_faces = _cut(data.edge_faces.tolist(), data.edge_face_starts.tolist())
        self.vertices = read_points(data.vertices)
        self.vertex_faces = _cut(data.vertex_faces.tolist(), data.vertex_face_starts.tolist())
        self.colors = cast("list[list[int]]", data.face_colors.tolist())


def _cut(items: list[Item], starts: Sequence[int]) -> list[list[Item]]:
    assert starts[0] == 0
    assert starts[-1] == len(items)
    return [items[start:end] for start, end in zip(starts, starts[1:])]


def _subtract(first: Point, second: Point) -> Point:
    return first[0] - second[0], first[1] - second[1], first[2] - second[2]


def _dot(first: Point, second: Point) -> float:
    return first[0] * second[0] + first[1] * second[1] + first[2] * second[2]


def _find_normal(triangle: tuple[Corner, ...]) -> Point:
    """Give the normal of the plane of a triangle. Its length is twice the area."""
    start, second, third = (point for point, _ in triangle)
    a, b = _subtract(second, start), _subtract(third, start)
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _measure_volume(faces: Sequence[Sequence[tuple[Corner, ...]]]) -> float:
    """Give the volume inside triangles that are counterclockwise from outside."""
    return sum(
        _dot(triangle[0][0], _find_normal(triangle)) / 6 for face in faces for triangle in face
    )


@pytest.fixture
def blocks() -> cad.CadModel:
    """Give three cubes of 10 mm."""
    return cad.read_step(STEP_FILES / "blocks.step")


@pytest.fixture
def ring() -> cad.CadModel:
    """Give a ring of 5 mm, with the radii 10 and 3 mm, around a pin with a radius of 2 mm."""
    return cad.read_step(STEP_FILES / "ring.step")


@pytest.mark.parametrize("name", ["blocks.step", "ring.step", "assembly.step", "sphere.step"])
def test_triangles_go_around_the_solid_from_outside(name: str) -> None:
    model = cad.read_step(STEP_FILES / name)
    drawing = Drawing(model)
    for part in model.parts:
        faces = [drawing.faces[face.index] for face in part.faces]
        # The triangles are inside a round surface.
        assert _measure_volume(faces) == approx(cad.measure_volume(part), rel=0.02)
    for face in model.faces:
        area = sum(math.hypot(*_find_normal(item)) / 2 for item in drawing.faces[face.index])
        assert area == approx(cad.measure_area([face]), rel=0.02)


@pytest.mark.parametrize("name", ["blocks.step", "ring.step", "sphere.step", "triangles.step"])
def test_normals_point_to_the_same_side_as_the_triangles(name: str) -> None:
    # A file can give only the triangles of a face, without its surface.
    drawing = Drawing(cad.read_step(STEP_FILES / name))
    for triangle in (triangle for face in drawing.faces for triangle in face):
        flat = _find_normal(triangle)
        for _, normal in triangle:
            assert math.hypot(*normal) == approx(1, abs=PRECISION)
            # A triangle at the pole of a sphere has no area.
            assert _dot(flat, normal) >= 0.9 * math.hypot(*flat)


def test_normals_of_a_cylinder_are_those_of_its_surface(ring: cad.CadModel) -> None:
    drawing = Drawing(ring)
    found = set[float]()
    for face in ring.faces:
        surface = face.get_surface()
        if not isinstance(surface, cad.Cylinder):
            continue
        for triangle in drawing.faces[face.index]:
            for point, normal in triangle:
                # Away from the axis, or toward it in the hole: the normal of a flat triangle is not
                outward = -1 if surface.radius == approx(3) else 1
                away = _subtract(point, surface.origin)
                height = _dot(away, surface.axis)
                expected = [
                    outward * (place - height * axis) / surface.radius
                    for place, axis in zip(away, surface.axis)
                ]
                assert normal == approx(expected, abs=PRECISION)
        found.add(round(surface.radius))
    assert found == {2, 3, 10}


def test_lines_follow_their_edges_on_the_triangles(
    blocks: cad.CadModel, ring: cad.CadModel
) -> None:
    for model in (blocks, ring):
        drawing = Drawing(model)
        corners = {point for face in drawing.faces for triangle in face for point, _ in triangle}
        assert len(drawing.edges) == len(model.list_edges())
        for edge in model.list_edges():
            line = drawing.edges[edge.index]
            ends = {line[0], line[-1]}
            assert ends == {drawing.vertices[vertex.index] for vertex in edge.list_vertices()}
            length = sum(math.dist(start, end) for start, end in zip(line, line[1:]))
            assert length == approx(cad.measure_length([edge]), rel=0.02)
            assert corners.issuperset(line)
        for vertex in model.list_vertices():
            assert drawing.vertices[vertex.index] == approx(vertex.get_point(), abs=PRECISION)


def test_line_where_a_cylinder_closes_is_smooth(ring: cad.CadModel) -> None:
    # The only straight lines of these round parts
    expected = [isinstance(edge.get_curve(), cad.Line) for edge in ring.list_edges()]
    assert Drawing(ring).smooth_edges == expected
    assert any(expected)


def test_faces_have_the_colors_of_the_file() -> None:
    model = cad.read_step(STEP_FILES / "assembly.step")
    colors = [bytes(color) for color in Drawing(model).colors]
    assert colors == [
        bytes(4) if face.color is None else bytes.fromhex(face.color[1:] + "ff")
        for face in model.faces
    ]
    assert bytes(4) in colors


def test_moved_model_far_from_the_origin_keeps_its_shape(ring: cad.CadModel) -> None:
    # A 32-bit float has a step of 1 mm here.
    far = cad.move_parts(ring, ring.parts, offset=(1e7, -2e7, 1e7))
    turned = cad.rotate_parts(far, far.parts, origin=(1e7, -2e7, 1e7), axis=(1, 2, 3), angle=1)
    near, drawing = Drawing(ring), Drawing(turned)
    for part in ring.parts:
        expected = _measure_volume([near.faces[face.index] for face in part.faces])
        x, y, z = turned.list_vertices()[0].get_point()
        faces = [
            [
                tuple((_subtract(point, (x, y, z)), normal) for point, normal in triangle)
                for triangle in drawing.faces[face.index]
            ]
            for face in part.faces
        ]
        assert _measure_volume(faces) == approx(expected, rel=PRECISION)
        for triangle in (triangle for face in faces for triangle in face):
            flat = _find_normal(triangle)
            assert all(_dot(flat, normal) >= 0.9 * math.hypot(*flat) for _, normal in triangle)


def test_edge_of_no_face_has_its_line() -> None:
    model = cad.read_step(STEP_FILES / "loose_edge.step")
    (edge,) = [edge for edge in model.list_edges() if not edge.list_faces()]
    line = sorted(Drawing(model).edges[edge.index])
    assert line[0] == approx((0, 0, 0), abs=PRECISION)
    assert line[-1] == approx((0, 0, 200), abs=PRECISION)


def test_line_without_an_end_is_not_drawn(tmp_path: Path) -> None:
    model = add_curve(tmp_path, INFINITE_LINE.replace("(1.,2.,30.)", "(2.E7,2.,30.)"))
    (edge,) = [edge for edge in model.list_edges() if not edge.list_faces()]
    drawing = Drawing(model)
    assert drawing.edges[edge.index] == []
    # The cubes give the middle: between them and the line, they would lose their shape.
    assert _core.make_display_data(model).middle == approx([5, 5, 5])


def test_face_without_triangles_keeps_its_place() -> None:
    model = cad.read_step(STEP_FILES / "flat_face.step")
    drawing = Drawing(model)
    (flat,) = model.parts[1].faces
    assert len(drawing.colors) == len(model.faces)
    assert [bool(face) for face in drawing.faces] == [face != flat for face in model.faces]


def test_empty_model_has_nothing_to_draw(blocks: cad.CadModel) -> None:
    empty = cad.remove_parts(blocks, blocks.parts)
    drawing = Drawing(empty)
    assert (drawing.faces, drawing.edges, drawing.vertices) == ([], [], [])
    assert encode_model(empty)


def _edit_triangles(tmp_path: Path, old: str, new: str) -> Path:
    """Change the square of ``triangles.step``, which has no surface."""
    content = (STEP_FILES / "triangles.step").read_text(encoding="utf-8")
    assert content.count(old) == 1
    path = tmp_path / "edited.step"
    path.write_text(content.replace(old, new), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("in_file", "expected"),
    [
        ("((0.,0.6,0.8))", (0, 0.6, 0.8)),
        ("()", (0, 0, 1)),
        ("((0.,0.,0.))", (0, 0, 1)),
        ("((0.,0.6,0.8),(0.,0.6,0.8))", (0, 0, 1)),
    ],
    ids=["given", "missing", "without a length", "not one for each point"],
)
def test_normals_of_a_face_without_a_surface(tmp_path: Path, in_file: str, expected: Point) -> None:
    path = _edit_triangles(tmp_path, "#9001,4,((0.,0.,1.)),$", f"#9001,4,{in_file},$")
    model = cad.read_step(path)
    before, after = tmp_path / "before.brep", tmp_path / "after.brep"
    cad.write_brep(model, before)
    # An operation gives a new model, which shares these triangles.
    for shown in (model, cad.move_parts(model, model.parts, offset=(0, 0, 5))):
        (face,) = shown.parts[1].faces
        corners = [corner for triangle in Drawing(shown).faces[face.index] for corner in triangle]
        assert corners
        for _, normal in corners:
            assert normal == approx(expected, abs=PRECISION)
    # Another thread can read the model, so nothing writes in it. The file has these normals.
    cad.write_brep(model, after)
    assert after.read_bytes() == before.read_bytes()


@pytest.mark.parametrize(
    ("in_file", "area"),
    [("((1,2,3),(1,3,5))", 50), ("((0,1,2),(1,3,2000000000))", 0)],
    ids=["one", "all"],
)
def test_triangle_of_a_missing_point_is_left_out(tmp_path: Path, in_file: str, area: int) -> None:
    model = cad.read_step(_edit_triangles(tmp_path, "((1,2,3),(1,3,4))", in_file))
    (face,) = model.parts[1].faces
    drawing = Drawing(model)
    assert sum(math.hypot(*_find_normal(item)) / 2 for item in drawing.faces[face.index]) == area
    assert all(drawing.faces[other.index] for other in model.parts[0].faces)


@pytest.mark.parametrize(
    ("kind", "width", "numbers", "expected"),
    [
        # The values that ComposeUI gives in its guide and in its tests
        ("H", 2, (258, 2, 1, 5), "02 ff 02 03 01 fe 00 00"),
        ("h", 2, (-1, 2, 1, -5), "ff 02 02 f9 ff 00 00 ff"),
        ("I", 1, (1, 0, 0x01020304), "01 ff 04 00 ff 03 00 ff 02 00 ff 01"),
        ("f", 1, (1.0, 1.0, -1.0), "00 00 00 00 00 00 80 00 00 3f 00 80"),
        ("I", 3, (), ""),
    ],
    ids=["2 bytes", "negative", "4 bytes", "floats", "empty"],
)
def test_packed_rows_have_the_bytes_that_composeui_reads(
    kind: str, width: int, numbers: tuple[float, ...], expected: str
) -> None:
    rows = memoryview(array(kind, numbers))
    if numbers:
        cast_bytes = cast("Callable[..., memoryview]", rows.cast("B").cast)
        rows = cast_bytes(kind, [len(numbers) // width, width])
    assert _core.pack_rows(rows) == bytes.fromhex(expected)


@pytest.mark.parametrize("shape", [(), (1, 2, 2)], ids=["number", "blocks"])
def test_only_lists_and_rows_are_packed(shape: tuple[int, ...]) -> None:
    content = memoryview(bytes(4 * math.prod(shape)))
    with pytest.raises(ValueError, match="a list of numbers or of rows"):
        _core.pack_rows(content.cast("I", shape))


@pytest.mark.parametrize("kind", ["b", "d"])
def test_numbers_of_another_size_are_refused(kind: str) -> None:
    with pytest.raises(ValueError, match="2 or 4 bytes"):
        _core.pack_rows(memoryview(array(kind, [1, 2])))


def _unpack(content: bytes, count: int, width: int, size: int) -> bytes:
    """Return the bytes of the numbers before `pack_rows`, row after row."""
    length = count * width
    rows = [[0] * width for _ in range(count)]
    for column in range(width):
        value = 0
        for row in range(count):
            place = column * count + row
            step = bytes(content[byte * length + place] for byte in range(size))
            value = (value + int.from_bytes(step, "little")) % 256**size
            rows[row][column] = value
    return b"".join(value.to_bytes(size, "little") for row in rows for value in row)


def test_bytes_give_back_each_number(ring: cad.CadModel) -> None:
    content = encode_model(ring)
    data = _core.make_display_data(ring)
    middle, counts = struct.unpack_from("<3d", content), struct.unpack_from("<8I", content, 24)
    points, triangles, faces, edge_points, edges, vertices, edge_faces, vertex_faces = counts
    assert list(middle) == list(data.middle)
    offset = struct.calcsize("<3d8I")
    for view, count, width, size in (
        (data.points, points, 3, 4),
        (data.triangles, triangles, 3, 4),
        (data.face_starts, faces + 1, 1, 4),
        (data.edge_points, edge_points, 3, 4),
        (data.edge_starts, edges + 1, 1, 4),
        (data.edge_faces, edge_faces, 1, 4),
        (data.edge_face_starts, edges + 1, 1, 4),
        (data.vertices, vertices, 3, 4),
        (data.vertex_faces, vertex_faces, 1, 4),
        (data.vertex_face_starts, vertices + 1, 1, 4),
        (data.normals, points, 3, 2),
    ):
        length = count * width * size
        assert _unpack(content[offset : offset + length], count, width, size) == view.tobytes()
        offset += length
    assert content[offset:] == data.face_colors.tobytes() + data.smooth_edges.tobytes()


def test_users_of_a_model_share_its_bytes(
    ring: cad.CadModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[cad.CadModel] = []
    second_call = Event()
    make_display_data = _core.make_display_data

    def count_calls(model: cad.CadModel) -> _core.DisplayData:
        calls.append(model)
        if len(calls) > 1:
            second_call.set()
        # Without the lock, another user comes here during this time.
        second_call.wait(timeout=0.5)
        return make_display_data(model)

    monkeypatch.setattr(_core, "make_display_data", count_calls)
    users = 4
    barrier = Barrier(users)

    def encode(_user: int) -> bytes:
        barrier.wait(timeout=30)
        return encode_model(ring)

    with ThreadPoolExecutor(users) as pool:
        first, *others = pool.map(encode, range(users))
    assert all(other is first for other in others)
    assert len(calls) == 1
    other = cad.read_step(STEP_FILES / "ring.step")
    assert encode_model(other) is not first


def test_failure_is_not_kept(ring: cad.CadModel, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_model: cad.CadModel) -> _core.DisplayData:
        raise MemoryError

    with monkeypatch.context() as patch:
        patch.setattr(_core, "make_display_data", fail)
        with pytest.raises(MemoryError):
            encode_model(ring)
    assert encode_model(ring)


def test_bytes_do_not_keep_their_model() -> None:
    model = cad.read_step(STEP_FILES / "ring.step")
    alive = weakref.ref(model)
    encode_model(model)
    del model
    gc.collect()
    assert alive() is None


@pytest.mark.parametrize("name", ["ring.step", "assembly.step"])
def test_edges_and_vertices_have_their_faces(name: str) -> None:
    model = cad.read_step(STEP_FILES / name)
    drawing = Drawing(model)
    for lists, items in (
        (drawing.edge_faces, model.list_edges()),
        (drawing.vertex_faces, model.list_vertices()),
    ):
        owners: list[set[int]] = [set() for _ in items]
        for face in model.faces:
            found = face.list_edges() if items[0] in model.list_edges() else face.list_vertices()
            for item in found:
                owners[item.index].add(face.index)
        assert [set(faces) for faces in lists] == owners


def test_each_model_has_a_name_of_its_own(ring: cad.CadModel, blocks: cad.CadModel) -> None:
    assert name_model(ring) == name_model(ring)
    assert name_model(ring) != name_model(blocks)
    assert name_model(ring) != name_model(cad.read_step(STEP_FILES / "ring.step"))


def _read_groups(content: bytes) -> tuple[bool, list[dict[int, int]]]:
    """Return whether the groups color the faces, and the group of each face, edge, and vertex."""
    colors_faces, *numbers = (number for (number,) in struct.iter_unpack("<I", content))
    counts, numbers = numbers[:3], numbers[3:]
    groups: list[dict[int, int]] = []
    for count in counts:
        groups.append(dict(zip(numbers[:count], numbers[count : 2 * count])))
        numbers = numbers[2 * count :]
    assert not numbers
    return bool(colors_faces), groups


def test_item_of_several_groups_has_the_last_one(blocks: cad.CadModel) -> None:
    first, second, third = blocks.faces[:3]
    edge, vertex = blocks.list_edges()[4], blocks.list_vertices()[5]
    other = cad.read_step(STEP_FILES / "ring.step").faces[3]
    groups: list[list[GroupItem]] = [[first, second, edge], [second, other, third, vertex]]
    assert _read_groups(encode_groups(blocks, groups)) == (
        True,
        [{first.index: 0, second.index: 1, third.index: 1}, {edge.index: 0}, {vertex.index: 1}],
    )


@pytest.mark.parametrize(
    ("kinds", "expected"),
    [
        ((), False),
        (("",), True),
        (("edge",), False),
        (("edge", "face"), True),
        (("vertex",), False),
    ],
)
def test_groups_without_a_face_do_not_color_the_faces(
    blocks: cad.CadModel, kinds: tuple[str, ...], *, expected: bool
) -> None:
    items: dict[str, list[GroupItem]] = {
        "": [],
        "face": [blocks.faces[0]],
        "edge": [blocks.list_edges()[0]],
        "vertex": [blocks.list_vertices()[0]],
    }
    colors_faces, _ = _read_groups(encode_groups(blocks, [items[kind] for kind in kinds]))
    assert colors_faces is expected


def test_list_keeps_the_numbers_that_it_shows(blocks: cad.CadModel) -> None:
    triangles = _core.make_display_data(blocks).triangles
    gc.collect()
    assert triangles.readonly
    assert triangles.tolist() == _core.make_display_data(blocks).triangles.tolist()
