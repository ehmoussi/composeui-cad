"""Test the operations on the parts of a model."""

from __future__ import annotations

from pathlib import Path

import pytest

import composeui_cad as cad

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
        (part.name, part.path, part.faces, part.color, part.face_colors) for part in model.parts
    ]


def test_fuse_makes_one_part_of_those_that_touch(blocks: cad.CadModel) -> None:
    fused = cad.fuse_parts(blocks, {"beam": range(3)})
    beam, corner = fused.parts
    assert (beam.name, beam.path, beam.sources) == ("beam", (), (0, 1))
    # The overlap cuts each of the four long sides in three. The two ends stay whole.
    assert len(beam.faces) == 4 * 3 + 2
    # The arm gives its color to its end, and to its side of each long face.
    assert beam.color == RED
    assert list(beam.face_colors.values()) == [BLUE] * 5
    # A common edge is not enough.
    assert (corner.name, corner.path, corner.color) == ("corner", ("machine",), GREEN)
    assert corner.sources == (2,)
    assert sorted(beam.faces + corner.faces) == list(range(20))


def test_fuse_connects_parts_through_others(assembly: cad.CadModel) -> None:
    # The two bolts touch the frame, not each other. The part 3 touches nothing.
    fused = cad.fuse_parts(assembly, {"all": [2, 3, 1, 0]})
    assert [(part.name, part.sources) for part in fused.parts] == [
        ("all", (0, 1, 2)),
        ("pièce", (3,)),
    ]


def test_fuse_keeps_parts_of_different_groups_apart(assembly: cad.CadModel) -> None:
    fused = cad.fuse_parts(assembly, {"bolts": [1, 2], "alone": [3], "left": [0]})
    names = [part.name for part in fused.parts]
    assert names == ["frame", "bolt", "bolt", "pièce"]
    assert [part.sources for part in fused.parts] == [(0,), (1,), (2,), (3,)]


def test_each_set_of_parts_that_touch_gives_a_part(pairs: cad.CadModel) -> None:
    # A number can come twice in a group.
    fused = cad.fuse_parts(pairs, {"all": [3, 1, 0, 2, 1]})
    assert [(part.name, part.sources) for part in fused.parts] == [("all", (0, 1)), ("all", (2, 3))]
    for part in fused.parts:
        assert part.color == RED
        assert list(part.face_colors.values()) == [BLUE] * 4 + [YELLOW]
    fused = cad.fuse_parts(pairs, {"right": [2, 3], "left": [0, 1]})
    assert [part.name for part in fused.parts] == ["left", "right"]


def test_split_shares_the_faces_between_parts(assembly: cad.CadModel) -> None:
    split = cad.split_parts(assembly)
    frame, left, right, _other = split.parts
    # Each bolt cuts its bottom out of the top of the frame. Both have this face.
    assert len(frame.faces) == 6 + 2
    # The top is yellow.
    assert list(frame.face_colors.values()) == [YELLOW] * 3
    for number, bolt in ((1, left), (2, right)):
        (shared,) = set(frame.faces) & set(bolt.faces)
        assert split.part_of_face(shared) == 0
        assert {split.part_of_face(face) for face in bolt.faces} == {0, number}
    assert {face for part in split.parts for face in part.faces} == set(range(24))


def test_split_makes_a_part_of_an_overlap(blocks: cad.CadModel) -> None:
    split = cad.split_parts(blocks)
    assert [(part.name, part.color, part.sources) for part in split.parts] == [
        ("base", RED, (0,)),
        ("base", RED, (0, 1)),
        ("arm", BLUE, (1,)),
        ("corner", GREEN, (2,)),
    ]
    assert [len(part.faces) for part in split.parts] == [6] * 4


def test_surface_stays_beside_solids_that_change(tmp_path: Path) -> None:
    content = (STEP_FILES / "assembly.step").read_text(encoding="utf-8")
    shell = "(#419,#539,#639,#686,#733,#740)"
    assert content.count(shell) == 1
    path = tmp_path / "open.step"
    # Without one of its faces, a bolt is a surface. Both bolts are the same shape.
    path.write_text(content.replace(shell, "(#419,#539,#639,#686,#733)"), encoding="utf-8")
    model = cad.read_step(path)
    count = len(model.parts)
    for changed in (cad.fuse_parts(model, {"all": range(count)}), cad.split_parts(model)):
        assert _describe(changed) == _describe(model)


def test_face_without_a_surface_does_not_stop_an_operation() -> None:
    model = cad.read_step(STEP_FILES / "flat_face.step")
    for changed in (cad.fuse_parts(model, {"all": [0, 1]}), cad.split_parts(model)):
        assert _describe(changed) == _describe(model)


@pytest.mark.parametrize(
    ("groups", "message"),
    [
        ({"a": [3]}, "'a' has the part 3, but the model has 3 parts"),
        ({"a": [-1]}, "'a' has the part -1"),
        ({"a": [0, 1], "b": [1]}, "part 1 is in the groups 'a' and 'b'"),
    ],
)
def test_wrong_groups_are_refused(
    blocks: cad.CadModel, groups: dict[str, list[int]], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        cad.fuse_parts(blocks, groups)


def test_face_outside_its_surface_is_invalid(tmp_path: Path) -> None:
    content = (STEP_FILES / "assembly.step").read_text(encoding="utf-8")
    face = "#419 = ADVANCED_FACE('',(#420),#434,.F.);"
    assert content.count(face) == 1
    path = tmp_path / "wrong.step"
    # Give the plane of another face to a face of the bolt.
    path.write_text(content.replace(face, face.replace("#434", "#446")), encoding="utf-8")
    # The two bolts are the same shape.
    assert cad.find_invalid_parts(cad.read_step(path)) == [1, 2]
    assert cad.find_invalid_parts(cad.read_step(STEP_FILES / "assembly.step")) == []
