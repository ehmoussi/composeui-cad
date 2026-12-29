"""Choice and check of the OpenGL interface that Qt uses, without loading Qt, EGL, or OpenGL."""

from __future__ import annotations

import os
import sys


def select_egl() -> None:
    """Make Qt use EGL on X11, unless ``QT_XCB_GL_INTEGRATION`` already has a value.

    Qt's xcb platform uses GLX by default, but the viewer needs EGL. Qt reads this variable when it
    first needs OpenGL, not when the application starts.
    """
    # Qt treats an empty value as unset.
    if not os.environ.get("QT_XCB_GL_INTEGRATION"):
        os.environ["QT_XCB_GL_INTEGRATION"] = "xcb_egl"


def explain_missing_context(platform: str, problem: str) -> str:
    """Say what the widget needs from a Qt platform, such as ``xcb``, and what to check."""
    interface = "a WGL" if platform == "windows" or sys.platform == "win32" else "an EGL"
    message = f"QtCadWidget requires {interface} context, but Qt's {platform} platform {problem}"
    if platform == "windows":
        return (
            f"{message}. Qt can use a software OpenGL, which the viewer cannot use: remove the "
            "environment variable QT_OPENGL if it is set, and install the driver of the graphics "
            "card"
        )
    if platform != "xcb":
        return message
    integration = os.environ.get("QT_XCB_GL_INTEGRATION")
    if integration == "xcb_egl":
        return (
            f"{message}. Import composeui_cad.qtcadwidget before the first OpenGL, Qt Quick, or "
            "video widget. If it is already imported first, Qt could not start EGL on this display"
        )
    return f"{message}. QT_XCB_GL_INTEGRATION is {integration!r}: remove it or set it to 'xcb_egl'"
