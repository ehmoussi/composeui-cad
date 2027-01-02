#include "viewer/meshes.h"

#include "model/model_edges.h"
#include "model/number.h"
#include "viewer/style.h"

#include <algorithm>
#include <cmath>
#include <optional>
#include <utility>
#include <vector>

#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <Graphic3d_Camera.hxx>
#include <Poly_Triangulation.hxx>
#include <TopoDS.hxx>
#include <gp_Pnt.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{
namespace
{

int count_nodes(const Mesh &mesh)
{
  return mesh.triangles ? mesh.triangles->NbNodes() : 0;
}

int count_triangles(const Mesh &mesh)
{
  return mesh.triangles ? mesh.triangles->NbTriangles() : 0;
}

gp_XYZ find_node(const Mesh &mesh, int number)
{
  return mesh.triangles->Node(number).Transformed(mesh.location).XYZ();
}

} // namespace

std::vector<Mesh> find_shown_meshes(const FaceShapes &faces, const Style &style)
{
  const std::vector<bool> shown = list_shown_faces(faces, style);
  std::vector<Mesh> meshes;
  for (FaceNumber face; faces.has(face); ++face)
  {
    if (shown.at(face.index()))
    {
      Mesh mesh;
      mesh.triangles = BRep_Tool::Triangulation(TopoDS::Face(faces.get(face)), mesh.location);
      meshes.push_back(std::move(mesh));
    }
  }
  return meshes;
}

std::optional<gp_Pnt> find_gravity_center(const std::vector<Mesh> &meshes)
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

std::vector<gp_XYZ> find_corners(const Bnd_Box &box)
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

CameraFrame find_frame(const Graphic3d_Camera &camera)
{
  const gp_XYZ forward = camera.Direction().XYZ();
  const gp_XYZ upward = camera.Up().XYZ();
  const gp_XYZ view = camera.ViewDimensions(1.0) / 2.0;
  return {forward, upward, forward.Crossed(upward), view};
}

namespace
{

bool is_in_frame(const gp_XYZ &sight, const CameraFrame &frame)
{
  const double depth = sight.Dot(frame.forward); // Negative behind the camera, so outside the view
  return std::abs(sight.Dot(frame.right)) <= frame.view.X() * depth &&
         std::abs(sight.Dot(frame.upward)) <= frame.view.Y() * depth;
}

} // namespace

bool is_in_view(const gp_Pnt &point, const Graphic3d_Camera &camera)
{
  return is_in_frame(point.XYZ() - camera.Eye().XYZ(), find_frame(camera));
}

bool is_whole(const std::vector<Mesh> &meshes, const Graphic3d_Camera &camera)
{
  const gp_XYZ eye = camera.Eye().XYZ();
  const CameraFrame frame = find_frame(camera);
  for (const Mesh &mesh : meshes)
  {
    for (int number = 1; number <= count_nodes(mesh); ++number)
    {
      if (!is_in_frame(find_node(mesh, number) - eye, frame))
      {
        return false;
      }
    }
  }
  return true;
}

void FitDistance::include(const gp_XYZ &point)
{
  const gp_XYZ reach = point - _center;
  const double nearer = -reach.Dot(_frame.forward);
  const double sight = std::max(std::abs(reach.Dot(_frame.right)) / _frame.view.X(),
                                std::abs(reach.Dot(_frame.upward)) / _frame.view.Y());
  _distance = std::max(_distance, nearer + (sight * (1.0 + FIT_MARGIN)));
  _front = std::max(_front, nearer);
  _widest = std::max(_widest, sight);
}

void FitDistance::include(const std::vector<gp_Pnt> &points)
{
  for (const gp_Pnt &point : points)
  {
    include(point.XYZ());
  }
}

void FitDistance::include(const Mesh &mesh)
{
  for (int number = 1; number <= count_nodes(mesh); ++number)
  {
    include(find_node(mesh, number));
  }
}

} // namespace composeui_cad
