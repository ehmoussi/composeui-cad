#include <nanobind/nanobind.h>
#include <nanobind/stl/map.h>
#include <nanobind/stl/string.h>

#include "egl_operation.h"
#include "segfault_guard.h"

#include <array>
#include <exception>
#include <map>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

#include <IFSelect_ReturnStatus.hxx>
#include <Interface_Check.hxx>
#include <Interface_EntityIterator.hxx>
#include <Interface_Graph.hxx>
#include <Interface_InterfaceModel.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_Handle.hxx>
#include <Standard_Transient.hxx>
#include <Standard_Type.hxx>
#include <StepRepr_RepresentationItem.hxx>
#include <StepShape_ConnectedFaceSet.hxx>
#include <StepShape_EdgeCurve.hxx>
#include <StepShape_EdgeLoop.hxx>
#include <StepShape_Face.hxx>
#include <StepShape_FaceBasedSurfaceModel.hxx>
#include <StepShape_FaceBound.hxx>
#include <StepShape_OrientedEdge.hxx>
#include <StepShape_ShapeRepresentation.hxx>
#include <StepShape_ShellBasedSurfaceModel.hxx>
#include <StepShape_SolidModel.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS_Shape.hxx>
#include <TransferBRep.hxx>
#include <Transfer_TransientProcess.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>

#include <Aspect_DisplayConnection.hxx>
#include <Aspect_NeutralWindow.hxx>
#include <OpenGl_Context.hxx>
#include <OpenGl_FrameBuffer.hxx>
#include <OpenGl_GraphicDriver.hxx>
#include <V3d_View.hxx>
#include <V3d_Viewer.hxx>

#include <EGL/egl.h>
#include <EGL/eglplatform.h>
#include <GL/gl.h>
#include <GL/glext.h>

#include <AIS_DisplayMode.hxx>
#include <AIS_InteractiveContext.hxx>
#include <AIS_Shape.hxx>
#include <Prs3d_Drawer.hxx>
#include <StdPrs_ToolTriangulatedShape.hxx>

namespace nb = nanobind;

