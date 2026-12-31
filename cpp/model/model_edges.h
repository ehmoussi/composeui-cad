#pragma once

#include "model/model_keys.h"

#include <atomic>
#include <memory>
#include <mutex>
#include <optional>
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
ShapeIndex list_edges(const TopoDS_Shape &shape);

inline ShapeIndex list_vertices(const TopoDS_Shape &shape)
{
  return list_shapes(shape, TopAbs_VERTEX);
}

// The ends of an edge: one if it is closed, or none if it is infinite
ShapeIndex list_ends(const TopoDS_Edge &edge);

// All the edges of a model, or all its vertices
class BoundaryIndex
{
public:
  BoundaryIndex(ShapeIndex shapes, BoundaryOrigins::Pairs origins)
      : _shapes(std::move(shapes)), _origins(_shapes.Extent(), std::move(origins))
  {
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
  [[nodiscard]] std::vector<int> find_numbers(const ShapeIndex &shapes) const;
  [[nodiscard]] const BoundaryOrigins &origins() const
  {
    return _origins;
  }

private:
  ShapeIndex _shapes;
  BoundaryOrigins _origins;
};

// What an operation knows of the edges and vertices of its new model
struct ChangedOrigins
{
  BoundaryOrigins::Pairs edges;
  BoundaryOrigins::Pairs vertices;
};

// The edges and vertices of a model, and what they touch
class Boundaries
{
public:
  // `changed` is for a model that an operation made: the ranks in its faces are not those of the
  // file.
  Boundaries(const TopoDS_Shape &shape, const ShapeIndex &faces, const FaceOrigins &face_origins,
             const std::optional<ChangedOrigins> &changed);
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
                 std::shared_ptr<const FaceOrigins> face_origins,
                 std::optional<ChangedOrigins> changed)
      : _shape(std::move(shape)), _faces(std::move(faces)), _face_origins(std::move(face_origins)),
        _changed(std::move(changed))
  {
  }
  // Several threads can call it.
  [[nodiscard]] const Boundaries &get();
  [[nodiscard]] bool is_ready() const
  {
    return _is_ready;
  }

private:
  TopoDS_Shape _shape;
  std::shared_ptr<const ShapeIndex> _faces;
  std::shared_ptr<const FaceOrigins> _face_origins;
  std::optional<ChangedOrigins> _changed;
  std::once_flag _once;
  std::atomic<bool> _is_ready = false;
  std::unique_ptr<const Boundaries> _value;
};

} // namespace composeui_cad
