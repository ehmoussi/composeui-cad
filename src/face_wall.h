#pragma once

#include <algorithm>
#include <utility>

#include <Standard_Handle.hxx>

#include <Bnd_Box.hxx>
#include <Poly_Triangle.hxx>
#include <Poly_Triangulation.hxx>
#include <Precision.hxx>
#include <TopLoc_Location.hxx>
#include <gp_Dir.hxx>
#include <gp_Lin.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{

// The straight way from the eye to a point
struct Sight
{
  gp_Pnt eye;
  gp_Pnt point;
};

// A face that hides what is behind it. It reads the triangles that the viewer draws. The selection
// of OCCT replaces a full cylinder by the exact one, which goes in front of its own drawn edges.
class FaceWall
{
public:
  // OCCT gives no triangles for a face that it could not divide: it hides nothing.
  FaceWall(Handle(Poly_Triangulation) triangles, const TopLoc_Location &location)
      : _triangles(std::move(triangles)), _to_face(location.Transformation().Inverted())
  {
    if (_triangles)
    {
      _triangles->MinMax(_box, gp_Trsf());
      _box.Enlarge(Precision::Confusion()); // The box of a flat face has no thickness.
    }
  }

  [[nodiscard]] bool hides(const Sight &sight) const
  {
    const Sight own{sight.eye.Transformed(_to_face), sight.point.Transformed(_to_face)};
    if (_box.IsOut(gp_Lin(own.eye, gp_Dir(own.point.XYZ() - own.eye.XYZ()))))
    {
      return false;
    }
    const auto triangles = _triangles->MapTriangleArray();
    return std::any_of(triangles->begin(), triangles->end(),
                       [&](const Poly_Triangle &triangle) { return is_crossed(triangle, own); });
  }

private:
  // How far on the way from the eye to a point a triangle hides it. The edges and the vertices are
  // corners of the triangles of their own faces, which are at the same distance except for the
  // rounding.
  static constexpr double WAY = 1.0 - 1e-6;

  [[nodiscard]] bool is_crossed(const Poly_Triangle &triangle, const Sight &sight) const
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

  Handle(Poly_Triangulation) _triangles;
  // From the space of the model to the one of the triangles
  gp_Trsf _to_face;
  // Around the triangles
  Bnd_Box _box;
};

} // namespace composeui_cad
