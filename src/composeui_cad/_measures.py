"""Measure the faces and the parts of a model."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from composeui_cad import _core
from composeui_cad._core import Face

if TYPE_CHECKING:
    from collections.abc import Iterable

    from composeui_cad._core import Part


class PartDistance(NamedTuple):
    """The smallest distance between two parts, which ``measure_distance`` gives."""

    #: in millimeters. It is 0 if the parts touch, overlap, or if one is inside the other
    value: float
    #: a point of each part, at this distance: x, y, and z, in millimeters. The two are the same
    #: point of the inner part if one is inside the other
    points: tuple[tuple[float, float, float], tuple[float, float, float]]


def _to_point(coordinates: list[float]) -> tuple[float, float, float]:
    x, y, z = coordinates
    return x, y, z


def measure_area(faces: Face | Iterable[Face]) -> float:
    """Return the area of a face, or of several faces together, in square millimeters.

    ``faces`` is for example ``Part.faces``. A face that comes twice counts once. For several faces,
    one call is faster than one for each.

    Raise ``ValueError`` if the faces are not all in the same model, and ``RuntimeError`` if OCCT
    cannot measure one. See ``measure_volume`` for the precision and the threads.
    """
    different = {faces} if isinstance(faces, Face) else set(faces)
    if not different:
        return 0.0
    model = next(iter(different)).model
    if any(face.model is not model for face in different):
        msg = "The faces are in different models"
        raise ValueError(msg)
    return _core.measure_area(model, sorted(face.index for face in different))


def measure_volume(part: Part) -> float | None:
    """Return the volume of a part, in cubic millimeters.

    Return ``None`` if the part is not a closed solid, such as a surface.

    OCCT integrates the surfaces, not the triangles of the display. The result is approximate for
    free-form surfaces, and it is wrong for a part whose shape is wrong: see
    ``find_invalid_parts``.

    Raise ``RuntimeError`` if OCCT cannot measure it. For example, a file can give a face as
    triangles, without its surface.

    The function releases the GIL, so a thread can call it. It waits for the other reads and
    operations, which can take several seconds.
    """
    return _core.measure_volume(part.model, part.index)


def measure_distance(first: Part, second: Part) -> PartDistance:
    """Return the smallest distance between two parts, and a point of each one there.

    The distance is 0 if the parts touch, overlap, or if one is inside the other. A bolt in its hole
    is not inside the part that has the hole. Several pairs of points can have the same distance:
    the function gives one of them. If a part is several separate surfaces, only the nearest one
    tells whether it is inside the other part.

    Raise ``ValueError`` if the parts are in different models. See ``measure_volume`` for the other
    errors and the threads. The function can take about a second for complex parts.
    """
    if first.model is not second.model:
        msg = "The parts are in different models"
        raise ValueError(msg)
    value, (start, end) = _core.measure_distance(first.model, first.index, second.index)
    return PartDistance(value, (_to_point(start), _to_point(end)))
