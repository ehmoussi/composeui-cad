#include "model/model.h"

#include "model/model_edges.h"
#include "model/model_keys.h"

#include <algorithm>
#include <cstddef>
#include <memory>
#include <optional>
#include <utility>
#include <vector>

#include <TopAbs_ShapeEnum.hxx>
#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

CadModel::CadModel(TopoDS_Shape shape, PartList list, MissingShapes missing_shapes,
                   int undefined_references)
    : _shape(std::move(shape)), _parts(std::move(list.parts)), _file(std::move(list.file)),
      _missing_shapes(std::move(missing_shapes)), _undefined_references(undefined_references),
      _faces(std::make_shared<const ShapeIndex>(list_shapes(_shape, TopAbs_FACE))),
      _face_origins(
          std::make_shared<const FaceOrigins>(_faces->Extent(), std::move(list.face_origins))),
      _part_of_face(static_cast<std::size_t>(_faces->Extent()), NO_PART),
      _parts_of_assembly(_file->assemblies.size()),
      _boundaries(std::make_shared<LazyBoundaries>(_shape, _faces, _face_origins,
                                                   std::move(list.changed_origins)))
{
  for (std::size_t index = 0; index < _parts.size(); ++index)
  {
    add_place(static_cast<int>(index));
    for (const int face : _parts.at(index).faces)
    {
      int &part = _part_of_face.at(static_cast<std::size_t>(face));
      if (part == NO_PART)
      {
        part = static_cast<int>(index);
      }
      else
      {
        _other_parts.emplace_back(face, static_cast<int>(index));
      }
    }
  }
  std::sort(_other_parts.begin(), _other_parts.end());
  std::sort(_parts_by_key.begin(), _parts_by_key.end());
}

std::optional<int> CadModel::part_of_face(int face) const
{
  if (face < 0 || face >= _faces->Extent())
  {
    return std::nullopt;
  }
  const int part = _part_of_face.at(static_cast<std::size_t>(face));
  return part == NO_PART ? std::nullopt : std::optional(part);
}

std::vector<int> CadModel::parts_of_face(int face) const
{
  std::vector<int> parts;
  if (const std::optional<int> first = part_of_face(face))
  {
    parts.push_back(*first);
  }
  const std::vector<int> others = find_values(_other_parts, face);
  parts.insert(parts.end(), others.begin(), others.end());
  return parts;
}

std::vector<int> CadModel::all_parts_of_assembly(int assembly) const
{
  std::vector<int> parts;
  std::vector<int> next = {assembly};
  while (!next.empty())
  {
    const int current = next.back();
    next.pop_back();
    const std::vector<int> &own = parts_of_assembly(current);
    parts.insert(parts.end(), own.begin(), own.end());
    const std::vector<int> &inner =
        _file->assemblies.at(static_cast<std::size_t>(current)).assemblies;
    next.insert(next.end(), inner.begin(), inner.end());
  }
  std::sort(parts.begin(), parts.end());
  return parts;
}

std::vector<int> CadModel::parts_of_faces(const std::vector<int> &faces) const
{
  std::vector<int> parts;
  for (const int face : faces)
  {
    const std::vector<int> found = parts_of_face(face);
    parts.insert(parts.end(), found.begin(), found.end());
  }
  std::sort(parts.begin(), parts.end());
  parts.erase(std::unique(parts.begin(), parts.end()), parts.end());
  return parts;
}

void CadModel::add_place(int number)
{
  const Part &part = _parts.at(static_cast<std::size_t>(number));
  if (part.assembly)
  {
    _parts_of_assembly.at(static_cast<std::size_t>(*part.assembly)).push_back(number);
  }
  if (part.sources.empty())
  {
    _parts_by_key.emplace_back(part.key, number);
  }
  for (const int source : part.sources)
  {
    _parts_by_key.emplace_back(source, number);
  }
}

} // namespace composeui_cad
