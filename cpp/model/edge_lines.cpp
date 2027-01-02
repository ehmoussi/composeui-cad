#include "model/edge_lines.h"

#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRep_Tool.hxx>
#include <Poly_Polygon3D.hxx>
#include <Poly_PolygonOnTriangulation.hxx>
#include <Poly_Triangulation.hxx>
#include <Precision.hxx>
#include <Standard_Handle.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS_Edge.hxx>
#include <gp_Pnt.hxx>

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

} // namespace composeui_cad
