#pragma once

#include "core/nameless_shapes.h"
#include "model/model.h"
#include "model/model_keys.h"
#include "model/occt_handle.h"
#include "model/part_faces.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <memory>
#include <numeric>
#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <NCollection_DataMap.hxx>
#include <NCollection_IndexedMap.hxx>
#include <NCollection_Map.hxx>
#include <NCollection_Sequence.hxx>
#include <Quantity_Color.hxx>
#include <Quantity_TypeOfColor.hxx>
#include <STEPCAFControl_ExternFile.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_ErrorHandler.hxx>
#include <Standard_Failure.hxx>
#include <Standard_Handle.hxx>
#include <Standard_Transient.hxx>
#include <Standard_Type.hxx>
#include <StepBasic_ProductDefinition.hxx>
#include <StepData_StepModel.hxx>
#include <StepRepr_MappedItem.hxx>
#include <StepRepr_NextAssemblyUsageOccurrence.hxx>
#include <StepShape_Face.hxx>
#include <StepShape_ShapeRepresentation.hxx>
#include <StepShape_SolidModel.hxx>
#include <StepVisual_TessellatedFace.hxx>
#include <TCollection_AsciiString.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TDF_Label.hxx>
#include <TDataStd_Name.hxx>
#include <TDocStd_Document.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS_Iterator.hxx>
#include <TopoDS_Shape.hxx>
#include <TransferBRep.hxx>
#include <Transfer_TransientProcess.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_ColorType.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <XCAFPrs_DocumentExplorer.hxx>
#include <XCAFPrs_DocumentNode.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>

namespace composeui_cad
{

// Reads the parts of a file, with their names and colors, once its shapes are converted.
//
// `STEPCAFControl_Reader::Transfer` would convert the shapes itself. It would also read the other
// files that this one names, which can be anywhere on the disk. So this class runs only the steps
// that follow the conversion.
class PartReader : private STEPCAFControl_Reader
{
public:
  // The reader of the shapes: call `ReadFile` and `TransferRoots` before `read`.
  STEPControl_Reader &shapes()
  {
    return ChangeReader();
  }

  // The parts of this shape, which `shapes().OneShape()` gave. Each face belongs to one part: the
  // faces whose part cannot be read are in a last part, without a name.
  PartList read(const TopoDS_Shape &shape)
  {
    _faces = list_shapes(shape, TopAbs_FACE);
    const NamelessShapes nameless_shapes;
    run_protected([&] { find_entities(); });
    Document document;
    run_protected([&] { document = read_document(); });
    add_other_faces(document);
    FaceOrigins::Pairs origins = find_origins(document.parts);
    PartList list;
    list.parts = std::move(document.parts);
    list.file = std::make_shared<const FileStructure>(std::move(document.file));
    list.face_origins = std::move(origins);
    return list;
  }

private:
  using ShapeSet = NCollection_Map<TopoDS_Shape, TopTools_ShapeMapHasher>;
  using Definitions = NCollection_DataMap<TopoDS_Shape, Handle(StepBasic_ProductDefinition),
                                          TopTools_ShapeMapHasher>;

  // The components of an assembly, by their shape at its place in it
  using Components =
      NCollection_DataMap<TopoDS_Shape, std::vector<TDF_Label>, TopTools_ShapeMapHasher>;
  using Assemblies = NCollection_DataMap<TopoDS_Shape, Components, TopTools_ShapeMapHasher>;

  struct Document
  {
    std::vector<Part> parts;
    FileStructure file;
  };

  // The names and colors of a damaged file can make OCCT fail, or crash as in `SegfaultGuard`. The
  // shapes are still good, so go on with what OCCT read before.
  template <typename Operation> static void run_protected(const Operation &operation)
  {
    try
    {
      OCC_CATCH_SIGNALS
      operation();
    }
    catch (const Standard_Failure &)
    {
      return;
    }
  }

  static void add_components(const TopoDS_Shape &shape, ShapeSet &shapes)
  {
    std::vector<TopoDS_Shape> next = {shape};
    while (!next.empty())
    {
      const TopoDS_Shape component = next.back();
      next.pop_back();
      // A part that the assembly repeats needs one visit.
      if (shapes.Add(component.Located(TopLoc_Location())) &&
          component.ShapeType() == TopAbs_COMPOUND)
      {
        for (TopoDS_Iterator child(component); child.More(); child.Next())
        {
          next.push_back(child.Value());
        }
      }
    }
  }

