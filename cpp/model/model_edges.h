#pragma once

#include "model/model_keys.h"

#include <algorithm>
#include <atomic>
#include <cstddef>
#include <memory>
#include <mutex>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <BRep_Tool.hxx>
#include <NCollection_IndexedMap.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Vertex.hxx>

namespace composeui_cad
{

using ShapeIndex = NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher>;

inline ShapeIndex list_shapes(const TopoDS_Shape &shape, TopAbs_ShapeEnum type)
{
  ShapeIndex shapes;
  TopExp::MapShapes(shape, type, shapes);
  return shapes;
}

// The edges of a shape. It omits those that OCCT adds where a surface shrinks to a point, such as
// the pole of a sphere: they have no length and no curve.
inline ShapeIndex list_edges(const TopoDS_Shape &shape)
{
  ShapeIndex edges;
  for (const TopoDS_Shape &edge : list_shapes(shape, TopAbs_EDGE))
  {
    if (!BRep_Tool::Degenerated(TopoDS::Edge(edge)))
    {
      edges.Add(edge);
    }
  }
  return edges;
}

inline ShapeIndex list_vertices(const TopoDS_Shape &shape)
{
  return list_shapes(shape, TopAbs_VERTEX);
}

// The ends of an edge: one if it is closed, or none if it is infinite
inline ShapeIndex list_ends(const TopoDS_Edge &edge)
{
  ShapeIndex ends;
  for (const TopoDS_Vertex &vertex : {TopExp::FirstVertex(edge), TopExp::LastVertex(edge)})
  {
    if (!vertex.IsNull())
    {
      ends.Add(vertex);
    }
  }
  return ends;
}

// The places in the file of edges or vertices, by their number in the model from 0. One that two
// others became has several. One that an operation created has none.
using BoundaryOrigins = std::vector<std::pair<BoundaryOrigin, int>>;

// All the edges of a model, or all its vertices
class BoundaryIndex
{
public:
  BoundaryIndex(ShapeIndex shapes, BoundaryOrigins origins)
      : _shapes(std::move(shapes)), _origins(std::move(origins)),
        _keys(static_cast<std::size_t>(_shapes.Extent()))
  {
    std::sort(_origins.begin(), _origins.end());
    // The smallest origin gives the key, as for a face.
    for (auto pair = _origins.rbegin(); pair != _origins.rend(); ++pair)
    {
      _keys.at(static_cast<std::size_t>(pair->second)) = pair->first;
    }
  }
  [[nodiscard]] int size() const
  {
    return _shapes.Extent();
  }
  [[nodiscard]] bool has(int number) const
  {
    return number >= 0 && number < size();
  }
  [[nodiscard]] const TopoDS_Shape &get(int number) const
  {
    return _shapes(number + 1);
  }
  // The numbers of those of these shapes that are in the model, in the same order
  [[nodiscard]] std::vector<int> find_numbers(const ShapeIndex &shapes) const
  {
    std::vector<int> numbers;
    numbers.reserve(static_cast<std::size_t>(shapes.Extent()));
    for (const TopoDS_Shape &shape : shapes)
    {
      if (const int index = _shapes.FindIndex(shape); index > 0)
      {
        numbers.push_back(index - 1);
      }
    }
    return numbers;
  }
  [[nodiscard]] const std::optional<BoundaryOrigin> &key(int number) const
  {
    return _keys.at(static_cast<std::size_t>(number));
  }
  [[nodiscard]] std::vector<int> find(const BoundaryOrigin &origin) const
  {
    return find_values(_origins, origin);
  }
  [[nodiscard]] std::vector<std::vector<BoundaryOrigin>> list_origins() const
  {
    std::vector<std::vector<BoundaryOrigin>> origins(_keys.size());
    for (const auto &[origin, number] : _origins)
    {
      origins.at(static_cast<std::size_t>(number)).push_back(origin);
    }
    return origins;
  }

private:
  ShapeIndex _shapes;
  BoundaryOrigins _origins;
  std::vector<std::optional<BoundaryOrigin>> _keys;
};

// The places of the edges, or of the vertices, in a model that comes directly from a file. Each one
// takes its rank in the first of its faces. One that is in no face has its rank among these.
template <typename List>
BoundaryOrigins find_file_origins(const ShapeIndex &faces, const std::vector<FaceOrigin> &face_keys,
                                  const ShapeIndex &shapes, const List &list)
{
  std::vector<std::optional<BoundaryOrigin>> places(static_cast<std::size_t>(shapes.Extent()));
  for (int face = 1; face <= faces.Extent(); ++face)
  {
    int rank = 0;
    for (const TopoDS_Shape &shape : list(faces(face)))
    {
      ++rank;
      const BoundaryOrigin origin{face_keys.at(static_cast<std::size_t>(face) - 1), rank};
      std::optional<BoundaryOrigin> &place =
          places.at(static_cast<std::size_t>(shapes.FindIndex(shape)) - 1);
      if (!place || origin < *place)
      {
        place = origin;
      }
    }
  }
  BoundaryOrigins origins;
  origins.reserve(places.size());
  int free_rank = 0;
  for (std::size_t number = 0; number < places.size(); ++number)
  {
    const std::optional<BoundaryOrigin> &place = places.at(number);
    origins.emplace_back(place ? *place : BoundaryOrigin{NO_FACE, ++free_rank},
                         static_cast<int>(number));
  }
  return origins;
}

// What an operation knows of the edges and vertices of its new model
struct ChangedOrigins
{
  BoundaryOrigins edges;
  BoundaryOrigins vertices;
};

// The edges and vertices of a model, and what they touch
class Boundaries
{
public:
  // `changed` is for a model that an operation made: the ranks in its faces are not those of the
  // file.
  Boundaries(const TopoDS_Shape &shape, const ShapeIndex &faces,
             const std::vector<FaceOrigin> &face_keys, const std::optional<ChangedOrigins> &changed)
      : _edges(make_index(list_edges(shape), faces, face_keys, list_edges,
                          changed ? &changed->edges : nullptr)),
        _vertices(make_index(list_vertices(shape), faces, face_keys, list_vertices,
                             changed ? &changed->vertices : nullptr))
  {
    for (int face = 0; face < faces.Extent(); ++face)
    {
      for (const int edge : _edges.find_numbers(list_edges(faces(face + 1))))
      {
        _faces_of_edges.emplace_back(edge, face);
      }
      for (const int vertex : _vertices.find_numbers(list_vertices(faces(face + 1))))
      {
        _faces_of_vertices.emplace_back(vertex, face);
      }
    }
    for (int edge = 0; edge < _edges.size(); ++edge)
    {
      for (const int vertex : _vertices.find_numbers(list_ends(TopoDS::Edge(_edges.get(edge)))))
      {
        _edges_of_vertices.emplace_back(vertex, edge);
      }
    }
    std::sort(_faces_of_edges.begin(), _faces_of_edges.end());
    std::sort(_faces_of_vertices.begin(), _faces_of_vertices.end());
    std::sort(_edges_of_vertices.begin(), _edges_of_vertices.end());
  }
  [[nodiscard]] const BoundaryIndex &edges() const
  {
    return _edges;
  }
  [[nodiscard]] const BoundaryIndex &vertices() const
  {
    return _vertices;
  }
  // In increasing order
  [[nodiscard]] std::vector<int> faces_of_edge(int edge) const
  {
    return find_values(_faces_of_edges, edge);
  }
  // An operation can put a vertex inside a face, on none of its edges.
  [[nodiscard]] std::vector<int> faces_of_vertex(int vertex) const
  {
    return find_values(_faces_of_vertices, vertex);
  }
  [[nodiscard]] std::vector<int> edges_of_vertex(int vertex) const
  {
    return find_values(_edges_of_vertices, vertex);
  }

private:
  template <typename List>
  static BoundaryIndex make_index(ShapeIndex shapes, const ShapeIndex &faces,
                                  const std::vector<FaceOrigin> &face_keys, const List &list,
                                  const BoundaryOrigins *changed)
  {
    BoundaryOrigins origins =
        changed == nullptr ? find_file_origins(faces, face_keys, shapes, list) : *changed;
    return {std::move(shapes), std::move(origins)};
  }

