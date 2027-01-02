#pragma once

#include "model/model_edges.h"
#include "viewer/style.h"

#include <algorithm>
#include <optional>
#include <vector>

#include <Bnd_Box.hxx>
#include <Graphic3d_Camera.hxx>
#include <Poly_Triangulation.hxx>
#include <Standard_Handle.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Pnt.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{

// The least free space between a fitted model and a side of the view: a tenth of the way from the
// center to that side, as in the meshes of ComposeUI.
inline constexpr double FIT_MARGIN = (1.0 / 0.9) - 1.0;

// The triangles of a face, if OCCT could create them, and where the model places them.
struct Mesh
{
  Handle(Poly_Triangulation) triangles;
  TopLoc_Location location;
};

// The triangles of the faces that the style does not hide.
std::vector<Mesh> find_shown_meshes(const FaceShapes &faces, const Style &style);

// The center of gravity of the surface. The center of the box around the model can be far from its
// matter: a thin antenna is enough.
std::optional<gp_Pnt> find_gravity_center(const std::vector<Mesh> &meshes);

std::vector<gp_XYZ> find_corners(const Bnd_Box &box);

// Whether the shape has edges or points that belong to no face. No style hides them.
inline bool has_loose_parts(const TopoDS_Shape &shape)
{
  return TopExp_Explorer(shape, TopAbs_EDGE, TopAbs_FACE).More() ||
         TopExp_Explorer(shape, TopAbs_VERTEX, TopAbs_EDGE).More();
}

// The axes of a camera, and half the size of its view at a distance of 1 from the eye
struct CameraFrame
{
  gp_XYZ forward;
  gp_XYZ upward;
  gp_XYZ right;
  gp_XYZ view;
};

CameraFrame find_frame(const Graphic3d_Camera &camera);

bool is_in_view(const gp_Pnt &point, const Graphic3d_Camera &camera);

// Whether the view shows all the triangles.
bool is_whole(const std::vector<Mesh> &meshes, const Graphic3d_Camera &camera);

// Finds how far from a center the camera shows a set of points.
class FitDistance
{
public:
  FitDistance(const CameraFrame &frame, const gp_Pnt &center) : _frame(frame), _center(center.XYZ())
  {
  }

  void include(const gp_XYZ &point);

  void include(const std::vector<gp_Pnt> &points);

  void include(const Mesh &mesh);

  // The end of a rod that points to the eye fits from very near, and would hide the model.
  [[nodiscard]] double get() const
  {
    return std::max(_distance, _front + (_widest * std::min(_frame.view.X(), _frame.view.Y())));
  }

private:
  CameraFrame _frame;
  gp_XYZ _center;
  double _distance = 0.0;
  double _front = 0.0;
  double _widest = 0.0;
};

} // namespace composeui_cad
