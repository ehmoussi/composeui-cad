"""Read and change the OpenGL context of this thread as the system knows it, without Qt."""

from __future__ import annotations

import ctypes
import inspect
import sys
from ctypes import c_void_p

if sys.platform == "win32":
    _gl = ctypes.WinDLL("opengl32")
    _gl.wglGetCurrentContext.restype = _gl.wglGetCurrentDC.restype = c_void_p
    _gl.wglMakeCurrent.argtypes = [c_void_p] * 2

    def get_native_context() -> tuple[int | None, ...]:
        """Return the context and its surface, or ``None`` for both."""
        return _gl.wglGetCurrentContext(), _gl.wglGetCurrentDC()

    def lose_native_context() -> None:
        """Leave the thread without a context. Qt does not know it."""
        assert _gl.wglMakeCurrent(None, None)

else:
    _egl = ctypes.CDLL("libEGL.so.1")
    _egl.eglGetCurrentContext.restype = _egl.eglGetCurrentDisplay.restype = c_void_p
    _egl.eglGetCurrentSurface.restype = c_void_p
    _egl.eglMakeCurrent.argtypes = [c_void_p] * 4
    _EGL_DRAW, _EGL_READ = 0x3059, 0x305A

    def get_native_context() -> tuple[int | None, ...]:
        """Return the context, its display, and its surfaces, or ``None`` for each one."""
        return (
            _egl.eglGetCurrentContext(),
            _egl.eglGetCurrentDisplay(),
            _egl.eglGetCurrentSurface(_EGL_DRAW),
            _egl.eglGetCurrentSurface(_EGL_READ),
        )

    def lose_native_context() -> None:
        """Leave the thread without a context. Qt does not know it."""
        assert _egl.eglMakeCurrent(_egl.eglGetCurrentDisplay(), None, None, None)


#: The start of a script for a child process, which cannot always import this module
NATIVE_CONTEXT = inspect.getsource(sys.modules[__name__]).partition("\n#: The start")[0]
