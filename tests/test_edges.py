"""Test the edges, the vertices, and the outlines of a model, and the surfaces and curves."""

from __future__ import annotations

import math
from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING, Union, get_type_hints

import pytest

import composeui_cad as cad
from tests.approx import approx

if TYPE_CHECKING:
    from typing_extensions import TypeAlias

STEP_FILES = Path(__file__).parent / "data" / "step"
# The files give their points with a precision of about 0.001 mm.
PRECISION = 2e-3
Point: TypeAlias = tuple[float, float, float]


@pytest.fixture
def blocks() -> cad.CadModel:
    """Give cubes of 10 mm. The second one overlaps the first one, and touches the third one."""
    return cad.read_step(STEP_FILES / "blocks.step")


@pytest.fixture
def ring() -> cad.CadModel:
    """Give a ring of 5 mm, with the radii 10 and 3 mm, around a pin with a radius of 2 mm."""
    return cad.read_step(STEP_FILES / "ring.step")


@pytest.fixture
def crossing(tmp_path: Path) -> cad.CadModel:
    """Give the same cubes, with the second one at (5, 5, 5): its edges cross faces of the first."""
    point = "#20 = CARTESIAN_POINT('',(5.,0.,0.));"
    return cad.read_step(_edit(tmp_path, "blocks.step", point, point.replace("0.,0.", "5.,5.")))


def _edit(tmp_path: Path, name: str, old: str, new: str) -> Path:
    content = (STEP_FILES / name).read_text(encoding="utf-8")
    assert content.count(old) == 1
    path = tmp_path / name
    path.write_text(content.replace(old, new), encoding="utf-8")
    return path


def _subtract(first: Point, second: Point) -> Point:
    return first[0] - second[0], first[1] - second[1], first[2] - second[2]


def _dot(first: Point, second: Point) -> float:
    return first[0] * second[0] + first[1] * second[1] + first[2] * second[2]


def _split(point: Point, origin: Point, axis: Point) -> tuple[float, float]:
    """Give the place of a point along an axis, and its distance from this axis."""
    offset = _subtract(point, origin)
    along = _dot(offset, axis)
    return along, math.sqrt(max(_dot(offset, offset) - along**2, 0.0))


def _find_gap(point: Point, shape: cad.Surface | cad.Curve) -> float:
    """Give the distance between a point and a surface or a curve, from its definition."""
    if isinstance(shape, cad.Plane):
        gap = _split(point, shape.origin, shape.normal)[0]
    elif isinstance(shape, cad.Cylinder):
        gap = _split(point, shape.origin, shape.axis)[1] - shape.radius
    elif isinstance(shape, cad.Cone):
        along, distance = _split(point, shape.apex, shape.axis)
        gap = distance * math.cos(shape.half_angle) - along * math.sin(shape.half_angle)
    elif isinstance(shape, cad.Sphere):
        gap = math.dist(point, shape.center) - shape.radius
    elif isinstance(shape, cad.Torus):
        along, distance = _split(point, shape.center, shape.axis)
        gap = math.hypot(distance - shape.major_radius, along) - shape.minor_radius
    elif isinstance(shape, cad.Line):
        gap = _split(point, shape.origin, shape.direction)[1]
    elif isinstance(shape, cad.Circle):
        along, distance = _split(point, shape.center, shape.axis)
        gap = math.hypot(distance - shape.radius, along)
    else:
        pytest.fail(f"No definition for {shape}")
    return abs(gap)


def test_cube_has_its_edges_and_vertices(blocks: cad.CadModel) -> None:
    base, arm, _ = blocks.parts
    corners = {(x, y, z) for x in (0.0, 10.0) for y in (0.0, 10.0) for z in (0.0, 10.0)}
    assert {vertex.get_point() for vertex in base.list_vertices()} == corners
    assert len(base.list_edges()) == 12  # noqa: PLR2004  # The edges of a cube
    for edge in base.list_edges():
        assert len(edge.list_faces()) == len(edge.list_vertices()) == 2  # noqa: PLR2004  # A cube
        assert edge.list_parts() == (base,)
        assert all(edge in face.list_edges() for face in edge.list_faces())
        assert all(edge in vertex.list_edges() for vertex in edge.list_vertices())
    for vertex in arm.list_vertices():
        assert len(vertex.list_edges()) == 3  # noqa: PLR2004  # The corner of a cube
        assert vertex.list_parts() == (arm,)
    assert len(blocks.list_edges()) == 3 * 12
    assert len(blocks.list_vertices()) == 3 * 8
    assert [edge.index for edge in blocks.list_edges()] == list(range(3 * 12))


