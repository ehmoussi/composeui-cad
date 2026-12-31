#pragma once

#include "core/occt_threads.h"
#include "core/triangles.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/model_keys.h"
#include "model/part_faces.h"

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <iterator>
#include <map>
#include <memory>
#include <numeric>
#include <optional>
#include <set>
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
#include <TopAbs_ShapeEnum.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

// The name of a group and the numbers of its parts
using PartGroup = std::pair<std::string, std::vector<int>>;

// The largest distance that OCCT accepts between the vertices or edges of a shape and its surfaces
inline double find_tolerance(const TopoDS_Shape &shape)
{
  return std::max(BRep_Tool::MaxTolerance(shape, TopAbs_VERTEX),
                  BRep_Tool::MaxTolerance(shape, TopAbs_EDGE));
}

// OCCT raises the tolerance of a vertex or an edge that it places badly. When it is no longer small
// compared with the shape, OCCT can take what is outside the shape for a part of its boundary, and
// `BRepCheck_Analyzer` accepts it. In the sample files, a good shape stays below 0.0003 times its
// size, and a wrong one is above 0.7 times.
inline bool is_imprecise(const TopoDS_Shape &shape)
{
  constexpr double largest_ratio = 0.01;
  Bnd_Box box;
  // Use the triangles, without the tolerances of the edges and vertices: the box could be infinite.
  BRepBndLib::AddOptimal(shape, box, true, false);
  return !box.IsVoid() && find_tolerance(shape) > largest_ratio * std::sqrt(box.SquareExtent());
}

// Changes the parts of a model, and gives a new model.
//
// It works on a copy: OCCT can change the tolerances and the triangles of the faces that it
// receives, and another thread can display them. The copy has the same surfaces and curves.
class PartOperation
{
public:
  explicit PartOperation(const CadModel &model)
      : _missing_shapes(model.missing_shapes()),
        _undefined_references(model.undefined_references()), _file(model.file())
  {
    const std::vector<std::vector<FaceOrigin>> origins = model.list_face_origins();
    const std::vector<std::vector<BoundaryOrigin>> edge_origins =
        model.boundaries().edges().list_origins();
    const std::vector<std::vector<BoundaryOrigin>> vertex_origins =
        model.boundaries().vertices().list_origins();
    const ShapeIndex &faces = model.faces();
    const std::vector<TopoDS_Shape> shapes = copy_shapes(model.parts(), faces.Extent());
    for (std::size_t index = 0; index < shapes.size(); ++index)
    {
      const Part &part = model.parts().at(index);
      Draft draft;
      draft.part.name = part.name;
      draft.part.path = part.path;
      draft.part.color = part.color;
      draft.part.assembly = part.assembly;
      draft.numbers = {index};
      _sources.push_back(part.sources.empty() ? std::vector<int>{part.key} : part.sources);
      draft.part.shape = shapes.at(index);
      const ShapeIndex originals = list_shapes(part.shape, TopAbs_FACE);
      const ShapeIndex copied_faces = list_shapes(draft.part.shape, TopAbs_FACE);
      for (int face = 1; face <= originals.Extent(); ++face)
      {
        const int number = faces.FindIndex(originals(face)) - 1;
        draft.colors.Bind(copied_faces(face), find_color(part, number));
        _origins.TryBind(copied_faces(face), origins.at(static_cast<std::size_t>(number)));
      }
      read_origins(model.boundaries().edges().find_numbers(list_edges(part.shape)),
                   list_edges(draft.part.shape), edge_origins, _edge_origins);
      read_origins(model.boundaries().vertices().find_numbers(list_vertices(part.shape)),
                   list_vertices(draft.part.shape), vertex_origins, _vertex_origins);
      _drafts.push_back(std::move(draft));
    }
  }

