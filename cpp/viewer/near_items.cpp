#include "viewer/near_items.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <optional>
#include <utility>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRep_Tool.hxx>
#include <Graphic3d_Camera.hxx>
#include <Poly_Polygon3D.hxx>
#include <Poly_PolygonOnTriangulation.hxx>
#include <Poly_Triangulation.hxx>
#include <Precision.hxx>
#include <Standard_Handle.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <gp_Pnt.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{
namespace
{

// The points of a line without a polygon: OCCT could not create the triangles of its faces.
std::vector<gp_Pnt> list_curve_points(const TopoDS_Edge &edge)
{
  std::vector<gp_Pnt> points;
  double first = 0.0;
  double last = 0.0;
  BRep_Tool::Range(edge, first, last);
  if (!BRep_Tool::IsGeometric(edge) || Precision::IsInfinite(first) || Precision::IsInfinite(last))
  {
    return points;
  }
  const BRepAdaptor_Curve curve(edge);
  constexpr int steps = 32;
  for (int step = 0; step <= steps; ++step)
  {
    points.push_back(curve.Value(first + ((last - first) * step / steps)));
  }
  return points;
}

} // namespace

std::vector<gp_Pnt> list_points(const TopoDS_Edge &edge)
{
  std::vector<gp_Pnt> points;
  TopLoc_Location location;
  Handle(Poly_PolygonOnTriangulation) polygon;
  Handle(Poly_Triangulation) triangles;
  BRep_Tool::PolygonOnTriangulation(edge, polygon, triangles, location);
  if (polygon && triangles)
  {
    for (const int node : polygon->Nodes())
    {
      points.push_back(triangles->Node(node).Transformed(location));
    }
    return points;
  }
  if (const Handle(Poly_Polygon3D) line = BRep_Tool::Polygon3D(edge, location))
  {
    for (const gp_Pnt &node : line->Nodes())
    {
      points.push_back(node.Transformed(location));
    }
    return points;
  }
  return list_curve_points(edge);
}

Screen::Screen(const Handle(Graphic3d_Camera) & camera, const ScreenPlace &place)
    : _eye(camera->Eye().XYZ()), _forward(camera->Direction().XYZ()), _upward(camera->Up().XYZ()),
      _right(_forward.Crossed(_upward)), _nearest(camera->Distance() * NEAREST_SHARE)
{
  const gp_XYZ view = camera->ViewDimensions(1.0); // at a distance of 1 from the eye
  const auto [width, height] = place.screen_size;
  constexpr double half = 0.5;
  _scale_x = width / view.X();
  _scale_y = height / view.Y();
  _x = place.position.front() - (width * half);
  _y = (height * half) - place.position.back();
}

std::optional<NearItem> Screen::find_vertex(const gp_Pnt &point, int number) const
{
  const Place place = find_place(point);
  if (place.depth < _nearest)
  {
    return std::nullopt; // behind the eye
  }
  return NearItem{std::hypot(place.x, place.y), place.depth, number, point};
}

void Screen::add_line(std::vector<NearItem> &items, int number, const std::vector<gp_Pnt> &points,
                      double reach) const
{
  for (std::size_t index = 1; index < points.size(); ++index)
  {
    const auto segment = clip({points.at(index - 1), points.at(index)});
    if (!segment)
    {
      continue;
    }
    if (const NearItem item = find_nearest(*segment, number); item.gap <= reach)
    {
      items.push_back(item);
    }
  }
}

std::optional<Screen::Segment> Screen::clip(Segment segment) const
{
  if (find_depth(segment.start) < find_depth(segment.end))
  {
    std::swap(segment.start, segment.end);
  }
  const double start = find_depth(segment.start);
  const double end = find_depth(segment.end);
  if (start <= _nearest)
  {
    return std::nullopt;
  }
  if (end < _nearest)
  {
    segment.end = find_between(segment, (start - _nearest) / (start - end));
  }
  return segment;
}

NearItem Screen::find_nearest(const Segment &segment, int number) const
{
  const Place start = find_place(segment.start);
  const Place end = find_place(segment.end);
  const double run_x = end.x - start.x;
  const double run_y = end.y - start.y;
  const double square = (run_x * run_x) + (run_y * run_y);
  // As a share of the way on the screen. A segment that points to the eye is one place there,
  // where the eye sees its nearest end.
  const double along =
      square == 0.0 ? 1.0 : std::clamp(-((start.x * run_x) + (start.y * run_y)) / square, 0.0, 1.0);
  // The perspective makes the far half of a segment shorter on the screen.
  const double share = along * start.depth / ((along * start.depth) + ((1.0 - along) * end.depth));
  return {
      std::hypot(start.x + (run_x * along), start.y + (run_y * along)),
      start.depth + ((end.depth - start.depth) * share),
      number,
      find_between(segment, share),
  };
}

} // namespace composeui_cad
