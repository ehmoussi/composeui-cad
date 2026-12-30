"""Native viewer that displays a CAD model in the current OpenGL context.

Importing this module loads OpenGL, and EGL on Linux. Reading a file with ``composeui_cad``
does not.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple, Union

try:
    from composeui_cad._viewer import (
        ContextRestoreError,
        Viewer,
        ViewerInvalidError,
        context_is_current,
    )
except ModuleNotFoundError as error:
    msg = "composeui-cad cannot show a model on this system: its 3D view needs Linux or Windows"
    raise ImportError(msg) from error

if TYPE_CHECKING:
    from collections.abc import Collection

    from composeui_cad._core import Edge, Face, Part, Vertex

__all__ = [
    "Camera",
    "ContextRestoreError",
    "FaceGroup",
    "Pick",
    "Vector",
    "Viewer",
    "ViewerInvalidError",
    # Only for the widget: `composeui_cad` does not give it.
    "context_is_current",
]

#: A point or a direction: x, y, and z
Vector = tuple[float, float, float]


class Camera(NamedTuple):
    """Where a viewer looks from, the point that it looks at, and which way is up on screen."""

    position: Vector
    focal_point: Vector
    view_up: Vector


class FaceGroup(NamedTuple):
    """Faces, edges, and vertices that the viewer draws in one color.

    The group keeps their model in memory. The widget ignores those of another model than the one it
    shows.
    """

    #: for example ``Part.faces``
    faces: Collection[Face]
    #: The color as ``#rrggbb``, and the one on a dark background
    color: str
    dark_color: str
    #: drawn three times as wide as the edges of the faces, also between two smooth faces
    edges: Collection[Edge] = ()
    #: drawn as points, whose size follows the width of the edges
    vertices: Collection[Vertex] = ()


@dataclass(frozen=True)
class Pick:
    """A place of a model that the user points at. It keeps the model in memory."""

    #: What is there
    item: Union[Face, Edge, Vertex]
    #: The point of the model there, in millimeters: ``read_step`` converts the file's lengths
    point: Vector
    #: The part that has it, or the first one if several parts share it. ``None`` if no part has it
    part: Part | None
