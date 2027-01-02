#pragma once

#include <vector>

#include <BRep_Tool.hxx>
#include <GeomAbs_Shape.hxx>
#include <TopoDS_Edge.hxx>
#include <gp_Pnt.hxx>

namespace composeui_cad
{

// The points of the line that a viewer draws for an edge. They are corners of the triangles of
// its faces, so the line lies exactly on them.
std::vector<gp_Pnt> list_points(const TopoDS_Edge &edge);

// Whether the surface continues smoothly there: between the two halves of a cylinder, or where the
// side of a full cylinder closes. The viewer does not draw this edge inside a color.
inline bool is_smooth(const TopoDS_Edge &edge)
{
  return BRep_Tool::MaxContinuity(edge) > GeomAbs_C0;
}

} // namespace composeui_cad