  // Call `visit` with the results of the conversion and each entity of the file.
  template <typename Visit> void visit_entities(const Visit &visit)
  {
    const Handle(XSControl_WorkSession) session = shapes().WS();
    const Handle(Transfer_TransientProcess) process = session->TransferReader()->TransientProcess();
    const Handle(Interface_InterfaceModel) entities = session->Model();
    for (int index = 1; index <= entities->NbEntities(); ++index)
    {
      visit(process, entities->Value(index));
    }
  }

  // Find the shapes that are a part or an assembly, and not only a group of shapes in a part.
  void find_products(ShapeSet &products, Definitions &definitions)
  {
    ShapeSet components;
    for (int index = 1; index <= shapes().NbShapes(); ++index)
    {
      add_components(shapes().Shape(index), components);
    }
    visit_entities([&](const Handle(Transfer_TransientProcess) &process,
                       const Handle(Standard_Transient) &entity) {
      const auto definition = Handle(StepBasic_ProductDefinition)::DownCast(entity);
      if (definition.IsNull() && !entity->IsKind(STANDARD_TYPE(StepShape_ShapeRepresentation)))
      {
        return;
      }
      const TopoDS_Shape shape = TransferBRep::ShapeResult(process, entity);
      if (shape.IsNull() || !components.Contains(shape))
      {
        return;
      }
      products.Add(shape);
      if (!definition.IsNull())
      {
        definitions.Bind(shape, definition);
      }
    });
  }

  // OCCT's own steps, as in `STEPCAFControl_Reader::Transfer`
  void fill(const Handle(TDocStd_Document) & document)
  {
    ShapeSet products;
    Definitions definitions;
    find_products(products, definitions);
    // Without a file, OCCT reads the product from this one.
    const NCollection_DataMap<Handle(StepBasic_ProductDefinition),
                              Handle(STEPCAFControl_ExternFile)>
        other_files;
    const Handle(XCAFDoc_ShapeTool) shape_tool = XCAFDoc_DocumentTool::ShapeTool(document->Main());
    for (int index = 1; index <= shapes().NbShapes(); ++index)
    {
      AddShape(shapes().Shape(index), shape_tool, products, definitions, other_files);
    }
    run_protected([&] { find_label_entities(definitions); });
    const Handle(XSControl_WorkSession) session = shapes().WS();
    // A wrong color must not lose the names.
    run_protected([&] { ReadColors(session, document); });
    run_protected([&] { ReadNames(session, document, other_files); });
  }

  [[nodiscard]] int find_number(const Handle(Standard_Transient) & entity)
  {
    const auto model = Handle(StepData_StepModel)::DownCast(shapes().WS()->Model());
    return model.IsNull() ? 0 : model->IdentLabel(entity);
  }

  // What an entity describes, if it is a face or a solid
  static std::optional<TopAbs_ShapeEnum> find_type(const Handle(Standard_Transient) & entity)
  {
    if (entity->IsKind(STANDARD_TYPE(StepShape_Face)) ||
        entity->IsKind(STANDARD_TYPE(StepVisual_TessellatedFace)))
    {
      return TopAbs_FACE;
    }
    return entity->IsKind(STANDARD_TYPE(StepShape_SolidModel)) ? std::optional(TopAbs_SOLID)
                                                               : std::nullopt;
  }

  // Find the entity of each face and solid. An assembly can repeat them at several places.
  void find_entities()
  {
    visit_entities([&](const Handle(Transfer_TransientProcess) &process,
                       const Handle(Standard_Transient) &entity) {
      const std::optional<TopAbs_ShapeEnum> type = find_type(entity);
      const TopoDS_Shape result =
          type ? TransferBRep::ShapeResult(process, entity) : TopoDS_Shape();
      if (result.IsNull())
      {
        return;
      }
      // OCCT can cut a face or a solid.
      for (const TopoDS_Shape &shape : list_shapes(result, *type))
      {
        _entities.TryBind(shape.Located(TopLoc_Location()), find_number(entity));
      }
    });
  }

  // The number of the entity of this item, or 0
  template <typename Entities, typename Item>
  static int find_entity(const Entities &entities, const Item &item)
  {
    const int *entity = entities.Seek(item);
    return entity == nullptr ? 0 : *entity;
  }

  [[nodiscard]] int find_shape_entity(const TopoDS_Shape &shape) const
  {
    return find_entity(_entities, shape.Located(TopLoc_Location()));
  }

