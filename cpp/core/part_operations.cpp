#include "core/part_operations.h"

#include "core/occt_threads.h"
#include "core/triangles.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/model_keys.h"
#include "model/number.h"
#include "model/part_faces.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <iterator>
#include <map>
#include <memory>
#include <mutex>
#include <numeric>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <BOPAlgo_Alerts.hxx>
#include <BOPAlgo_BOP.hxx>
#include <BOPAlgo_Builder.hxx>
#include <BOPAlgo_Operation.hxx>
#include <BOPAlgo_Options.hxx>
#include <BOPAlgo_PaveFiller.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_Copy.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <Message_Report.hxx>
#include <NCollection_DataMap.hxx>
#include <NCollection_List.hxx>
#include <NCollection_Map.hxx>
#include <OSD_Parallel.hxx>
#include <Standard_Type.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Trsf.hxx>

namespace composeui_cad
{
namespace
{

using Shapes = NCollection_List<TopoDS_Shape>;
template <typename Value>
using ShapeMap = NCollection_DataMap<TopoDS_Shape, Value, TopTools_ShapeMapHasher>;
using ShapeColors = ShapeMap<std::optional<FileColor>>;
using SolidOfFace = ShapeMap<TopoDS_Shape>;

// For each shape, the places in the file that it comes from
template <typename Origin> using OriginMap = ShapeMap<std::vector<Origin>>;

struct PartOrigins
{
  OriginMap<FaceOrigin> faces;
  OriginMap<BoundaryOrigin> edges;
  OriginMap<BoundaryOrigin> vertices;
};

// A part of the next model, before its faces have their numbers. A face that is not in `colors` has
// the color of the part.
struct Draft
{
  Part part;
  // The parts of the previous model that it comes from
  std::vector<PartNumber> numbers;
  ShapeColors colors;
};

// A piece of a part that an operation cut: the part, and the place among its pieces
struct PiecePlace
{
  PartNumber part;
  std::size_t index;
};

// Joins places into sets. The name of a set is its first place.
class PlaceSets
{
public:
  explicit PlaceSets(std::size_t size) : _set_of(size)
  {
    std::iota(_set_of.begin(), _set_of.end(), std::size_t{0});
  }

  [[nodiscard]] std::size_t find(std::size_t place) const
  {
    return _set_of.at(place);
  }

