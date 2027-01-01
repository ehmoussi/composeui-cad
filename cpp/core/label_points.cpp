#include "core/label_points.h"

#include "core/part_measures.h"
#include "model/model.h"
#include "model/number.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <optional>
#include <variant>
#include <vector>

#include <BRepAdaptor_Curve.hxx>
#include <BRep_Tool.hxx>
#include <Poly_PolygonOnTriangulation.hxx>
#include <Poly_Triangle.hxx>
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

// The most points of a face, and the most faces of a part. Each point of a label that the model
// hides takes time in each picture.
constexpr std::size_t FACE_POINTS = 6;
constexpr std::size_t PART_FACES = 12;

struct FlatTriangle
{
  std::array<gp_XYZ, 3> corners;
  gp_XYZ center;
  // Its length is twice the area.
  gp_XYZ normal;
};

// The center of a triangle, and how far it is from the points already chosen: the square
struct Spot
{
  gp_XYZ center;
  double distance = std::numeric_limits<double>::max();
};

struct RankedFace
{
  double area = 0.0;
  FaceNumber number;
};

struct Middle
{
  gp_XYZ point;
  double area = 0.0;
};

std::vector<FlatTriangle> list_triangles(const CadModel &model, FaceNumber face)
{
  std::vector<FlatTriangle> triangles;
  TopLoc_Location location;
  const Handle(Poly_Triangulation) mesh =
      BRep_Tool::Triangulation(TopoDS::Face(model.faces().get(face)), location);
  if (mesh.IsNull())
  {
    return triangles;
  }
  const auto find_corner = [&](int node) {
    return mesh->Node(node).Transformed(location.Transformation()).XYZ();
  };
  triangles.reserve(static_cast<std::size_t>(mesh->NbTriangles()));
  for (int number = 1; number <= mesh->NbTriangles(); ++number)
  {
    const Poly_Triangle &triangle = mesh->Triangle(number);
    const std::array<gp_XYZ, 3> corners = {
        find_corner(triangle.Value(1)),
        find_corner(triangle.Value(2)),
        find_corner(triangle.Value(3)),
    };
    const auto &[start, second, third] = corners;
    triangles.push_back({
        corners,
        (start + second + third) / static_cast<double>(corners.size()),
        (second - start).Crossed(third - start),
    });
  }
  return triangles;
}

Middle find_middle(const std::vector<FlatTriangle> &triangles)
{
  Middle middle;
  for (const FlatTriangle &triangle : triangles)
  {
    const double area = triangle.normal.Modulus() / 2.0;
    middle.point += triangle.center * area;
    middle.area += area;
  }
  if (middle.area > 0.0)
  {
    middle.point /= middle.area;
  }
  return middle;
}

// Whether the point is in the plane of the triangle, and inside it
bool has_point(const FlatTriangle &triangle, const gp_XYZ &point)
{
  const double length = triangle.normal.Modulus();
  const auto &[start, second, third] = triangle.corners;
  const auto is_on_inner_side = [&](const gp_XYZ &from, const gp_XYZ &end) {
    return (end - from).Crossed(point - from).Dot(triangle.normal) >= 0.0;
  };
  return length > 0.0 &&
         std::abs((point - start).Dot(triangle.normal)) <= Precision::Confusion() * length &&
         is_on_inner_side(start, second) && is_on_inner_side(second, third) &&
         is_on_inner_side(third, start);
}

// The middle of the face if it is on the face, else the center of the nearest triangle: the middle
// can be in a hole, or on the axis of a cylinder.
gp_XYZ find_center(const std::vector<FlatTriangle> &triangles)
{
  const gp_XYZ middle = find_middle(triangles).point;
  if (std::any_of(triangles.begin(), triangles.end(),
                  [&](const FlatTriangle &triangle) { return has_point(triangle, middle); }))
  {
    return middle;
  }
  const auto find_distance = [&](const FlatTriangle &triangle) {
    return (triangle.center - middle).SquareModulus();
  };
  return std::min_element(triangles.begin(), triangles.end(),
                          [&](const FlatTriangle &first, const FlatTriangle &second) {
                            return find_distance(first) < find_distance(second);
                          })
      ->center;
}

