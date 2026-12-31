#pragma once

#include "model/model_keys.h"
#include "model/number.h"

#include <atomic>
#include <cstddef>
#include <memory>
#include <mutex>
#include <optional>
#include <utility>
#include <vector>

#include <NCollection_IndexedMap.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopTools_ShapeMapHasher.hxx>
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

// All the faces of a model, all its edges, or all its vertices, by their number. OCCT counts them
// from 1: only this class knows it.
template <typename ItemNumber> class ItemShapes
{
public:
  ItemShapes() = default;
  explicit ItemShapes(ShapeIndex shapes) : _shapes(std::move(shapes))
  {
  }
  [[nodiscard]] int size() const
  {
    return _shapes.Extent();
  }
  [[nodiscard]] bool has(ItemNumber number) const
  {
    return number.value() >= 0 && number.value() < size();
  }
  [[nodiscard]] const TopoDS_Shape &get(ItemNumber number) const
  {
    return _shapes(number.value() + 1);
  }
  [[nodiscard]] std::optional<ItemNumber> find(const TopoDS_Shape &shape) const
  {
    const int index = _shapes.FindIndex(shape);
    return index == 0 ? std::nullopt : std::optional(ItemNumber(index - 1));
  }
  // The numbers of those of these shapes that are in the model, in the same order
  [[nodiscard]] std::vector<ItemNumber> find_numbers(const ShapeIndex &shapes) const
  {
    std::vector<ItemNumber> numbers;
    numbers.reserve(static_cast<std::size_t>(shapes.Extent()));
    for (const TopoDS_Shape &shape : shapes)
    {
      if (const std::optional<ItemNumber> number = find(shape))
      {
        numbers.push_back(*number);
      }
    }
    return numbers;
  }
  [[nodiscard]] const ShapeIndex &shapes() const
  {
    return _shapes;
  }

private:
  ShapeIndex _shapes;
};

using FaceShapes = ItemShapes<FaceNumber>;

// All the edges of a model, or all its vertices, with their places in the file
template <typename ItemNumber> class BoundaryIndex : public ItemShapes<ItemNumber>
{
public:
  using Origins = OriginIndex<BoundaryOrigin, ItemNumber>;

  BoundaryIndex(ItemShapes<ItemNumber> shapes, typename Origins::Pairs origins)
      : ItemShapes<ItemNumber>(std::move(shapes)), _origins(this->size(), std::move(origins))
  {
  }
  [[nodiscard]] const Origins &origins() const
  {
    return _origins;
  }

private:
  Origins _origins;
};

using EdgeIndex = BoundaryIndex<EdgeNumber>;

using VertexIndex = BoundaryIndex<VertexNumber>;

// What an operation knows of the edges and vertices of its new model
struct ChangedOrigins
{
  EdgeOrigins::Pairs edges;
  VertexOrigins::Pairs vertices;
};

// The edges and vertices of a model, and what they touch
class Boundaries
{
public:
  // `changed` is for a model that an operation made: the ranks in its faces are not those of the
  // file.
  Boundaries(const TopoDS_Shape &shape, const FaceShapes &faces, const FaceOrigins &face_origins,
             const std::optional<ChangedOrigins> &changed);
  [[nodiscard]] const EdgeIndex &edges() const
  {
    return _edges;
  }
  [[nodiscard]] const VertexIndex &vertices() const
  {
    return _vertices;
  }
  // In increasing order
  [[nodiscard]] std::vector<FaceNumber> faces_of_edge(EdgeNumber edge) const
  {
    return find_values(_faces_of_edges, edge);
  }
  // An operation can put a vertex inside a face, on none of its edges.
  [[nodiscard]] std::vector<FaceNumber> faces_of_vertex(VertexNumber vertex) const
  {
    return find_values(_faces_of_vertices, vertex);
  }
  [[nodiscard]] std::vector<EdgeNumber> edges_of_vertex(VertexNumber vertex) const
  {
    return find_values(_edges_of_vertices, vertex);
  }

private:
  EdgeIndex _edges;
  VertexIndex _vertices;
  // Sorted pairs of an edge or a vertex and one of its faces, and of a vertex and one of its edges
  std::vector<std::pair<EdgeNumber, FaceNumber>> _faces_of_edges;
  std::vector<std::pair<VertexNumber, FaceNumber>> _faces_of_vertices;
  std::vector<std::pair<VertexNumber, EdgeNumber>> _edges_of_vertices;
};

// The edges and vertices of a model, which the first use lists. It has what it needs for that, so
// it can live longer than the model.
class LazyBoundaries
{
public:
  LazyBoundaries(TopoDS_Shape shape, std::shared_ptr<const FaceShapes> faces,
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
  std::shared_ptr<const FaceShapes> _faces;
  std::shared_ptr<const FaceOrigins> _face_origins;
  std::optional<ChangedOrigins> _changed;
  std::once_flag _once;
  std::atomic<bool> _is_ready = false;
  std::unique_ptr<const Boundaries> _value;
};

} // namespace composeui_cad
