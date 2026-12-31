#pragma once

#include "model/model_edges.h"

#include <array>
#include <vector>

#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Dir.hxx>
#include <gp_XYZ.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad
{

// The outlines of a face, with the outer one first. A face can have none, such as a whole sphere.
std::vector<TopoDS_Shape> list_wires(const TopoDS_Face &face);

// The limits of a face on its surface, in the order of `BRepTools::UVBounds`, or zeros where
// `list_wire_edges` does not need them
using FaceLimits = std::array<double, 4>;

// OCCT needs them to follow an outline on these surfaces. It would find them again for each outline
// of the face, from all the edges of the face.
FaceLimits find_limits(const TopoDS_Face &face);

// The edges of an outline, each once, in the order where one follows the other
ShapeIndex list_wire_edges(const TopoDS_Face &face, const TopoDS_Shape &wire,
                           const FaceLimits &limits);

inline nanobind::tuple to_tuple(const gp_XYZ &coordinates)
{
  // The sum turns -0 into 0.
  return nanobind::make_tuple(coordinates.X() + 0.0, coordinates.Y() + 0.0, coordinates.Z() + 0.0);
}

inline nanobind::tuple to_tuple(const gp_Dir &direction)
{
  return to_tuple(direction.XYZ());
}

nanobind::object read_surface(const TopoDS_Face &face);

nanobind::object read_curve(const TopoDS_Edge &edge);

} // namespace composeui_cad