def test_items_are_equal_in_one_model_only(blocks: cad.CadModel) -> None:
    other = cad.read_step(STEP_FILES / "blocks.step")
    face = blocks.faces[0]
    for first, second, stranger in (
        (blocks.list_edges()[1], blocks.list_edges()[1], other.list_edges()[1]),
        (blocks.list_vertices()[1], blocks.list_vertices()[1], other.list_vertices()[1]),
        (face.list_loops()[0], face.list_loops()[0], other.faces[0].list_loops()[0]),
    ):
        assert first == second
        assert len({first, second, stranger}) == 2  # noqa: PLR2004  # The stranger is different.
    # The same number, in another type
    assert blocks.list_edges()[0] != blocks.list_vertices()[0]
    assert face.list_loops()[0] != blocks.faces[1].list_loops()[0]


def test_outline_goes_around_the_face(blocks: cad.CadModel) -> None:
    # After the operation, OCCT does not store the edges of the frame's top in order.
    split = cad.split_parts(cad.read_step(STEP_FILES / "assembly.step"))
    for face in [*blocks.faces, *split.faces]:
        loops = face.list_loops()
        assert {edge for loop in loops for edge in loop.list_edges()} == set(face.list_edges())
        for loop in loops:
            assert loop.face == face
            edges = loop.list_edges()
            # Each edge starts where the one before it ends.
            for edge, following in zip(edges, edges[1:] + edges[:1]):
                assert len(set(edge.list_vertices()) & set(following.list_vertices())) == 1


@pytest.mark.parametrize("order", ["(#128,#131)", "(#131,#128)"])
def test_outer_outline_comes_before_the_hole(tmp_path: Path, order: str) -> None:
    path = _edit(tmp_path, "ring.step", "(#128,#131)", order)
    ring = cad.read_step(path).parts[0]
    flat = [face for face in ring.faces if isinstance(face.get_surface(), cad.Plane)]
    assert len(flat) == 2  # noqa: PLR2004  # The two sides of the ring
    for face in flat:
        outer, hole = face.list_loops()
        assert (outer.is_outer, hole.is_outer) == (True, False)
        assert outer != hole
        assert cad.measure_length(outer.list_edges()) == approx(2 * math.pi * 10)
        assert cad.measure_length(hole.list_edges()) == approx(2 * math.pi * 3)


def test_side_of_a_cylinder_has_the_edge_that_closes_it_once(ring: cad.CadModel) -> None:
    pin = ring.parts[1]
    side = next(face for face in pin.faces if isinstance(face.get_surface(), cad.Cylinder))
    (loop,) = side.list_loops()
    edges = loop.list_edges()
    assert len(edges) == len(set(edges)) == 3  # noqa: PLR2004  # Two circles and a line
    (closing,) = [edge for edge in edges if isinstance(edge.get_curve(), cad.Line)]
    assert closing.list_faces() == (side,)
    assert all(len(edge.list_vertices()) == 1 for edge in edges if edge != closing)


def test_sphere_has_no_edge_without_a_length() -> None:
    model = cad.read_step(STEP_FILES / "sphere.step")
    (edge,) = model.list_edges()
    assert model.faces[0].list_edges() == (edge,)
    # OCCT gives the edge of each pole a place in the outline too.
    assert model.faces[0].list_loops()[0].list_edges() == (edge,)
    assert cad.measure_length(edge) == approx(math.pi * 10)
    assert model.faces[0].get_surface() == cad.Sphere((0.0, 0.0, 0.0), 10.0)


