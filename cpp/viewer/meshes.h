#pragma once

#include "viewer/style.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <optional>
#include <utility>
#include <vector>

#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <Graphic3d_Camera.hxx>
#include <Poly_Triangulation.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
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

inline int count_nodes(const Mesh &mesh)
{
  return mesh.triangles ? mesh.triangles->NbNodes() : 0;
}

inline int count_triangles(const Mesh &mesh)
{
  return mesh.triangles ? mesh.triangles->NbTriangles() : 0;
}

inline gp_XYZ find_node(const Mesh &mesh, int number)
{
  return mesh.triangles->Node(number).Transformed(mesh.location).XYZ();
}

// The triangles of the faces that the style does not hide.
inline std::vector<Mesh> find_shown_meshes(const FaceMap &faces, const Style &style)
{
  const std::vector<std::size_t> group_of_face = find_groups(faces, style);
  std::vector<Mesh> meshes;
  for (int face = 0; face < faces.Extent(); ++face)
  {
    if (hides_faces(style) &&
        group_of_face.at(static_cast<std::size_t>(face)) == style.groups.size())
    {
      continue;
    }
    Mesh mesh;
    mesh.triangles = BRep_Tool::Triangulation(TopoDS::Face(faces(face + 1)), mesh.location);
    meshes.push_back(std::move(mesh));
  }
  return meshes;
}

// The center of gravity of the surface. The center of the box around the model can be far from its
// matter: a thin antenna is enough.
inline std::optional<gp_Pnt> find_gravity_center(const std::vector<Mesh> &meshes)
{
  gp_XYZ sum;
  double weight = 0.0;
  constexpr double CORNERS = 3.0;
  for (const Mesh &mesh : meshes)
  {
    for (int number = 1; number <= count_triangles(mesh); ++number)
    {
      int first = 0;
      int second = 0;
      int third = 0;
      mesh.triangles->Triangle(number).Get(first, second, third);
      const gp_XYZ corner = find_node(mesh, first);
      const gp_XYZ side = find_node(mesh, second) - corner;
      const gp_XYZ other_side = find_node(mesh, third) - corner;
      const double area = side.Crossed(other_side).Modulus(); // twice the area
      sum += (corner + (side + other_side) / CORNERS) * area;
      weight += area;
    }
  }
  if (weight <= 0.0)
  {
    return std::nullopt;
  }
  return gp_Pnt(sum / weight);
}

inline std::vector<gp_XYZ> find_corners(const Bnd_Box &box)
{
  std::vector<gp_XYZ> corners;
  if (box.IsVoid())
  {
    return corners;
  }
  const gp_Pnt low = box.CornerMin();
  const gp_Pnt high = box.CornerMax();
  for (const double corner_x : {low.X(), high.X()})
  {
    for (const double corner_y : {low.Y(), high.Y()})
    {
      for (const double corner_z : {low.Z(), high.Z()})
      {
        corners.emplace_back(corner_x, corner_y, corner_z);
      }
    }
  }
  return corners;
}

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

inline CameraFrame find_frame(const Graphic3d_Camera &camera)
{
  const gp_XYZ forward = camera.Direction().XYZ();
  const gp_XYZ upward = camera.Up().XYZ();
  const gp_XYZ view = camera.ViewDimensions(1.0) / 2.0;
  return {forward, upward, forward.Crossed(upward), view};
}

// Whether the view shows all the triangles.
inline bool is_whole(const std::vector<Mesh> &meshes, const Graphic3d_Camera &camera)
{
  const gp_XYZ eye = camera.Eye().XYZ();
  const CameraFrame frame = find_frame(camera);
  for (const Mesh &mesh : meshes)
  {
    for (int number = 1; number <= count_nodes(mesh); ++number)
    {
      const gp_XYZ sight = find_node(mesh, number) - eye;
      // Negative behind the camera, so outside the view
      const double depth = sight.Dot(frame.forward);
      if (std::abs(sight.Dot(frame.right)) > frame.view.X() * depth ||
          std::abs(sight.Dot(frame.upward)) > frame.view.Y() * depth)
      {
        return false;
      }
    }
  }
  return true;
}

// Finds how far from a center the camera shows a set of points.
class FitDistance
{
public:
  FitDistance(const CameraFrame &frame, const gp_Pnt &center) : _frame(frame), _center(center.XYZ())
  {
  }

  void include(const gp_XYZ &point)
  {
    const gp_XYZ reach = point - _center;
    const double nearer = -reach.Dot(_frame.forward);
    const double sight = std::max(std::abs(reach.Dot(_frame.right)) / _frame.view.X(),
                                  std::abs(reach.Dot(_frame.upward)) / _frame.view.Y());
    _distance = std::max(_distance, nearer + (sight * (1.0 + FIT_MARGIN)));
    _front = std::max(_front, nearer);
    _widest = std::max(_widest, sight);
  }

  void include(const std::vector<gp_Pnt> &points)
  {
    for (const gp_Pnt &point : points)
    {
      include(point.XYZ());
    }
  }

  void include(const Mesh &mesh)
  {
    for (int number = 1; number <= count_nodes(mesh); ++number)
    {
      include(find_node(mesh, number));
    }
  }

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
