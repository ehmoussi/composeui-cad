#include <nanobind/nanobind.h>
#include <nanobind/stl/string.h>

#include "egl_operation.h"

#include <string>

#include <STEPControl_Reader.hxx>
#include <TopoDS_Shape.hxx>

#include <Aspect_DisplayConnection.hxx>
#include <OpenGl_GraphicDriver.hxx>
#include <V3d_Viewer.hxx>
#include <V3d_View.hxx>

#ifdef COMPOSEUI_CAD_USE_EGL
#include <EGL/egl.h>
#include <Aspect_NeutralWindow.hxx>
#include <OpenGl_Context.hxx>
#include <OpenGl_FrameBuffer.hxx>

#include <GL/gl.h>
#include <GL/glext.h>
#else
#include <Xw_Window.hxx>
#endif

#include <AIS_InteractiveContext.hxx>
#include <AIS_Shape.hxx>

#include <stdexcept>

namespace nb = nanobind;

#ifdef COMPOSEUI_CAD_USE_EGL
// OCCT may bind its own EGL surface even when Qt made the same context current.
class EglCurrentGuard
{
public:
  EglCurrentGuard()
      : _display(eglGetCurrentDisplay()), _context(eglGetCurrentContext()),
        _draw(eglGetCurrentSurface(EGL_DRAW)), _read(eglGetCurrentSurface(EGL_READ))
  {
  }

  void restore()
  {
    if (_display != EGL_NO_DISPLAY &&
        (eglGetCurrentDisplay() != _display || eglGetCurrentContext() != _context ||
         eglGetCurrentSurface(EGL_DRAW) != _draw || eglGetCurrentSurface(EGL_READ) != _read) &&
        !eglMakeCurrent(_display, _draw, _read, _context))
    {
      throw EglContextRestoreError("Failed to restore the previous EGL context and surfaces");
    }
  }

  EglCurrentGuard(const EglCurrentGuard &) = delete;
  EglCurrentGuard &operator=(const EglCurrentGuard &) = delete;

private:
  EGLDisplay _display;
  EGLContext _context;
  EGLSurface _draw;
  EGLSurface _read;
};

class DefaultFramebufferGuard
{
public:
  DefaultFramebufferGuard()
  {
    using GetInteger = void(APIENTRYP)(GLenum, GLint *);

    const auto get_integer =
        reinterpret_cast<GetInteger>(eglGetProcAddress("glGetIntegerv"));
    _bind_framebuffer = reinterpret_cast<PFNGLBINDFRAMEBUFFERPROC>(
        eglGetProcAddress("glBindFramebuffer"));

    if (get_integer == nullptr || _bind_framebuffer == nullptr)
    {
      throw std::runtime_error("Could not load OpenGL framebuffer functions");
    }

    get_integer(GL_DRAW_FRAMEBUFFER_BINDING, &_draw_framebuffer);
    get_integer(GL_READ_FRAMEBUFFER_BINDING, &_read_framebuffer);
    _bind_framebuffer(GL_FRAMEBUFFER, 0);
  }
  ~DefaultFramebufferGuard()
  {
    _bind_framebuffer(GL_DRAW_FRAMEBUFFER, static_cast<GLuint>(_draw_framebuffer));
    _bind_framebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(_read_framebuffer));
  }

  DefaultFramebufferGuard(const DefaultFramebufferGuard &) = delete;
  DefaultFramebufferGuard &operator=(const DefaultFramebufferGuard &) = delete;

private:
  PFNGLBINDFRAMEBUFFERPROC _bind_framebuffer = nullptr;
  GLint _draw_framebuffer = 0;
  GLint _read_framebuffer = 0;
};

