#include <nanobind/nanobind.h>
#include <nanobind/stl/array.h>    // IWYU pragma: keep
#include <nanobind/stl/optional.h> // IWYU pragma: keep
#include <nanobind/stl/pair.h>     // IWYU pragma: keep
#include <nanobind/stl/tuple.h>    // IWYU pragma: keep
#include <nanobind/stl/vector.h>   // IWYU pragma: keep

#include "egl_operation.h"
#include "model.h"
#include "occt_handle.h"
#include "part_faces.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <exception>
#include <map>
#include <optional>
#include <stdexcept>
#include <tuple>
#include <utility>
#include <vector>

#include <Standard_Handle.hxx>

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

#include <AIS_ColoredDrawer.hxx>
#include <AIS_ColoredShape.hxx>
#include <AIS_DisplayMode.hxx>
#include <AIS_InteractiveContext.hxx>
#include <AIS_Shape.hxx>
#include <Aspect_TypeOfDeflection.hxx>
#include <Aspect_TypeOfLine.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GeomAbs_Shape.hxx>
#include <Graphic3d_Camera.hxx>
#include <Graphic3d_MaterialAspect.hxx>
#include <Graphic3d_NameOfMaterial.hxx>
#include <NCollection_IndexedMap.hxx>
#include <Poly_Triangle.hxx>
#include <Poly_Triangulation.hxx>
#include <Prs3d_Drawer.hxx>
#include <Prs3d_LineAspect.hxx>
#include <Quantity_Color.hxx>
#include <Quantity_NameOfColor.hxx>
#include <Quantity_TypeOfColor.hxx>
#include <StdSelect_BRepOwner.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Shape.hxx>
#include <V3d_AmbientLight.hxx>
#include <V3d_DirectionalLight.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>
#include <gp_XYZ.hxx>

namespace nb = nanobind;
using composeui_cad::CadModel;
using composeui_cad::FileColor;
using composeui_cad::find_color;
using composeui_cad::Part;