  void join(std::size_t place, std::size_t other)
  {
    const auto [first, second] = std::minmax({find(place), find(other)});
    if (first != second)
    {
      std::replace(_set_of.begin(), _set_of.end(), second, first);
    }
  }

private:
  // By place
  std::vector<std::size_t> _set_of;
};

// The largest distance that OCCT accepts between the vertices or edges of a shape and its surfaces
double find_tolerance(const TopoDS_Shape &shape)
{
  return std::max(BRep_Tool::MaxTolerance(shape, TopAbs_VERTEX),
                  BRep_Tool::MaxTolerance(shape, TopAbs_EDGE));
}

// OCCT raises the tolerance of a vertex or an edge that it places badly. When it is no longer small
// compared with the shape, OCCT can take what is outside the shape for a part of its boundary, and
// `BRepCheck_Analyzer` accepts it. In the sample files, a good shape stays below 0.0003 times its
// size, and a wrong one is above 0.7 times.
bool is_imprecise(const TopoDS_Shape &shape)
{
  constexpr double largest_ratio = 0.01;
  Bnd_Box box;
  // Use the triangles, without the tolerances of the edges and vertices: the box could be infinite.
  BRepBndLib::AddOptimal(shape, box, true, false);
  return !box.IsVoid() && find_tolerance(shape) > largest_ratio * std::sqrt(box.SquareExtent());
}

// Whether two parts have a face, an edge, or a vertex in common. Parts that share a face or an
// edge also share its vertices, but a closed face can have no vertex.
bool have_common_shapes(const std::vector<Part> &parts, int face_count)
{
  ShapeIndex vertices;
  int part_vertices = 0;
  std::size_t part_faces = 0;
  for (const Part &part : parts)
  {
    const ShapeIndex own = list_vertices(part.shape);
    part_vertices += own.Extent();
    part_faces += part.faces.size();
    for (const TopoDS_Shape &vertex : own)
    {
      vertices.Add(vertex);
    }
  }
  return part_vertices != vertices.Extent() || part_faces != static_cast<std::size_t>(face_count);
}

// Copy a part that the assembly repeats once, so that the next model still repeats it.
std::vector<TopoDS_Shape> copy_apart(const std::vector<Part> &parts)
{
  std::vector<TopoDS_Shape> copies;
  copies.reserve(parts.size());
  ShapeMap<TopoDS_Shape> known;
  for (const Part &part : parts)
  {
    const TopoDS_Shape shape = part.shape.Located(TopLoc_Location());
    if (!known.IsBound(shape))
    {
      known.Bind(shape, BRepBuilderAPI_Copy(shape, false, true).Shape());
    }
    copies.push_back(known.Find(shape).Located(part.shape.Location()));
  }
  return copies;
}

// Copy the parts together, so that they still share their faces, edges, and vertices.
std::vector<TopoDS_Shape> copy_together(const std::vector<Part> &parts)
{
  std::vector<TopoDS_Shape> shapes(parts.size());
  std::transform(parts.begin(), parts.end(), shapes.begin(),
                 [](const Part &part) { return part.shape; });
  const TopoDS_Shape copy = BRepBuilderAPI_Copy(make_compound(shapes), false, true).Shape();
  std::size_t index = 0;
  for (TopoDS_Iterator child(copy); child.More(); child.Next())
  {
    shapes.at(index) = child.Value();
    ++index;
  }
  return shapes;
}

// The copies have their faces in the same order.
std::vector<TopoDS_Shape> copy_shapes(const std::vector<Part> &parts, int face_count)
{
  return have_common_shapes(parts, face_count) ? copy_together(parts) : copy_apart(parts);
}

// The last movement of a shape. OCCT gives the elements of a location from the first movement.
TopLoc_Location find_last_movement(const TopoDS_Shape &shape)
{
  TopLoc_Location location = shape.Location();
  if (location.IsIdentity())
  {
    return location;
  }
  while (!location.NextLocation().IsIdentity())
  {
    location = location.NextLocation();
  }
  return location;
}

// Move shapes together. Two of them that share a face still share it only if their locations have
// the same elements, so each one receives the same new element.
//
// If all of them had the same last movement, combine it with the new one. Otherwise, a shape that
// an app moves step by step would keep each step.
void move_together(const std::vector<TopoDS_Shape *> &shapes, const gp_Trsf &movement)
{
  if (shapes.empty())
  {
    return;
  }
  const TopLoc_Location last = find_last_movement(*shapes.front());
  const bool is_common = std::all_of(shapes.begin(), shapes.end(), [&](const TopoDS_Shape *shape) {
    return find_last_movement(*shape) == last;
  });
  const TopLoc_Location replaced = is_common ? last : TopLoc_Location();
  const TopLoc_Location added(movement * replaced.Transformation());
  for (TopoDS_Shape *shape : shapes)
  {
    shape->Location(added * (replaced.Inverted() * shape->Location()));
  }
}

// The numbers of the faces of a part, in the order of its shape
std::vector<FaceNumber> list_face_numbers(const CadModel &model, const Part &part)
{
  const ShapeIndex faces = list_shapes(part.shape, TopAbs_FACE);
  std::vector<FaceNumber> numbers = model.faces().find_numbers(faces);
  // The copies of the faces have the same places: a missing number would move the next ones.
  if (numbers.size() != static_cast<std::size_t>(faces.Extent()))
  {
    throw std::runtime_error("A part has a face that its model does not have");
  }
  return numbers;
}

// Give the origins of these shapes of the model to their copies, which have the same order.
template <typename ItemNumber, typename Origin>
void copy_origins(const std::vector<ItemNumber> &numbers, const ShapeIndex &copies,
                  const std::vector<std::vector<Origin>> &origins, OriginMap<Origin> &result)
{
  int place = 0;
  for (const ItemNumber number : numbers)
  {
    ++place;
    result.TryBind(copies(place), origins.at(number.index()));
  }
}

// The origins of the faces, edges, and vertices of these copies of the parts of a model
PartOrigins read_origins(const CadModel &model, const std::vector<TopoDS_Shape> &copies)
{
  const EdgeIndex &edges = model.boundaries().edges();
  const VertexIndex &vertices = model.boundaries().vertices();
  const std::vector<std::vector<FaceOrigin>> face_origins = model.face_origins().list();
  const std::vector<std::vector<BoundaryOrigin>> edge_origins = edges.origins().list();
  const std::vector<std::vector<BoundaryOrigin>> vertex_origins = vertices.origins().list();
  PartOrigins result;
  auto copy = copies.begin();
  for (const Part &part : model.parts())
  {
    copy_origins(list_face_numbers(model, part), list_shapes(*copy, TopAbs_FACE), face_origins,
                 result.faces);
    copy_origins(edges.find_numbers(list_edges(part.shape)), list_edges(*copy), edge_origins,
                 result.edges);
    copy_origins(vertices.find_numbers(list_vertices(part.shape)), list_vertices(*copy),
                 vertex_origins, result.vertices);
    ++copy;
  }
  return result;
}

// A part that did not change yet, with this copy of its shape
Draft make_draft(const CadModel &model, PartNumber number, const TopoDS_Shape &copy)
{
  const Part &part = model.part(number);
  Draft draft;
  draft.part.name = part.name;
  draft.part.path = part.path;
  draft.part.color = part.color;
  draft.part.assembly = part.assembly;
  draft.part.shape = copy;
  draft.numbers = {number};
  const ShapeIndex copied_faces = list_shapes(copy, TopAbs_FACE);
  int place = 0;
  for (const FaceNumber face : list_face_numbers(model, part))
  {
    ++place;
    draft.colors.Bind(copied_faces(place), find_color(part, face));
  }
  return draft;
}

void check(const BOPAlgo_Options &algorithm)
{
  if (algorithm.HasErrors())
  {
    std::ostringstream reason;
    algorithm.DumpErrors(reason);
    throw std::runtime_error("OCCT cannot combine these parts: " + reason.str());
  }
  // OCCT only warns, and goes on as if the two shapes did not touch.
  if (algorithm.GetReport()->HasAlert(STANDARD_TYPE(BOPAlgo_AlertIntersectionOfPairOfShapesFailed)))
  {
    throw std::runtime_error("OCCT cannot combine these parts: it does not find where two of "
                             "their faces or edges cross");
  }
}

// Build the result of an operation from these intersections of its arguments.
void combine(BOPAlgo_Builder &builder, const BOPAlgo_PaveFiller &intersections)
{
  builder.SetRunParallel(can_use_threads());
  builder.PerformWithFiller(intersections);
  check(builder);
}

// What a solid or a face became. It can be unchanged, or gone.
Shapes find_images(BOPAlgo_Builder &builder, const TopoDS_Shape &shape)
{
  Shapes images = builder.Modified(shape);
  if (images.IsEmpty() && !builder.IsDeleted(shape))
  {
    images.Append(shape);
  }
  return images;
}

// The faces of what a solid became
ShapeIndex list_result_faces(BOPAlgo_Builder &builder, const TopoDS_Shape &solid)
{
  ShapeIndex faces;
  for (const TopoDS_Shape &piece : find_images(builder, solid))
  {
    for (const TopoDS_Shape &face : list_shapes(piece, TopAbs_FACE))
    {
      faces.Add(face);
    }
  }
  return faces;
}

SolidOfFace map_faces_to_solids(const TopoDS_Shape &shape)
{
  SolidOfFace solid_of_face;
  for (const TopoDS_Shape &solid : list_shapes(shape, TopAbs_SOLID))
  {
    for (const TopoDS_Shape &face : list_shapes(solid, TopAbs_FACE))
    {
      solid_of_face.Bind(face, solid);
    }
  }
  return solid_of_face;
}

// The solid that the parts of a group became, from the faces of these parts
TopoDS_Shape find_fused_solid(const std::string &name, const ShapeColors &faces,
                              const SolidOfFace &solid_of_face)
{
  ShapeIndex solids;
  for (const auto &[face, color] : faces.Items())
  {
    if (const TopoDS_Shape *solid = solid_of_face.Seek(face); solid != nullptr)
    {
      solids.Add(*solid);
    }
  }
  // Parts that touch are one solid. OCCT can give several if the shapes are not precise.
  if (solids.Extent() != 1)
  {
    throw std::runtime_error("OCCT cannot fuse the group '" + name + "': its result has " +
                             std::to_string(solids.Extent()) + " solids for parts that touch");
  }
  return solids(1);
}

// Add the values that are not there yet, in the same order.
template <typename Value>
void add_missing(std::vector<Value> &values, const std::vector<Value> &added)
{
  for (const Value &value : added)
  {
    if (std::find(values.begin(), values.end(), value) == values.end())
    {
      values.push_back(value);
    }
  }
}

template <typename Origin>
void add_origins(const std::vector<Origin> &added, const TopoDS_Shape &image,
                 OriginMap<Origin> &result)
{
  if (!result.IsBound(image))
  {
    result.Bind(image, added);
    return;
  }
  add_missing(result.ChangeFind(image), added);
}

// Give the origins of these edges or vertices to what they became.
void follow(BOPAlgo_Builder &builder, const ShapeIndex &shapes, OriginMap<BoundaryOrigin> &origins)
{
  for (const TopoDS_Shape &shape : shapes)
  {
    for (const TopoDS_Shape &image : builder.Modified(shape))
    {
      // An edge that an earlier operation created has no origin.
      if (const std::vector<BoundaryOrigin> *own = origins.Seek(shape);
          own != nullptr && !image.IsSame(shape))
      {
        add_origins(*own, image, origins);
      }
    }
  }
}

// A piece of a part, with the colors of its faces among these ones
Draft make_piece(const Draft &whole, const TopoDS_Shape &shape, const ShapeColors &colors)
{
  Draft piece;
  piece.part = whole.part;
  piece.numbers = whole.numbers;
  piece.part.shape = shape;
  for (const TopoDS_Shape &face : list_shapes(shape, TopAbs_FACE))
  {
    if (const std::optional<FileColor> *color = colors.Seek(face); color != nullptr)
    {
      piece.colors.Bind(face, *color);
    }
  }
  return piece;
}

// The origins of these faces, edges, or vertices of the new model
template <typename ItemNumber, typename Origin>
typename OriginIndex<Origin, ItemNumber>::Entries collect_origins(const ShapeIndex &shapes,
                                                                  const OriginMap<Origin> &origins)
{
  typename OriginIndex<Origin, ItemNumber>::Entries result;
  result.reserve(static_cast<std::size_t>(shapes.Extent()));
  ItemNumber number;
  for (const TopoDS_Shape &shape : shapes)
  {
    if (const std::vector<Origin> *own = origins.Seek(shape); own != nullptr)
    {
      for (const Origin &origin : *own)
      {
        result.push_back({origin, number});
      }
    }
    ++number;
  }
  return result;
}

// Give a part the numbers of its faces in the new model, and their colors.
void set_faces(Draft &draft, const FaceShapes &faces)
{
  FaceColors colors;
  draft.part.faces = faces.find_numbers(list_shapes(draft.part.shape, TopAbs_FACE));
  for (const FaceNumber number : draft.part.faces)
  {
    const std::optional<FileColor> *own_color = draft.colors.Seek(faces.get(number));
    if (const auto color = own_color == nullptr ? draft.part.color : *own_color; color)
    {
      colors[number] = *color;
    }
  }
  std::sort(draft.part.faces.begin(), draft.part.faces.end());
  set_colors(draft.part, colors);
}

// Changes the parts of a model, and gives a new model. An object does one operation.
//
// It works on a copy: OCCT can change the tolerances and the triangles of the faces that it
// receives, and another thread can display them. The copy has the same surfaces and curves.
class PartOperation
{
public:
  explicit PartOperation(const CadModel &model)
      : PartOperation(model, copy_shapes(model.parts(), model.faces().size()))
  {
  }

