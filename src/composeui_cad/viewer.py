"""Native viewer that displays a CAD model in the current OpenGL context.

Importing this module loads OpenGL, and EGL on Linux. Reading a file with ``composeui_cad``
does not.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

try:
    from composeui_cad._viewer import (
        ContextRestoreError,
        Viewer,
        ViewerInvalidError,
        _context_is_current,  # noqa: F401  # The widget imports it from here.
    )
except ModuleNotFoundError as error:
    msg = "composeui-cad cannot show a model on this system: its 3D view needs Linux or Windows"
    raise ImportError(msg) from error

if TYPE_CHECKING:
    from collections.abc import Sequence

__all__ = [
    "Camera",
    "ContextRestoreError",
    "FaceGroup",
    "FacePick",
    "Vector",
    "Viewer",
    "ViewerInvalidError",
]

#: A point or a direction: x, y, and z
Vector = tuple[float, float, float]


class Camera(NamedTuple):
    """Where a viewer looks from, the point that it looks at, and which way is up on screen."""

    position: Vector
    focal_point: Vector
    view_up: Vector


class FaceGroup(NamedTuple):
    """Faces of a model that the viewer draws in one color."""

    #: Their numbers, from 0, as in ``FacePick``. A number that the model does not have is ignored
    faces: Sequence[int]
    #: The color as ``#rrggbb``, and the one on a dark background
    color: str
    dark_color: str


class FacePick(NamedTuple):
    """A place of a model that the user points at."""

    #: The number of the face, from 0. The same file gives the same numbers with one version of
    #: ``composeui-cad``.
    face: int
    #: The point of the model there, in millimeters: ``read_step`` converts the file's lengths
    point: Vector