class EglSurface
{
public:
  void create(EGLDisplay display, EGLContext context)
  {
    EGLint config_id = 0;
    if (!eglQueryContext(display, context, EGL_CONFIG_ID, &config_id))
    {
      throw std::runtime_error("Could not query the EGL context configuration");
    }

    const EGLint config_attributes[] = {EGL_CONFIG_ID, config_id, EGL_NONE};
    EGLConfig config = nullptr;
    EGLint count = 0;
    if (!eglChooseConfig(display, config_attributes, &config, 1, &count) || count != 1)
    {
      throw std::runtime_error("Could not find the EGL context configuration");
    }
    const EGLint surface_attributes[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
    _display = display;
    _surface = eglCreatePbufferSurface(display, config, surface_attributes);
    if (_surface == EGL_NO_SURFACE)
    {
      throw std::runtime_error("Could not create an EGL offscreen surface");
    }
    if (!eglMakeCurrent(display, _surface, _surface, context))
    {
      throw std::runtime_error("Could not make the EGL offscreen surface current");
    }
  }

  ~EglSurface()
  {
    if (_surface != EGL_NO_SURFACE)
    {
      eglDestroySurface(_display, _surface);
    }
  }

  EglSurface() = default;
  EglSurface(const EglSurface &) = delete;
  EglSurface &operator=(const EglSurface &) = delete;

private:
  EGLDisplay _display = EGL_NO_DISPLAY;
  EGLSurface _surface = EGL_NO_SURFACE;
};
#endif

template <typename Operation>
auto run_viewer_operation(Operation &&operation) -> decltype(operation())
{
#ifdef COMPOSEUI_CAD_USE_EGL
  EglCurrentGuard guard;
  return egl_run_operation(std::forward<Operation>(operation), [&guard]() { guard.restore(); });
#else
  return operation();
#endif
}

class Model
{
public:
  explicit Model(const TopoDS_Shape &shape) : _shape(shape) {}
  const TopoDS_Shape &shape() const
  {
    return _shape;
  }

private:
  TopoDS_Shape _shape;
};

class Viewer
{
public:
#ifdef COMPOSEUI_CAD_USE_EGL
  explicit Viewer(int width, int height)
  {
    run_viewer_operation([&]() {
      EGLDisplay display = eglGetCurrentDisplay();
      EGLContext context = eglGetCurrentContext();
      if (display == EGL_NO_DISPLAY || context == EGL_NO_CONTEXT)
      {
        throw std::runtime_error("A current EGL context is required");
      }

      if (width <= 0 || height <= 0)
      {
        throw nb::value_error("Viewer dimensions must be positive");
      }
      if (eglGetCurrentSurface(EGL_DRAW) == EGL_NO_SURFACE)
      {
        _surface.create(display, context);
      }
      // std::fprintf(stderr, "EGL: creating driver\n");
      _driver = new OpenGl_GraphicDriver(Handle(Aspect_DisplayConnection)(), false);
      // std::fprintf(stderr, "EGL: initializing driver context\n");
      if (!_driver->InitEglContext(display, context, nullptr))
      {
        throw std::runtime_error("Failed to initialize the OCCT EGL driver");
      }
      _driver->SetBuffersNoSwap(true);
      // std::fprintf(stderr, "EGL: creating viewer and view\n");
      _viewer = new V3d_Viewer(_driver);
      _view = _viewer->CreateView();
      _view->SetImmediateUpdate(false);
      _window = new Aspect_NeutralWindow();
      _window->SetSize(width, height);
      _window->SetVirtual(true);
      // std::fprintf(stderr, "EGL: setting window\n");
      {
        DefaultFramebufferGuard framebuffer_guard;
        _view->SetWindow(_window, context);
      }
      // Initialize lighting and context
      // std::fprintf(stderr, "EGL: setting lights and context\n");
      _viewer->SetDefaultLights();
      _viewer->SetLightOn();
      _context = new AIS_InteractiveContext(_viewer);
      // std::fprintf(stderr, "EGL: constructor complete\n");
    });
  }
#else
  explicit Viewer(unsigned long window_id)
  {
    // Initialize the viewer
    _display = new Aspect_DisplayConnection();
    _driver = new OpenGl_GraphicDriver(_display);
    _viewer = new V3d_Viewer(_driver);
    _view = _viewer->CreateView();
    _window = new Xw_Window(_display, window_id);
    _view->SetWindow(_window);

    // Initialize lighting and context
    _viewer->SetDefaultLights();
    _viewer->SetLightOn();
    _context = new AIS_InteractiveContext(_viewer);
  }
#endif

  void display(const Model &model)
  {
    run_viewer_operation([&]() {
      if (_shape)
      {
        _context->Remove(_shape, false);
      }
      _shape = new AIS_Shape(model.shape());
      _context->SetDisplayMode(_shape, AIS_Shaded, false);
      _context->Display(_shape, false);
      _view->FitAll();
    });
  }

  void start_rotation(int x, int y)
  {
    run_viewer_operation([&]() { _view->StartRotation(x, y); });
  }