  // The copies of the parts can have another place.
  PartOperation(const CadModel &model, const std::vector<TopoDS_Shape> &copies)
      : _missing_shapes(model.missing_shapes()),
        _undefined_references(model.undefined_references()), _file(model.file())
  {
    _origins = read_origins(model, copies);
    for (const TopoDS_Shape &copy : copies)
    {
      _drafts.push_back(make_draft(model, PartNumber::at(_drafts.size()), copy));
    }
    for (const Part &part : model.parts())
    {
      _sources.push_back(part.sources.empty() ? std::vector<FilePartNumber>{part.key}
                                              : part.sources);
    }
  }

  // Each group gives one part for the parts that touch each other by a face or overlap.
  CadModel fuse(const std::vector<PartGroup> &groups)
  {
    // The largest tolerance in the group of each part. OCCT can change it, so read it before.
    std::vector<double> tolerances(_drafts.size(), 0.0);
    for (const auto &[name, numbers] : groups)
    {
      const std::vector<PartNumber> solids = find_solids(numbers);
      if (solids.size() > 1)
      {
        const double largest = find_largest_tolerance(solids);
        for (const PartNumber number : solids)
        {
          tolerances.at(number.index()) = largest;
        }
        fuse_group(name, solids);
      }
    }
    CadModel model = build();
    check_precision(model, tolerances);
    return model;
  }

