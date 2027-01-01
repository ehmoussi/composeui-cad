#include <nanobind/nanobind.h>
#include <nanobind/stl/array.h>    // IWYU pragma: keep
#include <nanobind/stl/optional.h> // IWYU pragma: keep
#include <nanobind/stl/pair.h>     // IWYU pragma: keep
#include <nanobind/stl/tuple.h>    // IWYU pragma: keep
#include <nanobind/stl/vector.h>   // IWYU pragma: keep

#include "viewer/native_viewer.h"

#include "model/model.h"
#include "model/number.h"
#include "model/number_caster.h" // IWYU pragma: keep
#include "viewer/gl_operation.h"
#include "viewer/style.h"

#include <array>
#include <cstddef>
#include <optional>
#include <tuple>
#include <utility>
#include <vector>

#include <Bnd_Box.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>
#include <gp_XYZ.hxx>

namespace nb = nanobind;
using composeui_cad::CadModel;
using composeui_cad::Color;
using composeui_cad::context_is_current;
using composeui_cad::EdgeNumber;
using composeui_cad::FaceGroup;
using composeui_cad::FaceNumber;
using composeui_cad::MarkGroup;
using composeui_cad::Pick;
using composeui_cad::Style;
using composeui_cad::VertexNumber;
using composeui_cad::Viewer;
using composeui_cad::ViewerInvalidError;

namespace
{

// A point or a direction in the space of the model, as Python gives and receives it
using Vector = std::tuple<double, double, double>;

// The position, the focal point, and the direction that is up on the screen
using CameraTuple = std::tuple<Vector, Vector, Vector>;

Vector to_tuple(const gp_XYZ &coordinates)
{
  return {coordinates.X(), coordinates.Y(), coordinates.Z()};
}

void fit(Viewer &viewer, const Vector &direction, const Vector &view_up)
{
  viewer.fit(std::make_from_tuple<gp_Vec>(direction), std::make_from_tuple<gp_Vec>(view_up));
}

void start_rotation(Viewer &viewer, int x, int y, const Vector &vertical)
{
  viewer.start_rotation(x, y, std::make_from_tuple<gp_Vec>(vertical));
}

void set_camera(Viewer &viewer, const CameraTuple &camera)
{
  const auto &[position, focal_point, view_up] = camera;
  viewer.set_camera({
      std::make_from_tuple<gp_Pnt>(position),
      std::make_from_tuple<gp_Pnt>(focal_point),
      std::make_from_tuple<gp_Vec>(view_up),
  });
}

CameraTuple get_camera(Viewer &viewer)
{
  const auto [position, focal_point, view_up] = viewer.camera();
  return {to_tuple(position.XYZ()), to_tuple(focal_point.XYZ()), to_tuple(view_up.XYZ())};
}

// The groups as Python gives them: faces, or edges and vertices, and their color
using FaceTuple = std::tuple<std::vector<FaceNumber>, Color>;
using MarkTuple = std::tuple<std::vector<EdgeNumber>, std::vector<VertexNumber>, Color>;

template <typename Group, typename Tuple> std::vector<Group> to_groups(std::vector<Tuple> tuples)
{
  std::vector<Group> groups;
  groups.reserve(tuples.size());
  for (Tuple &tuple : tuples)
  {
    groups.push_back(
        std::apply([](auto &...fields) { return Group{std::move(fields)...}; }, tuple));
  }
  return groups;
}

// The number of the item under the pointer, and its point there
template <typename ItemNumber> using PickTuple = std::pair<ItemNumber, Vector>;

template <typename ItemNumber>
std::optional<PickTuple<ItemNumber>> to_tuple(const std::optional<Pick<ItemNumber>> &pick)
{
  return pick ? std::optional(PickTuple<ItemNumber>(pick->number, to_tuple(pick->point.XYZ())))
              : std::nullopt;
}

std::optional<PickTuple<FaceNumber>> pick(Viewer &viewer, int x, int y)
{
  return to_tuple(viewer.pick(x, y));
}

std::optional<PickTuple<EdgeNumber>> pick_edge(Viewer &viewer, const std::array<int, 2> &place,
                                               double reach)
{
  return to_tuple(viewer.pick_edge(place, reach));
}

std::optional<PickTuple<VertexNumber>> pick_vertex(Viewer &viewer, const std::array<int, 2> &place,
                                                   double reach)
{
  return to_tuple(viewer.pick_vertex(place, reach));
}

std::optional<std::size_t> find_visible_point(Viewer &viewer, const std::vector<Vector> &points)
{
  std::vector<gp_Pnt> places;
  places.reserve(points.size());
  for (const Vector &point : points)
  {
    places.push_back(std::make_from_tuple<gp_Pnt>(point));
  }
  return viewer.find_visible_point(places);
}

std::optional<std::pair<Vector, Vector>> find_box(Viewer &viewer)
{
  const Bnd_Box box = viewer.find_box();
  return box.IsVoid() ? std::nullopt
                      : std::optional(std::pair(to_tuple(box.CornerMin().XYZ()),
                                                to_tuple(box.CornerMax().XYZ())));
}

void display(Viewer &viewer, const CadModel &model, std::optional<std::vector<FaceTuple>> groups,
             std::optional<std::vector<MarkTuple>> marks)
{
  std::optional<std::vector<FaceGroup>> face_groups;
  std::optional<std::vector<MarkGroup>> mark_groups;
  if (groups)
  {
    face_groups = to_groups<FaceGroup>(std::move(*groups));
  }
  if (marks)
  {
    mark_groups = to_groups<MarkGroup>(std::move(*marks));
  }
  viewer.display(model, std::move(face_groups), std::move(mark_groups));
}

void set_style(Viewer &viewer, const Color &color, bool has_edges, double edge_width,
               const Color &edge_color, std::vector<FaceTuple> groups, double other_opacity,
               bool has_file_colors, std::vector<MarkTuple> marks)
{
  Style style;
  style.color = color;
  style.has_edges = has_edges;
  style.edge_width = edge_width;
  style.edge_color = edge_color;
  style.groups = to_groups<FaceGroup>(std::move(groups));
  style.other_opacity = other_opacity;
  style.has_file_colors = has_file_colors;
  style.marks = to_groups<MarkGroup>(std::move(marks));
  viewer.set_style(std::move(style));
}

} // namespace

