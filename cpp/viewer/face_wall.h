#pragma once

#include <Bnd_Box.hxx>
#include <Poly_Triangle.hxx>
#include <Poly_Triangulation.hxx>
#include <Standard_Handle.hxx>
#include <TopLoc_Location.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>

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
  FaceWall(Handle(Poly_Triangulation) triangles, const TopLoc_Location &location);

  [[nodiscard]] bool hides(const Sight &sight) const;

private:
  // How far on the way from the eye to a point a triangle hides it. The edges and the vertices are
  // corners of the triangles of their own faces, which are at the same distance except for the
  // rounding.
  static constexpr double WAY = 1.0 - 1e-6;

  [[nodiscard]] bool is_near(const Sight &sight) const;
  [[nodiscard]] bool is_crossed(const Poly_Triangle &triangle, const Sight &sight) const;

  Handle(Poly_Triangulation) _triangles;
  // From the space of the model to the one of the triangles
  gp_Trsf _to_face;
  // Around the triangles, in the space of the model
  Bnd_Box _box;
};

} // namespace composeui_cad
