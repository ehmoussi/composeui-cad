#pragma once

// This file and its .cpp are the only ones that know EGL, on Linux, and WGL, on Windows.

#include "viewer/gl_operation.h"

#ifdef _WIN32
// Before OCCT, which removes from windows.h the functions used here
#include <windows.h>
#endif

#include <OpenGl_GraphicDriver.hxx>

#include <Aspect_DisplayConnection.hxx>
#include <Aspect_Drawable.hxx>
#include <Aspect_RenderingContext.hxx>
#include <Standard_Handle.hxx>

#include <utility>

#ifdef _WIN32
#include <GL/gl.h>
// OCCT's copy: the Windows SDK has none.
#include <OpenGl_glext.h>
#else
#include <EGL/egl.h>
#include <GL/gl.h>
#include <GL/glext.h>
#endif

#ifdef _WIN32

// The OpenGL context of a thread, or none, with the surface that it draws in.
class GlContext
{
public:
  GlContext() = default;

  static GlContext get_current();

  [[nodiscard]] bool exists() const
  {
    return _surface != nullptr && _context != nullptr;
  }

  // The surface can be another one.
  [[nodiscard]] bool is_current() const
  {
    return wglGetCurrentContext() == _context;
  }

  [[nodiscard]] bool make_current() const
  {
    return wglMakeCurrent(_surface, _context) == TRUE;
  }

  void restore() const;

  [[nodiscard]] Aspect_RenderingContext get_handle() const
  {
    return _context;
  }

  [[nodiscard]] HDC get_surface() const
  {
    return _surface;
  }

private:
  HDC _surface = nullptr;
  HGLRC _context = nullptr;
};

// OCCT takes its surface from this window. Without one, it takes the screen, which has no OpenGL.
Aspect_Drawable find_window(const GlContext &context);

#else

// The OpenGL context of a thread, or none, with the surfaces that it draws in and reads from.
class GlContext
{
public:
  GlContext() = default;

  static GlContext get_current();

  [[nodiscard]] bool exists() const
  {
    return _display != EGL_NO_DISPLAY && _context != EGL_NO_CONTEXT;
  }

  // The surfaces can be other ones.
  [[nodiscard]] bool is_current() const
  {
    return eglGetCurrentDisplay() == _display && eglGetCurrentContext() == _context;
  }

  [[nodiscard]] bool make_current() const
  {
    return eglMakeCurrent(_display, _draw, _read, _context) == EGL_TRUE;
  }

  void restore() const;

  [[nodiscard]] EGLDisplay get_display() const
  {
    return _display;
  }

  [[nodiscard]] Aspect_RenderingContext get_handle() const
  {
    return _context;
  }

private:
  EGLDisplay _display = EGL_NO_DISPLAY;
  EGLContext _context = EGL_NO_CONTEXT;
  EGLSurface _draw = EGL_NO_SURFACE;
  EGLSurface _read = EGL_NO_SURFACE;
};

// OCCT needs no window: it draws in the current surface, or in a framebuffer of its own.
Aspect_Drawable find_window(const GlContext &context);

#endif

// Draws in the context of the caller, which can have no surface: Qt 6.12 gives none on Wayland.
class BorrowedContextDriver : public OpenGl_GraphicDriver
{
public:
  BorrowedContextDriver() : OpenGl_GraphicDriver(Handle(Aspect_DisplayConnection)(), false)
  {
  }

#ifdef _WIN32
  // OCCT receives the context with the window of the view.
  static bool init(const GlContext & /*context*/)
  {
    return true;
  }
#else
  bool init(const GlContext &context);
#endif
};

// Gives the caller its framebuffer again. Create it with the owning context current.
class FramebufferGuard
{
public:
  FramebufferGuard();
  ~FramebufferGuard();

  void bind_default() const
  {
    _bind_framebuffer(GL_FRAMEBUFFER, 0);
  }

  FramebufferGuard(const FramebufferGuard &) = delete;
  FramebufferGuard &operator=(const FramebufferGuard &) = delete;
  FramebufferGuard(FramebufferGuard &&) = delete;
  FramebufferGuard &operator=(FramebufferGuard &&) = delete;

private:
  PFNGLBINDFRAMEBUFFERPROC _bind_framebuffer;
  GLint _draw_framebuffer = 0;
  GLint _read_framebuffer = 0;
};

// OCCT binds the surface that was current when the viewer was created, even when Qt made the same
// context current: the caller gets its own back.
template <typename Operation>
auto run_viewer_operation(Operation &&operation) -> decltype(operation())
{
  const GlContext previous = GlContext::get_current();
  return gl_run_operation(std::forward<Operation>(operation), [&previous] { previous.restore(); });
}
