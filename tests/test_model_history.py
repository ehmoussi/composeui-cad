"""Test the search for an item of a model in the models that operations made before or after it."""

from __future__ import annotations

import gc
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Union

import pytest

import composeui_cad as cad

if TYPE_CHECKING:
    from typing_extensions import TypeAlias

    Item: TypeAlias = Union[cad.Part, cad.Face, cad.Edge, cad.Vertex]

STEP_FILES = Path(__file__).parent / "data" / "step"
ASSEMBLY = STEP_FILES / "assembly.step"
OFFSET = (1, 2, 3)


@pytest.fixture
def assembly() -> cad.CadModel:
    """Return a frame with three bolts, of which two stand on its yellow top."""
    return cad.read_step(ASSEMBLY)


def _move(model: cad.CadModel) -> cad.CadModel:
    return cad.move_parts(model, model.parts, offset=OFFSET)


def _cut(model: cad.CadModel) -> cad.CadModel:
    low = cad.move_parts(model, model.parts[1:3], offset=(0, 0, -4))
    return cad.cut_parts(low, low.parts[:1], tools=low.parts[1:3])


def _fuse(model: cad.CadModel) -> cad.CadModel:
    return cad.fuse_parts(model, {"all": model.parts})


def _split_then_fuse(model: cad.CadModel) -> cad.CadModel:
    return _fuse(cad.split_parts(model))


def _remove(model: cad.CadModel) -> cad.CadModel:
    return cad.remove_parts(model, model.parts[:1])


OPERATIONS = (_move, cad.split_parts, _cut, _fuse, _split_then_fuse, _remove)


def _find(model: cad.CadModel, item: Item) -> tuple[Item, ...]:
    if isinstance(item, cad.Part):
        return model.find_parts(item)
    if isinstance(item, cad.Face):
        return model.find_faces(item)
    if isinstance(item, cad.Edge):
        return model.find_edges(item)
    return model.find_vertices(item)


def _find_by_key(model: cad.CadModel, item: Item) -> tuple[Item, ...]:
    key = item.key
    assert key is not None
    if isinstance(item, cad.Part):
        return model.find_parts(key)
    if isinstance(item, cad.Face):
        return model.find_faces(key)
    if isinstance(item, cad.Edge):
        return model.find_edges(key)
    return model.find_vertices(key)


def _list_places(
    item: cad.Face | cad.Edge | cad.Vertex, offset: tuple[float, float, float] = (0, 0, 0)
) -> list[tuple[float, ...]]:
    """Return the sorted points of the vertices of an item, after a move."""
    vertices = (item,) if isinstance(item, cad.Vertex) else item.list_vertices()
    return sorted(
        tuple(round(value + move, 3) for value, move in zip(vertex.get_point(), offset))
        for vertex in vertices
    )


def _list_items(model: cad.CadModel) -> list[Item]:
    return [*model.parts, *model.faces, *model.list_edges(), *model.list_vertices()]


def test_piece_finds_only_itself_after_another_operation(assembly: cad.CadModel) -> None:
    top = assembly.parts[0].faces[5]
    split = cad.split_parts(assembly)
    pieces = split.find_faces(top)
    assert len(pieces) == 3  # noqa: PLR2004  # Two bolts cut it in three.
    moved = _move(split)
    for piece in pieces:
        (face,) = moved.find_faces(piece)
        # Two pieces have the same area: only their place tells them apart.
        assert _list_places(face) == _list_places(piece, OFFSET)
        assert split.find_faces(face) == (piece,)
        assert top in assembly.find_faces(face)
        # The key cannot tell the three pieces from each other.
        assert set(moved.find_faces(piece.key)) == set(moved.find_faces(top))


def test_shared_face_finds_the_faces_of_both_parts(assembly: cad.CadModel) -> None:
    split = cad.split_parts(assembly)
    frame, bolt = split.parts[:2]
    (shared,) = set(frame.faces) & set(bolt.faces)
    # Its key only gives the first one.
    assert len(assembly.find_faces(shared.key)) == 1
    found = assembly.find_faces(shared)
    assert [face.list_parts() for face in found] == [(assembly.parts[0],), (assembly.parts[1],)]


