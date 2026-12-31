#pragma once

#include "model/occt_handle.h"

#include <cstddef>
#include <numeric>
#include <utility>
#include <vector>

#include <Standard_Handle.hxx>

#include <AIS_ColoredShape.hxx>
#include <Aspect_TypeOfLine.hxx>
#include <Aspect_TypeOfMarker.hxx>
#include <Graphic3d_ArrayOfPoints.hxx>
#include <Graphic3d_ArrayOfPolylines.hxx>
#include <Graphic3d_AspectLine3d.hxx>
#include <Graphic3d_AspectMarker3d.hxx>
#include <Graphic3d_Group.hxx>
#include <Prs3d_Presentation.hxx>
#include <PrsMgr_PresentationManager.hxx>
#include <Quantity_Color.hxx>
#include <gp_Pnt.hxx>

namespace composeui_cad
{

// Edges and vertices drawn in one color. Sizes are in pixels.
struct Mark
{
  Quantity_Color color;
  double line_width = 1.0;
  double point_size = 1.0;
  // The points of each edge, two at least
  std::vector<std::vector<gp_Pnt>> lines;
  std::vector<gp_Pnt> points;
};

// A shape with marks on some of its edges and vertices. OCCT can color an edge itself, but it draws
// the exact curve, which goes in and out of the triangles.
class MarkedShape : public AIS_ColoredShape
{
public:
  using AIS_ColoredShape::AIS_ColoredShape;

  // They show at the next computation of the shape.
  void set_marks(std::vector<Mark> marks)
  {
    _marks = std::move(marks);
  }

  [[nodiscard]] const std::vector<Mark> &marks() const
  {
    return _marks;
  }

protected:
  void Compute(const Handle(PrsMgr_PresentationManager) & manager,
               const Handle(Prs3d_Presentation) & presentation, const int mode) override
  {
    AIS_ColoredShape::Compute(manager, presentation, mode);
    for (const Mark &mark : _marks)
    {
      add_lines(presentation, mark);
      add_points(presentation, mark);
    }
  }

private:
  static void add_lines(const Handle(Prs3d_Presentation) & presentation, const Mark &mark)
  {
    if (mark.lines.empty())
    {
      return;
    }
    const auto count = std::accumulate(
        mark.lines.begin(), mark.lines.end(), std::size_t{0},
        [](std::size_t sum, const std::vector<gp_Pnt> &line) { return sum + line.size(); });
    const auto lines = make_handle<Graphic3d_ArrayOfPolylines>(static_cast<int>(count),
                                                               static_cast<int>(mark.lines.size()));
    for (const std::vector<gp_Pnt> &line : mark.lines)
    {
      lines->AddBound(static_cast<int>(line.size()));
      for (const gp_Pnt &point : line)
      {
        lines->AddVertex(point);
      }
    }
    const Handle(Graphic3d_Group) group = presentation->NewGroup();
    group->SetPrimitivesAspect(
        make_handle<Graphic3d_AspectLine3d>(mark.color, Aspect_TOL_SOLID, mark.line_width));
    group->AddPrimitiveArray(lines);
  }

  static void add_points(const Handle(Prs3d_Presentation) & presentation, const Mark &mark)
  {
    if (mark.points.empty())
    {
      return;
    }
    const auto points = make_handle<Graphic3d_ArrayOfPoints>(static_cast<int>(mark.points.size()));
    for (const gp_Pnt &point : mark.points)
    {
      points->AddVertex(point);
    }
    const Handle(Graphic3d_Group) group = presentation->NewGroup();
    group->SetPrimitivesAspect(
        make_handle<Graphic3d_AspectMarker3d>(Aspect_TOM_POINT, mark.color, mark.point_size));
    group->AddPrimitiveArray(points);
  }

  std::vector<Mark> _marks;
};

} // namespace composeui_cad
