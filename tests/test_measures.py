"""Test the measurements of the faces and the parts of a model."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import composeui_cad as cad

STEP_FILES = Path(__file__).parent / "data" / "step"


@pytest.fixture
def blocks() -> cad.CadModel:
    """Give cubes of 10 mm. The second one overlaps the first one, and touches the third one."""
    return cad.read_step(STEP_FILES / "blocks.step")


@pytest.fixture
def assembly() -> cad.CadModel:
    """Give a frame of 100 x 60 x 10 mm, two bolts on it, and a part that is 10 mm away."""
    return cad.read_step(STEP_FILES / "assembly.step")


def test_area_is_the_one_of_the_faces(blocks: cad.CadModel) -> None:
    faces = blocks.parts[1].faces
    assert cad.measure_area(blocks, faces) == pytest.approx(600)
    assert cad.measure_area(blocks, [faces[0], faces[3], faces[0]]) == pytest.approx(200)
    assert cad.measure_area(blocks, []) == 0


def test_volume_follows_an_operation(blocks: cad.CadModel) -> None:
    fused = cad.fuse_parts(blocks, {"beam": [0, 1]})
    # The cubes overlap on 5 mm.
    assert [cad.measure_volume(fused, part) for part in range(2)] == pytest.approx([1500, 1000])
    split = cad.split_parts(blocks)
    assert [cad.measure_volume(split, part) for part in range(4)] == pytest.approx(
        [500, 500, 500, 1000]
    )


def test_curved_surface_is_exact_and_not_its_triangles() -> None:
    model = cad.read_step(STEP_FILES / "sphere.step")
    # The triangles are inside the sphere: they give a volume that is about 1 % smaller.
    assert cad.measure_volume(model, 0) == pytest.approx(4 / 3 * math.pi * 10**3, rel=1e-6)
    assert cad.measure_area(model, [0]) == pytest.approx(4 * math.pi * 10**2, rel=1e-6)


def test_open_surface_has_no_volume(tmp_path: Path) -> None:
    content = (STEP_FILES / "assembly.step").read_text(encoding="utf-8")
    shell = "(#419,#539,#639,#686,#733,#740)"
    assert content.count(shell) == 1
    path = tmp_path / "open.step"
    # Without one of its faces, a bolt is a surface.
    path.write_text(content.replace(shell, "(#419,#539,#639,#686,#733)"), encoding="utf-8")
    model = cad.read_step(path)
    volumes = [cad.measure_volume(model, part) for part in range(len(model.parts))]
    assert volumes.count(None) == 2  # noqa: PLR2004  # Both bolts are the same shape.
    assert [volume for volume in volumes if volume] == pytest.approx([60_000, 12_000])


def _edit_nested(tmp_path: Path, old: str, new: str, entities: str = "") -> cad.CadModel:
    """Read a cube of 10 mm around one of 2 mm, after a change in the file."""
    content = (STEP_FILES / "nested.step").read_text(encoding="utf-8")
    end = "ENDSEC;\nEND-ISO"
    assert (content.count(old), content.count(end)) == (1, 1)
    path = tmp_path / "edited.step"
    path.write_text(content.replace(old, new).replace(end, entities + end), encoding="utf-8")
    return cad.read_step(path)


def test_solid_beside_a_curve_is_still_a_solid(tmp_path: Path) -> None:
    curve = """#9001 = GEOMETRIC_CURVE_SET('',(#9002));