// The center of the face, then others far from one another: a part can hide some of them only.
std::vector<gp_Pnt> list_points(const CadModel &model, FaceNumber face)
{
  const std::vector<FlatTriangle> triangles = list_triangles(model, face);
  std::vector<gp_Pnt> points;
  if (triangles.empty())
  {
    return points;
  }
  points.emplace_back(find_center(triangles));
  std::vector<Spot> spots;
  spots.reserve(triangles.size());
  for (const FlatTriangle &triangle : triangles)
  {
    spots.push_back({triangle.center});
  }
  while (points.size() < FACE_POINTS)
  {
    for (Spot &spot : spots)
    {
      spot.distance = std::min(spot.distance, (spot.center - points.back().XYZ()).SquareModulus());
    }
    const auto farthest =
        std::max_element(spots.begin(), spots.end(), [](const Spot &first, const Spot &second) {
          return first.distance < second.distance;
        });
    if (farthest->distance <= Precision::SquareConfusion())
    {
      break;
    }
    points.emplace_back(farthest->center);
  }
  return points;
}

// The point at a share of the length of the line that the viewer draws for an edge. The point of
// its curve can be just inside the triangles of its faces, which would hide it.
std::optional<gp_Pnt> find_drawn_point(const TopoDS_Edge &edge, double share)
{
  TopLoc_Location location;
  Handle(Poly_PolygonOnTriangulation) polygon;
  Handle(Poly_Triangulation) mesh;
  BRep_Tool::PolygonOnTriangulation(edge, polygon, mesh, location);
  if (polygon.IsNull() || mesh.IsNull())
  {
    return std::nullopt;
  }
  const auto find_node = [&](int index) {
    return mesh->Node(polygon->Node(index)).Transformed(location.Transformation());
  };
  double length = 0.0;
  for (int index = 2; index <= polygon->NbNodes(); ++index)
  {
    length += find_node(index - 1).Distance(find_node(index));
  }
  double rest = length * share;
  for (int index = 2; index <= polygon->NbNodes(); ++index)
  {
    const gp_Pnt start = find_node(index - 1);
    const gp_Pnt end = find_node(index);
    const double step = start.Distance(end);
    if (step > 0.0 && rest <= step)
    {
      return start.XYZ() + ((end.XYZ() - start.XYZ()) * (rest / step));
    }
    rest -= step;
  }
  return std::nullopt;
}

std::optional<gp_Pnt> find_curve_point(const TopoDS_Edge &edge, double share)
{
  double first = 0.0;
  double last = 0.0;
  BRep_Tool::Range(edge, first, last);
  if (!BRep_Tool::IsGeometric(edge) || Precision::IsInfinite(first) || Precision::IsInfinite(last))
  {
    return std::nullopt;
  }
  return BRepAdaptor_Curve(edge).Value(first + ((last - first) * share));
}

std::vector<gp_Pnt> list_points(const CadModel &model, EdgeNumber number)
{
  const TopoDS_Edge edge = TopoDS::Edge(model.boundaries().edges().get(number));
  std::vector<gp_Pnt> points;
  for (const double share : {0.5, 0.25, 0.75})
  {
    std::optional<gp_Pnt> point = find_drawn_point(edge, share);
    if (!point)
    {
      point = find_curve_point(edge, share);
    }
    if (point)
    {
      points.push_back(*point);
    }
  }
  return points;
}

std::vector<gp_Pnt> list_points(const CadModel &model, VertexNumber vertex)
{
  return {BRep_Tool::Pnt(TopoDS::Vertex(model.boundaries().vertices().get(vertex)))};
}

// The centers of its largest faces, then their other points
std::vector<gp_Pnt> list_points(const CadModel &model, PartNumber part)
{
  std::vector<RankedFace> faces;
  for (const FaceNumber face : model.part(part).faces)
  {
    faces.push_back({find_middle(list_triangles(model, face)).area, face});
  }
  std::stable_sort(
      faces.begin(), faces.end(),
      [](const RankedFace &first, const RankedFace &second) { return first.area > second.area; });
  if (faces.size() > PART_FACES)
  {
    faces.resize(PART_FACES);
  }
  std::vector<gp_Pnt> points;
  std::vector<gp_Pnt> others;
  for (const RankedFace &face : faces)
  {
    const std::vector<gp_Pnt> found = list_points(model, face.number);
    if (!found.empty())
    {
      points.push_back(found.front());
      others.insert(others.end(), found.begin() + 1, found.end());
    }
  }
  points.insert(points.end(), others.begin(), others.end());
  return points;
}

} // namespace

std::vector<gp_Pnt> list_label_points(const CadModel &model, const Measured &item)
{
  return std::visit([&](auto number) { return list_points(model, number); }, item);
}

} // namespace composeui_cad
