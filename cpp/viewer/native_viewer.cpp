#include "viewer/native_viewer.h"

#include "model/model.h"
#include "model/occt_handle.h"
#include "viewer/gl_context.h"
#include "viewer/gl_operation.h"
#include "viewer/marked_shape.h"
#include "viewer/meshes.h"
#include "viewer/style.h"

#include <exception>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

#include <AIS_DisplayMode.hxx>
#include <AIS_InteractiveContext.hxx>
#include <Aspect_NeutralWindow.hxx>
#include <Aspect_TypeOfDeflection.hxx>
#include <Graphic3d_Camera.hxx>
#include <OpenGl_Context.hxx>
#include <OpenGl_FrameBuffer.hxx>
#include <Standard_Handle.hxx>
#include <V3d_AmbientLight.hxx>
#include <V3d_DirectionalLight.hxx>
#include <V3d_View.hxx>
#include <V3d_Viewer.hxx>
#include <gp_Dir.hxx>
#include <gp_Vec.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad
{
namespace
{

constexpr int SAMPLES = 4;

// Where the lamp shines, seen from the camera: to the right, down, and forward.
constexpr gp_Vec LAMP(0.4, -0.6, -1.0);

// Give a shape its colors and its marks. They show at its next computation.
void set_look(MarkedShape &shape, const Scene &scene, const Style &style)
{
  apply_style(shape, *scene.faces, scene.file_colors, style);
  shape.set_marks(make_marks(*scene.boundaries, style));
}

} // namespace

Viewer::Viewer(int width, int height)
{
  try
  {
    run_viewer_operation([&] { create(width, height); });
  }
  catch (...)
  {
    gl_finish_operation(std::current_exception(), [&] { release(); });
  }
}

Viewer::~Viewer()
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

void Viewer::close()
{
  _valid = false;
  if (!_driver.IsNull() && !has_owner_context())
  {
    throw std::runtime_error("Native viewer cleanup requires its owning OpenGL context");
  }
  run_viewer_operation(
      [&] { const ViewerResources resources(std::move(static_cast<ViewerResources &>(*this))); });
}

void Viewer::close_on_context_destruction()
{
  _valid = false;
  if (_driver.IsNull())
  {
    return;
  }
  // Only called during Qt's aboutToBeDestroyed signal: the native context and
  // its surface, if any, still exist even if their Python wrappers are invalid.
  run_viewer_operation([&] {
    if (!has_owner_context() && !_owner.make_current())
    {
      throw std::runtime_error("Could not acquire the owning OpenGL context for destruction");
    }
    close();
  });
}

void Viewer::display(const CadModel &model, std::optional<std::vector<FaceGroup>> groups,
                     std::optional<std::vector<MarkGroup>> marks)
{
  run_operation(
      [&] {
        Style style = _style;
        if (groups)
        {
          style.groups = std::move(*groups);
        }
        if (marks)
        {
          style.marks = std::move(*marks);
        }
        Scene scene;
        scene.faces = model.shared_faces();
        scene.boundaries = model.shared_boundaries();
        scene.file_colors = find_file_colors(model);
        scene.has_loose_parts = has_loose_parts(model.shape());
        Handle(MarkedShape) candidate = make_handle<MarkedShape>(model.shape());
        // `_core` created the triangles. OCCT would check them again, and try again to create
        // those that it could not.
        candidate->Attributes()->SetAutoTriangulation(false);
        // Nothing uses the deflection then. OCCT would compute the exact bounds of the model for
        // a relative one, before the first pick.
        candidate->Attributes()->SetTypeOfDeflection(Aspect_TOD_ABSOLUTE);
        set_look(*candidate, scene, style);
        add_shape(candidate);
        replace_shape(std::move(candidate), std::move(scene), std::move(style));
      },
      false);
}

void Viewer::clear()
{
  run_operation([&] {
    if (_shape)
    {
      _context->Remove(_shape, false);
      _shape.Nullify();
      _scene = {};
    }
  });
}

void Viewer::set_background(const Color &color)
{
  run_operation([&] { _view->SetBackgroundColor(to_occt_color(color)); });
}

void Viewer::set_style(Style style)
{
  run_operation([&] {
    if (style == _style)
    {
      return; // A new display creates all the triangles and edges again.
    }
    const bool changes_hidden_faces = hides_faces(_style) || hides_faces(style);
    _style = std::move(style);
    _scene.opaque_walls.reset();
    if (_shape)
    {
      set_look(*_shape, _scene, _style);
      _context->RecomputePrsOnly(_shape, false);
      if (changes_hidden_faces)
      {
        _scene.gravity_center.reset();
        _scene.walls.reset();
        _scene.box.reset();
        _context->RecomputeSelectionOnly(_shape);
      }
    }
  });
}

void Viewer::redraw()
{
  run_operation([&] {
    const Handle(OpenGl_Context) &gl_context = make_context_current();
    // OCCT leaves its own framebuffer bound.
    const FramebufferGuard framebuffer_guard;
    Handle(OpenGl_FrameBuffer) frame_buffer = make_handle<OpenGl_FrameBuffer>();
    if (!frame_buffer->InitWrapper(gl_context))
    {
      throw std::runtime_error("Failed to wrap the current frame buffer");
    }
    _view->View()->SetFBO(frame_buffer);
    _view->Redraw();
  });
}

void Viewer::resize(int width, int height)
{
  run_operation([&] {
    if (width <= 0 || height <= 0)
    {
      throw nanobind::value_error("Viewer dimension must be positive");
    }
    _window->SetSize(width, height);
    {
      // Without a surface, OCCT creates its framebuffer again and binds it.
      make_context_current();
      const FramebufferGuard framebuffer_guard;
      _view->MustBeResized();
    }
    set_view_angle();
  });
}

void Viewer::create(int width, int height)
{
  const GlContext context = GlContext::get_current();
  if (!context.exists())
  {
    throw std::runtime_error("A current OpenGL context is required");
  }
  _owner = context;
  if (width <= 0 || height <= 0)
  {
    throw nanobind::value_error("Viewer dimensions must be positive");
  }
  create_driver();
  _viewer = make_handle<V3d_Viewer>(_driver);
  create_view(width, height);
  add_lights();
  _context = make_handle<AIS_InteractiveContext>(_viewer);
  _context->SetAutoActivateSelection(false);
}

void Viewer::release()
{
  if (!_driver.IsNull() && !has_owner_context())
  {
    quarantine_if_unsafe();
  }
  else
  {
    close();
  }
}

void Viewer::create_driver()
{
  _driver = make_handle<BorrowedContextDriver>();
  // Qt shows the pixels as they are: OCCT must write the colors of the screen in them.
  _driver->ChangeOptions().sRGBDisable = true;
  if (!_driver->init(_owner))
  {
    throw std::runtime_error("Failed to initialize the OpenGL driver of OCCT");
  }
  _driver->SetBuffersNoSwap(true);
}

void Viewer::create_view(int width, int height)
{
  _view = _viewer->CreateView();
  _view->SetImmediateUpdate(false);
  _window = make_handle<Aspect_NeutralWindow>();
  _window->SetNativeHandle(find_window(_owner));
  _window->SetSize(width, height);
  _window->SetVirtual(true);
  {
    const FramebufferGuard framebuffer_guard;
    framebuffer_guard.bind_default();
    _view->SetWindow(_window, _owner.get_handle());
  }
  set_view_angle();
  _view->Camera()->SetProjectionType(Graphic3d_Camera::Projection_Perspective);
  _view->ChangeRenderingParams().NbMsaaSamples = SAMPLES;
}

void Viewer::add_lights()
{
  Handle(V3d_DirectionalLight) lamp = make_handle<V3d_DirectionalLight>();
  lamp->SetHeadlight(true);
  lamp->SetDirection(LAMP);
  _viewer->AddLight(lamp);
  _viewer->AddLight(make_handle<V3d_AmbientLight>());
  _viewer->SetLightOn();
}

void Viewer::add_shape(const Handle(MarkedShape) & shape)
{
  try
  {
    _context->SetDisplayMode(shape, AIS_Shaded, false);
    _context->Display(shape, false);
  }
  catch (...)
  {
    const auto preparation_error = std::current_exception();
    try
    {
      _context->Remove(shape, false);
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
}

void Viewer::replace_shape(Handle(MarkedShape) shape, Scene scene, Style style)
{
  try
  {
    if (_shape)
    {
      _context->Remove(_shape, false);
    }
    _shape = std::move(shape);
    _scene = std::move(scene);
    _style = std::move(style);
    fit_shown();
  }
  catch (...)
  {
    _valid = false;
    throw ViewerInvalidError("Model replacement failed: " +
                             exception_message(std::current_exception()));
  }
}

const Handle(OpenGl_Context) & Viewer::make_context_current()
{
  const Handle(OpenGl_Context) &gl_context = _driver->GetSharedContext();
  if (gl_context.IsNull() || !gl_context->MakeCurrent())
  {
    throw std::runtime_error("The OCCT OpenGL context is not current");
  }
  return gl_context;
}

void Viewer::ensure_valid() const
{
  if (!_valid)
  {
    throw ViewerInvalidError("The viewer is invalid; close it and create a new viewer");
  }
}

void Viewer::quarantine_if_unsafe()
{
  if (!_driver.IsNull() && !has_owner_context())
  {
    // OCCT destructors issue GL calls. A permanently lost borrowed context has no safe
    // cleanup path: quarantine native resources, not Python objects, until process exit.
    (void)new ViewerResources(std::move(static_cast<ViewerResources &>(*this)));
  }
}

} // namespace composeui_cad