  // The parts that touch each other share their faces, and an overlap becomes a part.
  CadModel split()
  {
    std::vector<PartNumber> numbers(_drafts.size());
    std::iota(numbers.begin(), numbers.end(), PartNumber());
    const std::vector<PartNumber> solids = find_solids(numbers);
    if (solids.size() > 1)
    {
      split_solids(solids);
    }
    return build();
  }

  // The new model, with what the operation changed
  CadModel build()
  {
    std::vector<Draft> drafts = take_drafts();
    std::vector<TopoDS_Shape> shapes(drafts.size());
    std::transform(drafts.begin(), drafts.end(), shapes.begin(),
                   [](const Draft &draft) { return draft.part.shape; });
    const TopoDS_Compound shape = make_compound(shapes);
    const FaceShapes faces(list_shapes(shape, TopAbs_FACE));
    if (!std::all_of(faces.shapes().begin(), faces.shapes().end(),
                     [&](const TopoDS_Shape &face) { return _origins.faces.IsBound(face); }))
    {
      throw std::runtime_error("OCCT does not tell which face of the file a new one comes from");
    }
    std::vector<Part> parts;
    parts.reserve(drafts.size());
    for (Draft &draft : drafts)
    {
      set_faces(draft, faces);
      set_sources(draft);
      _built_from.push_back(std::move(draft.numbers));
      parts.push_back(std::move(draft.part));
    }
    ChangedOrigins changed{
        collect_origins<EdgeNumber>(list_edges(shape), _origins.edges),
        collect_origins<VertexNumber>(list_vertices(shape), _origins.vertices),
    };
    create_triangles(shape);
    PartList list{
        std::move(parts),
        std::move(_file),
        collect_origins<FaceNumber>(faces.shapes(), _origins.faces),
        std::move(changed),
    };
    return {shape, std::move(list), std::move(_missing_shapes), _undefined_references};
  }

private:
  // The parts that are one solid. OCCT does not mix solids and surfaces: the others do not change.
  [[nodiscard]] std::vector<PartNumber> find_solids(const std::vector<PartNumber> &numbers) const
  {
    std::vector<PartNumber> solids;
    for (const PartNumber number : numbers)
    {
      const TopoDS_Shape &shape = _drafts.at(number.index()).part.shape;
      if (find_only_solid(shape) && has_surfaces(list_shapes(shape, TopAbs_FACE)))
      {
        solids.push_back(number);
      }
    }
    return solids;
  }