  // Find the entity of each product and of each use of a component in an assembly. A file places a
  // component with an "assembly usage", or with a "mapped item" in the shape of the assembly.
  void find_label_entities(const Definitions &definitions)
  {
    for (const auto &[shape, definition] : definitions.Items())
    {
      if (const TDF_Label *label = GetShapeLabelMap().Seek(shape); label != nullptr)
      {
        _label_entities.TryBind(*label, find_number(definition));
      }
    }
    Assemblies assemblies;
    visit_entities([&](const Handle(Transfer_TransientProcess) &process,
                       const Handle(Standard_Transient) &entity) {
      if (const auto use = Handle(StepRepr_NextAssemblyUsageOccurrence)::DownCast(entity);
          !use.IsNull() && !use->RelatingProductDefinition().IsNull())
      {
        add_use(TransferBRep::ShapeResult(process, use->RelatingProductDefinition()),
                TransferBRep::ShapeResult(process, use), find_number(use), assemblies);
      }
      else if (const auto shape = Handle(StepShape_ShapeRepresentation)::DownCast(entity);
               !shape.IsNull() && !shape->Items().IsNull())
      {
        add_mapped_items(process, shape, assemblies);
      }
    });
  }

  // Find the entities of the components that this shape of an assembly places with a mapped item.
  void add_mapped_items(const Handle(Transfer_TransientProcess) & process,
                        const Handle(StepShape_ShapeRepresentation) & assembly,
                        Assemblies &assemblies)
  {
    const TopoDS_Shape result = TransferBRep::ShapeResult(process, assembly);
    if (result.IsNull())
    {
      return;
    }
    if (const TDF_Label *label = GetShapeLabelMap().Seek(result); label != nullptr)
    {
      _label_entities.TryBind(*label, find_number(assembly)); // Without a product
    }
    for (int item = 1; item <= assembly->NbItems(); ++item)
    {
      if (const auto use = Handle(StepRepr_MappedItem)::DownCast(assembly->ItemsValue(item));
          !use.IsNull())
      {
        add_use(result, TransferBRep::ShapeResult(process, use), find_number(use), assemblies);
      }
    }
  }

  // Give the entity of a use to the first component that has this shape and no entity: two uses can
  // be at the same place.
  void add_use(const TopoDS_Shape &assembly, const TopoDS_Shape &component, int entity,
               Assemblies &assemblies)
  {
    if (component.IsNull() || assembly.IsNull() || !GetShapeLabelMap().IsBound(assembly))
    {
      return;
    }
    if (!assemblies.IsBound(assembly))
    {
      assemblies.Bind(assembly, find_components(assembly));
    }
    std::vector<TDF_Label> *labels = assemblies.ChangeFind(assembly).ChangeSeek(component);
    if (labels != nullptr && !labels->empty())
    {
      _label_entities.TryBind(labels->front(), entity);
      labels->erase(labels->begin());
    }
  }

  // `AddShape` gave a label to each component, in this order.
  [[nodiscard]] Components find_components(const TopoDS_Shape &assembly) const
  {
    Components components;
    NCollection_Sequence<TDF_Label> labels;
    XCAFDoc_ShapeTool::GetComponents(GetShapeLabelMap().Find(assembly), labels);
    int index = 1;
    for (TopoDS_Iterator child(assembly); child.More() && index <= labels.Length();
         child.Next(), ++index)
    {
      components.TryBound(child.Value(), {}).push_back(labels.Value(index));
    }
    return components;
  }

  // The step of a key for a use of a component, or for a whole model. Without the entity of the
  // use, take the one of what it places, with its place in the assembly.
  [[nodiscard]] std::string make_step(const XCAFPrs_DocumentNode &node) const
  {
    if (const int entity = find_entity(_label_entities, node.Label); entity != 0)
    {
      return make_key_step(entity, 0);
    }
    return make_key_step(find_entity(_label_entities, node.RefLabel), node.Label.Tag());
  }

  // The start of the keys of what is directly in an assembly, or in none
  static std::string make_key_start(const FileStructure &file, const std::optional<int> &assembly)
  {
    return assembly ? file.assembly_keys.get(*assembly) + "/" : std::string();
  }

  Document read_document()
  {
    const Handle(TDocStd_Document) document =
        make_handle<TDocStd_Document>(TCollection_ExtendedString("BinXCAF"));
    fill(document);
    Document result;
    std::map<std::string, int> assemblies;
    for (XCAFPrs_DocumentExplorer explorer(document, XCAFPrs_DocumentExplorerFlags_OnlyLeafNodes);
         explorer.More(); explorer.Next())
    {
      const std::optional<int> assembly = add_assemblies(explorer, assemblies, result.file);
      add_parts(explorer, assembly, result);
    }
    return result;
  }

