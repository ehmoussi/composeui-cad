"""Choice of the OpenGL interface that Qt uses, without loading Qt, EGL, or OpenGL."""

from __future__ import annotations

import os


def select_egl() -> None:
    """Make Qt use EGL on X11, unless ``QT_XCB_GL_INTEGRATION`` already has a value.

    Qt's xcb platform uses GLX by default, but the viewer needs EGL. Qt reads this variable when it
    first needs OpenGL, not when the application starts.
    """
    # Qt treats an empty value as unset.
    if not os.environ.get("QT_XCB_GL_INTEGRATION"):
        os.environ["QT_XCB_GL_INTEGRATION"] = "xcb_egl"
