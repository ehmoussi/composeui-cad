"""Measure the faces and the parts of a model."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

from composeui_cad import _core

if TYPE_CHECKING:
    from collections.abc import Iterable

    from composeui_cad._core import CadModel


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


def _check_part(model: CadModel, part: int) -> None:
    count = len(model.parts)
    if not 0 <= part < count:
        msg = f"The model has no part {part}: it has {count} parts"
        raise ValueError(msg)


def measure_area(model: CadModel, faces: Iterable[int]) -> float:
    """Return the area of these faces together, in square millimeters.

    ``faces`` gives the numbers of the faces, for example ``Part.faces``. A face that comes twice
    counts once. For several faces, one call is faster than one for each.

    Raise ``ValueError`` if the model does not have a face, and ``RuntimeError`` if OCCT cannot
    measure one. See ``measure_volume`` for the precision and the threads.
    """
    numbers = sorted(set(faces))
    for face in numbers:
        if model.part_of_face(face) is None:
            msg = f"The model has no face {face}"
            raise ValueError(msg)
    return _core.measure_area(model, numbers)


def measure_volume(model: CadModel, part: int) -> float | None:
    """Return the volume of a part, in cubic millimeters.

    Return ``None`` if the part is not a closed solid, such as a surface.

    OCCT integrates the surfaces, not the triangles of the display. The result is approximate for
    free-form surfaces, and it is wrong for a part whose shape is wrong: see
    ``find_invalid_parts``.

    Raise ``ValueError`` if the model does not have the part, and ``RuntimeError`` if OCCT cannot
    measure it. For example, a file can give a face as triangles, without its surface.

    The function releases the GIL, so a thread can call it. It waits for the other reads and
    operations, which can take several seconds.
    """
    _check_part(model, part)
    return _core.measure_volume(model, part)


def measure_distance(model: CadModel, first: int, second: int) -> PartDistance:
    """Return the smallest distance between two parts, and a point of each one there.

    The distance is 0 if the parts touch, overlap, or if one is inside the other. A bolt in its hole
    is not inside the part that has the hole. Several pairs of points can have the same distance:
    the function gives one of them. If a part is several separate surfaces, only the nearest one
    tells whether it is inside the other part.

    It can take about a second for complex parts. See ``measure_volume`` for the errors and the
    threads.
    """
    _check_part(model, first)
    _check_part(model, second)
    value, (start, end) = _core.measure_distance(model, first, second)
    return PartDistance(value, (_to_point(start), _to_point(end)))
