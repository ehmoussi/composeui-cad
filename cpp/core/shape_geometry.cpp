#include "core/shape_geometry.h"

#include "model/model_edges.h"

#include <cmath>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepTools.hxx>
#include <BRepTools_WireExplorer.hxx>
#include <BRep_Tool.hxx>
#include <GeomAbs_CurveType.hxx>
#include <GeomAbs_SurfaceType.hxx>
#include <TopAbs_Orientation.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Wire.hxx>
#include <gp_Circ.hxx>
#include <gp_Cone.hxx>
#include <gp_Cylinder.hxx>
#include <gp_Dir.hxx>
#include <gp_Elips.hxx>
#include <gp_Lin.hxx>
#include <gp_Pln.hxx>
#include <gp_Sphere.hxx>
#include <gp_Torus.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad
{
namespace
{

// Whether a wire limits its face. An operation adds a wire that does not where an edge of another
// part touches the inside of the face.
bool is_outline(const TopoDS_Shape &wire)
{
  for (TopoDS_Iterator edge(wire); edge.More(); edge.Next())
  {
    const TopAbs_Orientation side = edge.Value().Orientation();
    if (side == TopAbs_FORWARD || side == TopAbs_REVERSED)
    {
      return true;
    }
  }
  return false;
}

// Create one of the values of `_geometry.py`.
template <typename... Fields> nanobind::object make_value(const char *type, const Fields &...fields)
{
  return nanobind::module_::import_("composeui_cad._geometry").attr(type)(fields...);
}

nanobind::object make_plane(const gp_Pln &plane, bool is_reversed)
{
  // These two directions give the side of the face, also for a mirrored plane.
  gp_Dir normal = plane.XAxis().Direction().Crossed(plane.YAxis().Direction());
  if (is_reversed)
  {
    normal.Reverse();
  }
  return make_value("Plane", to_tuple(plane.Location().XYZ()), to_tuple(normal));
}

nanobind::object make_cone(const gp_Cone &cone)
{
  gp_Dir axis = cone.Axis().Direction();
  // With a negative angle, the cone becomes narrower along its axis.
  if (cone.SemiAngle() < 0.0)
  {
    axis.Reverse();
  }
  return make_value("Cone", to_tuple(cone.Apex().XYZ()), to_tuple(axis),
                    std::abs(cone.SemiAngle()));
}

const char *name_surface(GeomAbs_SurfaceType type)
{
  switch (type)
  {
  case GeomAbs_BezierSurface:
    return "bezier";
  case GeomAbs_BSplineSurface:
    return "bspline";
  case GeomAbs_SurfaceOfRevolution:
    return "revolution";
  case GeomAbs_SurfaceOfExtrusion:
    return "extrusion";
  case GeomAbs_OffsetSurface:
    return "offset";
  default:
    return "other";
  }
}

const char *name_curve(GeomAbs_CurveType type)
{
  switch (type)
  {
  case GeomAbs_Hyperbola:
    return "hyperbola";
  case GeomAbs_Parabola:
    return "parabola";
  case GeomAbs_BezierCurve:
    return "bezier";
  case GeomAbs_BSplineCurve:
    return "bspline";
  case GeomAbs_OffsetCurve:
    return "offset";
  default:
    return "other";
  }
}

} // namespace

std::vector<TopoDS_Shape> list_wires(const TopoDS_Face &face)
{
  const ShapeIndex wires = list_shapes(face, TopAbs_WIRE);
  std::vector<TopoDS_Shape> result;
  // OCCT compares the outlines on the surface.
  if (wires.Extent() > 1 && !BRep_Tool::Surface(face).IsNull())
  {
    const TopoDS_Wire outer = BRepTools::OuterWire(face);
    result.push_back(outer);
  }
  for (const TopoDS_Shape &wire : wires)
  {
    if (is_outline(wire) && (result.empty() || !wire.IsSame(result.front())))
    {
      result.push_back(wire);
    }
  }
  return result;
}

FaceLimits find_limits(const TopoDS_Face &face)
{
  FaceLimits limits = {};
  if (!BRep_Tool::Surface(face).IsNull())
  {
    const GeomAbs_SurfaceType type = BRepAdaptor_Surface(face, false).GetType();
    if (type == GeomAbs_Cone || type == GeomAbs_BSplineSurface || type == GeomAbs_BezierSurface)
    {
      auto &[u_min, u_max, v_min, v_max] = limits;
      BRepTools::UVBounds(face, u_min, u_max, v_min, v_max);
    }
  }
  return limits;
}

ShapeIndex list_wire_edges(const TopoDS_Face &face, const TopoDS_Shape &wire,
                           const FaceLimits &limits)
{
  const ShapeIndex all = list_edges(wire);
  ShapeIndex edges;
  if (!BRep_Tool::Surface(face).IsNull())
  {
    const auto &[u_min, u_max, v_min, v_max] = limits;
    BRepTools_WireExplorer explorer;
    for (explorer.Init(TopoDS::Wire(wire), face, u_min, u_max, v_min, v_max); explorer.More();
         explorer.Next())
    {
      if (all.Contains(explorer.Current()))
      {
        edges.Add(explorer.Current());
      }
    }
  }
  // OCCT stops at a gap in the outline.
  for (const TopoDS_Shape &edge : all)
  {
    edges.Add(edge);
  }
  return edges;
}

nanobind::object read_surface(const TopoDS_Face &face)
{
  if (BRep_Tool::Surface(face).IsNull())
  {
    return make_value("OtherSurface", "triangles");
  }
  const BRepAdaptor_Surface surface(face, false);
  switch (surface.GetType())
  {
  case GeomAbs_Plane:
    return make_plane(surface.Plane(), face.Orientation() == TopAbs_REVERSED);
  case GeomAbs_Cylinder: {
    const gp_Cylinder cylinder = surface.Cylinder();
    return make_value("Cylinder", to_tuple(cylinder.Location().XYZ()),
                      to_tuple(cylinder.Axis().Direction()), cylinder.Radius());
  }
  case GeomAbs_Cone:
    return make_cone(surface.Cone());
  case GeomAbs_Sphere: {
    const gp_Sphere sphere = surface.Sphere();
    return make_value("Sphere", to_tuple(sphere.Location().XYZ()), sphere.Radius());
  }
  case GeomAbs_Torus: {
    const gp_Torus torus = surface.Torus();
    return make_value("Torus", to_tuple(torus.Location().XYZ()), to_tuple(torus.Axis().Direction()),
                      torus.MajorRadius(), torus.MinorRadius());
  }
  default:
    return make_value("OtherSurface", name_surface(surface.GetType()));
  }
}

nanobind::object read_curve(const TopoDS_Edge &edge)
{
  if (!BRep_Tool::IsGeometric(edge))
  {
    return make_value("OtherCurve", "segments");
  }
  const BRepAdaptor_Curve curve(edge);
  switch (curve.GetType())
  {
  case GeomAbs_Line: {
    const gp_Lin line = curve.Line();
    return make_value("Line", to_tuple(line.Location().XYZ()), to_tuple(line.Direction()));
  }
  case GeomAbs_Circle: {
    const gp_Circ circle = curve.Circle();
    return make_value("Circle", to_tuple(circle.Location().XYZ()),
                      to_tuple(circle.Axis().Direction()), circle.Radius());
  }
  case GeomAbs_Ellipse: {
    const gp_Elips ellipse = curve.Ellipse();
    return make_value("Ellipse", to_tuple(ellipse.Location().XYZ()),
                      to_tuple(ellipse.Axis().Direction()), to_tuple(ellipse.XAxis().Direction()),
                      ellipse.MajorRadius(), ellipse.MinorRadius());
  }
  default:
    return make_value("OtherCurve", name_curve(curve.GetType()));
  }
}

} // namespace composeui_cad
