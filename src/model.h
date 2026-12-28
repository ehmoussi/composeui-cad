#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

// The number of missing shapes of each type. A type without a missing shape has no entry.
using MissingShapes = std::map<std::string, int>;

// Red, green, and blue, as on the screen (sRGB)
using FileColor = std::array<std::uint8_t, 3>;

// A part of the model, as the file describes it. The numbers of the faces start from 0.
struct Part
{
  std::optional<std::string> name;
  std::vector<std::string> path;
  std::vector<int> faces;
  std::optional<FileColor> color;
  // Of the faces that have another color than the part, or none while the part has one
  std::map<int, std::optional<FileColor>> face_colors;
};

// `_core` creates a model and `_viewer` displays it: they share this type. nanobind finds a type by
// its C++ name in all the extensions of the process, so a namespace keeps it apart from a type of
// the same name in another package.
class CadModel
{
public:
  // Each face belongs to one part.
  CadModel(TopoDS_Shape shape, std::vector<Part> parts, MissingShapes missing_shapes,
           int undefined_references)
      : _shape(std::move(shape)), _parts(std::move(parts)),
        _missing_shapes(std::move(missing_shapes)), _undefined_references(undefined_references)
  {
    std::size_t count = 0;
    for (const Part &part : _parts)
    {
      count += part.faces.size();
    }
    _part_of_face.resize(count);
    for (std::size_t index = 0; index < _parts.size(); ++index)
    {
      for (const int face : _parts.at(index).faces)
      {
        _part_of_face.at(static_cast<std::size_t>(face)) = static_cast<int>(index);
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
  // The part that has this face, or nothing if the model does not have the face
  [[nodiscard]] std::optional<int> part_of_face(int face) const
  {
    if (face < 0 || static_cast<std::size_t>(face) >= _part_of_face.size())
    {
      return std::nullopt;
    }
    return _part_of_face.at(static_cast<std::size_t>(face));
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
  std::vector<int> _part_of_face;
  MissingShapes _missing_shapes;
  int _undefined_references;
};

} // namespace composeui_cad
