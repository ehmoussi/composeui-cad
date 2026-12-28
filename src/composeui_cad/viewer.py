"""Native viewer that displays a CAD model in the current EGL context.

Importing this module loads EGL and OpenGL. Reading a file with ``composeui_cad`` does not.
"""

from __future__ import annotations

from composeui_cad._viewer import EglContextRestoreError, Viewer, ViewerInvalidError

__all__ = ["EglContextRestoreError", "Viewer", "ViewerInvalidError"]