def test_created_item_is_found_later_but_not_before() -> None:
    blocks = cad.read_step(STEP_FILES / "blocks.step")
    # The edges of the second cube then cross faces of the first one.
    crossing = cad.move_parts(blocks, blocks.parts[1:2], offset=(0, 5, 5))
    fused = cad.fuse_parts(crossing, {"both": crossing.parts[:2]})
    items: list[cad.Edge | cad.Vertex] = [*fused.list_edges(), *fused.list_vertices()]
    created = [item for item in items if item.key is None]
    assert {type(item) for item in created} == {cad.Edge, cad.Vertex}
    moved = _move(fused)
    for item in created:
        (found,) = _find(moved, item)
        assert found.key is None
        assert isinstance(found, (cad.Edge, cad.Vertex))
        assert _list_places(found) == _list_places(item, OFFSET)
        assert _find(fused, found) == (item,)
        assert _find(crossing, found) == ()


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("name", ["assembly.step", "blocks.step"])
def test_item_of_the_file_finds_the_same_as_its_key(
    name: str, operation: Callable[[cad.CadModel], cad.CadModel]
) -> None:
    # The keys use the same links, but not through the history of the models. Other tests check that
    # the keys are right.
    model = cad.read_step(STEP_FILES / name)
    changed = operation(model)
    sources: dict[Item, list[Item]] = {item: [] for item in _list_items(changed)}
    for item in _list_items(model):
        found = _find(changed, item)
        assert found == _find_by_key(changed, item)
        for other in found:
            sources[other].append(item)
    # The search back gives the same links.
    assert {item: list(_find(model, item)) for item in sources} == sources


def test_face_made_again_from_its_pieces_is_found_once(assembly: cad.CadModel) -> None:
    split = cad.split_parts(assembly)
    (shared,) = set(split.parts[0].faces) & set(split.parts[1].faces)
    last = split
    for height in (5, -5):
        last = cad.move_parts(last, last.parts[1:2], offset=(0, 0, height))
    # The frame and the bolt have a face each, which both come from the shared one.
    assert len(last.find_faces(shared)) == 2  # noqa: PLR2004  # One for each part
    last = cad.split_parts(last)
    frame, bolt = last.parts[:2]
    (again,) = set(frame.faces) & set(bolt.faces)
    assert last.find_faces(shared) == (again,)
    (_top, bottom) = assembly.find_faces(shared)
    assert last.find_faces(bottom) == (again,)
    assert last.find_faces(bottom.key) == (again,)
    assert split.find_faces(again) == (shared,)


def test_links_stay_when_the_models_between_are_gone(assembly: cad.CadModel) -> None:
    def change(*, keep: bool) -> tuple[cad.CadModel, list[cad.CadModel]]:
        models = [assembly]
        for operation in (cad.split_parts, _move, _fuse, _move):
            models.append(operation(models[-1]))
            if not keep:
                del models[:-1]
                gc.collect()
        return models[-1], models

    last, models = change(keep=True)
    other, _ = change(keep=False)
    assert len(models) == 5  # noqa: PLR2004  # One for each operation, and the first
    for item in _list_items(assembly):
        assert [found.index for found in _find(other, item)] == [
            found.index for found in _find(last, item)
        ]
    for item, same in zip(_list_items(last), _list_items(other)):
        assert _find(assembly, same) == _find(assembly, item)


def test_links_start_from_the_earliest_model_that_stays() -> None:
    split = cad.split_parts(cad.read_step(ASSEMBLY))
    gc.collect()  # The model of the file is gone.
    last = _move(_move(split))
    for item in _list_items(split):
        (found,) = _find(last, item)
        assert _find(split, found) == (item,)


def test_item_finds_itself_in_its_model(assembly: cad.CadModel) -> None:
    for model in (assembly, cad.split_parts(assembly)):
        for item in _list_items(model):
            assert _find(model, item) == (item,)


def test_removed_item_is_not_found(assembly: cad.CadModel) -> None:
    removed = _remove(assembly)
    frame = assembly.parts[0]
    items: list[Item] = [frame, *frame.faces, *frame.list_edges(), *frame.list_vertices()]
    for item in items:
        assert _find(removed, item) == ()


def test_assembly_is_found_in_related_models(assembly: cad.CadModel) -> None:
    bolts = assembly.assemblies[0].assemblies[0]
    fused = _fuse(assembly)
    (found,) = fused.find_assemblies(bolts)
    assert (found.model is fused, found.key) == (True, bolts.key)
    assert assembly.find_assemblies(found) == (bolts,)
    with pytest.raises(ValueError, match="key"):
        cad.read_step(ASSEMBLY).find_assemblies(bolts)


def test_item_of_an_unrelated_model_is_refused(assembly: cad.CadModel) -> None:
    moved, split = _move(assembly), cad.split_parts(assembly)
    again = cad.read_step(ASSEMBLY)
    for item in (moved.parts[0], moved.faces[0], moved.list_edges()[0], moved.list_vertices()[0]):
        # Two operations on one model do not make one result from the other.
        for other in (split, again):
            with pytest.raises(ValueError, match="key"):
                _find(other, item)