namespace
{

// Create an OCCT object. Use it instead of `new`, so that a handle always owns the object.
template <typename T, typename... Args> Handle(T) make_handle(Args &&...args)
{
  // NOLINTNEXTLINE(cppcoreguidelines-owning-memory)  # The handle releases the object.
  return Handle(T)(new T(std::forward<Args>(args)...));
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

// OCCT may bind its own EGL surface even when Qt made the same context current.
class EglCurrentGuard
{
public:
  EglCurrentGuard()
      : _display(eglGetCurrentDisplay()), _context(eglGetCurrentContext()),
        _draw(eglGetCurrentSurface(EGL_DRAW)), _read(eglGetCurrentSurface(EGL_READ))
  {
  }
  ~EglCurrentGuard() = default;

  void restore()
  {
    if (_display == EGL_NO_DISPLAY)
    {
      EGLDisplay current_display = eglGetCurrentDisplay();
      if (current_display != EGL_NO_DISPLAY &&
          eglMakeCurrent(current_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) !=
              EGL_TRUE)
      {
        throw EglContextRestoreError("Failed to restore the previous unbound EGL context");
      }
      return;
    }
    if ((eglGetCurrentDisplay() != _display || eglGetCurrentContext() != _context ||
         eglGetCurrentSurface(EGL_DRAW) != _draw || eglGetCurrentSurface(EGL_READ) != _read) &&
        eglMakeCurrent(_display, _draw, _read, _context) != EGL_TRUE)
    {
      throw EglContextRestoreError("Failed to restore the previous EGL context and surfaces");
    }
  }

  EglCurrentGuard(const EglCurrentGuard &) = delete;
  EglCurrentGuard &operator=(const EglCurrentGuard &) = delete;
  EglCurrentGuard(EglCurrentGuard &&) = delete;
  EglCurrentGuard &operator=(EglCurrentGuard &&) = delete;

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

    const auto get_integer = load_gl_function<GetInteger>("glGetIntegerv");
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
  DefaultFramebufferGuard(DefaultFramebufferGuard &&) = delete;
  DefaultFramebufferGuard &operator=(DefaultFramebufferGuard &&) = delete;

private:
  PFNGLBINDFRAMEBUFFERPROC _bind_framebuffer =
      load_gl_function<PFNGLBINDFRAMEBUFFERPROC>("glBindFramebuffer");
  GLint _draw_framebuffer = 0;
  GLint _read_framebuffer = 0;
};

class EglSurface
{
public:
  void create(EGLDisplay display, EGLContext context)
  {
    EGLint config_id = 0;
    if (eglQueryContext(display, context, EGL_CONFIG_ID, &config_id) != EGL_TRUE)
    {
      throw std::runtime_error("Could not query the EGL context configuration");
    }

    const std::array<EGLint, 3> config_attributes = {EGL_CONFIG_ID, config_id, EGL_NONE};
    EGLConfig config = nullptr;
    EGLint count = 0;
    if (eglChooseConfig(display, config_attributes.data(), &config, 1, &count) != EGL_TRUE ||
        count != 1)
    {
      throw std::runtime_error("Could not find the EGL context configuration");
    }
    const std::array<EGLint, 5> surface_attributes = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
    _display = display;
    _surface = eglCreatePbufferSurface(display, config, surface_attributes.data());
    if (_surface == EGL_NO_SURFACE)
    {
      throw std::runtime_error("Could not create an EGL offscreen surface");
    }
    if (eglMakeCurrent(display, _surface, _surface, context) != EGL_TRUE)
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
  EglSurface(EglSurface &&other) noexcept : _display(other._display), _surface(other._surface)
  {
    other._surface = EGL_NO_SURFACE;
  }
  EglSurface(const EglSurface &) = delete;
  EglSurface &operator=(const EglSurface &) = delete;
  EglSurface &operator=(EglSurface &&) = delete;

private:
  EGLDisplay _display = EGL_NO_DISPLAY;
  EGLSurface _surface = EGL_NO_SURFACE;
};

template <typename Operation>
auto run_viewer_operation(Operation &&operation) -> decltype(operation())
{
  EglCurrentGuard guard;
  return egl_run_operation(std::forward<Operation>(operation), [&guard] { guard.restore(); });
}

// The number of missing shapes of each type. A type without a missing shape has no entry.
using MissingShapes = std::map<std::string, int>;

class Model
{
public:
  Model(TopoDS_Shape shape, MissingShapes missing_shapes, int undefined_references)
      : _shape(std::move(shape)), _missing_shapes(std::move(missing_shapes)),
        _undefined_references(undefined_references)
  {
  }
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return _shape;
  }
  [[nodiscard]] const MissingShapes &missing_shapes() const
  {
    return _missing_shapes;
  }
  [[nodiscard]] int undefined_references() const
  {
    return _undefined_references;
  }

private:
  TopoDS_Shape _shape;
  MissingShapes _missing_shapes;
  int _undefined_references;
};

class ViewerInvalidError : public std::runtime_error
{
public:
  using std::runtime_error::runtime_error;
};

struct ViewerResources
{
  // OCCT borrows this surface; release it after the viewer and driver.
  EglSurface _surface;
  Handle(OpenGl_GraphicDriver) _driver;
  Handle(V3d_Viewer) _viewer;
  Handle(V3d_View) _view;
  Handle(Aspect_NeutralWindow) _window;
  Handle(AIS_InteractiveContext) _context;
  Handle(AIS_Shape) _shape;
};

class Viewer : private ViewerResources
{
public:
  explicit Viewer(int width, int height)
  {
    try
    {
      run_viewer_operation([&] {
        EGLDisplay display = eglGetCurrentDisplay();
        EGLContext context = eglGetCurrentContext();
        if (display == EGL_NO_DISPLAY || context == EGL_NO_CONTEXT)
        {
          throw std::runtime_error("A current EGL context is required");
        }
        _owner_context = context;
        _owner_display = display;

        if (width <= 0 || height <= 0)
        {
          throw nb::value_error("Viewer dimensions must be positive");
        }
        if (eglGetCurrentSurface(EGL_DRAW) == EGL_NO_SURFACE)
        {
          _surface.create(display, context);
        }
        _owner_draw = eglGetCurrentSurface(EGL_DRAW);
        _owner_read = eglGetCurrentSurface(EGL_READ);
        _driver = make_handle<OpenGl_GraphicDriver>(Handle(Aspect_DisplayConnection)(), false);
        if (!_driver->InitEglContext(display, context, nullptr))
        {
          throw std::runtime_error("Failed to initialize the OCCT EGL driver");
        }
        _driver->SetBuffersNoSwap(true);
        _viewer = make_handle<V3d_Viewer>(_driver);
        _view = _viewer->CreateView();
        _view->SetImmediateUpdate(false);
        _window = make_handle<Aspect_NeutralWindow>();
        _window->SetSize(width, height);
        _window->SetVirtual(true);
        {
          const DefaultFramebufferGuard framebuffer_guard;
          _view->SetWindow(_window, context);
        }
        _viewer->SetDefaultLights();
        _viewer->SetLightOn();
        _context = make_handle<AIS_InteractiveContext>(_viewer);
      });
    }
    catch (...)
    {
      egl_finish_operation(std::current_exception(), [&] {
        if (!_driver.IsNull() && !has_owner_context())
        {
          quarantine_if_unsafe();
        }
        else
        {
          close();
        }
      });
    }
  }

  ~Viewer()
  {
    try
    {
      close();
    }
    catch (...)
    {
      quarantine_if_unsafe();
    }
  }

  Viewer(const Viewer &) = delete;
  Viewer &operator=(const Viewer &) = delete;
  Viewer(Viewer &&) = delete;
  Viewer &operator=(Viewer &&) = delete;

  [[nodiscard]] bool is_valid() const
  {
    return _valid;
  }

  [[nodiscard]] bool egl_owner_context_is_current() const
  {
    return _owner_context != EGL_NO_CONTEXT && _owner_display != EGL_NO_DISPLAY &&
           has_owner_context();
  }

  void invalidate()
  {
    _valid = false;
  }

  void close()
  {
    _valid = false;
    if (!_driver.IsNull() && !has_owner_context())
    {
      throw std::runtime_error("Native viewer cleanup requires its owning EGL context");
    }
    run_viewer_operation(
        [&] { const ViewerResources resources(std::move(static_cast<ViewerResources &>(*this))); });
  }

  void close_on_context_destruction()
  {
    _valid = false;
    if (_driver.IsNull())
    {
      return;
    }
    // Only called during Qt's aboutToBeDestroyed signal: the native context and
    // offscreen surface still exist even if their Python wrappers are invalid.
    run_viewer_operation([&] {
      if (!has_owner_context() &&
          eglMakeCurrent(_owner_display, _owner_draw, _owner_read, _owner_context) != EGL_TRUE)
      {
        throw std::runtime_error("Could not acquire the owning EGL context for destruction");
      }
      close();
    });
  }

  void display(const Model &model)
  {
    run_operation(
        [&] {
          Handle(AIS_Shape) candidate = make_handle<AIS_Shape>(model.shape());
          // `read_step` created the triangles. OCCT would check them again, and try again to create
          // those that it could not.
          candidate->Attributes()->SetAutoTriangulation(false);
          try
          {
            _context->SetDisplayMode(candidate, AIS_Shaded, false);
            _context->Display(candidate, false);
          }
          catch (...)
          {
            const auto preparation_error = std::current_exception();
            try
            {
              _context->Remove(candidate, false);
            }
            catch (...)
            {
              _valid = false;
              throw ViewerInvalidError(
                  "Model preparation failed: " + exception_message(preparation_error) +
                  "; candidate cleanup failed: " + exception_message(std::current_exception()));
            }
            std::rethrow_exception(preparation_error);
          }
          try
          {
            if (_shape)
            {
              _context->Remove(_shape, false);
            }
            _shape = std::move(candidate);
            _view->FitAll();
          }
          catch (...)
          {
            _valid = false;
            throw ViewerInvalidError("Model replacement failed: " +
                                     exception_message(std::current_exception()));
          }
        },
        false);
  }

  void start_rotation(int x, int y)
  {
    run_operation([&] { _view->StartRotation(x, y); });
  }

  void rotate(int x, int y)
  {
    run_operation([&] { _view->Rotation(x, y); });
  }

  void zoom(double factor)
  {
    run_operation([&] {
      if (factor <= 0.0)
      {
        throw nb::value_error("Zoom factor must be positive");
      }
      _view->SetZoom(factor);
    });
  }

  void pan(int dx, int dy)
  {
    run_operation([&] { _view->Pan(dx, dy); });
  }

  void fit_all()
  {
    run_operation([&] { _view->FitAll(); });
  }

  bool select_at(int x, int y)
  {
    return run_operation([&] {
      _context->MoveTo(x, y, _view, false);
      _context->SelectDetected();
      return _context->NbSelected() > 0;
    });
  }

  void redraw()
  {
    run_operation([&] {
      const Handle(OpenGl_Context) &gl_context = _driver->GetSharedContext();
      if (gl_context.IsNull() || !gl_context->MakeCurrent())
      {
        throw std::runtime_error("The OCCT OpenGL context is not current");
      }
      Handle(OpenGl_FrameBuffer) frame_buffer = make_handle<OpenGl_FrameBuffer>();
      if (!frame_buffer->InitWrapper(gl_context))
      {
        throw std::runtime_error("Failed to wrap the current frame buffer");
      }
      _view->View()->SetFBO(frame_buffer);
      _view->Redraw();
    });
  }

  void resize(int width, int height)
  {
    run_operation([&] {
      if (width <= 0 || height <= 0)
      {
        throw nb::value_error("Viewer dimension must be positive");
      }
      _window->SetSize(width, height);
      _view->MustBeResized();
    });
  }

private:
  void ensure_valid() const
  {
    if (!_valid)
    {
      throw ViewerInvalidError("The viewer is invalid; close it and create a new viewer");
    }
  }

  template <typename Operation>
  auto run_operation(Operation &&operation, bool invalidate_on_failure = true)
      -> decltype(operation())
  {
    ensure_valid();
    try
    {
      return run_viewer_operation(std::forward<Operation>(operation));
    }
    catch (const EglContextRestoreError &)
    {
      _valid = false;
      throw;
    }
    catch (const nb::builtin_exception &)
    {
      throw;
    }
    catch (...)
    {
      if (!invalidate_on_failure)
      {
        throw;
      }
      _valid = false;
      throw ViewerInvalidError("Viewer operation failed: " +
                               exception_message(std::current_exception()));
    }
  }

  bool _valid = true;
  [[nodiscard]] bool has_owner_context() const
  {
    return eglGetCurrentDisplay() == _owner_display && eglGetCurrentContext() == _owner_context;
  }

  void quarantine_if_unsafe()
  {
    if (!_driver.IsNull() && !has_owner_context())
    {
      // OCCT destructors issue GL calls. A permanently lost borrowed context has no safe
      // cleanup path: quarantine native resources, not Python objects, until process exit.
      (void)new ViewerResources(std::move(static_cast<ViewerResources &>(*this)));
    }
  }

  EGLDisplay _owner_display = EGL_NO_DISPLAY;
  EGLContext _owner_context = EGL_NO_CONTEXT;
  EGLSurface _owner_draw = EGL_NO_SURFACE;
  EGLSurface _owner_read = EGL_NO_SURFACE;
};

bool has_displayable_shape(const TopoDS_Shape &shape)
{
  // A tessellated face can have no edge and no vertex, so test each type.
  return !shape.IsNull() && (TopExp_Explorer(shape, TopAbs_FACE).More() ||
                             TopExp_Explorer(shape, TopAbs_EDGE).More() ||
                             TopExp_Explorer(shape, TopAbs_VERTEX).More());
}

// Tell whether the file defines the whole boundary. An edge that exists but has no curve is a
// missing edge, and is not checked here.
bool is_boundary_complete(const Handle(StepShape_FaceBound) & boundary)
{
  if (boundary.IsNull() || boundary->Bound().IsNull())
  {
    return false;
  }
  const Handle(StepShape_EdgeLoop) loop = Handle(StepShape_EdgeLoop)::DownCast(boundary->Bound());
  if (loop.IsNull())
  {
    return true; // A vertex loop or a polygon.
  }
  if (loop->EdgeList().IsNull() || loop->NbEdgeList() == 0)
  {
    return false;
  }
  for (int index = 1; index <= loop->NbEdgeList(); ++index)
  {
    const Handle(StepShape_OrientedEdge) edge = loop->EdgeListValue(index);
    if (edge.IsNull() || edge->EdgeElement().IsNull())
    {
      return false;
    }
  }
  return true;
}

// OCCT keeps a face without its boundary and gives it the limits of its surface.
int count_missing_boundaries(const Handle(StepShape_Face) & face)
{
  if (face->Bounds().IsNull() || face->NbBounds() == 0)
  {
    return 1;
  }
  int count = 0;
  for (int index = 1; index <= face->NbBounds(); ++index)
  {
    count += is_boundary_complete(face->BoundsValue(index)) ? 0 : 1;
  }
  return count;
}

// A shell can refer to a face that the file does not define.
int count_undefined_faces(const Handle(StepShape_ConnectedFaceSet) & shell)
{
  if (shell->CfsFaces().IsNull())
  {
    return 0;
  }
  int count = 0;
  for (int index = 1; index <= shell->NbCfsFaces(); ++index)
  {
    count += shell->CfsFacesValue(index).IsNull() ? 1 : 0;
  }
  return count;
}

bool has_result(const Handle(Transfer_TransientProcess) & process,
                const Handle(Standard_Transient) & entity)
{
  return !TransferBRep::ShapeResult(process, entity).IsNull();
}

// OCCT skips on purpose the entities that no part uses, such as construction planes. These have no
// binder. The faces and edges of a solid get one when their conversion fails.
bool has_failed(const Handle(Transfer_TransientProcess) & process,
                const Handle(Standard_Transient) & entity)
{
  return !process->Find(entity).IsNull() && !has_result(process, entity);
}

bool is_surface(const Handle(StepRepr_RepresentationItem) & item)
{
  return item->IsKind(STANDARD_TYPE(StepShape_ShellBasedSurfaceModel)) ||
         item->IsKind(STANDARD_TYPE(StepShape_FaceBasedSurfaceModel));
}

// OCCT's own messages do not say reliably what is lost: it reports a lost solid as a warning.
// Compare the STEP entities with their results instead.
class MissingShapeCounter
{
public:
  explicit MissingShapeCounter(const Handle(XSControl_WorkSession) & session)
      : _session(session), _process(session->TransferReader()->TransientProcess())
  {
  }

  MissingShapes count()
  {
    const Handle(Interface_InterfaceModel) entities = _session->Model();
    for (int index = 1; index <= entities->NbEntities(); ++index)
    {
      visit(entities->Value(index));
    }
    add("solid", static_cast<int>(_solids.size()));
    add("surface", static_cast<int>(_surfaces.size()));
    return std::move(_missing);
  }

private:
  // A type without a missing shape must have no entry.
  void add(const char *type, int count)
  {
    if (count > 0)
    {
      _missing[type] += count;
    }
  }

  void visit(const Handle(Standard_Transient) & entity)
  {
    if (const auto face = Handle(StepShape_Face)::DownCast(entity); !face.IsNull())
    {
      visit_face(face);
    }
    else if (entity->IsKind(STANDARD_TYPE(StepShape_EdgeCurve)))
    {
      add("edge", has_failed(_process, entity) ? 1 : 0);
    }
    else if (const auto shell = Handle(StepShape_ConnectedFaceSet)::DownCast(entity);
             !shell.IsNull())
    {
      // Without a result, the shell is unused or its whole solid or surface is missing.
      add("face", has_result(_process, shell) ? count_undefined_faces(shell) : 0);
    }
    else if (const auto representation = Handle(StepShape_ShapeRepresentation)::DownCast(entity);
             !representation.IsNull())
    {
      visit_representation(representation);
    }
  }

  void visit_face(const Handle(StepShape_Face) & face)
  {
    if (has_failed(_process, face))
    {
      add("face", 1);
    }
    else if (has_result(_process, face))
    {
      add("boundary", count_missing_boundaries(face));
    }
  }

  // A lost solid or surface can have no binder, so look for those of the representations in use.
  void visit_representation(const Handle(StepShape_ShapeRepresentation) & representation)
  {
    if (representation->Items().IsNull() ||
        _session->Graph().Sharings(representation).NbEntities() == 0)
    {
      return;
    }
    for (int index = 1; index <= representation->NbItems(); ++index)
    {
      const Handle(StepRepr_RepresentationItem) item = representation->ItemsValue(index);
      if (item.IsNull() || has_result(_process, item))
      {
        continue;
      }
      if (item->IsKind(STANDARD_TYPE(StepShape_SolidModel)))
      {
        _solids.insert(item.get());
      }
      else if (is_surface(item))
      {
        _surfaces.insert(item.get());
      }
    }
  }

  Handle(XSControl_WorkSession) _session;
  Handle(Transfer_TransientProcess) _process;
  MissingShapes _missing;
  // Two representations can share a solid or a surface.
  std::set<const Standard_Transient *> _solids;
  std::set<const Standard_Transient *> _surfaces;
};

// The reader reports each reference to an entity that the file does not define. The original form
// of its message is constant: the final form adds the identifiers.
int count_undefined_references(const STEPControl_Reader &reader)
{
  const Handle(Interface_Check) check = reader.WS()->Model()->GlobalCheck();
  int count = 0;
  for (int index = 1; index <= check->NbFails(); ++index)
  {
    count += std::string_view(check->CFail(index, false)) == "Unresolved Reference" ? 1 : 0;
  }
  return count;
}

// This function runs without the GIL, so that a thread can read a file while the others run. It
// must not use a Python object.
Model read_step(const std::string &path)
{
  // The first reader initializes global data of OCCT without a lock.
  static std::mutex mutex;
  const std::scoped_lock lock(mutex);
  STEPControl_Reader reader;
  if (reader.ReadFile(path.c_str()) != IFSelect_RetDone)
  {
    const std::string message = "Failed to read the step file: " + path;
    throw nb::value_error(message.c_str());
  }
  const SegfaultGuard guard;
  if (reader.TransferRoots() == 0)
  {
    const std::string message = "Failed to transfer shapes from the STEP file: " + path;
    throw nb::value_error(message.c_str());
  }
  const TopoDS_Shape shape = reader.OneShape();
  if (!has_displayable_shape(shape))
  {
    const std::string message = "The STEP file produced nothing to display: " + path;
    throw nb::value_error(message.c_str());
  }
  MissingShapes missing_shapes = MissingShapeCounter(reader.WS()).count();
  // The viewer reuses these triangles. It would otherwise create them on the thread of the window.
  StdPrs_ToolTriangulatedShape::Tessellate(shape, make_handle<Prs3d_Drawer>());
  return {shape, std::move(missing_shapes), count_undefined_references(reader)};
}

bool egl_context_is_current()
{
  return eglGetCurrentContext() != EGL_NO_CONTEXT;
}

} // namespace

// The macro and the class wrappers of nanobind generate code that these checks reject.
// NOLINTBEGIN(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
NB_MODULE(_core, m)
{
  m.doc() = "composeui-cad module";
  nb::exception<EglContextRestoreError>(m, "EglContextRestoreError", PyExc_RuntimeError);
  nb::exception<ViewerInvalidError>(m, "ViewerInvalidError", PyExc_RuntimeError);

  nb::class_<Model>(m, "Model")
      .def_prop_ro("missing_shapes", &Model::missing_shapes, R"pbdoc(
      The number of missing shapes, by type: ``"boundary"``, ``"edge"``, ``"face"``, ``"solid"``, or
      ``"surface"``. A type without a missing shape has no key. Other losses can go unreported.
  )pbdoc")
      .def_prop_ro("undefined_references", &Model::undefined_references, R"pbdoc(
      The number of references in the file to an entity that the file does not define.
  )pbdoc");

  nb::class_<Viewer>(m, "Viewer")
      .def(nb::init<int, int>())
      .def_prop_ro("is_valid", &Viewer::is_valid)
      .def("_egl_owner_context_is_current", &Viewer::egl_owner_context_is_current)
      .def("_close_on_context_destruction", &Viewer::close_on_context_destruction)
      .def("invalidate", &Viewer::invalidate)
      .def("close", &Viewer::close)
      .def("display", &Viewer::display)
      .def("start_rotation", &Viewer::start_rotation)
      .def("rotate", &Viewer::rotate)
      .def("zoom", &Viewer::zoom)
      .def("pan", &Viewer::pan)
      .def("fit_all", &Viewer::fit_all)
      .def("select_at", &Viewer::select_at)
      .def("redraw", &Viewer::redraw)
      .def("resize", &Viewer::resize);

  m.def("_egl_context_is_current", &egl_context_is_current);
  m.def("read_step", &read_step, nb::call_guard<nb::gil_scoped_release>(), R"pbdoc(
      Read a STEP file.
  )pbdoc");
}
// NOLINTEND(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