  // Add the assemblies above a part that are not in the file yet. Return the one that contains the
  // part. `known` has the number of each assembly by the identifier of its node.
  std::optional<int> add_assemblies(const XCAFPrs_DocumentExplorer &explorer,
                                    std::map<std::string, int> &known, FileStructure &file) const
  {
    std::optional<int> parent;
    for (int depth = 0; depth < explorer.CurrentDepth(); ++depth)
    {
      const XCAFPrs_DocumentNode &node = explorer.Current(depth);
      const auto [place, is_new] =
          known.try_emplace(node.Id.ToCString(), static_cast<int>(file.assemblies.size()));
      const int number = place->second;
      if (is_new)
      {
        file.assembly_keys.add(make_key_start(file, parent) + make_step(node));
        (parent ? file.assemblies.at(static_cast<std::size_t>(*parent)).assemblies
                : file.top_assemblies)
            .push_back(number);
        const std::string name = read_node_name(node, false);
        file.assemblies.push_back({name.empty() ? std::nullopt : std::optional(name), parent, {}});
      }
      parent = number;
    }
    return parent;
  }

  static std::string read_name(const TDF_Label &label)
  {
    Handle(TDataStd_Name) attribute;
    if (!label.FindAttribute(TDataStd_Name::GetID(), attribute))
    {
      return {};
    }
    TCollection_AsciiString name(attribute->Get());
    name.LeftAdjust();
    name.RightAdjust();
    return name.ToCString();
  }

  // An assembly names each use of a component. Many programs write only a number or this text.
  static std::string read_use_name(const TDF_Label &label)
  {
    const std::string name = read_name(label);
    const bool is_number = name.find_first_not_of("0123456789") == std::string::npos;
    return is_number || name == "Next assembly relationship" ? std::string() : name;
  }

  // The part has the name of its product, which is the same for all its uses.
  static std::string read_node_name(const XCAFPrs_DocumentNode &node, bool is_part)
  {
    const std::string product = read_name(node.RefLabel);
    const std::string use = read_use_name(node.Label);
    return use.empty() || (is_part && !product.empty()) ? product : use;
  }

  // From the whole model to the part. A shape without a name takes the name above it.
  static std::vector<std::string> read_names(const XCAFPrs_DocumentExplorer &explorer)
  {
    std::vector<std::string> names;
    for (int depth = 0; depth <= explorer.CurrentDepth(); ++depth)
    {
      std::string name = read_node_name(explorer.Current(depth), depth == explorer.CurrentDepth());
      if (!name.empty())
      {
        names.push_back(std::move(name));
      }
    }
    return names;
  }

  static FileColor to_file_color(const Quantity_Color &color)
  {
    double red = 0.0;
    double green = 0.0;
    double blue = 0.0;
    color.Values(red, green, blue, Quantity_TOC_sRGB);
    const auto to_byte = [](double share) {
      constexpr double maximum = 255.0;
      return static_cast<std::uint8_t>(std::lround(share * maximum));
    };
    return {to_byte(red), to_byte(green), to_byte(blue)};
  }

  // The numbers of the faces of a shape, from 0
  [[nodiscard]] std::vector<int> find_faces(const TopoDS_Shape &shape) const
  {
    std::vector<int> numbers;
    for (const TopoDS_Shape &face : list_shapes(shape, TopAbs_FACE))
    {
      if (const int index = _faces.FindIndex(face); index > 0)
      {
        numbers.push_back(index - 1);
      }
    }
    return numbers;
  }

  // The color of each face: its own, else the one of its shell, of its solid, and of the part.
  [[nodiscard]] FaceColors read_colors(const XCAFPrs_DocumentNode &node,
                                       const std::vector<int> &faces) const
  {
    FaceColors colors;
    if (node.Style.IsSetColorSurf())
    {
      for (const int face : faces)
      {
        colors[face] = to_file_color(node.Style.GetColorSurf());
      }
    }
    std::vector<std::pair<TopoDS_Shape, FileColor>> shapes;
    NCollection_Sequence<TDF_Label> labels;
    XCAFDoc_ShapeTool::GetSubShapes(node.RefLabel, labels);
    for (const TDF_Label &label : labels)
    {
      Quantity_Color color;
      if (XCAFDoc_ColorTool::GetColor(label, XCAFDoc_ColorSurf, color) ||
          XCAFDoc_ColorTool::GetColor(label, XCAFDoc_ColorGen, color))
      {
        shapes.emplace_back(XCAFDoc_ShapeTool::GetShape(label).Moved(node.Location),
                            to_file_color(color));
      }
    }
    // OCCT numbers the types from the compound to the vertex.
    std::stable_sort(shapes.begin(), shapes.end(), [](const auto &first, const auto &second) {
      return first.first.ShapeType() < second.first.ShapeType();
    });
    for (const auto &[shape, color] : shapes)
    {
      for (const int face : find_faces(shape))
      {
        colors[face] = color;
      }
    }
    return colors;
  }

