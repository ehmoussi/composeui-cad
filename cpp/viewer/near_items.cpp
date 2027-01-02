#include "viewer/near_items.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <optional>
#include <utility>
#include <vector>

#include <Graphic3d_Camera.hxx>
#include <Standard_Handle.hxx>
#include <gp_Pnt.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{

Screen::Screen(const Handle(Graphic3d_Camera) & camera, const ScreenPlace &place)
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

std::optional<NearPoint> Screen::find_point(const gp_Pnt &point) const
{
  const Place place = find_place(point);
  if (place.depth < _nearest)
  {
    return std::nullopt;
  }
  return NearPoint{std::hypot(place.x, place.y), place.depth, point};
}

std::vector<NearPoint> Screen::find_line_points(const std::vector<gp_Pnt> &line, double reach) const
{
  std::vector<NearPoint> near;
  for (std::size_t index = 1; index < line.size(); ++index)
  {
    const auto segment = clip({line.at(index - 1), line.at(index)});
    if (!segment)
    {
      continue;
    }
    if (const NearPoint point = find_nearest(*segment); point.gap <= reach)
    {
      near.push_back(point);
    }
  }
  return near;
}

std::optional<Screen::Segment> Screen::clip(Segment segment) const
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

NearPoint Screen::find_nearest(const Segment &segment) const
{
  const Place start = find_place(segment.start);
  const Place end = find_place(segment.end);
  const double run_x = end.x - start.x;
  const double run_y = end.y - start.y;
  const double square = (run_x * run_x) + (run_y * run_y);
  // As a share of the way on the screen. A segment that points to the eye is one place there,
  // where the eye sees its nearest end.
  const double along =
      square == 0.0 ? 1.0 : std::clamp(-((start.x * run_x) + (start.y * run_y)) / square, 0.0, 1.0);
  // The perspective makes the far half of a segment shorter on the screen.
  const double share = along * start.depth / ((along * start.depth) + ((1.0 - along) * end.depth));
  return {
      std::hypot(start.x + (run_x * along), start.y + (run_y * along)),
      start.depth + ((end.depth - start.depth) * share),
      find_between(segment, share),
  };
}

} // namespace composeui_cad