  [[nodiscard]] TopoDS_Shape find_solid(PartNumber number) const
  {
    return list_shapes(_drafts.at(number.index()).part.shape, TopAbs_SOLID)(1);
  }

  [[nodiscard]] double find_largest_tolerance(const std::vector<PartNumber> &numbers) const
  {
    double largest = 0.0;
    for (const PartNumber number : numbers)
    {
      largest = std::max(largest, find_tolerance(_drafts.at(number.index()).part.shape));
    }
    return largest;
  }

  void intersect(BOPAlgo_PaveFiller &intersections, const std::vector<PartNumber> &numbers) const
  {
    for (const PartNumber number : numbers)
    {
      intersections.AddArgument(find_solid(number));
    }
    intersections.SetRunParallel(can_use_threads());
    intersections.Perform();
    check(intersections);
  }

  // Cut these solids where they meet.
  void cut(BOPAlgo_Builder &builder, const BOPAlgo_PaveFiller &intersections,
           const std::vector<PartNumber> &numbers) const
  {
    for (const PartNumber number : numbers)
    {
      builder.AddArgument(find_solid(number));
    }
    combine(builder, intersections);
  }

  // A file can have parts that are not precise. OCCT adds the tolerances of two shapes that touch,
  // so refuse only a tolerance that this does not explain.
  void check_precision(const CadModel &fused, const std::vector<double> &tolerances) const
  {
    constexpr double largest_increase = 2.0;
    for (std::size_t index = 0; index < fused.parts().size(); ++index)
    {
      const Part &part = fused.parts().at(index);
      const std::vector<PartNumber> &numbers = _built_from.at(index);
      const double before = tolerances.at(numbers.front().index());
      const double tolerance = find_tolerance(part.shape);
      if (numbers.size() > 1 && tolerance > largest_increase * before && is_imprecise(part.shape))
      {
        std::ostringstream message;
        message << "OCCT cannot fuse the group '" << part.name.value_or("")
                << "': its result has a tolerance of " << tolerance
                << " mm, too large for its size";
        throw std::runtime_error(message.str());
      }
    }
  }

