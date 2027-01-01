#pragma once

#include "model/model_edges.h"
#include "model/model_history.h"
#include "model/model_keys.h"
#include "model/number.h"

#include <array>
#include <cstdint>
#include <map>
#include <memory>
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

// A part of the model, from the file or from an operation on other parts
struct Part
{
  std::optional<std::string> name;
  std::vector<std::string> path;
  // In increasing order
  std::vector<FaceNumber> faces;
  std::optional<FileColor> color;
  // Of the faces that have another color than the part, or none while the part has one
  std::map<FaceNumber, std::optional<FileColor>> face_colors;
  // The same part in the file, or the first of its sources
  FilePartNumber key;
  // The parts of the file that an operation made it from
  std::vector<FilePartNumber> sources;
  // The assembly that contains it
  std::optional<AssemblyNumber> assembly;
  // At its place in the model
  TopoDS_Shape shape;
};

// The parts of a model, with their places in the file
struct PartList
{
  std::vector<Part> parts;
  std::shared_ptr<const FileStructure> file;
  // The places of the faces in the file. Each face has at least one.
  FaceOrigins::Entries face_origins;
  // Those of the edges and vertices, if an operation made the parts
  std::optional<ChangedOrigins> changed_origins;
  // The earlier models, if an operation made the parts
  ModelHistory history;
};

// `_core` creates a model and `_viewer` displays it: they share this type. nanobind finds a type by
// its C++ name in all the extensions of the process, so a namespace keeps it apart from a type of
// the same name in another package.
class CadModel
{
public:
  // Each face belongs to a part, or to several that share it.
  CadModel(TopoDS_Shape shape, PartList list, MissingShapes missing_shapes,
           int undefined_references);
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return _shape;
  }
  [[nodiscard]] const std::vector<Part> &parts() const
  {
    return _parts;
  }
  [[nodiscard]] const Part &part(PartNumber number) const
  {
    return _parts.at(number.index());
  }
  [[nodiscard]] const FaceShapes &faces() const
  {
    return *_faces;
  }
  // The same, for a viewer, which can live longer than the model
  [[nodiscard]] const std::shared_ptr<const FaceShapes> &shared_faces() const
  {
    return _faces;
  }
  // The first part that has this face, or nothing if the model does not have the face
  [[nodiscard]] std::optional<PartNumber> part_of_face(FaceNumber face) const;
  // All the parts that have this face, in increasing order
  [[nodiscard]] std::vector<PartNumber> parts_of_face(FaceNumber face) const;
  [[nodiscard]] const std::shared_ptr<const FileStructure> &file() const
  {
    return _file;
  }
  // The parts directly in an assembly, in increasing order
  [[nodiscard]] const std::vector<PartNumber> &parts_of_assembly(AssemblyNumber assembly) const
  {
    return _parts_of_assembly.at(assembly.index());
  }
  // All the parts in an assembly, in increasing order
  [[nodiscard]] std::vector<PartNumber> all_parts_of_assembly(AssemblyNumber assembly) const;
  [[nodiscard]] std::string face_key(FaceNumber face) const
  {
    return make_face_key(*_file, get_key_origin(*_face_origins, face));
  }
  // The parts that this one of the file became, in increasing order
  [[nodiscard]] std::vector<PartNumber> find_parts(const std::string &key) const
  {
    const std::optional<FilePartNumber> number = _file->part_keys.find(key);
    return number ? find_values(_parts_by_key, *number) : std::vector<PartNumber>();
  }
  // The same for a face
  [[nodiscard]] std::vector<FaceNumber> find_faces(const std::string &key) const
  {
    const std::optional<FaceOrigin> origin = parse_face_key(*_file, key);
    return origin ? _face_origins->find(*origin) : std::vector<FaceNumber>();
  }
  // The earlier models that this one comes from, which find the items of another model in it
  [[nodiscard]] const ModelHistory &history() const
  {
    return _history;
  }
  // The places of the faces in the file
  [[nodiscard]] const FaceOrigins &face_origins() const
  {
    return *_face_origins;
  }
  // The edges and vertices. The first call lists them: many programs never use them. Several
  // threads can call it.
  [[nodiscard]] const Boundaries &boundaries() const
  {
    return _boundaries->get();
  }
  // The same, for a viewer, which can live longer than the model
  [[nodiscard]] const std::shared_ptr<LazyBoundaries> &shared_boundaries() const
  {
    return _boundaries;
  }
  // Whether `boundaries` only reads them
  [[nodiscard]] bool has_boundaries() const
  {
    return _boundaries->is_ready();
  }
  // The parts that have one of these faces, in increasing order
  [[nodiscard]] std::vector<PartNumber> parts_of_faces(const std::vector<FaceNumber> &faces) const;
  [[nodiscard]] std::vector<PartNumber> parts_of_edge(EdgeNumber edge) const
  {
    return parts_of_faces(boundaries().faces_of_edge(edge));
  }
  [[nodiscard]] std::vector<PartNumber> parts_of_vertex(VertexNumber vertex) const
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
  void add_place(PartNumber number);

  TopoDS_Shape _shape;
  std::vector<Part> _parts;
  std::shared_ptr<const FileStructure> _file;
  MissingShapes _missing_shapes;
  int _undefined_references;
  std::shared_ptr<const FaceShapes> _faces;
  std::shared_ptr<const FaceOrigins> _face_origins;
  // The first part of each face, or none before the constructor finds it
  std::vector<std::optional<PartNumber>> _part_of_face;
  // The faces that several parts share, which are few, each with a part after the first one
  std::vector<Entry<FaceNumber, PartNumber>> _other_parts;
  // The parts of each assembly, by its number
  std::vector<std::vector<PartNumber>> _parts_of_assembly;
  // Sorted, for the searches by key: a part can come from several of the file
  std::vector<Entry<FilePartNumber, PartNumber>> _parts_by_key;
  std::shared_ptr<LazyBoundaries> _boundaries;
  ModelHistory _history;
};

} // namespace composeui_cad
