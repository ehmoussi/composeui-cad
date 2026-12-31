#pragma once

#include <array>
#include <cmath>
#include <optional>
#include <tuple>
#include <vector>

#include <BRep_Tool.hxx>
#include <GeomAbs_Shape.hxx>
#include <Graphic3d_Camera.hxx>
#include <Standard_Handle.hxx>
#include <TopoDS_Edge.hxx>
#include <gp_Pnt.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{

// The points of the line that the viewer draws for an edge. They are corners of the triangles of
// its faces, so the line lies exactly on them.
std::vector<gp_Pnt> list_points(const TopoDS_Edge &edge);

// Whether the surface continues smoothly there: between the two halves of a cylinder, or where the
// side of a full cylinder closes. The viewer does not draw this edge inside a color.
inline bool is_smooth(const TopoDS_Edge &edge)
{
  return BRep_Tool::MaxContinuity(edge) > GeomAbs_C0;
}

// A point of the model near a place of the screen
struct NearPoint
{
  // From this place, in pixels
  double gap = 0.0;
  // From the eye, along its direction
  double depth = 0.0;
  gp_Pnt point;
};

// An edge or a vertex near a place of the screen, and its point there
template <typename ItemNumber> struct NearItem
{
  ItemNumber number;
  NearPoint place;
};

// Between two points at the same place of the screen, the one in front comes first. The two halves
// of a circle seen from its side are such points, except for the rounding.
template <typename ItemNumber>
bool is_nearer(const NearItem<ItemNumber> &first, const NearItem<ItemNumber> &second)
{
  constexpr double same_place = 0.5; // in pixels
  return std::tuple(std::floor(first.place.gap / same_place), first.place.depth, first.number) <
         std::tuple(std::floor(second.place.gap / same_place), second.place.depth, second.number);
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
  Screen(const Handle(Graphic3d_Camera) & camera, const ScreenPlace &place);

  // Nothing for a point behind the eye
  [[nodiscard]] std::optional<NearPoint> find_point(const gp_Pnt &point) const;

  // For each segment of a line, its nearest point, within `reach` pixels. A face can hide some of
  // them and not the others.
  [[nodiscard]] std::vector<NearPoint> find_line_points(const std::vector<gp_Pnt> &line,
                                                        double reach) const;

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
  [[nodiscard]] std::optional<Segment> clip(Segment segment) const;

  [[nodiscard]] NearPoint find_nearest(const Segment &segment) const;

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
