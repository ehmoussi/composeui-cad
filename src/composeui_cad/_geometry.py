"""Describe the surfaces of the faces and the curves of the edges."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from typing_extensions import TypeAlias

# x, y, and z. It exists at run time, for the libraries that read the types of a dataclass.
_Vector: TypeAlias = tuple[float, float, float]


@dataclass(frozen=True)
class Plane:
    """The surface of a flat face."""

    #: a point of the plane, which can be outside the face
    origin: _Vector
    #: the unit vector that points out of the solid. For a face that ``split_parts`` shares between
    #: several parts, it points out of the first one. A face outside a solid gives its own side
    normal: _Vector


@dataclass(frozen=True)
class Cylinder:
    """The surface of a face that is on a cylinder, such as a round hole."""

    #: a point of the axis, which can be far from the face
    origin: _Vector
    #: the unit vector of the axis, in one of its two directions
    axis: _Vector
    radius: float


@dataclass(frozen=True)
class Cone:
    """The surface of a face that is on a cone, such as a countersink."""

    #: the point of the cone, which can be outside the face
    apex: _Vector
    #: the unit vector of the axis, from the apex to the wide side
    axis: _Vector
    #: the angle between the axis and the surface, in radians
    half_angle: float


@dataclass(frozen=True)
class Sphere:
    """The surface of a face that is on a sphere."""

    center: _Vector
    radius: float


@dataclass(frozen=True)
class Torus:
    """The surface of a face that is on a torus, such as a constant fillet along a circle."""

    center: _Vector
    #: the unit vector of the axis, in one of its two directions
    axis: _Vector
    #: from the center to the middle of the tube
    major_radius: float
    #: the radius of the tube
    minor_radius: float


@dataclass(frozen=True)
class OtherSurface:
    """The surface of a face that is none of the simple ones, such as a free-form surface."""

    #: ``"bspline"``, ``"bezier"``, ``"extrusion"``, ``"revolution"``, ``"offset"``, ``"other"``, or
    #: ``"triangles"`` if the file gives the face only as triangles
    kind: str


@dataclass(frozen=True)
class Line:
    """The curve of a straight edge."""

    #: a point of the line, which can be outside the edge
    origin: _Vector
    #: the unit vector of the line, in one of its two directions
    direction: _Vector


@dataclass(frozen=True)
class Circle:
    """The curve of an edge that is a circle or an arc."""

    center: _Vector
    #: the unit vector that is perpendicular to the circle, in one of its two directions
    axis: _Vector
    radius: float


@dataclass(frozen=True)
class Ellipse:
    """The curve of an edge that is an ellipse or a part of one."""

    center: _Vector
    #: the unit vector that is perpendicular to the ellipse, in one of its two directions
    axis: _Vector
    #: the unit vector along the major radius
    major_direction: _Vector
    major_radius: float
    minor_radius: float


@dataclass(frozen=True)
class OtherCurve:
    """The curve of an edge that is none of the simple ones, such as a free-form curve."""

    #: ``"bspline"``, ``"bezier"``, ``"hyperbola"``, ``"parabola"``, ``"offset"``, ``"other"``, or
    #: ``"segments"`` if the file gives the edge only as straight segments
    kind: str


#: What ``Face.get_surface`` gives
Surface: TypeAlias = Union[Plane, Cylinder, Cone, Sphere, Torus, OtherSurface]
#: What ``Edge.get_curve`` gives
Curve: TypeAlias = Union[Line, Circle, Ellipse, OtherCurve]