  BoundaryIndex _edges;
  BoundaryIndex _vertices;
  // Sorted pairs of an edge or a vertex and one of its faces, and of a vertex and one of its edges
  std::vector<std::pair<int, int>> _faces_of_edges;
  std::vector<std::pair<int, int>> _faces_of_vertices;
  std::vector<std::pair<int, int>> _edges_of_vertices;
};

// The edges and vertices of a model, which the first use lists. It has what it needs for that, so
// it can live longer than the model.
class LazyBoundaries
{
public:
  LazyBoundaries(TopoDS_Shape shape, std::shared_ptr<const ShapeIndex> faces,
                 std::shared_ptr<const std::vector<FaceOrigin>> face_keys,
                 std::optional<ChangedOrigins> changed)
      : _shape(std::move(shape)), _faces(std::move(faces)), _face_keys(std::move(face_keys)),
        _changed(std::move(changed))
  {
  }
  // Several threads can call it.
  [[nodiscard]] const Boundaries &get()
  {
    std::call_once(_once, [&] {
      _value = std::make_unique<const Boundaries>(_shape, *_faces, *_face_keys, _changed);
      _changed.reset();
      _is_ready = true;
    });
    return *_value;
  }
  [[nodiscard]] bool is_ready() const
  {
    return _is_ready;
  }

private:
  TopoDS_Shape _shape;
  std::shared_ptr<const ShapeIndex> _faces;
  std::shared_ptr<const std::vector<FaceOrigin>> _face_keys;
  std::optional<ChangedOrigins> _changed;
  std::once_flag _once;
  std::atomic<bool> _is_ready = false;
  std::unique_ptr<const Boundaries> _value;
};

} // namespace composeui_cad
