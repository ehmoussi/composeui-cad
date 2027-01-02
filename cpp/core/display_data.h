#pragma once

#include "model/model.h"

#include <array>
#include <cstdint>
#include <vector>

namespace composeui_cad
{

// Three numbers for each point, one after the other: a graphics card reads them without a change.
using FloatPoint = std::array<float, 3>;

// What a viewer without OCCT needs to draw a model, such as the one of a browser. The items have
// the order of their numbers.
struct DisplayData
{
  // The middle of the model. The points start from it: `float` loses the details of a model far
  // from the origin.
  std::array<double, 3> middle{};
  // The corners of the triangles. Each face has its own.
  std::vector<FloatPoint> points;
  // Of the surface at each point, out of the solid, or of the first one that has the face. 32767 is
  // a length of 1.
  std::vector<std::array<std::int16_t, 3>> normals;
  // The places of their corners in `points`, counterclockwise from outside the solid
  std::vector<std::array<std::uint32_t, 3>> triangles;
  // The place of the first triangle of each face, then the number of triangles
  std::vector<std::uint32_t> face_starts;
  // Red, green, blue, and 255, or only 0 for a face without a color in the file
  std::vector<std::array<std::uint8_t, 4>> face_colors;
  // The lines of the edges, which lie exactly on the triangles
  std::vector<FloatPoint> edge_points;
  // The place of the first point of each edge, then the number of points
  std::vector<std::uint32_t> edge_starts;
  // 1 for an edge where the surface continues smoothly, which a viewer does not draw, else 0
  std::vector<std::uint8_t> smooth_edges;
  // The faces of each edge, one edge after the other, and the place of the first one of each
  std::vector<std::uint32_t> edge_faces;
  std::vector<std::uint32_t> edge_face_starts;
  // The points of the vertices
  std::vector<FloatPoint> vertices;
  // The faces of each vertex, in the same way
  std::vector<std::uint32_t> vertex_faces;
  std::vector<std::uint32_t> vertex_face_starts;
};

// It only reads the model, also its triangles: other threads can use them at the same time.
DisplayData make_display_data(const CadModel &model);

} // namespace composeui_cad