namespace
{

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

// Red, green, and blue, from 0 to 1, as the screen shows them.
using Color = std::array<double, 3>;

Quantity_Color to_occt_color(const Color &color)
{
  const auto [red, green, blue] = color;
  return {red, green, blue, Quantity_TOC_sRGB};
}

// The share of its color that a face keeps when it turns away from the light, as in the meshes of
// ComposeUI.
constexpr double AMBIENT_SHARE = 0.4;
constexpr int SAMPLES = 4;

// A point or a direction in the space of the model.
using Vector = std::tuple<double, double, double>;

// The position, the focal point, and the direction that is up on the screen.
using Camera = std::tuple<Vector, Vector, Vector>;

// The sine of the angle below which two directions are parallel.
constexpr double PARALLEL = 1e-6;
// The angle that the camera sees from top to bottom, in degrees, and the least free space between a
// fitted model and a side of the view: a tenth of the way from the center to that side. The meshes
// of ComposeUI use the same values.
constexpr double VIEW_ANGLE = 30.0;
constexpr double RADIAN = 57.29577951308232; // in degrees
constexpr double HALF_TURN = 180.0 / RADIAN;
constexpr double FIT_MARGIN = (1.0 / 0.9) - 1.0;

// Where the lamp shines, seen from the camera: to the right, down, and forward.
constexpr Vector LAMP = {0.4, -0.6, -1.0};

gp_Pnt to_point(const Vector &vector)
{
  return std::make_from_tuple<gp_Pnt>(vector);
}

gp_Vec to_vec(const Vector &vector)
{
  return std::make_from_tuple<gp_Vec>(vector);
}

// The faces of a model by their numbers, from 1
using FaceMap = NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>;

// The numbers of the faces of a group, from 0, and their color.
using FaceGroup = std::pair<std::vector<int>, Color>;

struct Style
{
  // Of the model, or of the faces in no group
  Color color = {0.23, 0.43, 0.65};
  bool has_edges = true;
  double edge_width = 1.0;
  Color edge_color = {0.25, 0.25, 0.25};
  // Without a group, the whole model has the color. A face of several groups has the last one's.
  std::vector<FaceGroup> groups;
  // Of the faces in no group: 0 hides them.
  double other_opacity = 1.0;
  // Without a group, whether the model has the colors of its file
  bool has_file_colors = true;
};

bool is_same(const Style &first, const Style &second)
{
  const auto tie = [](const Style &style) {
    return std::tie(style.color, style.has_edges, style.edge_width, style.edge_color, style.groups,
                    style.other_opacity, style.has_file_colors);
  };
  return tie(first) == tie(second);
}

bool hides_faces(const Style &style)
{
  return !style.groups.empty() && style.other_opacity <= 0.0;
}

// The faces that have a color in the file, by color
std::vector<FaceGroup> find_file_colors(const CadModel &model)
{
  std::map<FileColor, std::vector<int>> faces_of_color;
  int number = 0;
  for (const Part &part : model.parts())
  {
    for (const int face : part.faces)
    {
      // Parts can share a face: it has the color of the first one.
      const auto color = find_color(part, face);
      if (color && model.part_of_face(face) == number)
      {
        faces_of_color[*color].push_back(face);
      }
    }
    ++number;
  }
  std::vector<FaceGroup> groups;
  constexpr double maximum = 255.0;
  for (auto &[color, faces] : faces_of_color)
  {
    const auto [red, green, blue] = color;
    groups.emplace_back(std::move(faces), Color{red / maximum, green / maximum, blue / maximum});
  }
  return groups;
}

// The group whose color each face has, by the number of the face from 0. The faces in no group have
// the number of groups.
std::vector<std::size_t> find_groups(const FaceMap &faces, const Style &style)
{
  const std::size_t others = style.groups.size();
  std::vector<std::size_t> group_of_face(static_cast<std::size_t>(faces.Extent()), others);
  for (std::size_t group = 0; group < others; ++group)
  {
    for (const int face : style.groups.at(group).first)
    {
      // A group can name faces that this model does not have.
      if (face >= 0 && face < faces.Extent())
      {
        group_of_face.at(static_cast<std::size_t>(face)) = group;
      }
    }
  }
  return group_of_face;
}

// The triangles of a face, if OCCT could create them, and where the model places them.
struct Mesh
{
  Handle(Poly_Triangulation) triangles;
  TopLoc_Location location;
};

int count_nodes(const Mesh &mesh)
{
  return mesh.triangles ? mesh.triangles->NbNodes() : 0;
}

int count_triangles(const Mesh &mesh)
{
  return mesh.triangles ? mesh.triangles->NbTriangles() : 0;
}

gp_XYZ find_node(const Mesh &mesh, int number)
{
  return mesh.triangles->Node(number).Transformed(mesh.location).XYZ();
}

// The triangles of the faces that the style does not hide.
std::vector<Mesh> find_shown_meshes(const FaceMap &faces, const Style &style)
{
  const std::vector<std::size_t> group_of_face = find_groups(faces, style);
  std::vector<Mesh> meshes;
  for (int face = 0; face < faces.Extent(); ++face)
  {
    if (hides_faces(style) &&
        group_of_face.at(static_cast<std::size_t>(face)) == style.groups.size())
    {
      continue;
    }
    Mesh mesh;
    mesh.triangles = BRep_Tool::Triangulation(TopoDS::Face(faces(face + 1)), mesh.location);
    meshes.push_back(std::move(mesh));
  }
  return meshes;
}

// The center of gravity of the surface. The center of the box around the model can be far from its
// matter: a thin antenna is enough.
std::optional<gp_Pnt> find_gravity_center(const std::vector<Mesh> &meshes)
{
  gp_XYZ sum;
  double weight = 0.0;
  constexpr double CORNERS = 3.0;
  for (const Mesh &mesh : meshes)
  {
    for (int number = 1; number <= count_triangles(mesh); ++number)
    {
      int first = 0;
      int second = 0;
      int third = 0;
      mesh.triangles->Triangle(number).Get(first, second, third);
      const gp_XYZ corner = find_node(mesh, first);
      const gp_XYZ side = find_node(mesh, second) - corner;
      const gp_XYZ other_side = find_node(mesh, third) - corner;
      const double area = side.Crossed(other_side).Modulus(); // twice the area
      sum += (corner + (side + other_side) / CORNERS) * area;
      weight += area;
    }
  }
  if (weight <= 0.0)
  {
    return std::nullopt;
  }
  return gp_Pnt(sum / weight);
}

std::vector<gp_XYZ> find_corners(const Bnd_Box &box)
{
  std::vector<gp_XYZ> corners;
  if (box.IsVoid())
  {
    return corners;
  }
  const gp_Pnt low = box.CornerMin();
  const gp_Pnt high = box.CornerMax();
  for (const double corner_x : {low.X(), high.X()})
  {
    for (const double corner_y : {low.Y(), high.Y()})
    {
      for (const double corner_z : {low.Z(), high.Z()})
      {
        corners.emplace_back(corner_x, corner_y, corner_z);
      }
    }
  }
  return corners;
}

// Whether the shape has edges or points that belong to no face. No style hides them.
bool has_loose_parts(const TopoDS_Shape &shape)
{
  return TopExp_Explorer(shape, TopAbs_EDGE, TopAbs_FACE).More() ||
         TopExp_Explorer(shape, TopAbs_VERTEX, TopAbs_EDGE).More();
}

// Whether the view shows all the triangles.
bool is_whole(const std::vector<Mesh> &meshes, const Handle(Graphic3d_Camera) & camera)
{
  const gp_XYZ eye = camera->Eye().XYZ();
  const gp_XYZ forward = camera->Direction().XYZ();
  const gp_XYZ upward = camera->Up().XYZ();
  const gp_XYZ right = forward.Crossed(upward);
  const gp_XYZ view = camera->ViewDimensions(1.0) / 2.0; // at a distance of 1 from the eye
  for (const Mesh &mesh : meshes)
  {
    for (int number = 1; number <= count_nodes(mesh); ++number)
    {
      const gp_XYZ sight = find_node(mesh, number) - eye;
      const double depth = sight.Dot(forward); // negative behind the camera, so outside the view
      if (std::abs(sight.Dot(right)) > view.X() * depth ||
          std::abs(sight.Dot(upward)) > view.Y() * depth)
      {
        return false;
      }
    }
  }
  return true;
}

void set_color(const Handle(AIS_ColoredShape) & shape, const TopoDS_Compound &part,
               const Color &color)
{
  shape->SetCustomColor(part, to_occt_color(color));
  // The color also went to the edges.
  shape->CustomAspects(part)->SetFaceBoundaryAspect(shape->Attributes()->FaceBoundaryAspect());
}

void apply_file_colors(const Handle(AIS_ColoredShape) & shape, const FaceMap &faces,
                       const std::vector<FaceGroup> &file_colors)
{
  const BRep_Builder builder;
  for (const auto &[numbers, color] : file_colors)
  {
    TopoDS_Compound part;
    builder.MakeCompound(part);
    for (const int face : numbers)
    {
      builder.Add(part, faces(face + 1));
    }
    set_color(shape, part, color);
  }
}

// Give each group its color, and draw the other faces without edges.
void apply_groups(const Handle(AIS_ColoredShape) & shape, const FaceMap &faces, const Style &style)
{
  const std::size_t others = style.groups.size();
  const std::vector<std::size_t> group_of_face = find_groups(faces, style);
  const BRep_Builder builder;
  std::vector<TopoDS_Compound> parts(others + 1);
  for (TopoDS_Compound &part : parts)
  {
    builder.MakeCompound(part);
  }
  for (int face = 0; face < faces.Extent(); ++face)
  {
    builder.Add(parts.at(group_of_face.at(static_cast<std::size_t>(face))), faces(face + 1));
  }
  for (std::size_t group = 0; group < others; ++group)
  {
    set_color(shape, parts.at(group), style.groups.at(group).second);
  }
  const Handle(AIS_ColoredDrawer) drawer = shape->CustomAspects(parts.back());
  drawer->SetHidden(style.other_opacity <= 0.0);
  drawer->SetFaceBoundaryDraw(false);
  shape->SetCustomTransparency(parts.back(), 1.0 - style.other_opacity);
}

void apply_style(const Handle(AIS_ColoredShape) & shape, const FaceMap &faces,
                 const std::vector<FaceGroup> &file_colors, const Style &style)
{
  Graphic3d_MaterialAspect material(Graphic3d_NameOfMaterial_DEFAULT);
  material.SetAmbientColor(to_occt_color({AMBIENT_SHARE, AMBIENT_SHARE, AMBIENT_SHARE}));
  constexpr double lit_share = 1.0 - AMBIENT_SHARE;
  material.SetDiffuseColor(to_occt_color({lit_share, lit_share, lit_share}));
  material.SetSpecularColor(Quantity_Color(Quantity_NOC_BLACK));
  shape->SetMaterial(material);
  shape->SetColor(to_occt_color(style.color));
  const Handle(Prs3d_Drawer) &drawer = shape->Attributes();
  drawer->SetFaceBoundaryDraw(style.has_edges);
  // The line between two faces that continue each other, such as the two halves of a cylinder, is
  // not an edge that the user sees on the part.
  drawer->SetFaceBoundaryUpperContinuity(GeomAbs_C0);
  drawer->SetFaceBoundaryAspect(make_handle<Prs3d_LineAspect>(to_occt_color(style.edge_color),
                                                              Aspect_TOL_SOLID, style.edge_width));
  shape->ClearCustomAspects();
  if (!style.groups.empty())
  {
    apply_groups(shape, faces, style);
  }
  else if (style.has_file_colors)
  {
    apply_file_colors(shape, faces, file_colors);
  }
}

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
  Handle(AIS_ColoredShape) _shape;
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
        // Qt shows the pixels as they are: OCCT must write the colors of the screen in them.
        _driver->ChangeOptions().sRGBDisable = true;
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
        set_view_angle();
        _view->Camera()->SetProjectionType(Graphic3d_Camera::Projection_Perspective);
        _view->ChangeRenderingParams().NbMsaaSamples = SAMPLES;
        // The light turns with the camera, from above its left: each side of a box has its shade.
        Handle(V3d_DirectionalLight) lamp = make_handle<V3d_DirectionalLight>();
        lamp->SetHeadlight(true);
        lamp->SetDirection(to_vec(LAMP));
        _viewer->AddLight(lamp);
        _viewer->AddLight(make_handle<V3d_AmbientLight>());
        _viewer->SetLightOn();
        _context = make_handle<AIS_InteractiveContext>(_viewer);
        _context->SetAutoActivateSelection(false);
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