  void add_parts(const XCAFPrs_DocumentExplorer &explorer, const std::optional<int> &assembly,
                 Document &document)
  {
    const XCAFPrs_DocumentNode &node = explorer.Current();
    const TopoDS_Shape shape = XCAFDoc_ShapeTool::GetShape(node.RefLabel).Located(node.Location);
    if (shape.IsNull())
    {
      return;
    }
    Part part;
    part.assembly = assembly;
    part.path = read_names(explorer);
    if (!part.path.empty())
    {
      part.name = std::move(part.path.back());
      part.path.pop_back();
    }
    const std::vector<int> faces = find_faces(shape);
    const FaceColors colors = read_colors(node, faces);
    const std::string key = make_key_start(document.file, assembly) + make_step(node);
    const ShapeIndex solids = list_shapes(shape, TopAbs_SOLID);
    if (solids.Extent() < 2)
    {
      add_part(part, key, shape, faces, colors, document);
      return;
    }
    // Each solid gives a part, and the other faces give one more.
    const std::string key_start = key + "/";
    int rank = 0;
    for (const TopoDS_Shape &solid : solids)
    {
      ++rank;
      const int entity = find_shape_entity(solid);
      const std::string solid_key = key_start + make_key_step(entity, entity == 0 ? rank : 0);
      add_part(part, solid_key, solid, find_faces(solid), colors, document);
    }
    add_part_of_faces(part, key, faces, colors, document);
  }

  void mark_used(const std::vector<int> &faces)
  {
    for (const int face : faces)
    {
      _is_used.at(static_cast<std::size_t>(face)) = true;
    }
  }

  void add_part(Part part, const std::string &key, const TopoDS_Shape &shape,
                std::vector<int> faces, const FaceColors &colors, Document &document)
  {
    if (faces.empty())
    {
      return;
    }
    _is_used.resize(static_cast<std::size_t>(_faces.Extent()));
    mark_used(faces);
    std::sort(faces.begin(), faces.end());
    part.faces = std::move(faces);
    part.shape = shape;
    part.key = document.file.part_keys.add(key);
    set_colors(part, colors);
    document.parts.push_back(std::move(part));
  }

  // Add a part with those of these faces that are in no part.
  void add_part_of_faces(const Part &part, const std::string &key, const std::vector<int> &faces,
                         const FaceColors &colors, Document &document)
  {
    std::vector<int> others;
    std::vector<TopoDS_Shape> shapes;
    for (const int face : faces)
    {
      if (!_is_used.at(static_cast<std::size_t>(face)))
      {
        others.push_back(face);
        shapes.push_back(_faces(face + 1));
      }
    }
    add_part(part, key, make_compound(shapes), std::move(others), colors, document);
  }

  void add_other_faces(Document &document)
  {
    // A failure can leave marks on the faces of parts that are lost.
    _is_used.assign(static_cast<std::size_t>(_faces.Extent()), false);
    for (const Part &part : document.parts)
    {
      mark_used(part.faces);
    }
    std::vector<int> all(static_cast<std::size_t>(_faces.Extent()));
    std::iota(all.begin(), all.end(), 0);
    add_part_of_faces({}, "~", all, {}, document);
  }

  // The place of each face in the file. A face that several parts share has one in each of them.
  [[nodiscard]] FaceOrigins::Pairs find_origins(const std::vector<Part> &parts) const
  {
    FaceOrigins::Pairs origins;
    origins.reserve(static_cast<std::size_t>(_faces.Extent()));
    for (const Part &part : parts)
    {
      std::map<int, int> counts;
      for (const int face : part.faces)
      {
        const int entity = find_shape_entity(_faces(face + 1));
        const int rank = ++counts[entity];
        origins.push_back({{part.key, entity, entity != 0 && rank == 1 ? 0 : rank}, face});
      }
    }
    return origins;
  }

  ShapeIndex _faces;
  std::vector<bool> _is_used;
  // The number in the file of the faces and solids, without their place in the model
  NCollection_DataMap<TopoDS_Shape, int, TopTools_ShapeMapHasher> _entities;
  // The same for the products and the uses of a component
  NCollection_DataMap<TDF_Label, int> _label_entities;
};

} // namespace composeui_cad