  // Each group gives one part for the parts that touch each other by a face or overlap.
  CadModel fuse(const std::vector<PartGroup> &groups)
  {
    // The largest tolerance in the group of each part. OCCT can change it, so read it before.
    std::vector<double> tolerances(_drafts.size(), 0.0);
    for (const auto &[name, numbers] : groups)
    {
      const std::vector<std::size_t> solids = find_solids(numbers);
      if (solids.size() > 1)
      {
        double largest = 0.0;
        for (const std::size_t number : solids)
        {
          largest = std::max(largest, find_tolerance(_drafts.at(number).part.shape));
        }
        for (const std::size_t number : solids)
        {
          tolerances.at(number) = largest;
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
    std::vector<int> numbers(_drafts.size());
    std::iota(numbers.begin(), numbers.end(), 0);
    const std::vector<std::size_t> solids = find_solids(numbers);
    if (solids.size() > 1)
    {
      split_solids(solids);
    }
    return build();
  }

private:
  using Shapes = NCollection_List<TopoDS_Shape>;
  using ShapeColors =
      NCollection_DataMap<TopoDS_Shape, std::optional<FileColor>, TopTools_ShapeMapHasher>;

  // For each shape, the places in the file that it comes from
  template <typename Origin>
  using OriginMap = NCollection_DataMap<TopoDS_Shape, std::vector<Origin>, TopTools_ShapeMapHasher>;

  using SolidOfFace = NCollection_DataMap<TopoDS_Shape, TopoDS_Shape, TopTools_ShapeMapHasher>;

  // A part of the next model, before its faces have their numbers. A face that is not in `colors`
  // has the color of the part.
  struct Draft
  {
    Part part;
    // The parts of the previous model that it comes from
    std::vector<std::size_t> numbers;
    ShapeColors colors;
  };

  // Give the origins of these edges or vertices of the model to their copies, which have the same
  // order.
  static void read_origins(const std::vector<int> &originals, const ShapeIndex &copies,
                           const std::vector<std::vector<BoundaryOrigin>> &origins,
                           OriginMap<BoundaryOrigin> &result)
  {
    int place = 0;
    for (const int number : originals)
    {
      ++place;
      result.TryBind(copies(place), origins.at(static_cast<std::size_t>(number)));
    }
  }

  // The copies have their faces in the same order.
  static std::vector<TopoDS_Shape> copy_shapes(const std::vector<Part> &parts, int face_count)
  {
    std::vector<TopoDS_Shape> copies;
    copies.reserve(parts.size());
    // Parts that share a face or an edge also share its vertices.
    ShapeIndex vertices;
    int part_vertices = 0;
    for (const Part &part : parts)
    {
      const ShapeIndex own = list_vertices(part.shape);
      part_vertices += own.Extent();
      for (const TopoDS_Shape &vertex : own)
      {
        vertices.Add(vertex);
      }
    }
    // A closed face can have no vertex.
    std::size_t part_faces = 0;
    for (const Part &part : parts)
    {
      part_faces += part.faces.size();
    }
    if (part_vertices == vertices.Extent() && part_faces == static_cast<std::size_t>(face_count))
    {
      // Copy a part that the assembly repeats once, so that the next model still repeats it.
      NCollection_DataMap<TopoDS_Shape, TopoDS_Shape, TopTools_ShapeMapHasher> known;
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
    std::vector<TopoDS_Shape> shapes;
    shapes.reserve(parts.size());
    for (const Part &part : parts)
    {
      shapes.push_back(part.shape);
    }
    BRepBuilderAPI_Copy copy(make_compound(shapes), false, true);
    for (TopoDS_Iterator child(copy.Shape()); child.More(); child.Next())
    {
      copies.push_back(child.Value());
    }
    return copies;
  }

  // The parts that are one solid. OCCT does not mix solids and surfaces: the others do not change.
  [[nodiscard]] std::vector<std::size_t> find_solids(const std::vector<int> &numbers) const
  {
    std::vector<std::size_t> solids;
    for (const int number : numbers)
    {
      const TopoDS_Shape &shape = _drafts.at(static_cast<std::size_t>(number)).part.shape;
      if (find_only_solid(shape) && has_surfaces(list_shapes(shape, TopAbs_FACE)))
      {
        solids.push_back(static_cast<std::size_t>(number));
      }
    }
    return solids;
  }

  [[nodiscard]] TopoDS_Shape find_solid(std::size_t number) const
  {
    return list_shapes(_drafts.at(number).part.shape, TopAbs_SOLID)(1);
  }

  static void check(const BOPAlgo_Options &algorithm)
  {
    if (algorithm.HasErrors())
    {
      std::ostringstream reason;
      algorithm.DumpErrors(reason);
      throw std::runtime_error("OCCT cannot combine these parts: " + reason.str());
    }
    // OCCT only warns, and goes on as if the two shapes did not touch.
    if (algorithm.GetReport()->HasAlert(
            STANDARD_TYPE(BOPAlgo_AlertIntersectionOfPairOfShapesFailed)))
    {
      throw std::runtime_error("OCCT cannot combine these parts: it does not find where two of "
                               "their faces or edges cross");
    }
  }

  void intersect(BOPAlgo_PaveFiller &intersections, const std::vector<std::size_t> &numbers) const
  {
    for (const std::size_t number : numbers)
    {
      intersections.AddArgument(find_solid(number));
    }
    intersections.SetRunParallel(can_use_threads());
    intersections.Perform();
    check(intersections);
  }

  // A file can have parts that are not precise. OCCT adds the tolerances of two shapes that touch,
  // so refuse only a tolerance that this does not explain.
  void check_precision(const CadModel &fused, const std::vector<double> &tolerances) const
  {
    constexpr double largest_increase = 2.0;
    for (std::size_t index = 0; index < fused.parts().size(); ++index)
    {
      const Part &part = fused.parts().at(index);
      const std::vector<std::size_t> &numbers = _built_from.at(index);
      const double before = tolerances.at(numbers.front());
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

  // What a solid or a face became. It can be unchanged, or gone.
  static Shapes find_images(BOPAlgo_Builder &builder, const TopoDS_Shape &shape)
  {
    Shapes images = builder.Modified(shape);
    if (images.IsEmpty() && !builder.IsDeleted(shape))
    {
      images.Append(shape);
    }
    return images;
  }

  // The colors of the faces that the faces of this part became. Keep the origins of its faces,
  // edges, and vertices too.
  void find_colors(BOPAlgo_Builder &builder, std::size_t number, ShapeColors &colors)
  {
    const Draft &draft = _drafts.at(number);
    for (const TopoDS_Shape &face : list_shapes(draft.part.shape, TopAbs_FACE))
    {
      for (const TopoDS_Shape &image : find_images(builder, face))
      {
        colors.TryBind(image, draft.colors.Find(face));
        if (!image.IsSame(face))
        {
          add_origins(_origins.Find(face), image, _origins);
        }
      }
    }
    follow(builder, list_edges(draft.part.shape), _edge_origins);
    follow(builder, list_vertices(draft.part.shape), _vertex_origins);
  }

  // Give the origins of these edges or vertices to what they became.
  static void follow(BOPAlgo_Builder &builder, const ShapeIndex &shapes,
                     OriginMap<BoundaryOrigin> &origins)
  {
    for (const TopoDS_Shape &shape : shapes)
    {
      for (const TopoDS_Shape &image : builder.Modified(shape))
      {
        // An edge that an earlier operation created has no origin.
        if (const std::vector<BoundaryOrigin> *own = origins.Seek(shape);
            own != nullptr && !image.IsSame(shape))
        {
          add_origins(std::vector(*own), image, origins);
        }
      }
    }
  }

  template <typename Origin>
  static void add_origins(const std::vector<Origin> &added, const TopoDS_Shape &image,
                          OriginMap<Origin> &result)
  {
    if (!result.IsBound(image))
    {
      result.Bind(image, added);
      return;
    }
    std::vector<Origin> &origins = result.ChangeFind(image);
    for (const Origin &origin : added)
    {
      if (std::find(origins.begin(), origins.end(), origin) == origins.end())
      {
        origins.push_back(origin);
      }
    }
  }

  // The parts that overlap or share a face, and those that they connect, together
  static std::vector<std::vector<std::size_t>> find_connected(
      BOPAlgo_PaveFiller &intersections, const std::vector<TopoDS_Shape> &solids)
  {
    BOPAlgo_Builder builder;
    for (const TopoDS_Shape &solid : solids)
    {
      builder.AddArgument(solid);
    }
    builder.SetRunParallel(can_use_threads());
    builder.PerformWithFiller(intersections);
    check(builder);
    std::vector<std::size_t> first_of(solids.size());
    std::iota(first_of.begin(), first_of.end(), std::size_t{0});
    NCollection_DataMap<TopoDS_Shape, std::size_t, TopTools_ShapeMapHasher> solid_of_face;
    for (std::size_t index = 0; index < solids.size(); ++index)
    {
      for (const TopoDS_Shape &piece : find_images(builder, solids.at(index)))
      {
        for (const TopoDS_Shape &face : list_shapes(piece, TopAbs_FACE))
        {
          if (!solid_of_face.IsBound(face))
          {
            solid_of_face.Bind(face, index);
            continue;
          }
          const std::size_t other = first_of.at(solid_of_face.Find(face));
          const std::size_t old = first_of.at(index);
          std::replace(first_of.begin(), first_of.end(), std::max(old, other),
                       std::min(old, other));
        }
      }
    }
    std::map<std::size_t, std::vector<std::size_t>> connected;
    for (std::size_t index = 0; index < solids.size(); ++index)
    {
      connected[first_of.at(index)].push_back(index);
    }
    std::vector<std::vector<std::size_t>> result;
    result.reserve(connected.size());
    for (auto &[first, indices] : connected)
    {
      result.push_back(std::move(indices));
    }
    return result;
  }

  void fuse_group(const std::string &name, const std::vector<std::size_t> &numbers)
  {
    std::vector<TopoDS_Shape> solids;
    solids.reserve(numbers.size());
    for (const std::size_t number : numbers)
    {
      solids.push_back(find_solid(number));
    }
    BOPAlgo_PaveFiller intersections;
    intersect(intersections, numbers);
    const auto connected = find_connected(intersections, solids);
    if (connected.size() == numbers.size())
    {
      return; // Nothing touches.
    }
    BOPAlgo_BOP fusion;
    fusion.SetOperation(BOPAlgo_FUSE);
    fusion.AddArgument(solids.front());
    for (std::size_t index = 1; index < solids.size(); ++index)
    {
      fusion.AddTool(solids.at(index));
    }
    fusion.SetRunParallel(can_use_threads());
    fusion.PerformWithFiller(intersections);
    check(fusion);
    SolidOfFace solid_of_face;
    for (const TopoDS_Shape &solid : list_shapes(fusion.Shape(), TopAbs_SOLID))
    {
      for (const TopoDS_Shape &face : list_shapes(solid, TopAbs_FACE))
      {
        solid_of_face.Bind(face, solid);
      }
    }
    for (const std::vector<std::size_t> &indices : connected)
    {
      if (indices.size() > 1)
      {
        std::vector<std::size_t> touching;
        touching.reserve(indices.size());
        for (const std::size_t index : indices)
        {
          touching.push_back(numbers.at(index));
        }
        merge(name, touching, fusion, solid_of_face);
      }
    }
  }

  // Replace the first of these parts with the solid that they became, and forget the others.
  void merge(const std::string &name, const std::vector<std::size_t> &numbers,
             BOPAlgo_Builder &fusion, const SolidOfFace &solid_of_face)
  {
    Draft merged;
    merged.part.name = name;
    for (const std::size_t number : numbers)
    {
      find_colors(fusion, number, merged.colors);
      merged.numbers.push_back(number);
    }
    std::sort(merged.numbers.begin(), merged.numbers.end());
    ShapeIndex solids;
    for (const auto &[face, color] : merged.colors.Items())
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
    merged.part.shape = solids(1);
    const std::size_t first = merged.numbers.front();
    merged.part.color = _drafts.at(first).part.color;
    for (const std::size_t number : merged.numbers)
    {
      _is_replaced.insert(number);
    }
    _results[first].push_back(std::move(merged));
  }

  void split_solids(const std::vector<std::size_t> &numbers)
  {
    BOPAlgo_PaveFiller intersections;
    intersect(intersections, numbers);
    BOPAlgo_Builder builder;
    for (const std::size_t number : numbers)
    {
      builder.AddArgument(find_solid(number));
    }
    builder.SetRunParallel(can_use_threads());
    builder.PerformWithFiller(intersections);
    check(builder);
    // Each piece belongs to the first part that has it.
    NCollection_DataMap<TopoDS_Shape, std::pair<std::size_t, std::size_t>, TopTools_ShapeMapHasher>
        places;
    for (const std::size_t number : numbers)
    {
      const Draft &draft = _drafts.at(number);
      ShapeColors colors;
      find_colors(builder, number, colors);
      std::vector<Draft> &pieces = _results[number];
      _is_replaced.insert(number);
      for (const TopoDS_Shape &shape : find_images(builder, find_solid(number)))
      {
        if (places.IsBound(shape))
        {
          const auto &[owner, index] = places.Find(shape);
          _results.at(owner).at(index).numbers.push_back(number);
          continue;
        }
        places.Bind(shape, {number, pieces.size()});
        Draft piece;
        piece.part = draft.part;
        piece.numbers = draft.numbers;
        piece.part.shape = shape;
        for (const TopoDS_Shape &face : list_shapes(shape, TopAbs_FACE))
        {
          if (const std::optional<FileColor> *color = colors.Seek(face); color != nullptr)
          {
            piece.colors.Bind(face, *color);
          }
        }
        pieces.push_back(std::move(piece));
      }
    }
  }

  // The parts of the file that a new part comes from. The first one gives its key.
  void set_sources(Draft &draft) const
  {
    std::vector<int> &sources = draft.part.sources;
    for (const std::size_t number : draft.numbers)
    {
      for (const int source : _sources.at(number))
      {
        if (std::find(sources.begin(), sources.end(), source) == sources.end())
        {
          sources.push_back(source);
        }
      }
    }
    draft.part.key = sources.front();
  }

  // The origins of these edges or vertices of the new model
  static BoundaryOrigins collect_origins(const ShapeIndex &shapes,
                                         const OriginMap<BoundaryOrigin> &origins)
  {
    BoundaryOrigins result;
    result.reserve(static_cast<std::size_t>(shapes.Extent()));
    int number = 0;
    for (const TopoDS_Shape &shape : shapes)
    {
      if (const std::vector<BoundaryOrigin> *own = origins.Seek(shape); own != nullptr)
      {
        for (const BoundaryOrigin &origin : *own)
        {
          result.emplace_back(origin, number);
        }
      }
      ++number;
    }
    return result;
  }

  // The new model. A part stays at the place of its first source.
  CadModel build()
  {
    std::vector<Draft> drafts;
    for (std::size_t number = 0; number < _drafts.size(); ++number)
    {
      if (_is_replaced.count(number) == 0)
      {
        drafts.push_back(std::move(_drafts.at(number)));
      }
      else if (const auto results = _results.find(number); results != _results.end())
      {
        std::move(results->second.begin(), results->second.end(), std::back_inserter(drafts));
      }
    }
    std::vector<TopoDS_Shape> shapes;
    shapes.reserve(drafts.size());
    for (const Draft &draft : drafts)
    {
      shapes.push_back(draft.part.shape);
    }
    const TopoDS_Compound shape = make_compound(shapes);
    const ShapeIndex faces = list_shapes(shape, TopAbs_FACE);
    std::vector<Part> parts;
    parts.reserve(drafts.size());
    for (Draft &draft : drafts)
    {
      FaceColors colors;
      for (const TopoDS_Shape &face : list_shapes(draft.part.shape, TopAbs_FACE))
      {
        const int number = faces.FindIndex(face) - 1;
        draft.part.faces.push_back(number);
        const std::optional<FileColor> *own_color = draft.colors.Seek(face);
        if (const auto color = own_color == nullptr ? draft.part.color : *own_color; color)
        {
          colors[number] = *color;
        }
      }
      std::sort(draft.part.faces.begin(), draft.part.faces.end());
      set_colors(draft.part, colors);
      set_sources(draft);
      _built_from.push_back(std::move(draft.numbers));
      parts.push_back(std::move(draft.part));
    }
    std::vector<std::pair<int, FaceOrigin>> origins;
    origins.reserve(static_cast<std::size_t>(faces.Extent()));
    for (int face = 1; face <= faces.Extent(); ++face)
    {
      for (const FaceOrigin &origin : _origins.Find(faces(face)))
      {
        origins.emplace_back(face - 1, origin);
      }
    }
    ChangedOrigins changed{
        collect_origins(list_edges(shape), _edge_origins),
        collect_origins(list_vertices(shape), _vertex_origins),
    };
    create_triangles(shape);
    return {shape,
            {std::move(parts), std::move(_file), std::move(origins), std::move(changed)},
            std::move(_missing_shapes),
            _undefined_references};
  }

  MissingShapes _missing_shapes;
  int _undefined_references;
  std::shared_ptr<const FileStructure> _file;
  std::vector<Draft> _drafts;
  // For each part of the previous model, those of the file that it comes from
  std::vector<std::vector<int>> _sources;
  // For each face, those of the file that it comes from
  OriginMap<FaceOrigin> _origins;
  // The same for the edges and vertices
  OriginMap<BoundaryOrigin> _edge_origins;
  OriginMap<BoundaryOrigin> _vertex_origins;
  // For each part of the new model, those of the previous one that it comes from
  std::vector<std::vector<std::size_t>> _built_from;
  // The parts that a new one replaces, and the new ones at the place of their first source
  std::set<std::size_t> _is_replaced;
  std::map<std::size_t, std::vector<Draft>> _results;
};

// The numbers of the parts whose shape breaks a rule of OCCT, or is not precise
inline std::vector<int> find_invalid_parts(const CadModel &model)
{
  // A part that the assembly repeats needs one check.
  NCollection_DataMap<TopoDS_Shape, bool, TopTools_ShapeMapHasher> is_valid;
  std::vector<int> numbers;
  for (std::size_t index = 0; index < model.parts().size(); ++index)
  {
    const TopoDS_Shape shape = model.parts().at(index).shape.Located(TopLoc_Location());
    if (!is_valid.IsBound(shape))
    {
      is_valid.Bind(shape, BRepCheck_Analyzer(shape).IsValid() && !is_imprecise(shape));
    }
    if (!is_valid.Find(shape))
    {
      numbers.push_back(static_cast<int>(index));
    }
  }
  return numbers;
}

} // namespace composeui_cad
