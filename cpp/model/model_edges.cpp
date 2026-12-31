#include "model/model_edges.h"

#include "model/model_keys.h"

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

// The places of the edges, or of the vertices, in a model that comes directly from a file. Each one
// takes its rank in the first of its faces. One that is in no face has its rank among these.
template <typename List>
BoundaryOrigins::Pairs find_file_origins(const ShapeIndex &faces, const FaceOrigins &face_origins,
                                         const ShapeIndex &shapes, const List &list)
{
  std::vector<std::optional<BoundaryOrigin>> places(static_cast<std::size_t>(shapes.Extent()));
  for (int face = 0; face < faces.Extent(); ++face)
  {
    const FaceOrigin &face_key = get_key_origin(face_origins, face);
    int rank = 0;
    for (const TopoDS_Shape &shape : list(faces(face + 1)))
    {
      ++rank;
      const BoundaryOrigin origin{face_key, rank};
      std::optional<BoundaryOrigin> &place =
          places.at(static_cast<std::size_t>(shapes.FindIndex(shape)) - 1);
      if (!place || origin < *place)
      {
        place = origin;
      }
    }
  }
  BoundaryOrigins::Pairs origins;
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

template <typename List>
BoundaryIndex make_index(ShapeIndex shapes, const ShapeIndex &faces,
                         const FaceOrigins &face_origins, const List &list,
                         const BoundaryOrigins::Pairs *changed)
{
  BoundaryOrigins::Pairs origins =
      changed == nullptr ? find_file_origins(faces, face_origins, shapes, list) : *changed;
  return {std::move(shapes), std::move(origins)};
}

} // namespace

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

std::vector<int> BoundaryIndex::find_numbers(const ShapeIndex &shapes) const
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

Boundaries::Boundaries(const TopoDS_Shape &shape, const ShapeIndex &faces,
                       const FaceOrigins &face_origins,
                       const std::optional<ChangedOrigins> &changed)
    : _edges(make_index(list_edges(shape), faces, face_origins, list_edges,
                        changed ? &changed->edges : nullptr)),
      _vertices(make_index(list_vertices(shape), faces, face_origins, list_vertices,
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
