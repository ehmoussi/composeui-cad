#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <optional>
#include <tuple>
#include <utility>
#include <vector>

#include <Standard_Handle.hxx>

#include <BRepAdaptor_Curve.hxx>
#include <BRep_Tool.hxx>
#include <GeomAbs_Shape.hxx>
#include <Graphic3d_Camera.hxx>
#include <Poly_Polygon3D.hxx>
#include <Poly_PolygonOnTriangulation.hxx>
#include <Poly_Triangulation.hxx>
#include <Precision.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <gp_Pnt.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{

// The points of a line without a polygon: OCCT could not create the triangles of its faces.
inline std::vector<gp_Pnt> list_curve_points(const TopoDS_Edge &edge)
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

// The points of the line that the viewer draws for an edge. They are corners of the triangles of
// its faces, so the line lies exactly on them.
inline std::vector<gp_Pnt> list_points(const TopoDS_Edge &edge)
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

// Whether the surface continues smoothly there: between the two halves of a cylinder, or where the
// side of a full cylinder closes. The viewer does not draw this edge inside a color.
inline bool is_smooth(const TopoDS_Edge &edge)
{
  return BRep_Tool::MaxContinuity(edge) > GeomAbs_C0;
}

// A point of an edge, or a vertex, near a place of the screen
struct NearItem
{
  // From this place, in pixels
  double gap;
  // From the eye, along its direction
  double depth;
  int number;
  gp_Pnt point;
};

// Between two points at the same place of the screen, the one in front comes first. The two halves
// of a circle seen from its side are such points, except for the rounding.
inline bool is_nearer(const NearItem &first, const NearItem &second)
{
  constexpr double same_place = 0.5; // in pixels
  return std::tuple(std::floor(first.gap / same_place), first.depth, first.number) <
         std::tuple(std::floor(second.gap / same_place), second.depth, second.number);
}

// In pixels, from the top left
struct ScreenPlace
{
  std::array<int, 2> screen_size;
  std::array<int, 2> position;
};

// Where a camera with a perspective shows the points of the model, around a place of the screen
class Screen
{
public:
  Screen(const Handle(Graphic3d_Camera) & camera, const ScreenPlace &place)
      : _eye(camera->Eye().XYZ()), _forward(camera->Direction().XYZ()), _upward(camera->Up().XYZ()),
        _right(_forward.Crossed(_upward)), _nearest(camera->Distance() * NEAREST_SHARE)
  {
    const gp_XYZ view = camera->ViewDimensions(1.0); // at a distance of 1 from the eye
    const auto [width, height] = place.screen_size;
    constexpr double half = 0.5;
    _scale_x = width / view.X();
    _scale_y = height / view.Y();
    _x = place.position.front() - (width * half);
    _y = (height * half) - place.position.back();
  }

  [[nodiscard]] std::optional<NearItem> find_vertex(const gp_Pnt &point, int number) const
  {
    const Place place = find_place(point);
    if (place.depth < _nearest)
    {
      return std::nullopt; // behind the eye
    }
    return NearItem{std::hypot(place.x, place.y), place.depth, number, point};
  }

  // For each segment of a line, its nearest point, within `reach` pixels. A face can hide some of
  // them and not the others.
  void add_line(std::vector<NearItem> &items, int number, const std::vector<gp_Pnt> &points,
                double reach) const
  {
    for (std::size_t index = 1; index < points.size(); ++index)
    {
      const auto segment = clip({points.at(index - 1), points.at(index)});
      if (!segment)
      {
        continue;
      }
      if (const NearItem item = find_nearest(*segment, number); item.gap <= reach)
      {
        items.push_back(item);
      }
    }
  }

private:
  // The part of the way from the eye to the point that it looks at, before which nothing shows
  static constexpr double NEAREST_SHARE = 1e-6;

  struct Segment
  {
    gp_Pnt start;
    gp_Pnt end;
  };

  // On the screen, in pixels from the place of the user, and from the eye
  struct Place
  {
    double x;
    double y;
    double depth;
  };

  [[nodiscard]] double find_depth(const gp_Pnt &point) const
  {
    return (point.XYZ() - _eye).Dot(_forward);
  }

  [[nodiscard]] Place find_place(const gp_Pnt &point) const
  {
    const gp_XYZ sight = point.XYZ() - _eye;
    const double depth = find_depth(point);
    return {
        (sight.Dot(_right) / depth * _scale_x) - _x,
        (sight.Dot(_upward) / depth * _scale_y) - _y,
        depth,
    };
  }

  static gp_Pnt find_between(const Segment &segment, double share)
  {
    return segment.start.XYZ() + ((segment.end.XYZ() - segment.start.XYZ()) * share);
  }

  // The part of a segment in front of the eye, from its farthest end
  [[nodiscard]] std::optional<Segment> clip(Segment segment) const
  {
    if (find_depth(segment.start) < find_depth(segment.end))
    {
      std::swap(segment.start, segment.end);
    }
    const double start = find_depth(segment.start);
    const double end = find_depth(segment.end);
    if (start <= _nearest)
    {
      return std::nullopt;
    }
    if (end < _nearest)
    {
      segment.end = find_between(segment, (start - _nearest) / (start - end));
    }
    return segment;
  }

  [[nodiscard]] NearItem find_nearest(const Segment &segment, int number) const
  {
    const Place start = find_place(segment.start);
    const Place end = find_place(segment.end);
    const double run_x = end.x - start.x;
    const double run_y = end.y - start.y;
    const double square = (run_x * run_x) + (run_y * run_y);
    // As a share of the way on the screen. A segment that points to the eye is one place there,
    // where the eye sees its nearest end.
    const double along =
        square == 0.0 ? 1.0
                      : std::clamp(-((start.x * run_x) + (start.y * run_y)) / square, 0.0, 1.0);
    // The perspective makes the far half of a segment shorter on the screen.
    const double share =
        along * start.depth / ((along * start.depth) + ((1.0 - along) * end.depth));
    return {
        std::hypot(start.x + (run_x * along), start.y + (run_y * along)),
        start.depth + ((end.depth - start.depth) * share),
        number,
        find_between(segment, share),
    };
  }

  gp_XYZ _eye;
  gp_XYZ _forward;
  gp_XYZ _upward;
  gp_XYZ _right;
  double _nearest;
  // Pixels for each unit at a distance of 1 from the eye
  double _scale_x = 1.0;
  double _scale_y = 1.0;
  // The place of the user, from the center of the screen
  double _x = 0.0;
  double _y = 0.0;
};

} // namespace composeui_cad