  // Give the origins of the faces, edges, and vertices of this part to what they became, and add
  // the colors of its faces to `colors`.
  void follow_part(BOPAlgo_Builder &builder, PartNumber number, ShapeColors &colors)
  {
    const Draft &draft = _drafts.at(number.index());
    for (const TopoDS_Shape &face : list_shapes(draft.part.shape, TopAbs_FACE))
    {
      for (const TopoDS_Shape &image : find_images(builder, face))
      {
        colors.TryBind(image, draft.colors.Find(face));
        if (!image.IsSame(face))
        {
          add_origins(_origins.faces.Find(face), image, _origins.faces);
        }
      }
    }
    follow(builder, list_edges(draft.part.shape), _origins.edges);
    follow(builder, list_vertices(draft.part.shape), _origins.vertices);
  }

  // The parts that overlap or share a face, and those that they connect, together: the numbers of
  // the parts of each set, by the place of its first one in `numbers`
  [[nodiscard]] std::map<std::size_t, std::vector<PartNumber>> find_connected(
      const BOPAlgo_PaveFiller &intersections, const std::vector<PartNumber> &numbers) const
  {
    BOPAlgo_Builder builder;
    cut(builder, intersections, numbers);
    PlaceSets sets(numbers.size());
    ShapeMap<std::size_t> owner_of_face;
    for (std::size_t place = 0; place < numbers.size(); ++place)
    {
      for (const TopoDS_Shape &face : list_result_faces(builder, find_solid(numbers.at(place))))
      {
        sets.join(owner_of_face.TryBound(face, place), place);
      }
    }
    std::map<std::size_t, std::vector<PartNumber>> connected;
    for (std::size_t place = 0; place < numbers.size(); ++place)
    {
      connected[sets.find(place)].push_back(numbers.at(place));
    }
    return connected;
  }

  void fuse_group(const std::string &name, const std::vector<PartNumber> &numbers)
  {
    BOPAlgo_PaveFiller intersections;
    intersect(intersections, numbers);
    const auto connected = find_connected(intersections, numbers);
    if (connected.size() == numbers.size())
    {
      return; // Nothing touches.
    }
    BOPAlgo_BOP fusion;
    fusion.SetOperation(BOPAlgo_FUSE);
    fusion.AddArgument(find_solid(numbers.front()));
    std::for_each(std::next(numbers.begin()), numbers.end(),
                  [&](PartNumber number) { fusion.AddTool(find_solid(number)); });
    combine(fusion, intersections);
    const SolidOfFace solid_of_face = map_faces_to_solids(fusion.Shape());
    for (const auto &[first, touching] : connected)
    {
      if (touching.size() > 1)
      {
        merge(name, touching, fusion, solid_of_face);
      }
    }
  }

  // Replace the first of these parts with the solid that they became, and forget the others.
  void merge(const std::string &name, const std::vector<PartNumber> &numbers,
             BOPAlgo_Builder &fusion, const SolidOfFace &solid_of_face)
  {
    Draft merged;
    merged.part.name = name;
    for (const PartNumber number : numbers)
    {
      follow_part(fusion, number, merged.colors);
      merged.numbers.push_back(number);
    }
    std::sort(merged.numbers.begin(), merged.numbers.end());
    merged.part.shape = find_fused_solid(name, merged.colors, solid_of_face);
    const PartNumber first = merged.numbers.front();
    merged.part.color = _drafts.at(first.index()).part.color;
    for (const PartNumber number : merged.numbers)
    {
      _results.try_emplace(number);
    }
    _results.at(first).push_back(std::move(merged));
  }

