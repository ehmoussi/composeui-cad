#pragma once

#include <utility>
#include <vector>

#include <AIS_ColoredShape.hxx>
#include <Prs3d_Presentation.hxx>
#include <PrsMgr_PresentationManager.hxx>
#include <Quantity_Color.hxx>
#include <Standard_Handle.hxx>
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
               const Handle(Prs3d_Presentation) & presentation, int mode) override;

private:
  std::vector<Mark> _marks;
};

} // namespace composeui_cad
