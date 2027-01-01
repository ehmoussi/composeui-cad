#include "viewer/face_wall.h"

#include <algorithm>
#include <utility>

#include <Bnd_Box.hxx>
#include <Poly_Triangle.hxx>
#include <Poly_Triangulation.hxx>
#include <Precision.hxx>
#include <Standard_Handle.hxx>
#include <TopLoc_Location.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{

FaceWall::FaceWall(Handle(Poly_Triangulation) triangles, const TopLoc_Location &location)
    : _triangles(std::move(triangles)), _to_face(location.Transformation().Inverted())
{
  if (_triangles)
  {
    _triangles->MinMax(_box, location.Transformation());
    _box.Enlarge(Precision::Confusion()); // The box of a flat face has no thickness.
  }
}

bool FaceWall::hides(const Sight &sight) const
{
  if (!is_near(sight))
  {
    return false;
  }
  const Sight own{sight.eye.Transformed(_to_face), sight.point.Transformed(_to_face)};
  const auto triangles = _triangles->MapTriangleArray();
  return std::any_of(triangles->begin(), triangles->end(),
                     [&](const Poly_Triangle &triangle) { return is_crossed(triangle, own); });
}

// Tells whether the way goes through the box. A model has many more boxes than boxes on the way.
bool FaceWall::is_near(const Sight &sight) const
{
  if (_box.IsVoid())
  {
    return false;
  }
  const gp_Pnt low = _box.CornerMin();
  const gp_Pnt high = _box.CornerMax();
  double first = 0.0;
  double last = 1.0;
  for (int axis = 1; axis <= 3; ++axis)
  {
    const double start = sight.eye.Coord(axis);
    const double step = sight.point.Coord(axis) - start;
    if (step == 0.0)
    {
      if (start < low.Coord(axis) || start > high.Coord(axis))
      {
        return false;
      }
      continue;
    }
    const auto [near, far] =
        std::minmax({(low.Coord(axis) - start) / step, (high.Coord(axis) - start) / step});
    first = std::max(first, near);
    last = std::min(last, far);
  }
  return first <= last;
}

bool FaceWall::is_crossed(const Poly_Triangle &triangle, const Sight &sight) const
{
  const gp_XYZ eye = sight.eye.XYZ();
  const gp_XYZ way = sight.point.XYZ() - eye;
  const gp_XYZ corner_a = _triangles->Node(triangle.Value(1)).XYZ() - eye;
  const gp_XYZ corner_b = _triangles->Node(triangle.Value(2)).XYZ() - eye;
  const gp_XYZ corner_c = _triangles->Node(triangle.Value(3)).XYZ() - eye;
  // The volumes between the way and each side have the same sign if it crosses the triangle.
  const double side_ab = way.Dot(corner_a.Crossed(corner_b));
  const double side_bc = way.Dot(corner_b.Crossed(corner_c));
  const double side_ca = way.Dot(corner_c.Crossed(corner_a));
  const auto [lowest, highest] = std::minmax({side_ab, side_bc, side_ca});
  const double sum = side_ab + side_bc + side_ca;
  if ((lowest < 0.0 && highest > 0.0) || sum == 0.0)
  {
    return false;
  }
  const double share = corner_a.Dot(corner_b.Crossed(corner_c)) / sum;
  return share > 0.0 && share < WAY;
}

} // namespace composeui_cad
