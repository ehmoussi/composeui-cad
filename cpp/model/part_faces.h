#pragma once

#include "model/model.h"

#include <algorithm>
#include <cstddef>
#include <map>
#include <optional>
#include <vector>

#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Shape.hxx>
#include <XCAFDoc_ShapeTool.hxx>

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
inline std::optional<TopoDS_Shape> find_only_solid(const TopoDS_Shape &shape)
{
  const ShapeIndex solids = list_shapes(shape, TopAbs_SOLID);
  if (solids.Extent() != 1 ||
      list_shapes(solids(1), TopAbs_FACE).Extent() != list_shapes(shape, TopAbs_FACE).Extent())
  {
    return std::nullopt;
  }
  return solids(1);
}

inline TopoDS_Compound make_compound(const std::vector<TopoDS_Shape> &shapes)
{
  const BRep_Builder builder;
  TopoDS_Compound compound;
  builder.MakeCompound(compound);
  for (const TopoDS_Shape &shape : shapes)
  {
    builder.Add(compound, shape);
  }
  return compound;
}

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
inline void set_colors(Part &part, const FaceColors &colors)
{
  const auto find = [&](int face) {
    const auto color = colors.find(face);
    return color == colors.end() ? std::nullopt : std::optional(color->second);
  };
  std::map<std::optional<FileColor>, std::size_t> counts;
  for (const int face : part.faces)
  {
    ++counts[find(face)];
  }
  part.color =
      std::max_element(counts.begin(), counts.end(), [](const auto &first, const auto &second) {
        return first.second < second.second;
      })->first;
  for (const int face : part.faces)
  {
    if (const auto color = find(face); color != part.color)
    {
      part.face_colors[face] = color;
    }
  }
}

// Without this, OCCT names "SOLID" or "COMPOUND" a shape that has no name.
class NamelessShapes
{
public:
  NamelessShapes() : _names_shapes(XCAFDoc_ShapeTool::AutoNaming())
  {
    XCAFDoc_ShapeTool::SetAutoNaming(false);
  }
  ~NamelessShapes()
  {
    XCAFDoc_ShapeTool::SetAutoNaming(_names_shapes);
  }
  NamelessShapes(const NamelessShapes &) = delete;
  NamelessShapes &operator=(const NamelessShapes &) = delete;
  NamelessShapes(NamelessShapes &&) = delete;
  NamelessShapes &operator=(NamelessShapes &&) = delete;

private:
  bool _names_shapes;
};

} // namespace composeui_cad
