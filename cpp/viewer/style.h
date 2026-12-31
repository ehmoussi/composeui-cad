#pragma once

#include "model/model.h"
#include "model/model_edges.h"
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
#include <tuple>
#include <utility>
#include <vector>

#include <AIS_ColoredDrawer.hxx>
#include <AIS_ColoredShape.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Graphic3d_MaterialAspect.hxx>
#include <Prs3d_Drawer.hxx>
#include <Prs3d_LineAspect.hxx>
#include <Quantity_Color.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>

namespace composeui_cad
{

// Red, green, and blue, from 0 to 1, as the screen shows them.
using Color = std::array<double, 3>;

inline Quantity_Color to_occt_color(const Color &color)
{
  const auto [red, green, blue] = color;
  return {red, green, blue, Quantity_TOC_sRGB};
}

// The share of its color that a face keeps when it turns away from the light, as in the meshes of
// ComposeUI.
inline constexpr double AMBIENT_SHARE = 0.4;

// The faces of a model by their numbers, from 1
using FaceMap = ShapeIndex;

// The numbers of the faces of a group, from 0, and their color.
using FaceGroup = std::pair<std::vector<int>, Color>;

// The numbers of the edges and of the vertices of a group, from 0, and their color
using MarkGroup = std::tuple<std::vector<int>, std::vector<int>, Color>;
inline constexpr std::size_t MARKED_EDGES = 0;
inline constexpr std::size_t MARKED_VERTICES = 1;

// An edge of a group is wider than the others, and a vertex, which has no size, is a larger point.
inline constexpr double MARK_WIDTH_SHARE = 3.0;
inline constexpr double MARK_SIZE_SHARE = 7.0;

struct Style
{
  // Of the model, or of the faces in no group
  Color color = {0.23, 0.43, 0.65};
  bool has_edges = true;
  double edge_width = 1.0;
  Color edge_color = {0.25, 0.25, 0.25};
  // Without a group, the whole model has the color. A face of several groups has the last one's.
  std::vector<FaceGroup> groups;
  // Of the faces in no group: 0 hides them.
  double other_opacity = 1.0;
  // Without a group, whether the model has the colors of its file
  bool has_file_colors = true;
  // Drawn over the edges of the faces
  std::vector<MarkGroup> marks;
};

inline bool is_same(const Style &first, const Style &second)
{
  const auto tie = [](const Style &style) {
    return std::tie(style.color, style.has_edges, style.edge_width, style.edge_color, style.groups,
                    style.other_opacity, style.has_file_colors, style.marks);
  };
  return tie(first) == tie(second);
}

inline bool hides_faces(const Style &style)
{
  return !style.groups.empty() && style.other_opacity <= 0.0;
}

// The faces that have a color in the file, by color
inline std::vector<FaceGroup> find_file_colors(const CadModel &model)
{
  std::map<FileColor, std::vector<int>> faces_of_color;
  for (int face = 0; face < model.faces().Extent(); ++face)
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
    groups.emplace_back(std::move(faces), Color{red / maximum, green / maximum, blue / maximum});
  }
  return groups;
}

// The group whose color each face has, by the number of the face from 0. The faces in no group have
// the number of groups.
inline std::vector<std::size_t> find_groups(const FaceMap &faces, const Style &style)
{
  const std::size_t others = style.groups.size();
  std::vector<std::size_t> group_of_face(static_cast<std::size_t>(faces.Extent()), others);
  for (std::size_t group = 0; group < others; ++group)
  {
    for (const int face : style.groups.at(group).first)
    {
      // A group can name faces that this model does not have.
      if (face >= 0 && face < faces.Extent())
      {
        group_of_face.at(static_cast<std::size_t>(face)) = group;
      }
    }
  }
  return group_of_face;
}

inline void set_color(const Handle(AIS_ColoredShape) & shape, const TopoDS_Compound &part,
                      const Color &color)
{
  shape->SetCustomColor(part, to_occt_color(color));
  // The color also went to the edges.
  shape->CustomAspects(part)->SetFaceBoundaryAspect(shape->Attributes()->FaceBoundaryAspect());
}