// The macro and the class wrappers of nanobind generate code that these checks reject.
// NOLINTBEGIN(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
NB_MODULE(_viewer, m)
{
  m.doc() = "Viewer of composeui-cad, which draws in the current OpenGL context";
  nb::exception<ContextRestoreError>(m, "ContextRestoreError", PyExc_RuntimeError);
  nb::exception<ViewerInvalidError>(m, "ViewerInvalidError", PyExc_RuntimeError);

  nb::class_<Viewer>(m, "Viewer")
      .def(nb::init<int, int>())
      .def_prop_ro("is_valid", &Viewer::is_valid)
      .def("_owner_context_is_current", &Viewer::owner_context_is_current)
      .def("_close_on_context_destruction", &Viewer::close_on_context_destruction)
      .def("invalidate", &Viewer::invalidate)
      .def("close", &Viewer::close)
      .def("display", &display, nb::arg("model"), nb::arg("groups") = nb::none(),
           nb::arg("marks") = nb::none())
      .def("clear", &Viewer::clear)
      .def("set_background", &Viewer::set_background)
      .def("set_style", &set_style)
      .def("start_rotation", &start_rotation)
      .def("rotate", &Viewer::rotate)
      .def("zoom", &Viewer::zoom)
      .def("pan", &Viewer::pan)
      .def("fit_all", &Viewer::fit_all)
      .def("fit", &fit)
      .def("set_camera", &set_camera)
      .def("camera", &get_camera)
      .def("pick", &pick)
      .def("pick_edge", &pick_edge)
      .def("pick_vertex", &pick_vertex)
      .def("find_visible_point", &find_visible_point)
      .def("find_box", &find_box)
      .def("redraw", &Viewer::redraw)
      .def("resize", &Viewer::resize);

  m.def("context_is_current", &context_is_current);
}
// NOLINTEND(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
