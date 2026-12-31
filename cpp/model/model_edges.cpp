#include "model/model_edges.h"

#include "model/model_keys.h"
#include "model/number.h"

#include <algorithm>
#include <atomic>
#include <cstddef>
#include <memory>
#include <mutex>
#include <optional>
#include <utility>
#include <vector>

#include <BRep_Tool.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Vertex.hxx>

namespace composeui_cad
{
namespace
{

// Replace this place with another one that is before it in the file.
void keep_first(std::optional<BoundaryOrigin> &place, const BoundaryOrigin &other)
{
  if (!place || other < *place)
  {
    place = other;
  }
}

// The places of the edges, or of the vertices, in a model that comes directly from a file. Each one
// takes its rank in the first of its faces. One that is in no face has its rank among these.
template <typename ItemNumber, typename List>
typename OriginIndex<BoundaryOrigin, ItemNumber>::Entries find_file_origins(
    const FaceShapes &faces, const FaceOrigins &face_origins, const ItemShapes<ItemNumber> &shapes,
    const List &list)
{
  std::vector<std::optional<BoundaryOrigin>> places(static_cast<std::size_t>(shapes.size()));
  for (FaceNumber face; faces.has(face); ++face)
  {
    const FaceOrigin &face_key = get_key_origin(face_origins, face);
    int rank = 0;
    for (const TopoDS_Shape &shape : list(faces.get(face)))
    {
      ++rank;
      if (const std::optional<ItemNumber> number = shapes.find(shape))
      {
        keep_first(places.at(number->index()), {face_key, rank});
      }
    }
  }
  typename OriginIndex<BoundaryOrigin, ItemNumber>::Entries origins;
  origins.reserve(places.size());
  int free_rank = 0;
  for (const std::optional<BoundaryOrigin> &place : places)
  {
    origins.push_back(
        {place ? *place : BoundaryOrigin{NO_FACE, ++free_rank}, ItemNumber::at(origins.size())});
  }
  return origins;
}

template <typename ItemNumber, typename List>
BoundaryIndex<ItemNumber> make_index(
    ItemShapes<ItemNumber> shapes, const FaceShapes &faces, const FaceOrigins &face_origins,
    const List &list, const typename OriginIndex<BoundaryOrigin, ItemNumber>::Entries *changed)
{
  auto origins =
      changed == nullptr ? find_file_origins(faces, face_origins, shapes, list) : *changed;
  return {std::move(shapes), std::move(origins)};
}

} // namespace

template <typename ItemNumber>
std::vector<ItemNumber> ItemShapes<ItemNumber>::find_numbers(const ShapeIndex &shapes) const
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

template class ItemShapes<FaceNumber>;
template class ItemShapes<EdgeNumber>;
template class ItemShapes<VertexNumber>;

ShapeIndex list_edges(const TopoDS_Shape &shape)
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

ShapeIndex list_ends(const TopoDS_Edge &edge)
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

Boundaries::Boundaries(const TopoDS_Shape &shape, const FaceShapes &faces,
                       const FaceOrigins &face_origins,
                       const std::optional<ChangedOrigins> &changed)
    : _edges(make_index(ItemShapes<EdgeNumber>(list_edges(shape)), faces, face_origins, list_edges,
                        changed ? &changed->edges : nullptr)),
      _vertices(make_index(ItemShapes<VertexNumber>(list_vertices(shape)), faces, face_origins,
                           list_vertices, changed ? &changed->vertices : nullptr))
{
  for (FaceNumber face; faces.has(face); ++face)
  {
    for (const EdgeNumber edge : _edges.find_numbers(list_edges(faces.get(face))))
    {
      _faces_of_edges.push_back({edge, face});
    }
    for (const VertexNumber vertex : _vertices.find_numbers(list_vertices(faces.get(face))))
    {
      _faces_of_vertices.push_back({vertex, face});
    }
  }
  for (EdgeNumber edge; _edges.has(edge); ++edge)
  {
    const ShapeIndex ends = list_ends(TopoDS::Edge(_edges.get(edge)));
    for (const VertexNumber vertex : _vertices.find_numbers(ends))
    {
      _edges_of_vertices.push_back({vertex, edge});
    }
  }
  std::sort(_faces_of_edges.begin(), _faces_of_edges.end());
  std::sort(_faces_of_vertices.begin(), _faces_of_vertices.end());
  std::sort(_edges_of_vertices.begin(), _edges_of_vertices.end());
}

const Boundaries &LazyBoundaries::get()
{
  std::call_once(_once, [&] {
    // Keep `_changed` until it succeeds: after an exception, the next call tries again.
    _value = std::make_unique<const Boundaries>(_shape, *_faces, *_face_origins, _changed);
    _changed.reset();
    _is_ready = true;
  });
  return *_value;
}

} // namespace composeui_cad
