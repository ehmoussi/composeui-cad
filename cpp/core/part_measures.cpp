#include "core/part_measures.h"

#include "core/occt_threads.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/number.h"
#include "model/part_faces.h"

#include <algorithm>
#include <array>
#include <optional>
#include <stdexcept>
#include <variant>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepClass3d_SolidClassifier.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepGProp.hxx>
#include <BRep_Tool.hxx>
#include <Extrema_ExtFlag.hxx>
#include <GCPnts_AbscissaPoint.hxx>
#include <GProp_GProps.hxx>
#include <Precision.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopAbs_State.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Pnt.hxx>

namespace composeui_cad
{
namespace
{

// OCCT ignores a face that has no surface: the result would be wrong without an error.
void check_surfaces(const TopoDS_Shape &shape)
{
  if (!has_surfaces(list_shapes(shape, TopAbs_FACE)))
  {
    throw std::runtime_error("OCCT cannot measure a face that has no surface");
  }
}

// OCCT ignores an edge that has no curve, as a face without a surface.
void check_curve(const TopoDS_Shape &edge)
{
  if (!BRep_Tool::IsGeometric(TopoDS::Edge(edge)))
  {
    throw std::runtime_error("OCCT cannot measure an edge that has no curve");
  }
  double first = 0.0;
  double last = 0.0;
  BRep_Tool::Range(TopoDS::Edge(edge), first, last);
  if (Precision::IsInfinite(first) || Precision::IsInfinite(last))
  {
    throw std::runtime_error("OCCT cannot measure an edge that has no end");
  }
}

// The solid of a part, if it is closed. OCCT also gives a volume for a surface that is open: this
// number depends on the place of the surface.
std::optional<TopoDS_Shape> find_closed_solid(const TopoDS_Shape &shape)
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

TopoDS_Shape find_faces(const TopoDS_Shape &shape)
{
  const ShapeIndex faces = list_shapes(shape, TopAbs_FACE);
  return make_compound({faces.begin(), faces.end()});
}

bool is_inside(const gp_Pnt &point, const TopoDS_Shape &shape)
{
  const std::optional<TopoDS_Shape> solid = find_closed_solid(shape);
  return solid &&
         BRepClass3d_SolidClassifier(*solid, point, Precision::Confusion()).State() == TopAbs_IN;
}

const TopoDS_Shape &get_shape(const CadModel &model, PartNumber part)
{
  return model.part(part).shape;
}

const TopoDS_Shape &get_shape(const CadModel &model, FaceNumber face)
{
  return model.faces().get(face);
}

const TopoDS_Shape &get_shape(const CadModel &model, EdgeNumber edge)
{
  return model.boundaries().edges().get(edge);
}

const TopoDS_Shape &get_shape(const CadModel &model, VertexNumber vertex)
{
  return model.boundaries().vertices().get(vertex);
}

const TopoDS_Shape &find_shape(const CadModel &model, const Measured &item)
{
  return std::visit([&](auto number) -> const TopoDS_Shape & { return get_shape(model, number); },
                    item);
}

// An edge of a face does not need its curve: the face has its surface.
void check_edge(const TopoDS_Shape &shape, const Measured &item)
{
  if (std::holds_alternative<EdgeNumber>(item))
  {
    check_curve(shape);
  }
}

// For a part, compare the faces: for solids, OCCT would search each vertex of one inside the other,
// which takes most of the time.
TopoDS_Shape find_boundary(const TopoDS_Shape &shape, const Measured &item)
{
  return std::holds_alternative<PartNumber>(item) ? find_faces(shape) : shape;
}

NearestPoints find_nearest_points(const std::array<TopoDS_Shape, 2> &shapes)
{
  BRepExtrema_DistShapeShape search;
  search.SetFlag(Extrema_ExtFlag_MIN);
  search.SetMultiThread(can_use_threads());
  search.LoadS1(shapes.front());
  search.LoadS2(shapes.back());
  if (!search.Perform() || search.NbSolution() == 0)
  {
    throw std::runtime_error("OCCT cannot find the distance between these shapes");
  }
  return {search.PointOnShape1(1), search.PointOnShape2(1), search.Value()};
}

} // namespace

double measure_area(const CadModel &model, const std::vector<FaceNumber> &faces)
{
  double area = 0.0;
  for (const FaceNumber face : faces)
  {
    const TopoDS_Shape &shape = model.faces().get(face);
    check_surfaces(shape);
    GProp_GProps properties;
    BRepGProp::SurfaceProperties(shape, properties);
    area += properties.Mass();
  }
  return area;
}

double measure_length(const CadModel &model, const std::vector<EdgeNumber> &edges)
{
  double length = 0.0;
  for (const EdgeNumber edge : edges)
  {
    const TopoDS_Shape &shape = model.boundaries().edges().get(edge);
    check_curve(shape);
    // `BRepGProp` has no tolerance here: its length of an ellipse can be wrong by 0.05 %.
    const BRepAdaptor_Curve curve(TopoDS::Edge(shape));
    length += GCPnts_AbscissaPoint::Length(curve, Precision::Confusion());
  }
  return length;
}

std::optional<double> measure_volume(const CadModel &model, PartNumber part)
{
  const TopoDS_Shape &shape = model.part(part).shape;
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

NearestPoints measure_distance(const CadModel &model, const Measured &first, const Measured &second)
{
  const TopoDS_Shape &shape = find_shape(model, first);
  const TopoDS_Shape &other = find_shape(model, second);
  check_surfaces(shape);
  check_surfaces(other);
  check_edge(shape, first);
  check_edge(other, second);
  NearestPoints nearest =
      find_nearest_points({find_boundary(shape, first), find_boundary(other, second)});
  if (nearest.distance <= Precision::Confusion())
  {
    nearest.distance = 0.0;
  }
  // Only a part has a solid that can contain the other shape.
  // When the faces do not touch, a part is inside the other as a whole or not at all. A part that
  // is several separate surfaces can break this rule: only the nearest one counts.
  else if (is_inside(nearest.end, shape))
  {
    nearest = {nearest.end, nearest.end, 0.0};
  }
  else if (is_inside(nearest.start, other))
  {
    nearest = {nearest.start, nearest.start, 0.0};
  }
  return nearest;
}

} // namespace composeui_cad
