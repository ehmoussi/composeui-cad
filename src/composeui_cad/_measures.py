"""Measure the parts, the faces, and the edges of a model."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, NamedTuple, TypeVar, Union

from composeui_cad import _core
from composeui_cad._core import Edge, Face, ItemType, Part, Vertex

if TYPE_CHECKING:
    from collections.abc import Iterable

    from typing_extensions import TypeAlias

    from composeui_cad._core import CadModel
    from composeui_cad._numbers import EdgeNumber, FaceNumber, PartNumber, VertexNumber

_Measurable: TypeAlias = Union[Part, Face, Edge, Vertex]
_Item = TypeVar("_Item", Face, Edge)


class Distance(NamedTuple):
    """The smallest distance between two shapes, which ``measure_distance`` gives."""

    #: in millimeters. It is 0 if the shapes touch, overlap, or if one is inside a part
    value: float
    #: a point of each shape, at this distance: x, y, and z, in millimeters. The two are the same
    #: point of the inner shape if it is inside the other
    points: tuple[tuple[float, float, float], tuple[float, float, float]]


def _to_point(coordinates: list[float]) -> tuple[float, float, float]:
    x, y, z = coordinates
    return x, y, z


def _select(items: Iterable[_Item], name: str) -> tuple[CadModel, set[_Item]] | None:
    """Give the model of these items and each one once, or nothing without items."""
    different = set(items)
    if not different:
        return None
    model = next(iter(different)).model
    if any(item.model is not model for item in different):
        msg = f"The {name} are in different models"
        raise ValueError(msg)
    return model, different


def measure_area(faces: Face | Iterable[Face]) -> float:
    """Return the area of a face, or of several faces together, in square millimeters.

    For several faces, one call is faster than one for each. See ``measure_volume`` for the
    precision and the threads.

    :param faces: one face, or for example ``Part.faces``. A face that comes twice counts once
    :raises ValueError: if the faces are not all in the same model
    :raises RuntimeError: if OCCT cannot measure a face
    """
    selection = _select([faces] if isinstance(faces, Face) else faces, "faces")
    if selection is None:
        return 0.0
    model, selected = selection
    return _core.measure_area(model, sorted(item.index for item in selected))


def measure_length(edges: Edge | Iterable[Edge]) -> float:
    """Return the length of an edge, or of several edges together, in millimeters.

    See ``measure_volume`` for the precision and the threads.

    :param edges: one edge, or for example ``Loop.list_edges()``. An edge that comes twice counts
        once
    :raises ValueError: if the edges are not all in the same model
    :raises RuntimeError: if OCCT cannot measure an edge
    """
    selection = _select([edges] if isinstance(edges, Edge) else edges, "edges")
    if selection is None:
        return 0.0
    model, selected = selection
    return _core.measure_length(model, sorted(item.index for item in selected))


def measure_volume(part: Part) -> float | None:
    """Return the volume of a part, in cubic millimeters.

    Return ``None`` if the part is not a closed solid, such as a surface.

    OCCT integrates the surfaces and the curves, not the triangles of the display. The result is
    approximate for free-form shapes, and it is wrong for a part whose shape is wrong: see
    ``find_invalid_parts``.

    The function releases the GIL, so a thread can call it. It waits for the other reads and
    operations, which can take several seconds.

    :param part: the part to measure
    :raises RuntimeError: if OCCT cannot measure it. For example, a file can give a face as
        triangles, without its surface
    """
    return _core.measure_volume(part.model, part.index)


def _describe(
    item: _Measurable,
) -> (
    tuple[Literal[ItemType.PART], PartNumber]
    | tuple[Literal[ItemType.FACE], FaceNumber]
    | tuple[Literal[ItemType.EDGE], EdgeNumber]
    | tuple[Literal[ItemType.VERTEX], VertexNumber]
):
    if isinstance(item, Part):
        return ItemType.PART, item.index
    if isinstance(item, Face):
        return ItemType.FACE, item.index
    if isinstance(item, Edge):
        return ItemType.EDGE, item.index
    return ItemType.VERTEX, item.index


def measure_distance(
    first: Part | Face | Edge | Vertex, second: Part | Face | Edge | Vertex
) -> Distance:
    """Return the smallest distance between two shapes, and a point of each one there.

    The distance is 0 if they touch, overlap, or if one is inside a part. A bolt in its hole is not
    inside the part that has the hole. If a part is several separate surfaces, only the nearest one
    tells whether it is inside the other part.

    It is the distance of the shapes themselves, not of the whole planes or lines that they are on.
    Several pairs of points can have the same distance: the function gives one of them.

    The function can take about a second for complex parts. See ``measure_volume`` for the precision
    and the threads.

    :param first: a part, a face, an edge, or a vertex
    :param second: another one, of the same model
    :raises ValueError: if they are in different models
    :raises RuntimeError: if OCCT cannot measure one of them
    """
    if first.model is not second.model:
        msg = "The shapes are in different models"
        raise ValueError(msg)
    value, (start, end) = _core.measure_distance(first.model, _describe(first), _describe(second))
    return Distance(value, (_to_point(start), _to_point(end)))
