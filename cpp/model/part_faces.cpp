#include "model/part_faces.h"

#include "model/model.h"
#include "model/model_edges.h"
#include "model/number.h"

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

namespace composeui_cad
{

std::optional<TopoDS_Shape> find_only_solid(const TopoDS_Shape &shape)
{
  const ShapeIndex solids = list_shapes(shape, TopAbs_SOLID);
  if (solids.Extent() != 1 ||
      list_shapes(solids(1), TopAbs_FACE).Extent() != list_shapes(shape, TopAbs_FACE).Extent())
  {
    return std::nullopt;
  }
  return solids(1);
}

TopoDS_Compound make_compound(const std::vector<TopoDS_Shape> &shapes)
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

void set_colors(Part &part, const FaceColors &colors)
{
  const auto find = [&](FaceNumber face) {
    const auto color = colors.find(face);
    return color == colors.end() ? std::nullopt : std::optional(color->second);
  };
  std::map<std::optional<FileColor>, std::size_t> counts;
  for (const FaceNumber face : part.faces)
  {
    ++counts[find(face)];
  }
  part.color =
      std::max_element(counts.begin(), counts.end(), [](const auto &first, const auto &second) {
        return first.second < second.second;
      })->first;
  for (const FaceNumber face : part.faces)
  {
    if (const auto color = find(face); color != part.color)
    {
      part.face_colors[face] = color;
    }
  }
}

} // namespace composeui_cad
