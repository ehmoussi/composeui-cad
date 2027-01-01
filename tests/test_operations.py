"""Test the operations on the parts of a model, and the files that they give."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

import composeui_cad as cad
from tests.approx import approx

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

STEP_FILES = Path(__file__).parent / "data" / "step"
RED, GREEN, BLUE, YELLOW = "#ff0000", "#00ff00", "#0000ff", "#ffff00"


@pytest.fixture
def blocks() -> cad.CadModel:
    """Give two boxes that overlap, and a third one that has only an edge in common with them."""
    return cad.read_step(STEP_FILES / "blocks.step")


@pytest.fixture
def pairs() -> cad.CadModel:
    """Give two pairs of boxes that overlap. The second pair repeats the parts of the first one."""
    return cad.read_step(STEP_FILES / "pairs.step")


@pytest.fixture
def assembly() -> cad.CadModel:
    """Give a frame, two bolts on it, and a part that is 10 mm away."""
    return cad.read_step(STEP_FILES / "assembly.step")


def _describe(model: cad.CadModel) -> list[tuple[object, ...]]:
    return [
        (part.name, part.path, part.color, [(face.index, face.color) for face in part.faces])
        for part in model.parts
    ]


def _count_colors(part: cad.Part) -> dict[str | None, int]:
    return dict(Counter(face.color for face in part.faces))


def _find_sources(model: cad.CadModel, changed: cad.CadModel) -> list[tuple[int, ...]]:
    """Give the numbers of the parts of the file that each part comes from."""
    number_of = {part.key: part.index for part in model.parts}
    return [tuple(number_of[key] for key in part.sources) for part in changed.parts]


def _number(parts: Iterable[cad.Part]) -> list[int]:
    return [part.index for part in parts]


def test_fuse_makes_one_part_of_those_that_touch(blocks: cad.CadModel) -> None:
    fused = cad.fuse_parts(blocks, {"beam": blocks.parts})
    beam, corner = fused.parts
    assert (beam.name, beam.path, beam.assembly) == ("beam", (), None)
    # The overlap cuts each of the four long sides in three. The two ends stay whole.
    assert len(beam.faces) == 4 * 3 + 2
    # The arm gives its color to its end, and to its side of each long face.
    assert beam.color == RED
    assert _count_colors(beam) == {RED: 9, BLUE: 5}
    # A common edge is not enough.
    assert (corner.name, corner.path, corner.color) == ("corner", ("machine",), GREEN)
    assert _find_sources(blocks, fused) == [(0, 1), (2,)]
    assert sorted(face.index for part in fused.parts for face in part.faces) == list(range(20))


# In the first file, the parts only touch. In the second one, they overlap.
@pytest.mark.parametrize("name", ["assembly.step", "blocks.step"])
def test_operations_do_not_change_the_model(name: str, tmp_path: Path) -> None:
    model = cad.read_step(STEP_FILES / name)

    def read_shapes() -> bytes:
        cad.write_brep(model, tmp_path / "shapes.brep")
        return (tmp_path / "shapes.brep").read_bytes()

    # The file has the tolerances and the triangles, which OCCT can change.
    before = read_shapes()
    cad.fuse_parts(model, {"all": model.parts})
    cad.split_parts(model)
    cad.move_parts(model, model.parts, offset=(1, 2, 3))
    cad.rotate_parts(model, model.parts, origin=(1, 2, 3), axis=(0, 1, 0), angle=1)
    cad.cut_parts(model, model.parts[:1], tools=model.parts[1:])
    cad.remove_parts(model, model.parts[:1])
    cad.write_step(model, tmp_path / "written.step")
    assert read_shapes() == before


def test_fuse_connects_parts_through_others(assembly: cad.CadModel) -> None:
    # The two bolts touch the frame, not each other. The part 3 touches nothing.
    fused = cad.fuse_parts(assembly, {"all": [assembly.parts[number] for number in (2, 3, 1, 0)]})
    assert [part.name for part in fused.parts] == ["all", "pièce"]
    assert _find_sources(assembly, fused) == [(0, 1, 2), (3,)]


def test_fuse_keeps_parts_of_different_groups_apart(assembly: cad.CadModel) -> None:
    frame, *bolts, other = assembly.parts
    fused = cad.fuse_parts(assembly, {"bolts": bolts, "alone": [other], "left": [frame]})
    names = [part.name for part in fused.parts]
    assert names == ["frame", "bolt", "bolt", "pièce"]
    assert _find_sources(assembly, fused) == [(0,), (1,), (2,), (3,)]


def test_each_set_of_parts_that_touch_gives_a_part(pairs: cad.CadModel) -> None:
    # A part can come twice in a group.
    fused = cad.fuse_parts(pairs, {"all": [pairs.parts[number] for number in (3, 1, 0, 2, 1)]})
    assert [part.name for part in fused.parts] == ["all", "all"]
    assert _find_sources(pairs, fused) == [(0, 1), (2, 3)]
    for part in fused.parts:
        assert part.color == RED
        assert _count_colors(part) == {RED: len(part.faces) - 5, BLUE: 4, YELLOW: 1}
    fused = cad.fuse_parts(pairs, {"right": pairs.parts[2:], "left": pairs.parts[:2]})
    assert [part.name for part in fused.parts] == ["left", "right"]


def test_split_shares_the_faces_between_parts(assembly: cad.CadModel) -> None:
    split = cad.split_parts(assembly)
    frame, left, right, _other = split.parts
    # Each bolt cuts its bottom out of the top of the frame. Both have this face.
    assert len(frame.faces) == 6 + 2
    # The top is yellow.
    assert _count_colors(frame) == {frame.color: 5, YELLOW: 3}
    for bolt in (left, right):
        (shared,) = set(frame.faces) & set(bolt.faces)
        assert shared.list_parts() == (frame, bolt)
        # The viewer shows it once, in the color of the first part.
        assert shared.color == YELLOW
        assert {face.list_parts() for face in bolt.faces} == {(frame, bolt), (bolt,)}
    assert {face for part in split.parts for face in part.faces} == set(split.faces)
    assert len(split.faces) == 24  # noqa: PLR2004


def test_split_makes_a_part_of_an_overlap(blocks: cad.CadModel) -> None:
    split = cad.split_parts(blocks)
    assert [(part.name, part.color) for part in split.parts] == [
        ("base", RED),
        ("base", RED),
        ("arm", BLUE),
        ("corner", GREEN),
    ]
    assert _find_sources(blocks, split) == [(0,), (0, 1), (1,), (2,)]
    assert [len(part.faces) for part in split.parts] == [6] * 4


def test_keys_follow_the_parts_that_an_operation_cuts(blocks: cad.CadModel) -> None:
    base, arm, corner = blocks.parts
    split = cad.split_parts(blocks)
    left, common, right, other = split.parts
    assert split.find_parts(base.key) == (left, common)
    assert split.find_parts(arm.key) == (common, right)
    assert split.find_parts(corner.key) == (other,)
    assert [part.key for part in split.parts] == [base.key, base.key, arm.key, corner.key]
    # A split part stays in its assembly.
    (machine,) = split.assemblies
    assert machine.list_all_parts() == (left, common, right, other)
    assert blocks.find_assemblies(machine.key) == tuple(blocks.assemblies)
    # Another operation keeps the first keys: the overlap brings the one of the arm.
    fused = cad.fuse_parts(split, {"beam": [left, common]})
    beam, rest, last = fused.parts
    assert beam.sources == (base.key, arm.key)
    assert fused.find_parts(base.key) == (beam,)
    assert fused.find_parts(arm.key) == (beam, rest)
    assert beam.assembly is None
    assert list(fused.assemblies[0].parts) == [rest, last]


def test_assembly_stays_when_its_parts_are_fused(assembly: cad.CadModel) -> None:
    bolts = assembly.assemblies[0].assemblies[0]
    fused = cad.fuse_parts(assembly, {"all": assembly.parts})
    (empty,) = fused.find_assemblies(bolts.key)
    assert (empty.name, list(empty.parts), empty.list_all_parts()) == ("bolts", [], ())


def _measure_found(model: cad.CadModel, key: str) -> float:
    return sum(map(cad.measure_area, model.find_faces(key)))


def test_keys_follow_the_faces_that_an_operation_cuts(assembly: cad.CadModel) -> None:
    frame, left, _right, _other = assembly.parts
    split = cad.split_parts(assembly)
    # The two bolts cut the yellow top in three. The keys find all its pieces.
    top = frame.faces[5]
    assert len(split.find_faces(top.key)) == 3  # noqa: PLR2004
    for face in assembly.faces:
        assert _measure_found(split, face.key) == approx(cad.measure_area(face))
    # The top of the frame and the bottom of the bolt share a face, which both keys find.
    (shared,) = set(split.parts[0].faces) & set(split.parts[1].faces)
    assert shared.key == top.key
    (bottom,) = [face for face in left.faces if shared in split.find_faces(face.key)]
    assert split.find_faces(bottom.key) == (shared,)
    # The fusion removes this face. The rest of the top stays.
    for model in (split, assembly):
        fused = cad.fuse_parts(model, {"all": model.parts})
        assert fused.find_faces(bottom.key) == ()
        assert {face.key for face in fused.find_faces(top.key)} == {top.key}
        assert _measure_found(fused, top.key) == approx(
            cad.measure_area(top) - 2 * cad.measure_area(bottom)
        )


def _find_box(part: cad.Part) -> tuple[list[float], list[float]]:
    """Give the smallest and the largest coordinates of the corners of a part."""
    axes = list(zip(*(vertex.get_point() for vertex in part.list_vertices())))
    return [min(axis) for axis in axes], [max(axis) for axis in axes]


def test_moved_part_keeps_all_but_its_place(assembly: cad.CadModel) -> None:
    frame, left, right, _other = assembly.parts
    moved = cad.move_parts(assembly, [left, left], offset=(0, 0, 7))
    assert _describe(moved) == _describe(assembly)
    for listed in ("parts", "faces"):
        before, after = getattr(assembly, listed), getattr(moved, listed)
        assert [item.key for item in after] == [item.key for item in before]
    assert [edge.key for edge in moved.list_edges()] == [e.key for e in assembly.list_edges()]
    assert moved.parts[1].assembly is not None
    # The two bolts are the same shape, on the frame. Only one leaves it.
    assert cad.measure_distance(frame, left).value == approx(0)
    assert cad.measure_distance(moved.parts[0], moved.parts[1]).value == approx(7)
    for number in (0, 2, 3):
        assert _find_box(moved.parts[number]) == _find_box(assembly.parts[number])
    assert _find_box(right) == _find_box(moved.parts[2])


def test_parts_turn_counterclockwise_around_the_axis(blocks: cad.CadModel) -> None:
    corner = blocks.parts[2]
    assert _find_box(corner) == (approx([15, 10, 0]), approx([25, 20, 10]))
    turned = cad.rotate_parts(
        blocks, [corner], origin=(15, 10, 0), axis=(0, 0, 3), angle=math.radians(90)
    )
    # The cube turns around its corner. The length of the axis changes nothing.
    assert _find_box(turned.parts[2]) == (approx([5, 10, 0]), approx([15, 20, 10]))
    assert cad.measure_volume(turned.parts[2]) == approx(1000)
    assert _find_box(turned.parts[0]) == (approx([0, 0, 0]), approx([10, 10, 10]))


def test_parts_that_move_together_still_share_their_face(assembly: cad.CadModel) -> None:
    def count_shared(model: cad.CadModel) -> int:
        return sum(len(face.list_parts()) > 1 for face in model.faces)

    split = cad.split_parts(assembly)
    assert count_shared(split) == len(split.parts[1:3])
    model = cad.move_parts(split, split.parts[1:2], offset=(0, 0, 5))
    assert count_shared(model) == 1
    # Each part then has its own face, which the key of both finds.
    (shared,) = set(split.parts[0].faces) & set(split.parts[1].faces)
    (bottom,) = [face for face in assembly.parts[1].faces if shared in split.find_faces(face.key)]
    found = model.find_faces(bottom.key)
    assert [face.list_parts() for face in found] == [(model.parts[0],), (model.parts[1],)]
    # The first parts have moved a different number of times.
    for offset in ((1, 0, 0), (0, 2, 0)):
        model = cad.move_parts(model, model.parts[:3], offset=offset)
    assert count_shared(model) == 1
    assert _find_box(model.parts[0]) == (approx([1, 2, 0]), approx([101, 62, 10]))


def test_moved_parts_are_moved_in_the_files(assembly: cad.CadModel, tmp_path: Path) -> None:
    model = cad.move_parts(assembly, assembly.parts[1:2], offset=(0, 0, 7))
    model = cad.rotate_parts(model, model.parts, origin=(0, 0, 0), axis=(1, 0, 0), angle=math.pi)
    cad.write_step(model, tmp_path / "moved.step")
    written = cad.read_step(tmp_path / "moved.step")
    assert sorted(map(_find_box, written.parts)) == [
        (approx(low), approx(high)) for low, high in sorted(map(_find_box, model.parts))
    ]


@pytest.mark.parametrize(
    ("origin", "axis", "angle", "message"),
    [
        ((0, math.nan, 0), (0, 0, 1), 1, "y must be a finite number"),
        ((0, 0, 0), (0, 0, 0), 1, "axis needs a direction"),
        ((0, 0, 0), (0, math.inf, 1), 1, "length of the axis must be a finite number"),
        ((0, 0, 0), (0, 0, 1), math.nan, "angle must be a finite number"),
    ],
)
def test_impossible_rotation_is_refused(
    blocks: cad.CadModel, origin: cad.Vector, axis: cad.Vector, angle: float, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        cad.rotate_parts(blocks, blocks.parts, origin=origin, axis=axis, angle=angle)


def test_wrong_move_is_refused(blocks: cad.CadModel) -> None:
    with pytest.raises(ValueError, match="z must be a finite number"):
        cad.move_parts(blocks, blocks.parts, offset=(0, 0, math.inf))


def test_cut_makes_a_hole_with_the_shape_of_the_tool(assembly: cad.CadModel) -> None:
    # The left bolt is a box of 10 x 10 x 30 mm. Put it 4 mm in the frame. The right one touches it.
    model = cad.move_parts(assembly, assembly.parts[1:2], offset=(0, 0, -4))
    frame, left, right, _other = model.parts
    cut = cad.cut_parts(model, [frame], tools=[right, left])
    assert [part.key for part in cut.parts] == [part.key for part in model.parts]
    drilled, *others = cut.parts
    assert cad.measure_volume(drilled) == approx(100 * 60 * 10 - 10 * 10 * 4)
    assert cad.find_invalid_parts(cut) == ()
    # The hole has four walls and a bottom, in the color of the frame. The bolt that only touches
    # the top does not cut it.
    assert len(drilled.faces) == 6 + 5
    assert _count_colors(drilled) == {frame.color: 5 + 5, YELLOW: 1}
    assert [_find_box(part) for part in others] == [_find_box(part) for part in model.parts[1:]]
    # The key of each side of the bolt also finds the wall that it made.
    found = [cut.find_faces(face.key) for face in left.faces]
    assert sorted(map(len, found)) == [1, 2, 2, 2, 2, 2]
    assert all(len(face.list_parts()) == 1 for face in cut.faces)
    top = frame.faces[5]
    assert _measure_found(cut, top.key) == approx(100 * 60 - 10 * 10)


def test_cut_also_gives_the_keys_of_edges_and_vertices(assembly: cad.CadModel) -> None:
    model = cad.move_parts(assembly, assembly.parts[1:2], offset=(0, 0, -4))
    frame, bolt = cad.cut_parts(model, model.parts[:1], tools=model.parts[1:2]).parts[:2]
    bottom = min(
        model.parts[1].faces,
        key=lambda face: sum(vertex.get_point()[2] for vertex in face.list_vertices()),
    )
    for edge in bottom.list_edges():
        assert edge.key is not None
        assert [found.list_parts() for found in frame.model.find_edges(edge.key)] == [
            (frame,),
            (bolt,),
        ]
    for vertex in bottom.list_vertices():
        assert vertex.key is not None
        found = frame.model.find_vertices(vertex.key)
        assert [item.list_parts() for item in found] == [(frame,), (bolt,)]


def test_tools_that_only_touch_change_nothing(assembly: cad.CadModel) -> None:
    cut = cad.cut_parts(assembly, assembly.parts[:1], tools=assembly.parts[1:])
    assert _describe(cut) == _describe(assembly)


def test_tool_marks_no_face_where_it_only_touches(pairs: cad.CadModel) -> None:
    # Three cubes of 10 mm make an L. The tool, a fourth cube, lies on its step and enters its side.
    model = pairs
    for number, offset in ((1, (5, 0, 0)), (2, (-100, 0, 10)), (3, (-100, 2, 10))):
        model = cad.move_parts(model, [model.parts[number]], offset=offset)

    def find_horizontal(part: cad.Part) -> cad.Face:
        (face,) = [
            face
            for face in part.faces
            if all(vertex.get_point()[2] == approx(10) for vertex in face.list_vertices())
        ]
        return face

    step, bottom = find_horizontal(model.parts[1]), find_horizontal(model.parts[3])
    angle = cad.fuse_parts(model, {"angle": model.parts[:3]})
    cut = cad.cut_parts(angle, angle.parts[:1], tools=angle.parts[1:])
    part, tool = cut.parts
    assert cad.measure_volume(part) == approx(3000 - 5 * 8 * 10)
    # The step stays whole. The bottom of the tool only makes the 5 x 8 mm face in the side.
    (whole,) = cut.find_faces(step.key)
    assert cad.measure_area(whole) == approx(10 * 10)
    found = {face.list_parts(): cad.measure_area(face) for face in cut.find_faces(bottom.key)}
    assert found == {(part,): approx(5 * 8), (tool,): approx(10 * 10)}


# The second tool lies on the frame: beside the hole, over its edge, or only over the hole.
@pytest.mark.parametrize("offset", [(-30, 5, 0), (-35, 0, 0), (-40, 0, 0)])
def test_tool_that_only_touches_does_not_mark_the_hole_of_another(
    assembly: cad.CadModel, offset: cad.Vector
) -> None:
    model = cad.move_parts(assembly, assembly.parts[1:2], offset=(0, 0, -4))
    model = cad.move_parts(model, model.parts[2:3], offset=offset)
    frame, _drill, idle, _other = cad.cut_parts(
        model, model.parts[:1], tools=model.parts[1:3]
    ).parts
    assert cad.measure_volume(frame) == approx(100 * 60 * 10 - 10 * 10 * 4)
    assert (len(frame.faces), len(frame.list_edges()), len(frame.list_vertices())) == (11, 24, 16)
    for vertex in model.parts[2].list_vertices():
        assert vertex.key is not None
        found = frame.model.find_vertices(vertex.key)
        assert [item.list_parts() for item in found] == [(idle,)]


def test_cut_gives_a_part_for_each_piece(assembly: cad.CadModel) -> None:
    # The part of 20 x 60 x 10 mm goes across the frame of 100 x 60 x 10 mm.
    model = cad.move_parts(assembly, assembly.parts[3:], offset=(-70, 0, 0))
    frame = model.parts[0]
    cut = cad.cut_parts(model, [frame], tools=model.parts[3:])
    pieces = cut.find_parts(frame.key)
    assert pieces == cut.parts[:2]
    assert frame.assembly is not None
    for piece in pieces:
        assert (piece.name, piece.color) == (frame.name, frame.color)
        assert piece.assembly in cut.find_assemblies(frame.assembly.key)
        assert cad.measure_volume(piece) == approx(40 * 60 * 10)
        assert _count_colors(piece) == {frame.color: 5, YELLOW: 1}


def test_cut_can_leave_a_cavity_or_nothing() -> None:
    model = cad.read_step(STEP_FILES / "nested.step")
    box, core = model.parts
    hollow = cad.cut_parts(model, [box], tools=[core]).parts[0]
    assert cad.measure_volume(hollow) == approx(1000 - 8)
    assert len(hollow.faces) == 6 + 6
    gone = cad.cut_parts(model, [core], tools=[box])
    assert [part.key for part in gone.parts] == [box.key]
    assert gone.find_parts(core.key) == ()


def test_each_part_is_cut_by_all_the_tools(blocks: cad.CadModel) -> None:
    base, arm, corner = blocks.parts
    # Each tool takes a half of the arm: the base on one side, the corner on the other.
    model = cad.move_parts(blocks, [corner], offset=(-5, -10, 0))
    cut = cad.cut_parts(model, model.parts[1:2], tools=[model.parts[0], model.parts[2]])
    assert [part.key for part in cut.parts] == [base.key, corner.key]
    cut = cad.cut_parts(model, [model.parts[0], model.parts[2]], tools=model.parts[1:2])
    assert [cad.measure_volume(part) for part in cut.parts] == approx([500, 1000, 500])
    assert cut.find_parts(arm.key) == (cut.parts[1],)


def test_wrong_cut_is_refused(assembly: cad.CadModel, tmp_path: Path) -> None:
    frame, bolt, *_others = assembly.parts
    with pytest.raises(ValueError, match="part 1 cannot be cut and be a tool"):
        cad.cut_parts(assembly, [frame, bolt], tools=[bolt])
    surfaces = _read_open_bolts(tmp_path)
    for cut, tool in ((0, 1), (1, 0)):
        with pytest.raises(ValueError, match="part 1 is not one solid"):
            cad.cut_parts(surfaces, [surfaces.parts[cut]], tools=[surfaces.parts[tool]])


def test_removed_parts_leave_the_others(assembly: cad.CadModel, tmp_path: Path) -> None:
    frame, left, right, other = assembly.parts
    rest = cad.remove_parts(assembly, [right, left])
    assert [part.key for part in rest.parts] == [frame.key, other.key]
    assert [(part.name, part.color, _find_box(part)) for part in rest.parts] == [
        (part.name, part.color, _find_box(part)) for part in (frame, other)
    ]
    assert rest.find_parts(left.key) == ()
    assert left.assembly is not None
    (bolts,) = rest.find_assemblies(left.assembly.key)
    assert list(bolts.parts) == []
    empty = cad.remove_parts(rest, rest.parts)
    assert (len(empty.parts), len(empty.faces), len(empty.list_edges())) == (0, 0, 0)
    saved = tmp_path / "saved.step"
    saved.write_text("the last result", encoding="utf-8")
    with pytest.raises(RuntimeError):
        cad.write_step(empty, saved)
    assert saved.read_text(encoding="utf-8") == "the last result"


@pytest.mark.parametrize("name", ["move", "rotate", "cut", "cut with", "remove"])
def test_part_of_another_model_is_refused(blocks: cad.CadModel, name: str) -> None:
    # The same number exists in both models.
    stranger = cad.read_step(STEP_FILES / "blocks.step").parts[0]
    others = blocks.parts[1:]
    operations: dict[str, Callable[[], cad.CadModel]] = {
        "move": lambda: cad.move_parts(blocks, [stranger], offset=(1, 0, 0)),
        "rotate": lambda: cad.rotate_parts(
            blocks, [stranger], origin=(0, 0, 0), axis=(0, 0, 1), angle=1
        ),
        "cut": lambda: cad.cut_parts(blocks, [stranger], tools=others),
        "cut with": lambda: cad.cut_parts(blocks, others, tools=[stranger]),
        "remove": lambda: cad.remove_parts(blocks, [stranger]),
    }
    with pytest.raises(ValueError, match="another model"):
        operations[name]()


def _read_open_bolts(tmp_path: Path) -> cad.CadModel:
    """Read the assembly without one of the faces of a bolt. Both bolts are then surfaces."""
    content = (STEP_FILES / "assembly.step").read_text(encoding="utf-8")
    shell = "(#419,#539,#639,#686,#733,#740)"
    assert content.count(shell) == 1
    path = tmp_path / "open.step"
    path.write_text(content.replace(shell, "(#419,#539,#639,#686,#733)"), encoding="utf-8")
    return cad.read_step(path)


def test_surface_stays_beside_solids_that_change(tmp_path: Path) -> None:
    model = _read_open_bolts(tmp_path)
    for changed in (cad.fuse_parts(model, {"all": model.parts}), cad.split_parts(model)):
        assert _describe(changed) == _describe(model)


@pytest.mark.parametrize("name", ["flat_face.step", "triangles.step"])
def test_unusual_face_does_not_stop_an_operation(name: str) -> None:
    model = cad.read_step(STEP_FILES / name)
    for changed in (cad.fuse_parts(model, {"all": model.parts}), cad.split_parts(model)):
        assert _describe(changed) == _describe(model)


def test_edge_of_no_part_is_only_in_the_brep_file(tmp_path: Path) -> None:
    model = cad.read_step(STEP_FILES / "loose_edge.step")
    counts: list[int] = []
    moved = cad.move_parts(model, model.parts, offset=(0, 0, 1))
    for shown in (model, cad.split_parts(model), moved):
        cad.write_brep(shown, tmp_path / "edge.brep")
        counts.append((tmp_path / "edge.brep").read_text(encoding="utf-8").splitlines().count("Ed"))
    # A box has 12 edges.
    assert counts == [13, 12, 12]


def test_wrong_groups_are_refused(blocks: cad.CadModel, tmp_path: Path) -> None:
    base, arm, _corner = blocks.parts
    # The same number exists in both models.
    stranger = cad.read_step(STEP_FILES / "blocks.step").parts[0]
    for groups, message in (
        ({"a": [base, stranger]}, "'a' has a part of another model"),
        ({"a": [base, arm], "b": [arm]}, "part 1 is in the groups 'a' and 'b'"),
    ):
        with pytest.raises(ValueError, match=message):
            cad.fuse_parts(blocks, groups)
        with pytest.raises(ValueError, match=message):
            cad.write_step(blocks, tmp_path / "blocks.step", groups)
    assert not list(tmp_path.iterdir())


def test_face_outside_its_surface_is_invalid(tmp_path: Path) -> None:
    content = (STEP_FILES / "assembly.step").read_text(encoding="utf-8")
    face = "#419 = ADVANCED_FACE('',(#420),#434,.F.);"
    assert content.count(face) == 1
    path = tmp_path / "wrong.step"
    # Give the plane of another face to a face of the bolt.
    path.write_text(content.replace(face, face.replace("#434", "#446")), encoding="utf-8")
    # The two bolts are the same shape.
    model = cad.read_step(path)
    assert cad.find_invalid_parts(model) == tuple(model.parts[1:3])
    assert cad.find_invalid_parts(cad.read_step(STEP_FILES / "assembly.step")) == ()


@pytest.mark.parametrize(
    ("point", "distance", "invalid", "invalid_after"),
    [
        ("#49", 0.1, [], []),
        ("#49", 1.0, [0], [0]),
        # This corner of the green cube is on the arm, which gets its tolerance.
        ("#747", 1.0, [2], [0, 1]),
    ],
)
def test_part_that_is_not_precise_is_invalid(
    tmp_path: Path, point: str, distance: float, invalid: list[int], invalid_after: list[int]
) -> None:
    content = (STEP_FILES / "blocks.step").read_text(encoding="utf-8")
    corner = f"{point} = CARTESIAN_POINT('',(0.,0.,0.));"
    assert content.count(corner) == 1
    path = tmp_path / "moved.step"
    # Move a corner of a cube away from its edges. The box of the cube has a diagonal of 17 mm.
    moved = corner.replace("(0.,0.,0.)", f"({distance},0.,0.)")
    path.write_text(content.replace(corner, moved), encoding="utf-8")
    model = cad.read_step(path)
    assert _number(cad.find_invalid_parts(model)) == invalid
    # The fusion accepts a tolerance that comes from the file.
    fused = cad.fuse_parts(model, {"all": model.parts})
    assert _find_sources(model, fused) == [(0, 1), (2,)]
    assert _number(cad.find_invalid_parts(fused)) == invalid_after


@pytest.mark.parametrize("name", ["assembly.step", "antenna.step", "nist_ctc_04_asme1_rd.stp"])
def test_step_file_keeps_the_parts(tmp_path: Path, name: str) -> None:
    model = cad.read_step(STEP_FILES / name)
    path = tmp_path / "written.step"
    cad.write_step(model, path)
    written = cad.read_step(path)
    assert _describe(written) == _describe(model)
    assert written.missing_shapes == {}
    assert written.undefined_references == 0
    # The parts are still at the same places: they touch as before.
    assert _describe(cad.split_parts(written)) == _describe(cad.split_parts(model))


def test_step_file_has_the_groups_as_assemblies(assembly: cad.CadModel, tmp_path: Path) -> None:
    path = tmp_path / "pièces.step"
    cad.write_step(assembly, str(path), {"vis é": assembly.parts[1:3]})
    parts = cad.read_step(path).parts
    assert [(part.name, part.path) for part in parts] == [
        ("frame", ("machine",)),
        ("pièce", ("machine",)),
        ("bolt", ("vis é",)),
        ("bolt", ("vis é",)),
    ]


def test_step_file_keeps_each_part_of_an_operation(blocks: cad.CadModel, tmp_path: Path) -> None:
    path = tmp_path / "blocks.step"
    fused = cad.fuse_parts(blocks, {"beam": blocks.parts[:2]})
    cad.write_step(fused, path)
    assert _describe(cad.read_step(path)) == _describe(fused)
    split = cad.split_parts(blocks)
    cad.write_step(split, path)
    parts = cad.read_step(path).parts
    assert [(part.name, part.color) for part in parts] == [
        (part.name, part.color) for part in split.parts
    ]
    # STEP cannot share a face between two parts.
    assert [len(part.faces) for part in parts] == [6] * 4
    assert len({face for part in parts for face in part.faces}) == 4 * 6


def test_step_file_keeps_parts_without_a_name(tmp_path: Path) -> None:
    content = (STEP_FILES / "blocks.step").read_text(encoding="utf-8")
    source = tmp_path / "nameless.step"
    for name in ("machine", "base"):
        content = content.replace(f"'{name}'", "''")
    source.write_text(content, encoding="utf-8")
    model = cad.read_step(source)
    assert model.parts[0].name is None
    assert model.assemblies[0].name is None
    path = tmp_path / "written.step"
    cad.write_step(model, path)
    assert _describe(cad.read_step(path)) == _describe(model)


def test_step_file_keeps_the_colors_of_a_shared_face(pairs: cad.CadModel, tmp_path: Path) -> None:
    split = cad.split_parts(pairs)
    overlap, arm = split.parts[1:3]
    (shared,) = set(overlap.faces) & set(arm.faces)
    assert shared.color == RED  # as the first part
    path = tmp_path / "split.step"
    cad.write_step(split, path)
    # In the file, each part has its own copy of the face, in its own color.
    written = cad.read_step(path).parts
    assert _count_colors(written[0]) == _count_colors(written[1]) == {RED: 6}
    assert _count_colors(written[2]) == {BLUE: 5, YELLOW: 1}
    # The second pair repeats the first one.
    assert list(map(_count_colors, written[3:])) == list(map(_count_colors, written[:3]))


def test_step_file_has_each_use_of_a_part(pairs: cad.CadModel, tmp_path: Path) -> None:
    content = (STEP_FILES / "pairs.step").read_text(encoding="utf-8")
    source, path = tmp_path / "nameless.step", tmp_path / "written.step"
    source.write_text(content.replace("'machine'", "''"), encoding="utf-8")
    model = cad.read_step(source)
    assert {part.path for part in model.parts} == {()}
    # The part 0 is in no assembly, and the part 2 is another use of it.
    cad.write_step(model, path, {"group": [model.parts[2]]})
    assert sorted((part.name, part.path) for part in cad.read_step(path).parts) == [
        ("arm", ()),
        ("arm", ()),
        ("base", ()),
        ("base", ("group",)),
    ]
    # A part that the assembly repeats is once in the file, also after an operation.
    products = len({part.name for part in pairs.parts})
    for kept in (pairs, cad.fuse_parts(pairs, {"arms": pairs.parts[1::2]})):
        cad.write_step(kept, path)
        assert path.read_text(encoding="utf-8").count("MANIFOLD_SOLID_BREP(") == products


def test_step_file_keeps_two_names_of_one_shape(tmp_path: Path) -> None:
    content = (STEP_FILES / "assembly.step").read_text(encoding="utf-8")
    for old in ("PRODUCT('bolt','bolt'", "PRODUCT('pair','pair'", "PRODUCT('machine','machine'"):
        content = content.replace(old, "PRODUCT('',''")
    source, path = tmp_path / "names.step", tmp_path / "written.step"
    source.write_text(content, encoding="utf-8")
    model = cad.read_step(source)
    assert [part.name for part in model.parts[1:3]] == ["left bolt", "right bolt"]
    cad.write_step(model, path)
    names = [part.name for part in cad.read_step(path).parts]
    assert sorted(map(str, names)) == ["frame", "left bolt", "pièce", "right bolt"]


def test_brep_file_keeps_the_shared_faces(blocks: cad.CadModel, tmp_path: Path) -> None:
    def count_faces(model: cad.CadModel) -> int:
        path = tmp_path / "blocks.brep"
        cad.write_brep(model, path)
        return path.read_text(encoding="utf-8").splitlines().count("Fa")

    # The overlap shares a face with each of the two parts beside it.
    assert count_faces(cad.split_parts(blocks)) == 4 * 6 - 2


def test_target_that_cannot_be_replaced_is_an_os_error(
    blocks: cad.CadModel, tmp_path: Path
) -> None:
    path = tmp_path / "blocks.step"
    path.mkdir()
    (path / "important").touch()
    with pytest.raises(OSError, match=r"blocks\.step"):
        cad.write_step(blocks, path)
    with pytest.raises(OSError, match="missing"):
        cad.write_brep(blocks, tmp_path / "missing" / "blocks.brep")
    assert [item.name for item in tmp_path.rglob("*")] == ["blocks.step", "important"]


def test_path_can_have_any_character(tmp_path: Path) -> None:
    # OCCT writes in a new folder beside the file, which only then gets its name.
    folder = tmp_path / "pièces 模型"
    folder.mkdir()
    path = folder / "vis é.step"
    model = cad.read_step(STEP_FILES / "screw.step")
    cad.write_step(model, path)
    assert path.is_file()
    assert len(cad.read_step(path).parts) == len(model.parts)
    cad.write_brep(model, path.with_suffix(".brep"))
    assert path.with_suffix(".brep").is_file()


def _run_child(script: str, *arguments: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  # Interpreter and script are fixed.
        [sys.executable, "-c", script, *map(str, arguments)],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_write_prints_nothing(tmp_path: Path) -> None:
    script = """
