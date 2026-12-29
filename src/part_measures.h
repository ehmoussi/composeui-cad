#pragma once

#include "model.h"
#include "occt_threads.h"
#include "part_faces.h"

#include <algorithm>
#include <array>
#include <cstddef>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

#include <BRepClass3d_SolidClassifier.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepGProp.hxx>
#include <BRep_Tool.hxx>
#include <Extrema_ExtFlag.hxx>
#include <GProp_GProps.hxx>
#include <Precision.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopAbs_State.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Pnt.hxx>

namespace composeui_cad
{

using Point = std::array<double, 3>;
// The distance of two parts, and the point of each one where it is the smallest
using PartDistance = std::pair<double, std::pair<Point, Point>>;

// OCCT ignores a face that has no surface: the result would be wrong without an error.
inline void check_surfaces(const TopoDS_Shape &shape)
{
  if (!has_surfaces(list_shapes(shape, TopAbs_FACE)))
  {
    throw std::runtime_error("OCCT cannot measure a face that has no surface");
  }
}

inline double measure_area(const CadModel &model, const std::vector<int> &faces)
{
  const ShapeIndex shapes = list_shapes(model.shape(), TopAbs_FACE);
  double area = 0.0;
  for (const int face : faces)
  {
    check_surfaces(shapes(face + 1));
    GProp_GProps properties;
    BRepGProp::SurfaceProperties(shapes(face + 1), properties);
    area += properties.Mass();
  }
  return area;
}

// The solid of a part, if it is closed. OCCT also gives a volume for a surface that is open: this
// number depends on the place of the surface.
inline std::optional<TopoDS_Shape> find_closed_solid(const TopoDS_Shape &shape)
{
  std::optional<TopoDS_Shape> solid = find_only_solid(shape);
  if (solid)
  {
    const ShapeIndex shells = list_shapes(*solid, TopAbs_SHELL);
    if (!std::all_of(shells.begin(), shells.end(),
                     [](const TopoDS_Shape &shell) { return BRep_Tool::IsClosed(shell); }))
    {
      solid.reset();
    }
  }
  return solid;
}

inline std::optional<double> measure_volume(const CadModel &model, int part)
{
  const TopoDS_Shape &shape = model.parts().at(static_cast<std::size_t>(part)).shape;
  check_surfaces(shape);
  const std::optional<TopoDS_Shape> solid = find_closed_solid(shape);
  if (!solid)
  {
    return std::nullopt;
  }
  GProp_GProps properties;
  BRepGProp::VolumeProperties(*solid, properties);
  return properties.Mass();
}

inline TopoDS_Shape find_faces(const TopoDS_Shape &shape)
{
  const ShapeIndex faces = list_shapes(shape, TopAbs_FACE);
  return make_compound({faces.begin(), faces.end()});
}

inline bool is_inside(const gp_Pnt &point, const TopoDS_Shape &shape)
{
  const std::optional<TopoDS_Shape> solid = find_closed_solid(shape);
  return solid &&
         BRepClass3d_SolidClassifier(*solid, point, Precision::Confusion()).State() == TopAbs_IN;
}

// The distance is 0 if the parts touch, overlap, or if one is inside the other.
inline PartDistance measure_distance(const CadModel &model, int first, int second)
{
  const TopoDS_Shape &shape = model.parts().at(static_cast<std::size_t>(first)).shape;
  const TopoDS_Shape &other = model.parts().at(static_cast<std::size_t>(second)).shape;
  check_surfaces(shape);
  check_surfaces(other);
  // Compare the faces: for solids, OCCT would search each vertex of one inside the other, which
  // takes most of the time.
  BRepExtrema_DistShapeShape search;
  search.SetFlag(Extrema_ExtFlag_MIN);
  search.SetMultiThread(can_use_threads());
  search.LoadS1(find_faces(shape));
  search.LoadS2(find_faces(other));
  if (!search.Perform() || search.NbSolution() == 0)
  {
    throw std::runtime_error("OCCT cannot find the distance between these parts");
  }
  gp_Pnt start = search.PointOnShape1(1);
  gp_Pnt end = search.PointOnShape2(1);
  double distance = search.Value();
  if (distance <= Precision::Confusion())
  {
    distance = 0.0;
  }
  // When the faces do not touch, a part is inside the other as a whole or not at all. A part that
  // is several separate surfaces can break this rule: only the nearest one counts.
  else if (is_inside(end, shape))
  {
    distance = 0.0;
    start = end;
  }
  else if (is_inside(start, other))
  {
    distance = 0.0;
    end = start;
  }
  return {distance, {{start.X(), start.Y(), start.Z()}, {end.X(), end.Y(), end.Z()}}};
}

} // namespace composeui_cad