  void split_solids(const std::vector<PartNumber> &numbers)
  {
    BOPAlgo_PaveFiller intersections;
    intersect(intersections, numbers);
    BOPAlgo_Builder builder;
    cut(builder, intersections, numbers);
    // Each piece belongs to the first part that has it.
    ShapeMap<PiecePlace> places;
    for (const PartNumber number : numbers)
    {
      const Draft &draft = _drafts.at(number.index());
      ShapeColors colors;
      follow_part(builder, number, colors);
      std::vector<Draft> &pieces = _results[number];
      for (const TopoDS_Shape &shape : find_images(builder, find_solid(number)))
      {
        if (places.IsBound(shape))
        {
          const PiecePlace &place = places.Find(shape);
          _results.at(place.part).at(place.index).numbers.push_back(number);
          continue;
        }
        places.Bind(shape, PiecePlace{number, pieces.size()});
        pieces.push_back(make_piece(draft, shape, colors));
      }
    }
  }

  // The parts of the file that a new part comes from. The first one gives its key.
  void set_sources(Draft &draft) const
  {
    std::vector<FilePartNumber> &sources = draft.part.sources;
    for (const PartNumber number : draft.numbers)
    {
      add_missing(sources, _sources.at(number.index()));
    }
    draft.part.key = sources.front();
  }

  // The parts of the new model, in order. A part stays at the place of its first source.
  std::vector<Draft> take_drafts()
  {
    std::vector<Draft> drafts;
    for (PartNumber number; number.index() < _drafts.size(); ++number)
    {
      if (const auto results = _results.find(number); results != _results.end())
      {
        std::move(results->second.begin(), results->second.end(), std::back_inserter(drafts));
      }
      else
      {
        drafts.push_back(std::move(_drafts.at(number.index())));
      }
    }
    return drafts;
  }

  MissingShapes _missing_shapes;
  int _undefined_references;
  std::shared_ptr<const FileStructure> _file;
  std::vector<Draft> _drafts;
  // For each part of the previous model, those of the file that it comes from
  std::vector<std::vector<FilePartNumber>> _sources;
  PartOrigins _origins;
  // For each part of the new model, those of the previous one that it comes from
  std::vector<std::vector<PartNumber>> _built_from;
  // The new parts, by the number of the one that they replace. The list is empty if an earlier part
  // has the result.
  std::map<PartNumber, std::vector<Draft>> _results;
};

// The shapes that break a rule of OCCT, or are not precise
NCollection_Map<TopoDS_Shape, TopTools_ShapeMapHasher> find_invalid_shapes(const ShapeIndex &shapes)
{
  NCollection_Map<TopoDS_Shape, TopTools_ShapeMapHasher> invalid;
  std::mutex mutex;
  // Each thread checks whole shapes. The parallel mode of `BRepCheck_Analyzer` is not safe: its
  // threads share the curve of an edge, which changes when they read it.
  OSD_Parallel::ForEach(
      shapes.begin(), shapes.end(),
      [&](const TopoDS_Shape &shape) {
        if (!BRepCheck_Analyzer(shape).IsValid() || is_imprecise(shape))
        {
          const std::scoped_lock lock(mutex);
          invalid.Add(shape);
        }
      },
      !can_use_threads(), shapes.Extent());
  return invalid;
}

} // namespace

CadModel fuse_parts(const CadModel &model, const std::vector<PartGroup> &groups)
{
  return PartOperation(model).fuse(groups);
}

CadModel split_parts(const CadModel &model)
{
  return PartOperation(model).split();
}

CadModel move_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                    const gp_Trsf &movement)
{
  std::vector<TopoDS_Shape> copies = copy_shapes(model.parts(), model.faces().size());
  std::vector<TopoDS_Shape *> moved;
  moved.reserve(parts.size());
  for (const PartNumber number : parts)
  {
    moved.push_back(&copies.at(number.index()));
  }
  move_together(moved, movement);
  return PartOperation(model, copies).build();
}

std::vector<PartNumber> find_invalid_parts(const CadModel &model)
{
  // Without its place, a part that the assembly repeats needs one check.
  const auto find_shape = [](const Part &part) { return part.shape.Located(TopLoc_Location()); };
  ShapeIndex shapes;
  for (const Part &part : model.parts())
  {
    shapes.Add(find_shape(part));
  }
  const auto invalid = find_invalid_shapes(shapes);
  std::vector<PartNumber> numbers;
  PartNumber number;
  for (const Part &part : model.parts())
  {
    if (invalid.Contains(find_shape(part)))
    {
      numbers.push_back(number);
    }
    ++number;
  }
  return numbers;
}

} // namespace composeui_cad
