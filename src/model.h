#pragma once

#include "model_edges.h"
#include "model_keys.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <TopAbs_ShapeEnum.hxx>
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
  // In increasing order
  std::vector<int> faces;
  std::optional<FileColor> color;
  // Of the faces that have another color than the part, or none while the part has one
  std::map<int, std::optional<FileColor>> face_colors;
  // The place of the part in the file, or of the first of its sources: a number of
  // `FileStructure::part_keys`
  int key = 0;
  // The parts of the file that an operation made it from, in the same way
  std::vector<int> sources;
  // The assembly that contains it
  std::optional<int> assembly;
  // At its place in the model
  TopoDS_Shape shape;
};

// The parts of a model, with their places in the file
struct PartList
{
  std::vector<Part> parts;
  std::shared_ptr<const FileStructure> file;
  // For each face, by its number, those that it comes from
  std::vector<std::pair<int, FaceOrigin>> face_origins;
  // Those of the edges and vertices, if an operation made the parts
  std::optional<ChangedOrigins> changed_origins;
};

// `_core` creates a model and `_viewer` displays it: they share this type. nanobind finds a type by
// its C++ name in all the extensions of the process, so a namespace keeps it apart from a type of
// the same name in another package.
class CadModel
{
public:
  // Each face belongs to a part, or to several that share it.
  CadModel(TopoDS_Shape shape, PartList list, MissingShapes missing_shapes,
           int undefined_references)
      : _shape(std::move(shape)), _parts(std::move(list.parts)), _file(std::move(list.file)),
        _missing_shapes(std::move(missing_shapes)), _undefined_references(undefined_references),
        _faces(std::make_shared<const ShapeIndex>(list_shapes(_shape, TopAbs_FACE))),
        _part_of_face(static_cast<std::size_t>(_faces->Extent()), NO_PART),
        _face_keys(_part_of_face.size(), FaceOrigin{0, 0, 0}),
        _parts_of_assembly(_file->assemblies.size()),
        _boundaries(std::make_shared<LazyBoundaries>())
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
    set_face_origins(list.face_origins);
    _boundaries->changed_origins = std::move(list.changed_origins);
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
    const std::vector<int> others = find_values(_other_parts, face);
    parts.insert(parts.end(), others.begin(), others.end());
    return parts;
  }
  [[nodiscard]] const std::shared_ptr<const FileStructure> &file() const
  {
    return _file;
  }
  // The parts directly in an assembly, in increasing order
  [[nodiscard]] const std::vector<int> &parts_of_assembly(int assembly) const
  {
    return _parts_of_assembly.at(static_cast<std::size_t>(assembly));
  }
  // All the parts in an assembly, in increasing order
  [[nodiscard]] std::vector<int> all_parts_of_assembly(int assembly) const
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
  [[nodiscard]] std::string face_key(int face) const
  {
    return make_face_key(*_file, _face_keys.at(static_cast<std::size_t>(face)));
  }
  // The parts that this one of the file became, in increasing order
  [[nodiscard]] std::vector<int> find_parts(const std::string &key) const
  {
    const std::optional<int> number = _file->part_keys.find(key);
    return number ? find_values(_parts_by_key, *number) : std::vector<int>();
  }
  // The same for a face
  [[nodiscard]] std::vector<int> find_faces(const std::string &key) const
  {
    const std::optional<FaceOrigin> origin = parse_face_key(*_file, key);
    return origin ? find_values(_faces_by_origin, *origin) : std::vector<int>();
  }
  // The origins of each face, by its number, which give the next model its keys
  [[nodiscard]] std::vector<std::vector<FaceOrigin>> list_face_origins() const
  {
    std::vector<std::vector<FaceOrigin>> origins(_face_keys.size());
    for (const auto &[origin, face] : _faces_by_origin)
    {
      origins.at(static_cast<std::size_t>(face)).push_back(origin);
    }
    return origins;
  }
  // The edges and vertices. The first call lists them: many programs never use them. Several
  // threads can call it.
  [[nodiscard]] const Boundaries &boundaries() const
  {
    LazyBoundaries &lazy = *_boundaries;
    std::call_once(lazy.is_ready, [&] {
      lazy.value =
          std::make_unique<const Boundaries>(_shape, *_faces, _face_keys, lazy.changed_origins);
      lazy.changed_origins.reset();
      lazy.is_done = true;
    });
    return *lazy.value;
  }
  // Whether `boundaries` only reads them
  [[nodiscard]] bool has_boundaries() const
  {
    return _boundaries->is_done;
  }
  // The parts that have one of these faces, in increasing order
  [[nodiscard]] std::vector<int> parts_of_faces(const std::vector<int> &faces) const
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
  [[nodiscard]] std::vector<int> parts_of_edge(int edge) const
  {
    return parts_of_faces(boundaries().faces_of_edge(edge));
  }
  [[nodiscard]] std::vector<int> parts_of_vertex(int vertex) const
  {
    return parts_of_faces(boundaries().faces_of_vertex(vertex));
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

  struct LazyBoundaries
  {
    std::once_flag is_ready;
    std::atomic<bool> is_done = false;
    std::optional<ChangedOrigins> changed_origins;
    std::unique_ptr<const Boundaries> value;
  };

  void add_place(int number)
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

  // The smallest origin gives the key: a face that comes from several has the key of the one
  // whose part is first in the file.
  void set_face_origins(const std::vector<std::pair<int, FaceOrigin>> &origins)
  {
    _faces_by_origin.reserve(origins.size());
    for (const auto &[face, origin] : origins)
    {
      _faces_by_origin.emplace_back(origin, face);
    }
    std::sort(_faces_by_origin.begin(), _faces_by_origin.end());
    for (auto pair = _faces_by_origin.rbegin(); pair != _faces_by_origin.rend(); ++pair)
    {
      _face_keys.at(static_cast<std::size_t>(pair->second)) = pair->first;
    }
  }

  TopoDS_Shape _shape;
  std::vector<Part> _parts;
  std::shared_ptr<const FileStructure> _file;
  MissingShapes _missing_shapes;
  int _undefined_references;
  std::shared_ptr<const ShapeIndex> _faces;
  // The first part of each face
  std::vector<int> _part_of_face;
  // The faces that several parts share, which are few, each with a part after the first one
  std::vector<std::pair<int, int>> _other_parts;
  // What gives the key of each face
  std::vector<FaceOrigin> _face_keys;
  // The parts of each assembly, by its number
  std::vector<std::vector<int>> _parts_of_assembly;
  // Sorted, for the searches by key: a part or a face can have several origins
  std::vector<std::pair<int, int>> _parts_by_key;
  std::vector<std::pair<FaceOrigin, int>> _faces_by_origin;
  // A `once_flag` cannot move, and a model can.
  std::shared_ptr<LazyBoundaries> _boundaries;
};

} // namespace composeui_cad