#9002 = POLYLINE('',(#9003,#9004));
#9003 = CARTESIAN_POINT('',(0.,0.,20.));
#9004 = CARTESIAN_POINT('',(0.,0.,30.));
"""
    model = _edit_nested(tmp_path, "(#11,#37)", "(#11,#37,#9001)", curve)
    assert cad.measure_volume(model, 0) == pytest.approx(1000)
    assert cad.measure_distance(model, 0, 1).value == 0


def test_open_surface_contains_nothing(tmp_path: Path) -> None:
    content = (STEP_FILES / "nested.step").read_text(encoding="utf-8")
    shell = content[content.index("CLOSED_SHELL('',(") :].partition(";")[0]
    # Without its last face, the large cube is open.
    opened = shell.rpartition(",")[0] + "))"
    model = _edit_nested(tmp_path, shell, opened)
    assert cad.measure_volume(model, 0) is None
    # The nearest face of the large cube is at x = 0.
    assert cad.measure_distance(model, 0, 1).value == pytest.approx(3)


def test_cavity_is_not_in_the_volume() -> None:
    blocks = cad.read_step(STEP_FILES / "nested.step")
    # The small cube is cut out of the large one, and stays in the hole that it leaves.
    split = cad.split_parts(blocks)
    volumes = [cad.measure_volume(split, part) for part in range(len(split.parts))]
    assert volumes == pytest.approx([1000 - 8, 8])


@pytest.mark.parametrize(
    ("first", "second", "distance"),
    [
        (0, 3, 10),
        # The assembly moves the two bolts, which are the same shape.
        (1, 2, 30),
        # The bolt touches the frame.
        (0, 1, 0),
    ],
)
def test_distance_uses_the_place_of_the_parts(
    assembly: cad.CadModel, first: int, second: int, distance: float
) -> None:
    for parts, sign in (((first, second), 1), ((second, first), -1)):
        result = cad.measure_distance(assembly, *parts)
        assert result.value == pytest.approx(distance)
        start, end = result.points
        assert math.dist(start, end) == pytest.approx(distance)
        # The first point is on the first part.
        assert end[0] - start[0] == pytest.approx(sign * distance)


def test_overlap_is_a_distance_of_zero(blocks: cad.CadModel) -> None:
    assert cad.measure_distance(blocks, 0, 1).value == 0
    assert cad.measure_distance(blocks, 0, 0).value == 0
    # These two have only an edge in common.
    assert cad.measure_distance(blocks, 1, 2).value == 0


def test_part_inside_another_is_at_a_distance_of_zero() -> None:
    # A cube of 2 mm is in the middle of one of 10 mm, 3 mm from its nearest face.
    model = cad.read_step(STEP_FILES / "nested.step")
    for parts in ((0, 1), (1, 0)):
        value, (start, end) = cad.measure_distance(model, *parts)
        assert value == 0
        assert start == end
        assert all(4 <= y_or_z <= 6 for y_or_z in start[1:])  # noqa: PLR2004  # The small cube


def test_part_in_a_hole_is_not_inside() -> None:
    # A ring around a pin of 4 mm, with a gap of 1 mm.
    model = cad.read_step(STEP_FILES / "ring.step")
    assert cad.measure_distance(model, 0, 1).value == pytest.approx(1)


def test_wrong_number_is_refused(blocks: cad.CadModel) -> None:
    for part in (-1, 3):
        with pytest.raises(ValueError, match=f"no part {part}: it has 3 parts"):
            cad.measure_volume(blocks, part)
        with pytest.raises(ValueError, match=f"no part {part}"):
            cad.measure_distance(blocks, 0, part)
        with pytest.raises(ValueError, match=f"no part {part}"):
            cad.measure_distance(blocks, part, 0)
    for face in (-1, 18):
        with pytest.raises(ValueError, match=f"no face {face}"):
            cad.measure_area(blocks, [0, face])


def test_face_without_a_surface_is_not_measured() -> None:
    model = cad.read_step(STEP_FILES / "triangles.step")
    with pytest.raises(RuntimeError, match="no surface"):
        cad.measure_area(model, model.parts[1].faces)
    with pytest.raises(RuntimeError, match="no surface"):
        cad.measure_volume(model, 1)
    for parts in ((0, 1), (1, 0)):
        with pytest.raises(RuntimeError, match="no surface"):
            cad.measure_distance(model, *parts)
    assert cad.measure_area(model, model.parts[0].faces) == pytest.approx(600)