import sys
import composeui_cad as cad

model = cad.read_step(sys.argv[1])
cad.write_step(cad.fuse_parts(model, {"beam": model.parts[:2]}), sys.argv[2])
cad.write_brep(model, sys.argv[2])
"""
    result = _run_child(script, STEP_FILES / "blocks.step", tmp_path / "written")
    assert (result.returncode, result.stdout) == (0, ""), result.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="Limits the size of the files of a process")
@pytest.mark.parametrize("function", ["write_step", "write_brep"])
def test_incomplete_file_does_not_replace_the_old_one(tmp_path: Path, function: str) -> None:
    script = """
import resource, signal, sys
import composeui_cad as cad

model = cad.read_step(sys.argv[1])
signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
resource.setrlimit(resource.RLIMIT_FSIZE, (5000, 5000))
try:
    getattr(cad, sys.argv[3])(model, sys.argv[2])
except RuntimeError as error:
    assert "cannot write" in str(error), error
else:
    raise AssertionError("no error")
"""
    path = tmp_path / "old"
    path.write_text("old", encoding="utf-8")
    result = _run_child(script, STEP_FILES / "blocks.step", path, Path(function))
    assert result.returncode == 0, result.stderr
    assert path.read_text(encoding="utf-8") == "old"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.skipif(sys.platform == "win32", reason="Requires the permissions of POSIX")
def test_new_file_has_the_permissions_of_the_old_one(blocks: cad.CadModel, tmp_path: Path) -> None:
    path = tmp_path / "private.brep"
    private = 0o600
    path.touch(mode=private)
    cad.write_brep(blocks, path)
    assert path.stat().st_size > 0
    assert path.stat().st_mode & 0o777 == private


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="Requires a named pipe")
@pytest.mark.parametrize("call", ["write_step(model, pipe, [[]] * 3)", "write_brep(model, pipe)"])
def test_other_threads_run_during_a_write(tmp_path: Path, call: str) -> None:
    # The write waits for a reader of the pipe, which is the main thread. The public functions
    # write a new file, so give the pipe to the native ones.
    script = f"""
import os, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from composeui_cad import _core

model, pipe = _core.read_step(sys.argv[1]), sys.argv[2]
os.mkfifo(pipe)
with ThreadPoolExecutor(1) as executor:
    future = executor.submit(lambda: _core.{call})
    assert Path(pipe).read_bytes()
    future.result()
"""
    result = _run_child(script, STEP_FILES / "blocks.step", tmp_path / "pipe")
    assert result.returncode == 0, result.stderr


def test_operations_run_on_several_threads(tmp_path: Path) -> None:
    script = """
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import composeui_cad as cad

model = cad.read_step(sys.argv[1])
barrier = Barrier(4)

def run(number):
    barrier.wait()
    path = f"{sys.argv[2]}-{number}"
    cad.write_step(cad.fuse_parts(model, {"beam": model.parts[:2]}), path)
    parts = len(cad.split_parts(cad.read_step(path)).parts)
    return parts, cad.find_invalid_parts(model)

with ThreadPoolExecutor(4) as executor:
    for _ in range(5):
        assert list(executor.map(run, range(4))) == [(2, ())] * 4
"""
    result = _run_child(script, STEP_FILES / "blocks.step", tmp_path / "written")
    assert result.returncode == 0, result.stderr
