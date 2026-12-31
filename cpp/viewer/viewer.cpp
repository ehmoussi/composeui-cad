#include <nanobind/nanobind.h>
#include <nanobind/stl/array.h>    // IWYU pragma: keep
#include <nanobind/stl/optional.h> // IWYU pragma: keep
#include <nanobind/stl/pair.h>     // IWYU pragma: keep
#include <nanobind/stl/tuple.h>    // IWYU pragma: keep
#include <nanobind/stl/vector.h>   // IWYU pragma: keep

#include "viewer/native_viewer.h"

namespace nb = nanobind;
using composeui_cad::context_is_current;
using composeui_cad::Viewer;
using composeui_cad::ViewerInvalidError;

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
      .def("display", &Viewer::display, nb::arg("model"), nb::arg("groups") = nb::none(),
           nb::arg("marks") = nb::none())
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
      .def("pick_edge", &Viewer::pick_edge)
      .def("pick_vertex", &Viewer::pick_vertex)
      .def("redraw", &Viewer::redraw)
      .def("resize", &Viewer::resize);

  m.def("context_is_current", &context_is_current);
}
// NOLINTEND(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
