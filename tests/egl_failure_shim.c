#define _GNU_SOURCE
#include <EGL/egl.h>
#include <dlfcn.h>

static int armed;
static int draw_queries;
static int watching_calls;
static int make_current_calls;
static int fail_unbind;
static int fail_bind;

void start_egl_call_watch(void)
{
  make_current_calls = 0;
  watching_calls = 1;
}

int finish_egl_call_watch(void)
{
  watching_calls = 0;
  return make_current_calls;
}

void inject_egl_restore_failure(void)
{
  armed = 1;
  draw_queries = 0;
}

void inject_egl_unbind_failure(void)
{
  fail_unbind = 1;
}

void inject_egl_bind_failure(void)
{
  fail_bind = 1;
}

EGLSurface eglGetCurrentSurface(EGLint which)
{
  static EGLSurface (*real_get_surface)(EGLint);
  if (!real_get_surface)
  {
    void *library = dlopen("libEGL.so.1", RTLD_NOW | RTLD_LOCAL);
    real_get_surface = dlsym(library, "eglGetCurrentSurface");
  }
  if (armed && which == EGL_DRAW && ++draw_queries == 2)
  {
    return (EGLSurface)1;
  }
  return real_get_surface(which);
}

EGLBoolean eglMakeCurrent(EGLDisplay display, EGLSurface draw, EGLSurface read, EGLContext context)
{
  if (watching_calls)
  {
    ++make_current_calls;
  }
  static EGLBoolean (*real_make_current)(EGLDisplay, EGLSurface, EGLSurface, EGLContext);
  if (!real_make_current)
  {
    void *library = dlopen("libEGL.so.1", RTLD_NOW | RTLD_LOCAL);
    real_make_current = dlsym(library, "eglMakeCurrent");
  }
  if (armed && draw_queries >= 2)
  {
    armed = 0;
    return EGL_FALSE;
  }
  if (fail_unbind && context == EGL_NO_CONTEXT)
  {
    fail_unbind = 0;
    return EGL_FALSE;
  }
  if (fail_bind && context != EGL_NO_CONTEXT)
  {
    fail_bind = 0;
    return EGL_FALSE;
  }
  return real_make_current(display, draw, read, context);
}
