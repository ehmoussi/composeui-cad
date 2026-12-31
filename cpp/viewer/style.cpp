#include "viewer/style.h"

#include "model/model.h"
#include "model/model_edges.h"
#include "model/number.h"
#include "model/occt_handle.h"
#include "model/part_faces.h"
#include "viewer/marked_shape.h"
#include "viewer/near_items.h"

#include <algorithm>
#include <array>
#include <cstddef>
#include <map>
#include <optional>
#include <set>
#include <utility>
#include <vector>

#include <AIS_ColoredDrawer.hxx>
#include <AIS_ColoredShape.hxx>
#include <Aspect_TypeOfLine.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <GeomAbs_Shape.hxx>
#include <Graphic3d_MaterialAspect.hxx>
#include <Graphic3d_NameOfMaterial.hxx>
#include <Prs3d_Drawer.hxx>
#include <Prs3d_LineAspect.hxx>
#include <Quantity_Color.hxx>
#include <Quantity_NameOfColor.hxx>
#include <Standard_Handle.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>

namespace composeui_cad
{
namespace
{

// The share of its color that a face keeps when it turns away from the light, as in the meshes of
// ComposeUI.
constexpr double AMBIENT_SHARE = 0.4;

// An edge of a group is wider than the others, and a vertex, which has no size, is a larger point.
constexpr double MARK_WIDTH_SHARE = 3.0;
constexpr double MARK_SIZE_SHARE = 7.0;

// The group whose color each face has, in the order of the numbers of the faces. The faces in no
// group have the number of groups.
std::vector<std::size_t> find_groups(const FaceShapes &faces, const Style &style)
{
  const std::size_t others = style.groups.size();
  std::vector<std::size_t> group_of_face(static_cast<std::size_t>(faces.size()), others);
  for (std::size_t group = 0; group < others; ++group)
  {
    for (const FaceNumber face : style.groups.at(group).faces)
    {
      // A group can name faces that this model does not have.
      if (faces.has(face))
      {
        group_of_face.at(face.index()) = group;
      }
    }
  }
  return group_of_face;
}

void set_color(AIS_ColoredShape &shape, const TopoDS_Compound &part, const Color &color)
{
  shape.SetCustomColor(part, to_occt_color(color));
  // The color also went to the edges.
  shape.CustomAspects(part)->SetFaceBoundaryAspect(shape.Attributes()->FaceBoundaryAspect());
}

void apply_file_colors(AIS_ColoredShape &shape, const FaceShapes &faces,
                       const std::vector<FaceGroup> &file_colors)
{
  const BRep_Builder builder;
  for (const auto &[numbers, color] : file_colors)
  {
    TopoDS_Compound part;
    builder.MakeCompound(part);
    for (const FaceNumber face : numbers)
    {
      builder.Add(part, faces.get(face));
    }
    set_color(shape, part, color);
  }
}

// Give each group its color, and draw the other faces without edges.
void apply_groups(AIS_ColoredShape &shape, const FaceShapes &faces, const Style &style)
{
  const std::size_t others = style.groups.size();
  const std::vector<std::size_t> group_of_face = find_groups(faces, style);
  const BRep_Builder builder;
  std::vector<TopoDS_Compound> parts(others + 1);
  for (TopoDS_Compound &part : parts)
  {
    builder.MakeCompound(part);
  }
  for (FaceNumber face; faces.has(face); ++face)
  {
    builder.Add(parts.at(group_of_face.at(face.index())), faces.get(face));
  }
  for (std::size_t group = 0; group < others; ++group)
  {
    set_color(shape, parts.at(group), style.groups.at(group).color);
  }
  const Handle(AIS_ColoredDrawer) drawer = shape.CustomAspects(parts.back());
  drawer->SetHidden(style.other_opacity <= 0.0);
  drawer->SetFaceBoundaryDraw(false);
  shape.SetCustomTransparency(parts.back(), 1.0 - style.other_opacity);
}

Graphic3d_MaterialAspect make_material()
{
  Graphic3d_MaterialAspect material(Graphic3d_NameOfMaterial_DEFAULT);
  material.SetAmbientColor(to_occt_color({AMBIENT_SHARE, AMBIENT_SHARE, AMBIENT_SHARE}));
  constexpr double lit_share = 1.0 - AMBIENT_SHARE;
  material.SetDiffuseColor(to_occt_color({lit_share, lit_share, lit_share}));
  material.SetSpecularColor(Quantity_Color(Quantity_NOC_BLACK));
  return material;
}

// Take a number that the model has and that no other group took. A group can name items that this
// model does not have.
template <typename ItemNumber>
bool take(const ItemShapes<ItemNumber> &shapes, ItemNumber number, std::set<ItemNumber> &taken)
{
  return shapes.has(number) && taken.insert(number).second;
}

std::vector<std::vector<gp_Pnt>> list_lines(const EdgeIndex &index,
                                            const std::vector<EdgeNumber> &edges,
                                            std::set<EdgeNumber> &taken)
{
  std::vector<std::vector<gp_Pnt>> lines;
  for (const EdgeNumber edge : edges)
  {
    if (take(index, edge, taken))
    {
      lines.push_back(list_points(TopoDS::Edge(index.get(edge))));
    }
  }
  lines.erase(std::remove_if(lines.begin(), lines.end(),
                             [](const std::vector<gp_Pnt> &line) { return line.empty(); }),
              lines.end());
  return lines;
}

std::vector<gp_Pnt> list_places(const VertexIndex &index, const std::vector<VertexNumber> &vertices,
                                std::set<VertexNumber> &taken)
{
  std::vector<gp_Pnt> places;
  for (const VertexNumber vertex : vertices)
  {
    if (take(index, vertex, taken))
    {
      places.push_back(BRep_Tool::Pnt(TopoDS::Vertex(index.get(vertex))));
    }
  }
  return places;
}

} // namespace

std::vector<FaceGroup> find_file_colors(const CadModel &model)
{
  std::map<FileColor, std::vector<FaceNumber>> faces_of_color;
  for (FaceNumber face; model.faces().has(face); ++face)
  {
    if (const auto color = find_shown_color(model, face))
    {
      faces_of_color[*color].push_back(face);
    }
  }
  std::vector<FaceGroup> groups;
  constexpr double maximum = 255.0;
  for (auto &[color, faces] : faces_of_color)
  {
    const auto [red, green, blue] = color;
    groups.push_back({std::move(faces), {red / maximum, green / maximum, blue / maximum}});
  }
  return groups;
}

std::vector<bool> list_shown_faces(const FaceShapes &faces, const Style &style)
{
  const std::vector<std::size_t> group_of_face = find_groups(faces, style);
  std::vector<bool> shown(group_of_face.size(), true);
  if (hides_faces(style))
  {
    std::transform(group_of_face.begin(), group_of_face.end(), shown.begin(),
                   [&](std::size_t group) { return group < style.groups.size(); });
  }
  return shown;
}

void apply_style(AIS_ColoredShape &shape, const FaceShapes &faces,
                 const std::vector<FaceGroup> &file_colors, const Style &style)
{
  shape.SetMaterial(make_material());
  shape.SetColor(to_occt_color(style.color));
  const Handle(Prs3d_Drawer) &drawer = shape.Attributes();
  drawer->SetFaceBoundaryDraw(style.has_edges);
  // The line between two faces that continue each other, such as the two halves of a cylinder, is
  // not an edge that the user sees on the part.
  drawer->SetFaceBoundaryUpperContinuity(GeomAbs_C0);
  drawer->SetFaceBoundaryAspect(make_handle<Prs3d_LineAspect>(to_occt_color(style.edge_color),
                                                              Aspect_TOL_SOLID, style.edge_width));
  shape.ClearCustomAspects();
  if (!style.groups.empty())
  {
    apply_groups(shape, faces, style);
  }
  else if (style.has_file_colors)
  {
    apply_file_colors(shape, faces, file_colors);
  }
}

std::vector<Mark> make_marks(LazyBoundaries &lazy, const Style &style)
{
  std::vector<Mark> marks;
  std::set<EdgeNumber> taken_edges;
  std::set<VertexNumber> taken_vertices;
  for (auto group = style.marks.rbegin(); group != style.marks.rend(); ++group)
  {
    const auto &[edges, vertices, color] = *group;
    // Only here: a model without a mark does not need the list of its edges.
    const Boundaries &boundaries = lazy.get();
    Mark mark;
    mark.color = to_occt_color(color);
    mark.line_width = style.edge_width * MARK_WIDTH_SHARE;
    mark.point_size = style.edge_width * MARK_SIZE_SHARE;
    mark.lines = list_lines(boundaries.edges(), edges, taken_edges);
    mark.points = list_places(boundaries.vertices(), vertices, taken_vertices);
    marks.push_back(std::move(mark));
  }
  std::reverse(marks.begin(), marks.end()); // The last group is drawn over the others.
  return marks;
}

} // namespace composeui_cad
