#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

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
        _missing_shapes(std::move(missing_shapes)), _undefined_references(undefined_references)
  {
    for (std::size_t index = 0; index < _parts.size(); ++index)
    {
      for (const int face : _parts.at(index).faces)
      {
        _part_of_face.try_emplace(face, static_cast<int>(index));
      }
    }
  }
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return _shape;
  }
  [[nodiscard]] const std::vector<Part> &parts() const
  {
    return _parts;
  }
  // The first part that has this face, or nothing if the model does not have the face
  [[nodiscard]] std::optional<int> part_of_face(int face) const
  {
    const auto part = _part_of_face.find(face);
    return part == _part_of_face.end() ? std::nullopt : std::optional(part->second);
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
  TopoDS_Shape _shape;
  std::vector<Part> _parts;
  std::unordered_map<int, int> _part_of_face;
  MissingShapes _missing_shapes;
  int _undefined_references;
};

} // namespace composeui_cad
