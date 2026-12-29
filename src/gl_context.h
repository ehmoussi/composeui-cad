#pragma once

// The only file that knows EGL

#include "gl_operation.h"

#include <OpenGl_GraphicDriver.hxx>

#include <Aspect_DisplayConnection.hxx>
#include <Aspect_Drawable.hxx>
#include <Aspect_RenderingContext.hxx>
#include <Standard_Handle.hxx>

#include <stdexcept>
#include <utility>

#include <EGL/egl.h>
#include <GL/gl.h>
#include <GL/glext.h>

// The OpenGL context of a thread, or none, with the surfaces that it draws in and reads from.
class GlContext
{
public:
  GlContext() = default;

  static GlContext get_current()
  {
    GlContext current;
    current._display = eglGetCurrentDisplay();
    current._context = eglGetCurrentContext();
    current._draw = eglGetCurrentSurface(EGL_DRAW);
    current._read = eglGetCurrentSurface(EGL_READ);
    return current;
  }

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

  void restore() const
  {
    if (_display == EGL_NO_DISPLAY)
    {
      EGLDisplay current_display = eglGetCurrentDisplay();
      if (current_display != EGL_NO_DISPLAY &&
          eglMakeCurrent(current_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) !=
              EGL_TRUE)
      {
        throw ContextRestoreError("Failed to restore the previous unbound OpenGL context");
      }
      return;
    }
    if ((!is_current() || eglGetCurrentSurface(EGL_DRAW) != _draw ||
         eglGetCurrentSurface(EGL_READ) != _read) &&
        !make_current())
    {
      throw ContextRestoreError("Failed to restore the previous OpenGL context and surfaces");
    }
  }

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
inline Aspect_Drawable find_window(const GlContext & /*context*/)
{
  return 0;
}

template <typename Function> Function load_gl_function(const char *name)
{
  // NOLINTNEXTLINE(cppcoreguidelines-pro-type-reinterpret-cast)  # EGL returns a generic pointer.
  const auto function = reinterpret_cast<Function>(eglGetProcAddress(name));
  if (function == nullptr)
  {
    throw std::runtime_error("Could not load OpenGL framebuffer functions");
  }
  return function;
}

// Draws in the context of the caller, which can have no surface: Qt 6.12 gives none on Wayland.
class BorrowedContextDriver : public OpenGl_GraphicDriver
{
public:
  BorrowedContextDriver() : OpenGl_GraphicDriver(Handle(Aspect_DisplayConnection)(), false)
  {
  }

  bool init(const GlContext &context)
  {
    if (!InitEglContext(context.get_display(), context.get_handle(), nullptr))
    {
      return false;
    }
    // With a configuration, OCCT creates an offscreen surface when there is none. Wayland has no
    // such surface. Without a configuration, OCCT uses a framebuffer of its own instead.
    myEglConfig = nullptr;
    return true;
  }
};

// Gives the caller its framebuffer again. Create it with the owning context current.
class FramebufferGuard
{
public:
  FramebufferGuard()
  {
    using GetInteger = void(APIENTRYP)(GLenum, GLint *);

    const auto get_integer = load_gl_function<GetInteger>("glGetIntegerv");
    get_integer(GL_DRAW_FRAMEBUFFER_BINDING, &_draw_framebuffer);
    get_integer(GL_READ_FRAMEBUFFER_BINDING, &_read_framebuffer);
  }
  ~FramebufferGuard()
  {
    _bind_framebuffer(GL_DRAW_FRAMEBUFFER, static_cast<GLuint>(_draw_framebuffer));
    _bind_framebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(_read_framebuffer));
  }

  void bind_default() const
  {
    _bind_framebuffer(GL_FRAMEBUFFER, 0);
  }

  FramebufferGuard(const FramebufferGuard &) = delete;
  FramebufferGuard &operator=(const FramebufferGuard &) = delete;
  FramebufferGuard(FramebufferGuard &&) = delete;
  FramebufferGuard &operator=(FramebufferGuard &&) = delete;

private:
  PFNGLBINDFRAMEBUFFERPROC _bind_framebuffer =
      load_gl_function<PFNGLBINDFRAMEBUFFERPROC>("glBindFramebuffer");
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