  void display(const CadModel &model)
  {
    run_operation(
        [&] {
          Handle(AIS_ColoredShape) candidate = make_handle<AIS_ColoredShape>(model.shape());
          FaceMap faces;
          TopExp::MapShapes(model.shape(), TopAbs_FACE, faces);
          // `_core` created the triangles. OCCT would check them again, and try again to create
          // those that it could not.
          candidate->Attributes()->SetAutoTriangulation(false);
          // Nothing uses the deflection then. OCCT would compute the exact bounds of the model for
          // a relative one, before the first pick.
          candidate->Attributes()->SetTypeOfDeflection(Aspect_TOD_ABSOLUTE);
          std::vector<FaceGroup> file_colors = find_file_colors(model);
          apply_style(candidate, faces, file_colors, _style);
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
            _faces = std::move(faces);
            _file_colors = std::move(file_colors);
            _has_loose_parts = has_loose_parts(model.shape());
            _is_pickable = false;
            _gravity_center.reset();
            fit_shown();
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

  void clear()
  {
    run_operation([&] {
      if (_shape)
      {
        _context->Remove(_shape, false);
        _shape.Nullify();
        _faces.Clear();
        _file_colors.clear();
        _gravity_center.reset();
      }
    });
  }

  void set_background(const Color &color)
  {
    run_operation([&] { _view->SetBackgroundColor(to_occt_color(color)); });
  }

  void set_style(const Color &color, bool has_edges, double edge_width, const Color &edge_color,
                 std::vector<FaceGroup> groups, double other_opacity, bool has_file_colors)
  {
    run_operation([&] {
      const Style style = {
          color,         has_edges,       edge_width, edge_color, std::move(groups),
          other_opacity, has_file_colors,
      };
      if (is_same(style, _style))
      {
        return; // A new display creates all the triangles and edges again.
      }
      const bool changes_hidden_faces = hides_faces(_style) || hides_faces(style);
      _style = style;
      if (_shape)
      {
        apply_style(_shape, _faces, _file_colors, _style);
        _context->RecomputePrsOnly(_shape, false);
        if (changes_hidden_faces)
        {
          _gravity_center.reset();
          _context->RecomputeSelectionOnly(_shape);
        }
      }
    });
  }

  // Rotate around the center of gravity while the view shows the whole model, else around the point
  // of the model under the pixel: neither leaves the screen. Beside the model, there is no such
  // point: rotate around the center of gravity, even outside the view.
  void start_rotation(int x, int y)
  {
    run_operation([&] { begin_rotation(x, y); });
  }

  void rotate(int x, int y)
  {
    run_operation([&] {
      if (!_rotation)
      {
        begin_rotation(x, y);
      }
      const auto &[start_x, start_y, width, height, pivot] = *_rotation;
      _view->Rotate(HALF_TURN * (x - start_x) / width, HALF_TURN * (start_y - y) / height, 0.0,
                    pivot.X(), pivot.Y(), pivot.Z(), false);
    });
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
    run_operation([&] { fit_shown(); });
  }

  // Show the whole model from a side: `direction` goes from the model to the camera.
  void fit(const Vector &direction, const Vector &view_up)
  {
    run_operation([&] {
      check_directions(to_vec(direction), to_vec(view_up));
      const Handle(Graphic3d_Camera) &camera = _view->Camera();
      const gp_Pnt center = camera->Center();
      look(center.Translated(to_vec(direction).Normalized() * camera->Distance()), center,
           to_vec(view_up));
      fit_shown();
    });
  }

  void set_camera(const Camera &camera)
  {
    const auto &[position, focal_point, view_up] = camera;
    const gp_Pnt eye = to_point(position);
    const gp_Pnt center = to_point(focal_point);
    const gp_Vec upward = to_vec(view_up);
    run_operation([&] {
      check_directions(gp_Vec(center, eye), upward);
      look(eye, center, upward);
      _view->AutoZFit();
    });
  }

  Camera camera()
  {
    return run_operation([&]() -> Camera {
      const Handle(Graphic3d_Camera) &camera = _view->Camera();
      const gp_Pnt eye = camera->Eye();
      const gp_Pnt &center = camera->Center();
      const gp_Dir &view_up = camera->Up();
      return {{eye.X(), eye.Y(), eye.Z()},
              {center.X(), center.Y(), center.Z()},
              {view_up.X(), view_up.Y(), view_up.Z()}};
    });
  }

  // The number of the face under a pixel, from 0, and the point of the model there.
  std::optional<std::pair<int, Vector>> pick(int x, int y)
  {
    return run_operation([&] { return find_pick(x, y); });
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
      set_view_angle();
    });
  }

private:
  struct Rotation
  {
    // The pixel where it starts
    int x;
    int y;
    // The size of the view then: another one must not change the turn already made.
    int width;
    int height;
    gp_Pnt pivot;
  };

  void begin_rotation(int x, int y)
  {
    const gp_Pnt pivot = find_pivot(x, y);
    int width = 0;
    int height = 0;
    _window->Size(width, height);
    _rotation = Rotation{x, y, width, height, pivot};
    _view->Rotate(0.0, 0.0, 0.0, pivot.X(), pivot.Y(), pivot.Z(), true);
  }

  // Show the whole model around the center of gravity of the faces shown. The model then turns in
  // place, but can leave more space on one side.
  void fit_shown()
  {
    const std::vector<Mesh> meshes = find_shown_meshes(_faces, _style);
    const auto center = find_center(meshes);
    if (!center)
    {
      _view->FitAll(FIT_MARGIN);
      return;
    }
    const Handle(Graphic3d_Camera) &camera = _view->Camera();
    const gp_XYZ forward = camera->Direction().XYZ();
    const gp_XYZ upward = camera->Up().XYZ();
    const gp_XYZ right = forward.Crossed(upward);
    const gp_XYZ view = camera->ViewDimensions(1.0) / 2.0; // at a distance of 1 from the eye
    double distance = 0.0;
    double front = 0.0;
    double widest = 0.0;
    const auto include = [&](const gp_XYZ &point) {
      const gp_XYZ reach = point - center->XYZ();
      const double nearer = -reach.Dot(forward);
      const double sight =
          std::max(std::abs(reach.Dot(right)) / view.X(), std::abs(reach.Dot(upward)) / view.Y());
      distance = std::max(distance, nearer + (sight * (1.0 + FIT_MARGIN)));
      front = std::max(front, nearer);
      widest = std::max(widest, sight);
    };
    for (const Mesh &mesh : meshes)
    {
      for (int number = 1; number <= count_nodes(mesh); ++number)
      {
        include(find_node(mesh, number));
      }
    }
    // OCCT draws the edges of a face that it could not divide into triangles.
    const bool draws_other_parts =
        _has_loose_parts || std::any_of(meshes.begin(), meshes.end(),
                                        [](const Mesh &mesh) { return mesh.triangles.IsNull(); });
    if (draws_other_parts)
    {
      for (const gp_XYZ &corner : find_corners(_view->View()->MinMaxValues()))
      {
        include(corner);
      }
    }
    // The end of a rod that points to the eye fits from very near, and would hide the model.
    distance = std::max(distance, front + (widest * std::min(view.X(), view.Y())));
    look(center->Translated(gp_Vec(forward) * -distance), *center, gp_Vec(upward));
    _view->AutoZFit();
  }

  std::optional<gp_Pnt> find_center(const std::vector<Mesh> &meshes)
  {
    if (!_gravity_center)
    {
      _gravity_center = find_gravity_center(meshes);
    }
    return _gravity_center;
  }

  gp_Pnt find_pivot(int x, int y)
  {
    const std::vector<Mesh> meshes = find_shown_meshes(_faces, _style);
    if (!is_whole(meshes, _view->Camera()))
    {
      if (const auto picked = find_pick(x, y))
      {
        return to_point(picked->second);
      }
    }
    return find_center(meshes).value_or(_view->Camera()->Center());
  }

  std::optional<std::pair<int, Vector>> find_pick(int x, int y)
  {
    if (!_shape)
    {
      return std::nullopt;
    }
    if (!_is_pickable)
    {
      // Only for a user who points at the model: it takes time and memory for a large one.
      _context->SelectionManager()->Load(_shape); // `Display` leaves it to a selection mode.
      _context->Activate(_shape, AIS_Shape::SelectionMode(TopAbs_FACE));
      _is_pickable = true;
    }
    // A zoom moves the camera, but only a paint brings the depths that the selection sees up to
    // date.
    _view->AutoZFit();
    const auto &selector = _context->MainSelector();
    selector->Pick(x, y, _view);
    if (selector->NbPicked() == 0)
    {
      return std::nullopt;
    }
    const Handle(StdSelect_BRepOwner) owner =
        Handle(StdSelect_BRepOwner)::DownCast(selector->Picked(1));
    const int face = owner.IsNull() ? 0 : _faces.FindIndex(owner->Shape());
    if (face == 0)
    {
      return std::nullopt;
    }
    const gp_Pnt point = selector->PickedPoint(1);
    return std::pair{face - 1, Vector{point.X(), point.Y(), point.Z()}};
  }

  static void check_directions(const gp_Vec &sight, const gp_Vec &view_up)
  {
    const double lengths = sight.Magnitude() * view_up.Magnitude();
    // Also false for a number that is not finite.
    if (!(sight.Crossed(view_up).Magnitude() > PARALLEL * lengths))
    {
      throw nb::value_error("The camera needs a direction, and another one across it for up");
    }
  }

  // OCCT applies its angle to the width of a view that is higher than wide. Keep the same angle
  // from top to bottom at each size, as the meshes of ComposeUI do: a camera then shows the same
  // height.
  void set_view_angle()
  {
    const Handle(Graphic3d_Camera) &camera = _view->Camera();
    constexpr double half_angle = VIEW_ANGLE / 2.0 / RADIAN;
    const double half = std::atan(std::tan(half_angle) * std::min(1.0, camera->Aspect()));
    camera->SetFOVy((half + half) * RADIAN);
  }

  void look(const gp_Pnt &eye, const gp_Pnt &center, const gp_Vec &view_up)
  {
    const Handle(Graphic3d_Camera) &camera = _view->Camera();
    camera->SetEyeAndCenter(eye, center);
    camera->SetUp(gp_Dir(view_up));
    camera->OrthogonalizeUp();
  }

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
  Style _style;
  // The faces of the shape by their numbers, from 1
  FaceMap _faces;
  std::vector<FaceGroup> _file_colors;
  bool _has_loose_parts = false;
  bool _is_pickable = false;
  // Of the faces shown, once a fit or a rotation needs it
  std::optional<gp_Pnt> _gravity_center;
  std::optional<Rotation> _rotation;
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

bool egl_context_is_current()
{
  return eglGetCurrentContext() != EGL_NO_CONTEXT;
}

} // namespace

// The macro and the class wrappers of nanobind generate code that these checks reject.
// NOLINTBEGIN(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
NB_MODULE(_viewer, m)
{
  m.doc() = "Viewer of composeui-cad, which requires EGL";
  nb::exception<EglContextRestoreError>(m, "EglContextRestoreError", PyExc_RuntimeError);
  nb::exception<ViewerInvalidError>(m, "ViewerInvalidError", PyExc_RuntimeError);

  nb::class_<Viewer>(m, "Viewer")
      .def(nb::init<int, int>())
      .def_prop_ro("is_valid", &Viewer::is_valid)
      .def("_egl_owner_context_is_current", &Viewer::egl_owner_context_is_current)
      .def("_close_on_context_destruction", &Viewer::close_on_context_destruction)
      .def("invalidate", &Viewer::invalidate)
      .def("close", &Viewer::close)
      .def("display", &Viewer::display)
      .def("clear", &Viewer::clear)
      .def("set_background", &Viewer::set_background)
      .def("set_style", &Viewer::set_style)
      .def("start_rotation", &Viewer::start_rotation)
      .def("rotate", &Viewer::rotate)
      .def("zoom", &Viewer::zoom)
      .def("pan", &Viewer::pan)
      .def("fit_all", &Viewer::fit_all)
      .def("fit", &Viewer::fit)
      .def("set_camera", &Viewer::set_camera)
      .def("camera", &Viewer::camera)
      .def("pick", &Viewer::pick)
      .def("redraw", &Viewer::redraw)
      .def("resize", &Viewer::resize);

  m.def("_egl_context_is_current", &egl_context_is_current);
}
// NOLINTEND(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
