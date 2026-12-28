"""Native viewer that displays a CAD model in the current EGL context.

Importing this module loads EGL and OpenGL. Reading a file with ``composeui_cad`` does not.
"""

from __future__ import annotations

from typing import NamedTuple

from composeui_cad._viewer import EglContextRestoreError, Viewer, ViewerInvalidError

__all__ = ["Camera", "EglContextRestoreError", "Vector", "Viewer", "ViewerInvalidError"]

#: A point or a direction: x, y, and z
Vector = tuple[float, float, float]


class Camera(NamedTuple):
    """Where a viewer looks from, the point that it looks at, and which way is up on screen."""

    position: Vector
    focal_point: Vector
    view_up: Vector
