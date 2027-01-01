#include "core/part_operations.h"

#include "core/occt_threads.h"
#include "core/triangles.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/model_history.h"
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
#include <TopExp.hxx>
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

// For each shape, the faces, edges, or vertices of the previous model that it comes from
template <typename ItemNumber> using OriginMap = ShapeMap<std::vector<ItemNumber>>;

struct PartOrigins
{
  OriginMap<FaceNumber> faces;
  OriginMap<EdgeNumber> edges;
  OriginMap<VertexNumber> vertices;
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

// Give the numbers of these items of the model to their copies, which have the same order.
template <typename ItemNumber>
void set_origins(const std::vector<ItemNumber> &numbers, const ShapeIndex &copies,
                 OriginMap<ItemNumber> &result)
{
  int place = 0;
  for (const ItemNumber number : numbers)
  {
    ++place;
    result.TryBind(copies(place), {number});
  }
}

// The origins of the faces, edges, and vertices of these copies of the parts of a model
PartOrigins read_origins(const CadModel &model, const std::vector<TopoDS_Shape> &copies)
{
  const EdgeIndex &edges = model.boundaries().edges();
  const VertexIndex &vertices = model.boundaries().vertices();
  PartOrigins result;
  auto copy = copies.begin();
  for (const Part &part : model.parts())
  {
    set_origins(list_face_numbers(model, part), list_shapes(*copy, TopAbs_FACE), result.faces);
    set_origins(edges.find_numbers(list_edges(part.shape)), list_edges(*copy), result.edges);
    set_origins(vertices.find_numbers(list_vertices(part.shape)), list_vertices(*copy),
                result.vertices);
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

void intersect(BOPAlgo_PaveFiller &intersections, const std::vector<TopoDS_Shape> &solids)
{
  for (const TopoDS_Shape &solid : solids)
  {
    intersections.AddArgument(solid);
  }
  intersections.SetRunParallel(can_use_threads());
  intersections.Perform();
  check(intersections);
}

// Cut these solids where they meet.
void cut(BOPAlgo_Builder &builder, const BOPAlgo_PaveFiller &intersections,
         const std::vector<TopoDS_Shape> &solids)
{
  for (const TopoDS_Shape &solid : solids)
  {
    builder.AddArgument(solid);
  }
  combine(builder, intersections);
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

template <typename ItemNumber>
void add_origins(const std::vector<ItemNumber> &added, const TopoDS_Shape &image,
                 OriginMap<ItemNumber> &result)
{
  if (!result.IsBound(image))
  {
    result.Bind(image, added);
    return;
  }
  add_missing(result.ChangeFind(image), added);
}

// Give the origins of these faces, edges, or vertices to what they became, in `result`. It can be
// the same map.
template <typename ItemNumber>
void follow(BOPAlgo_Builder &builder, const ShapeIndex &shapes,
            const OriginMap<ItemNumber> &origins, OriginMap<ItemNumber> &result)
{
  for (const TopoDS_Shape &shape : shapes)
  {
    // An edge that this operation created has no origin.
    if (const std::vector<ItemNumber> *own = origins.Seek(shape); own != nullptr)
    {
      for (const TopoDS_Shape &image : find_images(builder, shape))
      {
        add_origins(*own, image, result);
      }
    }
  }
}

// The same for all the faces, edges, and vertices of a shape
void follow_shape(BOPAlgo_Builder &builder, const TopoDS_Shape &shape, const PartOrigins &origins,
                  PartOrigins &result)
{
  follow(builder, list_shapes(shape, TopAbs_FACE), origins.faces, result.faces);
  follow(builder, list_edges(shape), origins.edges, result.edges);
  follow(builder, list_vertices(shape), origins.vertices, result.vertices);
}

// Add the origins that some of these shapes have in another map.
template <typename ItemNumber>
void add_known_origins(const ShapeIndex &shapes, const OriginMap<ItemNumber> &known,
                       OriginMap<ItemNumber> &result)
{
  for (const TopoDS_Shape &shape : shapes)
  {
    if (const std::vector<ItemNumber> *own = known.Seek(shape); own != nullptr)
    {
      add_origins(*own, shape, result);
    }
  }
}

struct CopiedSolid
{
  TopoDS_Shape solid;
  TopoDS_Shape copy;
};

// Give the origins of the faces, edges, or vertices of a solid to those of its copy, which have the
// same order.
template <typename ItemNumber>
void share_origins(const CopiedSolid &copied, TopAbs_ShapeEnum type,
                   const OriginMap<ItemNumber> &origins, OriginMap<ItemNumber> &result)
{
  const ShapeIndex copies = list_shapes(copied.copy, type);
  int place = 0;
  for (const TopoDS_Shape &shape : list_shapes(copied.solid, type))
  {
    ++place;
    if (const std::vector<ItemNumber> *own = origins.Seek(shape); own != nullptr)
    {
      result.Bind(copies(place), *own);
    }
  }
}

// The solids whose volume a part loses, and the origins of their faces, edges, and vertices
struct CutTools
{
  std::vector<TopoDS_Shape> solids;
  PartOrigins origins;
};

// The box tells quickly that two solids are far from each other.
struct BoxedSolid
{
  TopoDS_Shape solid;
  Bnd_Box box;
};

BoxedSolid add_box(const TopoDS_Shape &solid)
{
  BoxedSolid result{solid, {}};
  BRepBndLib::Add(solid, result.box);
  return result;
}

// OCCT only warns when it cannot close a piece of a solid. The piece would be lost.
void check_pieces(const BOPAlgo_Builder &builder)
{
  if (builder.GetReport()->HasAlert(STANDARD_TYPE(BOPAlgo_AlertSolidBuilderUnusedFaces)))
  {
    throw std::runtime_error("OCCT cannot cut these parts: one of them is not closed");
  }
}

// What the faces, edges, and vertices of these tools became, with their origins
PartOrigins follow_tools(BOPAlgo_Builder &builder, const CutTools &tools)
{
  PartOrigins result;
  for (const TopoDS_Shape &tool : tools.solids)
  {
    follow_shape(builder, tool, tools.origins, result);
  }
  return result;
}

// The pieces of a part, in the tools and out of them
struct CutPieces
{
  std::vector<TopoDS_Shape> removed;
  std::vector<TopoDS_Shape> kept;
};

std::vector<TopoDS_Shape> list_images(BOPAlgo_Builder &builder,
                                      const std::vector<TopoDS_Shape> &solids)
{
  std::vector<TopoDS_Shape> result;
  for (const TopoDS_Shape &solid : solids)
  {
    const Shapes images = find_images(builder, solid);
    // OCCT only warns when it cannot build a solid again. The part would be unchanged, or lost.
    if (images.IsEmpty())
    {
      throw std::runtime_error("OCCT cannot cut these parts: it loses one of them");
    }
    result.insert(result.end(), images.begin(), images.end());
  }
  return result;
}

// These shapes, and all their faces, edges, and vertices
ShapeIndex list_all_shapes(const std::vector<TopoDS_Shape> &shapes)
{
  ShapeIndex result;
  for (const TopoDS_Shape &shape : shapes)
  {
    TopExp::MapShapes(shape, result);
  }
  return result;
}

// `tools` has the pieces of the tools, and all their faces, edges, and vertices.
CutPieces sort_pieces(const std::vector<TopoDS_Shape> &pieces, const ShapeIndex &tools)
{
  CutPieces result;
  for (const TopoDS_Shape &piece : pieces)
  {
    (tools.Contains(piece) ? result.removed : result.kept).push_back(piece);
  }
  return result;
}

// Whether a tool touches what stays of a part elsewhere than around the volume that it removes
bool touches_elsewhere(const CutPieces &pieces, const ShapeIndex &tools)
{
  const ShapeIndex removed = list_all_shapes(pieces.removed);
  const ShapeIndex kept = list_all_shapes(pieces.kept);
  return std::any_of(kept.begin(), kept.end(), [&](const TopoDS_Shape &shape) {
    return tools.Contains(shape) && !removed.Contains(shape);
  });
}

// The tools that do not only touch a part. It also gives those that touch nothing that stays: they
// leave no mark.
std::vector<TopoDS_Shape> list_useful_tools(BOPAlgo_Builder &builder,
                                            const std::vector<TopoDS_Shape> &tools,
                                            const CutPieces &pieces)
{
  const ShapeIndex kept = list_all_shapes(pieces.kept);
  std::vector<TopoDS_Shape> result;
  for (const TopoDS_Shape &tool : tools)
  {
    const ShapeIndex shapes = list_all_shapes(list_images(builder, {tool}));
    const auto is_in_tool = [&](const TopoDS_Shape &shape) { return shapes.Contains(shape); };
    if (std::any_of(pieces.removed.begin(), pieces.removed.end(), is_in_tool) ||
        std::none_of(kept.begin(), kept.end(), is_in_tool))
    {
      result.push_back(tool);
    }
  }
  return result;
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

// The links from the previous model to these faces, edges, or vertices of the new one
template <typename ItemNumber>
ItemLinks<ItemNumber> make_links(const ShapeIndex &shapes, const OriginMap<ItemNumber> &origins)
{
  typename ItemLinks<ItemNumber>::Entries result;
  result.reserve(static_cast<std::size_t>(shapes.Extent()));
  ItemNumber number;
  for (const TopoDS_Shape &shape : shapes)
  {
    if (const std::vector<ItemNumber> *own = origins.Seek(shape); own != nullptr)
    {
      for (const ItemNumber origin : *own)
      {
        result.push_back({origin, number});
      }
    }
    ++number;
  }
  return ItemLinks<ItemNumber>(std::move(result));
}

// The same for the parts: `origins` has the parts of the previous model, by the number of the new
// one.
ItemLinks<PartNumber> make_part_links(const std::vector<std::vector<PartNumber>> &origins)
{
  ItemLinks<PartNumber>::Entries result;
  PartNumber number;
  for (const std::vector<PartNumber> &own : origins)
  {
    for (const PartNumber origin : own)
    {
      result.push_back({origin, number});
    }
    ++number;
  }
  return ItemLinks<PartNumber>(std::move(result));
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
  PartOperation(const CadModel &model, const std::vector<TopoDS_Shape> &copies) : _model(&model)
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

  // Remove the volume of these tools from each of these parts.
  CadModel subtract(const std::vector<PartNumber> &numbers, const std::vector<PartNumber> &tools)
  {
    check_solids(numbers);
    check_solids(tools);
    std::vector<BoxedSolid> boxed_tools(tools.size());
    std::transform(tools.begin(), tools.end(), boxed_tools.begin(),
                   [&](PartNumber tool) { return add_box(find_solid(tool)); });
    for (const PartNumber number : numbers)
    {
      subtract_from(number, copy_near(add_box(find_solid(number)).box, boxed_tools));
    }
    return build();
  }

  CadModel remove(const std::vector<PartNumber> &numbers)
  {
    for (const PartNumber number : numbers)
    {
      _results.try_emplace(number);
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
      throw std::runtime_error("OCCT does not tell which face a new one comes from");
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
    const auto links = std::make_shared<const ModelLinks>(ModelLinks{
        make_part_links(_built_from),
        make_links(faces.shapes(), _origins.faces),
        make_links(list_edges(shape), _origins.edges),
        make_links(list_vertices(shape), _origins.vertices),
    });
    create_triangles(shape);
    const Boundaries &previous = _model->boundaries();
    PartList list{
        std::move(parts),
        _model->file(),
        follow_entries(_model->face_origins().entries(), links->faces),
        ChangedOrigins{
            follow_entries(previous.edges().origins().entries(), links->edges),
            follow_entries(previous.vertices().origins().entries(), links->vertices),
        },
        _model->history().add(links),
    };
    return {shape, std::move(list), _model->missing_shapes(), _model->undefined_references()};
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

  [[nodiscard]] std::vector<TopoDS_Shape> list_solids(const std::vector<PartNumber> &numbers) const
  {
    std::vector<TopoDS_Shape> solids(numbers.size());
    std::transform(numbers.begin(), numbers.end(), solids.begin(),
                   [&](PartNumber number) { return find_solid(number); });
    return solids;
  }

  void check_solids(const std::vector<PartNumber> &numbers) const
  {
    const std::vector<PartNumber> solids = find_solids(numbers);
    for (const PartNumber number : numbers)
    {
      if (std::find(solids.begin(), solids.end(), number) == solids.end())
      {
        throw std::invalid_argument("The part " + std::to_string(number.index()) +
                                    " is not one solid, or has a face that is only triangles");
      }
    }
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
      }
    }
    follow_shape(builder, draft.part.shape, _origins, _origins);
  }

  // The parts that overlap or share a face, and those that they connect, together: the numbers of
  // the parts of each set, by the place of its first one in `numbers`
  [[nodiscard]] std::map<std::size_t, std::vector<PartNumber>> find_connected(
      const BOPAlgo_PaveFiller &intersections, const std::vector<PartNumber> &numbers) const
  {
    BOPAlgo_Builder builder;
    cut(builder, intersections, list_solids(numbers));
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
    intersect(intersections, list_solids(numbers));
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

  // Copies of the tools near this box. Without them, the cut part could share faces with a tool.
  [[nodiscard]] CutTools copy_near(const Bnd_Box &box, const std::vector<BoxedSolid> &tools) const
  {
    CutTools result;
    for (const BoxedSolid &tool : tools)
    {
      if (!tool.box.IsOut(box))
      {
        const CopiedSolid copied{tool.solid, BRepBuilderAPI_Copy(tool.solid, false, false).Shape()};
        share_origins(copied, TopAbs_FACE, _origins.faces, result.origins.faces);
        share_origins(copied, TopAbs_EDGE, _origins.edges, result.origins.edges);
        share_origins(copied, TopAbs_VERTEX, _origins.vertices, result.origins.vertices);
        result.solids.push_back(copied.copy);
      }
    }
    return result;
  }

  // OCCT also marks the faces of a part where a tool only touches it. Then cut the part again,
  // without the tools that only touch it, then with only the pieces that the others have in common
  // with it: they touch nothing else.
  void subtract_from(PartNumber number, CutTools tools)
  {
    bool are_common_pieces = false;
    while (!tools.solids.empty())
    {
      const TopoDS_Shape solid = find_solid(number);
      std::vector<TopoDS_Shape> solids = tools.solids;
      solids.push_back(solid);
      BOPAlgo_PaveFiller intersections;
      intersections.SetNonDestructive(true); // A part that the tools only touch must not change.
      intersect(intersections, solids);
      BOPAlgo_Builder builder;
      cut(builder, intersections, solids);
      check_pieces(builder);
      const ShapeIndex tool_pieces = list_all_shapes(list_images(builder, tools.solids));
      const CutPieces pieces = sort_pieces(list_images(builder, {solid}), tool_pieces);
      if (pieces.removed.empty() && !are_common_pieces)
      {
        return;
      }
      std::vector<TopoDS_Shape> useful = list_useful_tools(builder, tools.solids, pieces);
      if (useful.size() < tools.solids.size())
      {
        tools.solids = std::move(useful);
        continue;
      }
      PartOrigins origins = follow_tools(builder, tools);
      if (are_common_pieces || !touches_elsewhere(pieces, tool_pieces))
      {
        keep_pieces(builder, number, pieces.kept, origins);
        return;
      }
      tools = {pieces.removed, std::move(origins)};
      are_common_pieces = true;
    }
    if (are_common_pieces)
    {
      throw std::runtime_error("OCCT cannot cut the part " + std::to_string(number.index()));
    }
  }

  // Replace a part with these pieces. There can be none. The origins are those of the tools.
  void keep_pieces(BOPAlgo_Builder &builder, PartNumber number,
                   const std::vector<TopoDS_Shape> &kept, const PartOrigins &tool_origins)
  {
    // A new face, which comes from a tool, has no color here: it takes the one of the part.
    ShapeColors colors;
    follow_part(builder, number, colors);
    std::vector<Draft> &pieces = _results[number];
    for (const TopoDS_Shape &shape : kept)
    {
      add_known_origins(list_shapes(shape, TopAbs_FACE), tool_origins.faces, _origins.faces);
      add_known_origins(list_edges(shape), tool_origins.edges, _origins.edges);
      add_known_origins(list_vertices(shape), tool_origins.vertices, _origins.vertices);
      pieces.push_back(make_piece(_drafts.at(number.index()), shape, colors));
    }
  }

  void split_solids(const std::vector<PartNumber> &numbers)
  {
    const std::vector<TopoDS_Shape> solids = list_solids(numbers);
    BOPAlgo_PaveFiller intersections;
    intersect(intersections, solids);
    BOPAlgo_Builder builder;
    cut(builder, intersections, solids);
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

  // The previous model, which lives longer than the operation
  const CadModel *_model;
  std::vector<Draft> _drafts;
  // For each part of the previous model, those of the file that it comes from
  std::vector<std::vector<FilePartNumber>> _sources;
  PartOrigins _origins;
  // For each part of the new model, those of the previous one that it comes from
  std::vector<std::vector<PartNumber>> _built_from;
  // The new parts, by the number of the one that they replace. The list is empty if an earlier part
  // has the result, or if nothing is left of this one.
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

CadModel cut_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                   const std::vector<PartNumber> &tools)
{
  return PartOperation(model).subtract(parts, tools);
}

CadModel remove_parts(const CadModel &model, const std::vector<PartNumber> &parts)
{
  return PartOperation(model).remove(parts);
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