inline void apply_file_colors(const Handle(AIS_ColoredShape) & shape, const FaceMap &faces,
                              const std::vector<FaceGroup> &file_colors)
{
  const BRep_Builder builder;
  for (const auto &[numbers, color] : file_colors)
  {
    TopoDS_Compound part;
    builder.MakeCompound(part);
    for (const int face : numbers)
    {
      builder.Add(part, faces(face + 1));
    }
    set_color(shape, part, color);
  }
}

// Give each group its color, and draw the other faces without edges.
inline void apply_groups(const Handle(AIS_ColoredShape) & shape, const FaceMap &faces,
                         const Style &style)
{
  const std::size_t others = style.groups.size();
  const std::vector<std::size_t> group_of_face = find_groups(faces, style);
  const BRep_Builder builder;
  std::vector<TopoDS_Compound> parts(others + 1);
  for (TopoDS_Compound &part : parts)
  {
    builder.MakeCompound(part);
  }
  for (int face = 0; face < faces.Extent(); ++face)
  {
    builder.Add(parts.at(group_of_face.at(static_cast<std::size_t>(face))), faces(face + 1));
  }
  for (std::size_t group = 0; group < others; ++group)
  {
    set_color(shape, parts.at(group), style.groups.at(group).second);
  }
  const Handle(AIS_ColoredDrawer) drawer = shape->CustomAspects(parts.back());
  drawer->SetHidden(style.other_opacity <= 0.0);
  drawer->SetFaceBoundaryDraw(false);
  shape->SetCustomTransparency(parts.back(), 1.0 - style.other_opacity);
}

inline void apply_style(const Handle(AIS_ColoredShape) & shape, const FaceMap &faces,
                        const std::vector<FaceGroup> &file_colors, const Style &style)
{
  Graphic3d_MaterialAspect material(Graphic3d_NameOfMaterial_DEFAULT);
  material.SetAmbientColor(to_occt_color({AMBIENT_SHARE, AMBIENT_SHARE, AMBIENT_SHARE}));
  constexpr double lit_share = 1.0 - AMBIENT_SHARE;
  material.SetDiffuseColor(to_occt_color({lit_share, lit_share, lit_share}));
  material.SetSpecularColor(Quantity_Color(Quantity_NOC_BLACK));
  shape->SetMaterial(material);
  shape->SetColor(to_occt_color(style.color));
  const Handle(Prs3d_Drawer) &drawer = shape->Attributes();
  drawer->SetFaceBoundaryDraw(style.has_edges);
  // The line between two faces that continue each other, such as the two halves of a cylinder, is
  // not an edge that the user sees on the part.
  drawer->SetFaceBoundaryUpperContinuity(GeomAbs_C0);
  drawer->SetFaceBoundaryAspect(make_handle<Prs3d_LineAspect>(to_occt_color(style.edge_color),
                                                              Aspect_TOL_SOLID, style.edge_width));
  shape->ClearCustomAspects();
  if (!style.groups.empty())
  {
    apply_groups(shape, faces, style);
  }
  else if (style.has_file_colors)
  {
    apply_file_colors(shape, faces, file_colors);
  }
}

// Take a number that the model has and that no other group took. A group can name items that this
// model does not have.
inline bool take(const BoundaryIndex &index, int number, std::set<int> &taken)
{
  return index.has(number) && taken.insert(number).second;
}

inline std::vector<std::vector<gp_Pnt>> list_lines(const BoundaryIndex &index,
                                                   const std::vector<int> &edges,
                                                   std::set<int> &taken)
{
  std::vector<std::vector<gp_Pnt>> lines;
  for (const int edge : edges)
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

inline std::vector<gp_Pnt> list_places(const BoundaryIndex &index, const std::vector<int> &vertices,
                                       std::set<int> &taken)
{
  std::vector<gp_Pnt> places;
  for (const int vertex : vertices)
  {
    if (take(index, vertex, taken))
    {
      places.push_back(BRep_Tool::Pnt(TopoDS::Vertex(index.get(vertex))));
    }
  }
  return places;
}

// What the groups draw over the faces. The last group of an edge or a vertex wins.
inline std::vector<Mark> make_marks(LazyBoundaries &lazy, const Style &style)
{
  std::vector<Mark> marks;
  std::set<int> taken_edges;
  std::set<int> taken_vertices;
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
