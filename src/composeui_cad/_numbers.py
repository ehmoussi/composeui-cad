"""Types that the native code shares: the numbers of the items, and the colored groups."""

from __future__ import annotations

from typing import NamedTuple, NewType

PartNumber = NewType("PartNumber", int)
FaceNumber = NewType("FaceNumber", int)
EdgeNumber = NewType("EdgeNumber", int)
VertexNumber = NewType("VertexNumber", int)


class ColoredFaces(NamedTuple):
    """The faces of a group, and their color: red, green, and blue, from 0 to 1."""

    faces: list[FaceNumber]
    color: tuple[float, float, float]


class ColoredMarks(NamedTuple):
    """The edges and the vertices of a group, and their color."""

    edges: list[EdgeNumber]
    vertices: list[VertexNumber]
    color: tuple[float, float, float]
