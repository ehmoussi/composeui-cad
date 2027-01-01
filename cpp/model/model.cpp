#include "model/model.h"

#include "model/model_edges.h"
#include "model/model_history.h"
#include "model/model_keys.h"
#include "model/number.h"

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
      _faces(std::make_shared<const FaceShapes>(list_shapes(_shape, TopAbs_FACE))),
      _face_origins(
          std::make_shared<const FaceOrigins>(_faces->size(), std::move(list.face_origins))),
      _part_of_face(static_cast<std::size_t>(_faces->size())),
      _parts_of_assembly(_file->assemblies.size()),
      _boundaries(std::make_shared<LazyBoundaries>(_shape, _faces, _face_origins,
                                                   std::move(list.changed_origins))),
      _history(std::move(list.history))
{
  for (std::size_t index = 0; index < _parts.size(); ++index)
  {
    const auto number = PartNumber::at(index);
    add_place(number);
    for (const FaceNumber face : _parts.at(index).faces)
    {
      std::optional<PartNumber> &part = _part_of_face.at(face.index());
      if (part)
      {
        _other_parts.push_back({face, number});
      }
      else
      {
        part = number;
      }
    }
  }
  std::sort(_other_parts.begin(), _other_parts.end());
  std::sort(_parts_by_key.begin(), _parts_by_key.end());
}

std::optional<PartNumber> CadModel::part_of_face(FaceNumber face) const
{
  return _faces->has(face) ? _part_of_face.at(face.index()) : std::nullopt;
}

std::vector<PartNumber> CadModel::parts_of_face(FaceNumber face) const
{
  std::vector<PartNumber> parts;
  if (const std::optional<PartNumber> first = part_of_face(face))
  {
    parts.push_back(*first);
  }
  const std::vector<PartNumber> others = find_values(_other_parts, face);
  parts.insert(parts.end(), others.begin(), others.end());
  return parts;
}

std::vector<PartNumber> CadModel::all_parts_of_assembly(AssemblyNumber assembly) const
{
  std::vector<PartNumber> parts;
  std::vector<AssemblyNumber> next = {assembly};
  while (!next.empty())
  {
    const AssemblyNumber current = next.back();
    next.pop_back();
    const std::vector<PartNumber> &own = parts_of_assembly(current);
    parts.insert(parts.end(), own.begin(), own.end());
    const std::vector<AssemblyNumber> &inner = _file->assemblies.at(current.index()).assemblies;
    next.insert(next.end(), inner.begin(), inner.end());
  }
  std::sort(parts.begin(), parts.end());
  return parts;
}

std::vector<PartNumber> CadModel::parts_of_faces(const std::vector<FaceNumber> &faces) const
{
  std::vector<PartNumber> parts;
  for (const FaceNumber face : faces)
  {
    const std::vector<PartNumber> found = parts_of_face(face);
    parts.insert(parts.end(), found.begin(), found.end());
  }
  std::sort(parts.begin(), parts.end());
  parts.erase(std::unique(parts.begin(), parts.end()), parts.end());
  return parts;
}

void CadModel::add_place(PartNumber number)
{
  const Part &part = _parts.at(number.index());
  if (part.assembly)
  {
    _parts_of_assembly.at(part.assembly->index()).push_back(number);
  }
  if (part.sources.empty())
  {
    _parts_by_key.push_back({part.key, number});
  }
  for (const FilePartNumber source : part.sources)
  {
    _parts_by_key.push_back({source, number});
  }
}

} // namespace composeui_cad
