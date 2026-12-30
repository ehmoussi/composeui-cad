#pragma once

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <NCollection_IndexedMap.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

using ShapeIndex = NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>;

inline ShapeIndex list_shapes(const TopoDS_Shape &shape, TopAbs_ShapeEnum type)
{
  ShapeIndex shapes;
  TopExp::MapShapes(shape, type, shapes);
  return shapes;
}

// The number of missing shapes of each type. A type without a missing shape has no entry.
using MissingShapes = std::map<std::string, int>;

// Red, green, and blue, as on the screen (sRGB)
using FileColor = std::array<std::uint8_t, 3>;

// A part of the model, from the file or from an operation on other parts. The numbers of the faces
// start from 0.
struct Part
{
  std::optional<std::string> name;
  std::vector<std::string> path;
  // In increasing order
  std::vector<int> faces;
  std::optional<FileColor> color;
  // Of the faces that have another color than the part, or none while the part has one
  std::map<int, std::optional<FileColor>> face_colors;
  // The parts of the previous model that an operation made it from
  std::vector<int> sources;
  // At its place in the model
  TopoDS_Shape shape;
};

// `_core` creates a model and `_viewer` displays it: they share this type. nanobind finds a type by
// its C++ name in all the extensions of the process, so a namespace keeps it apart from a type of
// the same name in another package.
class CadModel
{
public:
  // Each face belongs to a part, or to several that share it.
  CadModel(TopoDS_Shape shape, std::vector<Part> parts, MissingShapes missing_shapes,
           int undefined_references)
      : _shape(std::move(shape)), _parts(std::move(parts)),
        _missing_shapes(std::move(missing_shapes)), _undefined_references(undefined_references),
        _faces(std::make_shared<const ShapeIndex>(list_shapes(_shape, TopAbs_FACE))),
        _part_of_face(static_cast<std::size_t>(_faces->Extent()), NO_PART)
  {
    for (std::size_t index = 0; index < _parts.size(); ++index)
    {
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
  }
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return _shape;
  }
  [[nodiscard]] const std::vector<Part> &parts() const
  {
    return _parts;
  }
  // The faces, by their number from 1: OCCT counts from 1
  [[nodiscard]] const ShapeIndex &faces() const
  {
    return *_faces;
  }
  // The same, for a viewer, which can live longer than the model
  [[nodiscard]] const std::shared_ptr<const ShapeIndex> &shared_faces() const
  {
    return _faces;
  }
  // The first part that has this face, or nothing if the model does not have the face
  [[nodiscard]] std::optional<int> part_of_face(int face) const
  {
    if (face < 0 || face >= _faces->Extent())
    {
      return std::nullopt;
    }
    const int part = _part_of_face.at(static_cast<std::size_t>(face));
    return part == NO_PART ? std::nullopt : std::optional(part);
  }
  // All the parts that have this face, in increasing order
  [[nodiscard]] std::vector<int> parts_of_face(int face) const
  {
    std::vector<int> parts;
    if (const std::optional<int> first = part_of_face(face))
    {
      parts.push_back(*first);
    }
    for (auto other =
             std::lower_bound(_other_parts.begin(), _other_parts.end(), std::pair(face, 0));
         other != _other_parts.end() && other->first == face; ++other)
    {
      parts.push_back(other->second);
    }
    return parts;
  }
  [[nodiscard]] const MissingShapes &missing_shapes() const
  {
    return _missing_shapes;
  }
  [[nodiscard]] int undefined_references() const
  {
    return _undefined_references;
  }

private:
  static constexpr int NO_PART = -1;

  TopoDS_Shape _shape;
  std::vector<Part> _parts;
  MissingShapes _missing_shapes;
  int _undefined_references;
  std::shared_ptr<const ShapeIndex> _faces;
  // The first part of each face
  std::vector<int> _part_of_face;
  // The faces that several parts share, which are few, each with a part after the first one
  std::vector<std::pair<int, int>> _other_parts;
};

} // namespace composeui_cad
