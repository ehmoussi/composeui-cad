#include "viewer/gl_context.h"

#include "viewer/gl_operation.h"

#include <stdexcept>

#include <Aspect_Drawable.hxx>

#ifndef _WIN32
#include <EGL/egl.h>
#include <GL/gl.h>
#include <GL/glext.h>
#endif

namespace
{

#ifdef _WIN32
template <typename Function> Function load_gl_function(const char *name)
{
  PROC function = wglGetProcAddress(name);
  if (function == nullptr)
  {
    // WGL does not give the functions of OpenGL 1.1, which the library itself exports.
    function = GetProcAddress(GetModuleHandleW(L"opengl32.dll"), name);
  }
  if (function == nullptr)
  {
    throw std::runtime_error("Could not load OpenGL framebuffer functions");
  }
  return reinterpret_cast<Function>(function);
}
#else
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
#endif

} // namespace

#ifdef _WIN32

GlContext GlContext::get_current()
{
  GlContext current;
  current._surface = wglGetCurrentDC();
  current._context = wglGetCurrentContext();
  return current;
}

void GlContext::restore() const
{
  if (!exists())
  {
    if (wglGetCurrentContext() != nullptr && wglMakeCurrent(nullptr, nullptr) != TRUE)
    {
      throw ContextRestoreError("Failed to restore the previous unbound OpenGL context");
    }
    return;
  }
  if ((!is_current() || wglGetCurrentDC() != _surface) && !make_current())
  {
    throw ContextRestoreError("Failed to restore the previous OpenGL context and surface");
  }
}

Aspect_Drawable find_window(const GlContext &context)
{
  HWND window = WindowFromDC(context.get_surface());
  if (window == nullptr)
  {
    throw std::runtime_error("The current OpenGL context has no window");
  }
  return window;
}

#else

GlContext GlContext::get_current()
{
  GlContext current;
  current._display = eglGetCurrentDisplay();
  current._context = eglGetCurrentContext();
  current._draw = eglGetCurrentSurface(EGL_DRAW);
  current._read = eglGetCurrentSurface(EGL_READ);
  return current;
}

void GlContext::restore() const
{
  if (_display == EGL_NO_DISPLAY)
  {
    EGLDisplay current_display = eglGetCurrentDisplay();
    if (current_display != EGL_NO_DISPLAY &&
        eglMakeCurrent(current_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) != EGL_TRUE)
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

Aspect_Drawable find_window(const GlContext & /*context*/)
{
  return 0;
}

bool BorrowedContextDriver::init(const GlContext &context)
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

#endif

FramebufferGuard::FramebufferGuard()
    : _bind_framebuffer(load_gl_function<PFNGLBINDFRAMEBUFFERPROC>("glBindFramebuffer"))
{
  using GetInteger = void(APIENTRYP)(GLenum, GLint *);

  const auto get_integer = load_gl_function<GetInteger>("glGetIntegerv");
  get_integer(GL_DRAW_FRAMEBUFFER_BINDING, &_draw_framebuffer);
  get_integer(GL_READ_FRAMEBUFFER_BINDING, &_read_framebuffer);
}

FramebufferGuard::~FramebufferGuard()
{
  _bind_framebuffer(GL_DRAW_FRAMEBUFFER, static_cast<GLuint>(_draw_framebuffer));
  _bind_framebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(_read_framebuffer));
}
