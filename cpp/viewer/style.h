#pragma once

#include "model/model.h"
#include "model/model_edges.h"
#include "viewer/marked_shape.h"

#include <array>
#include <tuple>
#include <vector>

#include <AIS_ColoredShape.hxx>
#include <Quantity_Color.hxx>

namespace composeui_cad
{

// Red, green, and blue, from 0 to 1, as the screen shows them.
using Color = std::array<double, 3>;

inline Quantity_Color to_occt_color(const Color &color)
{
  const auto [red, green, blue] = color;
  return {red, green, blue, Quantity_TOC_sRGB};
}

// The faces of a model by their numbers, from 1
using FaceMap = ShapeIndex;

// Faces by their numbers, from 0, and their color
struct FaceGroup
{
  std::vector<int> faces;
  Color color;
};

inline bool operator==(const FaceGroup &first, const FaceGroup &second)
{
  return first.faces == second.faces && first.color == second.color;
}

// Edges and vertices by their numbers, from 0, and their color
struct MarkGroup
{
  std::vector<int> edges;
  std::vector<int> vertices;
  Color color;
};

inline bool operator==(const MarkGroup &first, const MarkGroup &second)
{
  return first.edges == second.edges && first.vertices == second.vertices &&
         first.color == second.color;
}

inline constexpr Color MODEL_COLOR = {0.23, 0.43, 0.65};
inline constexpr Color EDGE_COLOR = {0.25, 0.25, 0.25};

struct Style
{
  // Of the model, or of the faces in no group
  Color color = MODEL_COLOR;
  bool has_edges = true;
  double edge_width = 1.0;
  Color edge_color = EDGE_COLOR;
  // Without a group, the whole model has the color. A face of several groups has the last one's.
  std::vector<FaceGroup> groups;
  // Of the faces in no group: 0 hides them.
  double other_opacity = 1.0;
  // Without a group, whether the model has the colors of its file
  bool has_file_colors = true;
  // Drawn over the edges of the faces
  std::vector<MarkGroup> marks;
};

inline bool operator==(const Style &first, const Style &second)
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
std::vector<FaceGroup> find_file_colors(const CadModel &model);

// Whether the style shows each face, by its number from 0
std::vector<bool> list_shown_faces(const FaceMap &faces, const Style &style);

// Give a shape the colors and the edges of a style. They show at its next computation.
void apply_style(AIS_ColoredShape &shape, const FaceMap &faces,
                 const std::vector<FaceGroup> &file_colors, const Style &style);

// What the groups draw over the faces. The last group of an edge or a vertex wins.
std::vector<Mark> make_marks(LazyBoundaries &lazy, const Style &style);

} // namespace composeui_cad