  void rotate(int x, int y)
  {
    run_viewer_operation([&]() { _view->Rotation(x, y); });
  }

  void zoom(double factor)
  {
    run_viewer_operation([&]() {
      if (factor <= 0.0)
      {
        throw nb::value_error("Zoom factor must be positive");
      }
      _view->SetZoom(factor);
    });
  }

  void pan(int dx, int dy)
  {
    run_viewer_operation([&]() { _view->Pan(dx, dy); });
  }

  void fit_all()
  {
    run_viewer_operation([&]() { _view->FitAll(); });
  }

  bool select_at(int x, int y)
  {
    return run_viewer_operation([&]() {
      _context->MoveTo(x, y, _view, false);
      _context->SelectDetected();
      return _context->NbSelected() > 0;
    });
  }

  void redraw()
  {
    run_viewer_operation([&]() {
#ifdef COMPOSEUI_CAD_USE_EGL
      const Handle(OpenGl_Context) &gl_context = _driver->GetSharedContext();
      if (gl_context.IsNull() || !gl_context->MakeCurrent())
      {
        throw std::runtime_error("The OCCT OpenGL context is not current");
      }
      Handle(OpenGl_FrameBuffer) frame_buffer = new OpenGl_FrameBuffer();
      if (!frame_buffer->InitWrapper(gl_context))
      {
        throw std::runtime_error("Failed to wrap the current frame buffer");
      }
      _view->View()->SetFBO(frame_buffer);
#endif
      _view->Redraw();
    });
  }
#ifdef COMPOSEUI_CAD_USE_EGL
  void resize(int width, int height)
  {
    run_viewer_operation([&]() {
      if (width <= 0 || height <= 0)
      {
        throw nb::value_error("Viewer dimension must be positive");
      }
      _window->SetSize(width, height);
      _view->MustBeResized();
    });
  }
#else
  void resize()
  {
    _view->MustBeResized();
  }
#endif

private:
#ifdef COMPOSEUI_CAD_USE_EGL
  // OCCT borrows this surface; release it after the viewer and driver.
  EglSurface _surface;
#endif
  Handle(Aspect_DisplayConnection) _display;
  Handle(OpenGl_GraphicDriver) _driver;
  Handle(V3d_Viewer) _viewer;
  Handle(V3d_View) _view;
#ifdef COMPOSEUI_CAD_USE_EGL
  Handle(Aspect_NeutralWindow) _window;
#else
  Handle(Xw_Window) _window;
#endif
  Handle(AIS_InteractiveContext) _context;

  Handle(AIS_Shape) _shape;
};

Model check_step_path(const std::string &path)
{
  STEPControl_Reader reader;
  if (reader.ReadFile(path.c_str()) != IFSelect_RetDone)
  {
    const std::string message = "Failed to read the step file: " + path;
    throw nb::value_error(message.c_str());
  }
  if (reader.TransferRoots() == 0)
  {
    const std::string message = "Failed to transfer shapes from the STEP file: " + path;
    throw nb::value_error(message.c_str());
  }
  const TopoDS_Shape shape = reader.OneShape();
  if (shape.IsNull())
  {
    const std::string message = "The STEP file produced an empty shape: " + path;
    throw nb::value_error(message.c_str());
  }
  return Model(shape);
}

NB_MODULE(_core, m)
{
  m.doc() = "composeui-cad module";
  nb::exception<EglContextRestoreError>(m, "EglContextRestoreError", PyExc_RuntimeError);

#ifdef COMPOSEUI_CAD_USE_EGL
  m.attr("render_backend") = "egl";
#else
  m.attr("render_backend") = "x11";
#endif

  nb::class_<Model>(m, "Model");

  nb::class_<Viewer>(m, "Viewer")
#ifdef COMPOSEUI_CAD_USE_EGL
      .def(nb::init<int, int>())
#else
      .def(nb::init<unsigned long>())
#endif
      .def("display", &Viewer::display)
      .def("start_rotation", &Viewer::start_rotation)
      .def("rotate", &Viewer::rotate)
      .def("zoom", &Viewer::zoom)
      .def("pan", &Viewer::pan)
      .def("fit_all", &Viewer::fit_all)
      .def("select_at", &Viewer::select_at)
      .def("redraw", &Viewer::redraw)
      .def("resize", &Viewer::resize);

  m.def("check_step_path", &check_step_path, R"pbdoc(
      Read and check a STEP file.
  )pbdoc");
}
