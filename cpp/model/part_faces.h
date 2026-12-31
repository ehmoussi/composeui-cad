#pragma once

#include "model/model.h"
#include "model/model_edges.h"

#include <algorithm>
#include <cstddef>
#include <map>
#include <optional>
#include <vector>

#include <BRep_Tool.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

// The color of each face that has one, by the number of the face
using FaceColors = std::map<int, FileColor>;

// Some files give only the triangles of a face.
inline bool has_surfaces(const ShapeIndex &faces)
{
  return std::all_of(faces.begin(), faces.end(), [](const TopoDS_Shape &face) {
    return !BRep_Tool::Surface(TopoDS::Face(face)).IsNull();
  });
}

// The solid of a part that is one, or nothing. The shape of the part can also have curves, which
// belong to no face.
std::optional<TopoDS_Shape> find_only_solid(const TopoDS_Shape &shape);

TopoDS_Compound make_compound(const std::vector<TopoDS_Shape> &shapes);

inline std::optional<FileColor> find_color(const Part &part, int face)
{
  const auto own_color = part.face_colors.find(face);
  return own_color == part.face_colors.end() ? part.color : own_color->second;
}

// The color that the viewer shows: the one of the first part that has the face
inline std::optional<FileColor> find_shown_color(const CadModel &model, int face)
{
  const std::optional<int> part = model.part_of_face(face);
  return part ? find_color(model.parts().at(static_cast<std::size_t>(*part)), face) : std::nullopt;
}

// The part has the color of most of its faces: some programs give the color to each face.
void set_colors(Part &part, const FaceColors &colors);

} // namespace composeui_cad