def test_surfaces_and_curves_have_the_dimensions_of_the_file(ring: cad.CadModel) -> None:
    outside, top, bottom, hole = (face.get_surface() for face in ring.parts[0].faces)
    assert outside == cad.Cylinder((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0)
    assert hole == cad.Cylinder((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 3.0)
    assert top == cad.Plane((0.0, 0.0, 5.0), (0.0, 0.0, 1.0))
    # The normal points out of the part.
    assert bottom == cad.Plane((0.0, 0.0, 0.0), (0.0, 0.0, -1.0))
    edge = ring.parts[0].faces[1].list_loops()[1].list_edges()[0]
    assert edge.get_curve() == cad.Circle((0.0, 0.0, 5.0), (0.0, 0.0, 1.0), 3.0)


@pytest.mark.parametrize("name", ["blocks.step", "antenna.step", "nested.step"])
def test_normals_point_out_of_the_parts(name: str) -> None:
    # The assembly of the antenna turns one of its parts.
    for part in cad.read_step(STEP_FILES / name).parts:
        points = [vertex.get_point() for vertex in part.list_vertices()]
        for face in part.faces:
            surface = face.get_surface()
            assert isinstance(surface, cad.Plane)
            # The part is a box: it is all behind each of its faces.
            sides = [_dot(_subtract(point, surface.origin), surface.normal) for point in points]
            assert max(sides) == approx(0)
            assert min(sides) < -0.5  # noqa: PLR2004  # The thinnest part has 1 mm.


@pytest.mark.parametrize("name", ["nist_ctc_04_asme1_rd.stp", "linkrods.step", "assembly.step"])
def test_surfaces_and_curves_go_through_the_vertices(name: str) -> None:
    model = cad.read_step(STEP_FILES / name)
    types: set[type[object]] = set()
    shapes: list[tuple[cad.Face | cad.Edge, cad.Surface | cad.Curve]] = [
        (face, face.get_surface()) for face in model.faces
    ]
    shapes.extend((edge, edge.get_curve()) for edge in model.list_edges())
    for item, shape in shapes:
        types.add(type(shape))
        if isinstance(shape, (cad.OtherSurface, cad.OtherCurve)):
            assert shape.kind == "bspline"
            continue
        for vertex in item.list_vertices():
            assert _find_gap(vertex.get_point(), shape) < PRECISION, (item, shape)
        if isinstance(shape, cad.Cone):
            assert 0 < shape.half_angle < math.pi / 2
            # The axis goes to the wide side.
            points = [vertex.get_point() for vertex in item.list_vertices()]
            assert max(_split(point, shape.apex, shape.axis)[0] for point in points) > PRECISION
    if name.startswith("nist"):
        simple = {cad.Plane, cad.Cylinder, cad.Cone, cad.Sphere, cad.Torus, cad.Line, cad.Circle}
        assert types == {*simple, cad.OtherCurve}


def test_types_of_the_values_can_be_read() -> None:
    # A library that converts the values to JSON needs their types.
    assert get_type_hints(cad.Cylinder) == {"origin": Point, "axis": Point, "radius": float}
    assert cad.Curve == Union[cad.Line, cad.Circle, cad.Ellipse, cad.OtherCurve]


def _add_curve(tmp_path: Path, entities: str) -> cad.CadModel:
    """Add a curve, whose entity is ``#9002``, beside the large cube of a file."""
    content = (STEP_FILES / "nested.step").read_text(encoding="utf-8")
    end = "ENDSEC;\nEND-ISO"
    assert (content.count("(#11,#37)"), content.count(end)) == (1, 1)
    content = content.replace("(#11,#37)", "(#11,#37,#9001)")
    entities = "#9001 = GEOMETRIC_CURVE_SET('',(#9002));\n" + entities
    path = tmp_path / "curve.step"
    path.write_text(content.replace(end, entities + end), encoding="utf-8")
    return cad.read_step(path)


def test_ellipse_beside_a_solid(tmp_path: Path) -> None:
    model = _add_curve(
        tmp_path,
        """#9002 = ELLIPSE('',#9003,5.,3.);
#9003 = AXIS2_PLACEMENT_3D('',#9004,#9005,#9006);
#9004 = CARTESIAN_POINT('',(1.,2.,30.));
#9005 = DIRECTION('',(0.,0.,1.));
#9006 = DIRECTION('',(0.,1.,0.));
""",
    )
    (edge,) = [edge for edge in model.list_edges() if not edge.list_faces()]
    assert edge.get_curve() == cad.Ellipse((1, 2, 30), (0, 0, 1), (0, 1, 0), 5, 3)
    # From the elliptic integral
    assert cad.measure_length(edge) == approx(25.526998863398124, rel=1e-6)
    assert edge.list_parts() == ()
    # No face can give its key.
    assert edge.key == "e1"
    assert model.find_edges("e1") == (edge,)
    assert model.find_vertices("v1") == edge.list_vertices()


def test_line_without_an_end_has_no_length(tmp_path: Path) -> None:
    model = _add_curve(
        tmp_path,
        """#9002 = LINE('',#9003,#9004);
#9003 = CARTESIAN_POINT('',(1.,2.,30.));
#9004 = VECTOR('',#9005,1.);
#9005 = DIRECTION('',(0.,0.,1.));
""",
    )
    (edge,) = [edge for edge in model.list_edges() if not edge.list_faces()]
    assert edge.list_vertices() == ()
    with pytest.raises(RuntimeError, match="no end"):
        cad.measure_length(edge)


def test_face_of_triangles_has_no_simple_surface() -> None:
    model = cad.read_step(STEP_FILES / "triangles.step")
    face = model.parts[1].faces[0]
    assert face.get_surface() == cad.OtherSurface("triangles")
    assert (face.list_loops(), face.list_edges()) == ((), ())


def test_length_counts_each_edge_once(blocks: cad.CadModel) -> None:
    edges = blocks.parts[0].list_edges()
    assert cad.measure_length(edges) == approx(120)
    assert cad.measure_length([edges[0], edges[1], edges[0]]) == approx(20)
    assert cad.measure_length(edges[0]) == approx(10)
    assert cad.measure_length([]) == 0
    other = cad.read_step(STEP_FILES / "blocks.step")
    with pytest.raises(ValueError, match="different models"):
        cad.measure_length([edges[0], other.list_edges()[1]])


def _find_vertex(part: cad.Part, point: Point) -> cad.Vertex:
    (vertex,) = [vertex for vertex in part.list_vertices() if vertex.get_point() == point]
    return vertex


def test_distance_between_two_types_of_shapes(blocks: cad.CadModel) -> None:
    base, _, corner = blocks.parts
    origin = _find_vertex(base, (0.0, 0.0, 0.0))
    far = _find_vertex(corner, (25.0, 20.0, 10.0))
    distance = cad.measure_distance(origin, far)
    assert distance.value == approx(math.dist((0, 0, 0), (25, 20, 10)))
    assert distance.points == ((0, 0, 0), (25, 20, 10))
    # The part starts at x = 15 and y = 10.
    distance = cad.measure_distance(origin, corner)
    assert distance.value == approx(math.hypot(15, 10))
    assert distance.points[1] == approx((15, 10, 0))
    side = next(
        face for face in corner.faces if face.get_surface() == cad.Plane((25, 10, 0), (1, 0, 0))
    )
    assert cad.measure_distance(side, origin).value == approx(math.hypot(25, 10))
    vertical = next(
        edge
        for edge in origin.list_edges()
        if {vertex.get_point()[2] for vertex in edge.list_vertices()} == {0.0, 10.0}
    )
    assert cad.measure_distance(vertical, side).value == approx(math.hypot(25, 10))
    assert cad.measure_distance(origin, vertical).value == 0


def test_only_a_part_contains_a_shape() -> None:
    # A cube of 2 mm is in the middle of one of 10 mm, 3 mm from its nearest face.
    outer, inner = cad.read_step(STEP_FILES / "nested.step").parts
    edge, vertex = inner.list_edges()[0], inner.list_vertices()[0]
    for item in (edge, vertex, inner.faces[0]):
        assert cad.measure_distance(outer, item).value == 0
        assert cad.measure_distance(item, outer).value == 0
    # No single face contains it.
    distances = [cad.measure_distance(*pair).value for pair in product(outer.faces, inner.faces)]
    assert min(distances) == approx(3)


def test_keys_find_the_edges_in_another_read() -> None:
    path = STEP_FILES / "assembly.step"
    model, again = cad.read_step(path), cad.read_step(path)
    edges, vertices = model.list_edges(), model.list_vertices()
    assert len({edge.key for edge in edges}) == len(edges)
    assert len({vertex.key for vertex in vertices}) == len(vertices)
    for edge in edges:
        assert edge.key is not None
        assert [found.index for found in again.find_edges(edge.key)] == [edge.index]
    for vertex in vertices:
        assert vertex.key is not None
        assert [found.index for found in again.find_vertices(vertex.key)] == [vertex.index]
    # The two bolts are the same shape, at two places.
    keys = [part.list_edges()[0].key for part in model.parts[1:3]]
    assert keys == ["#5/#407/#756/#419/e1", "#5/#407/#762/#419/e1"]


@pytest.mark.parametrize(
    "wrong", ["", "e", "e1", "/e1", "#5/#380/#43", "#5/#380/#43/e0", "#5/#380/#43/e1x", "#9/e1"]
)
def test_unknown_key_finds_nothing(wrong: str) -> None:
    model = cad.read_step(STEP_FILES / "assembly.step")
    assert len(model.find_edges("#5/#380/#43/e1")) == 1
    assert model.find_edges(wrong) == ()
    # The key of an edge is not the one of a vertex.
    assert model.find_vertices("#5/#380/#43/e1") == ()
    assert model.find_edges("#5/#380/#43/v1") == ()
    assert model.find_faces("#5/#380/#43/e1") == ()


@pytest.mark.parametrize(
    ("name", "operation", "cut"),
    [
        # The overlap cuts the four long edges of the two cubes.
        ("blocks.step", "split", 2 * 4),
        ("blocks.step", "fuse", 2 * 4),
        ("blocks.step", "fuse and split", 2 * 4),
        # The two bolts are the same shape.
        ("assembly.step", "split", 0),
    ],
)
def test_operation_keeps_the_keys(name: str, operation: str, cut: int) -> None:
    model = changed = cad.read_step(STEP_FILES / name)
    if "fuse" in operation:
        changed = cad.fuse_parts(changed, {"beam": model.parts[:2]})
    if "split" in operation:
        changed = cad.split_parts(changed)
    counts: list[int] = []
    for edge in model.list_edges():
        assert edge.key is not None
        pieces = changed.find_edges(edge.key)
        counts.append(len(pieces))
        # The pieces cover the edge.
        assert cad.measure_length(pieces) == approx(cad.measure_length(edge))
        curve = edge.get_curve()
        for piece in pieces:
            for vertex in piece.list_vertices():
                assert _find_gap(vertex.get_point(), curve) < PRECISION
    assert (sum(count > 1 for count in counts), min(counts)) == (cut, 1)
    for vertex in model.list_vertices():
        assert vertex.key is not None
        (found,) = changed.find_vertices(vertex.key)
        assert found.get_point() == approx(vertex.get_point())


def test_edges_that_an_operation_removes_are_not_found() -> None:
    model = cad.read_step(STEP_FILES / "nested.step")
    outer, inner = model.parts
    fused = cad.fuse_parts(model, {"all": model.parts})
    for part, count in ((outer, 1), (inner, 0)):
        for edge in part.list_edges():
            assert edge.key is not None
            assert len(fused.find_edges(edge.key)) == count
        for vertex in part.list_vertices():
            assert vertex.key is not None
            assert len(fused.find_vertices(vertex.key)) == count


def test_parts_share_edges_after_a_split() -> None:
    model = cad.split_parts(cad.read_step(STEP_FILES / "assembly.step"))
    frame, bolt, _, _ = model.parts
    (shared,) = [face for face in frame.faces if len(face.list_parts()) > 1 and face in bolt.faces]
    # The bolt is on the frame: the normal goes out of the frame, the first part.
    surface = shared.get_surface()
    assert isinstance(surface, cad.Plane)
    assert surface.normal == approx((0, 0, 1))
    for edge in shared.list_edges():
        assert edge.list_parts() == (frame, bolt)
        # The common face, the side of the bolt, and the top of the frame around it
        assert len(edge.list_faces()) == 3  # noqa: PLR2004
    for vertex in shared.list_vertices():
        assert vertex.list_parts() == (frame, bolt)


def _place_second_cube(tmp_path: Path, origin: str, axis: str, direction: str) -> cad.CadModel:
    """Split the cubes after a move of the second one: its corner, its z axis, and its x axis."""
    path = _edit(tmp_path, "blocks.step", "#20 = CARTESIAN_POINT('',(5.,0.,0.))", f"#20 = {origin}")
    content = path.read_text(encoding="utf-8")
    for old, new in (
        ("#21 = DIRECTION('',(0.,0.,1.))", f"#21 = DIRECTION('',({axis}))"),
        ("#22 = DIRECTION('',(1.,0.,-0.))", f"#22 = DIRECTION('',({direction}))"),
    ):
        assert content.count(old) == 1
        content = content.replace(old, new)
    path.write_text(content, encoding="utf-8")
    return cad.split_parts(cad.read_step(path))


def _find_top(part: cad.Part) -> cad.Face:
    (top,) = [face for face in part.faces if face.get_surface() == cad.Plane((0, 0, 10), (0, 0, 1))]
    return top


def test_edge_inside_a_face_is_not_a_hole(tmp_path: Path) -> None:
    # The second cube stands on an edge, along the diagonal of the top of the first one.
    origin = "CARTESIAN_POINT('',(1.464466,1.464466,10.))"
    model = _place_second_cube(
        tmp_path, origin, "0.5,-0.5,0.7071067811865476", "0.7071067811865476,0.7071067811865476,0."
    )
    base, cube, _ = model.parts
    top = _find_top(base)
    (loop,) = top.list_loops()
    (inside,) = set(top.list_edges()) - set(loop.list_edges())
    assert inside.list_parts() == (base, cube)


def test_vertex_inside_a_face_is_in_its_part(tmp_path: Path) -> None:
    # The second cube stands on a corner.
    model = _place_second_cube(
        tmp_path,
        "CARTESIAN_POINT('',(5.,5.,10.))",
        "-0.408248290463863,-0.7071067811865476,0.5773502691896258",
        "0.816496580927726,0.,0.5773502691896258",
    )
    base, cube, _ = model.parts
    (tip,) = set(base.list_vertices()) & set(cube.list_vertices())
    assert tip.get_point() == approx((5, 5, 10))
    assert tip in _find_top(base).list_vertices()
    assert tip.list_parts() == (base, cube)


def test_next_operation_keeps_a_shared_edge(blocks: cad.CadModel) -> None:
    # The third cube shares only an edge with the two others, once they are one part.
    model = cad.split_parts(cad.fuse_parts(blocks, {"beam": blocks.parts[:2]}))
    assert all(len(face.list_parts()) == 1 for face in model.faces)
    (shared,) = [
        edge
        for edge in model.list_edges()
        if len(edge.list_parts()) > 1 and edge in model.parts[-1].list_edges()
    ]
    parts = [part.key for part in shared.list_parts()]
    assert shared.key is not None
    # Nothing touches in this group, so nothing changes.
    again = cad.fuse_parts(model, {"corner": [model.parts[-1]]})
    (found,) = again.find_edges(shared.key)
    assert [part.key for part in found.list_parts()] == parts


def test_what_an_operation_creates_has_no_key(crossing: cad.CadModel) -> None:
    fused = cad.fuse_parts(crossing, {"both": crossing.parts[:2]})
    # Each cube has three edges that enter the other one: they stop at these points.
    points = {(10, 5, 5), (5, 10, 5), (5, 5, 10), (10, 10, 5), (10, 5, 10), (5, 10, 10)}
    created = [vertex for vertex in fused.list_vertices() if vertex.key is None]
    assert {tuple(round(value, 6) for value in vertex.get_point()) for vertex in created} == points
    assert len(created) == len(points)
    edges = [edge for edge in fused.list_edges() if edge.key is None]
    # They make a closed line where the surfaces of the cubes cross.
    assert len(edges) == len(points)
    assert {vertex for edge in edges for vertex in edge.list_vertices()} == set(created)
    # Another operation does not give them a key either.
    again = cad.split_parts(fused)
    assert sum(edge.key is None for edge in again.list_edges()) >= len(edges)
    lengths = sorted(
        cad.measure_length(fused.find_edges(edge.key))
        for part in crossing.parts[:2]
        for edge in part.list_edges()
        if edge.key is not None
    )
    assert lengths == approx([5] * 6 + [10] * 18)


def test_large_split_loses_no_edge() -> None:
    model = cad.read_step(STEP_FILES.parents[2] / "examples" / "shaft_support.step")
    split = cad.split_parts(model)
    keys = [edge.key for edge in model.list_edges() if edge.key is not None]
    assert all(split.find_edges(key) for key in keys)
    found = {piece for key in keys for piece in split.find_edges(key)}
    created = {edge for edge in split.list_edges() if edge.key is None}
    assert found | created == set(split.list_edges())
    assert not found & created
