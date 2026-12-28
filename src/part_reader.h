#pragma once

#include "model.h"
#include "occt_handle.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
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
#include <StepShape_ShapeRepresentation.hxx>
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
  std::vector<Part> read(const TopoDS_Shape &shape)
  {
    TopExp::MapShapes(shape, TopAbs_FACE, _faces);
    std::vector<Part> parts;
    // OCCT would name "SOLID" or "COMPOUND" a shape that has no name in the file.
    const bool names_shapes = XCAFDoc_ShapeTool::AutoNaming();
    XCAFDoc_ShapeTool::SetAutoNaming(false);
    run_protected([&] { parts = read_document(); });
    XCAFDoc_ShapeTool::SetAutoNaming(names_shapes);
    add_other_faces(parts);
    return parts;
  }

private:
  using ShapeSet = NCollection_Map<TopoDS_Shape, TopTools_ShapeMapHasher>;
  using FaceColors = std::map<int, FileColor>;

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

  // OCCT's own steps, as in `STEPCAFControl_Reader::Transfer`
  void fill(const Handle(TDocStd_Document) & document)
  {
    const Handle(XSControl_WorkSession) session = shapes().WS();
    ShapeSet components;
    for (int index = 1; index <= shapes().NbShapes(); ++index)
    {
      add_components(shapes().Shape(index), components);
    }
    // The components that are a part or an assembly, and not only a group of shapes in a part
    ShapeSet products;
    NCollection_DataMap<TopoDS_Shape, Handle(StepBasic_ProductDefinition), TopTools_ShapeMapHasher>
        definitions;
    // Without a file, OCCT reads the product from this one.
    const NCollection_DataMap<Handle(StepBasic_ProductDefinition),
                              Handle(STEPCAFControl_ExternFile)>
        other_files;
    const Handle(Transfer_TransientProcess) process = session->TransferReader()->TransientProcess();
    const Handle(Interface_InterfaceModel) entities = session->Model();
    for (int index = 1; index <= entities->NbEntities(); ++index)
    {
      const Handle(Standard_Transient) entity = entities->Value(index);
      const auto definition = Handle(StepBasic_ProductDefinition)::DownCast(entity);
      if (definition.IsNull() && !entity->IsKind(STANDARD_TYPE(StepShape_ShapeRepresentation)))
      {
        continue;
      }
      const TopoDS_Shape shape = TransferBRep::ShapeResult(process, entity);
      if (shape.IsNull() || !components.Contains(shape))
      {
        continue;
      }
      products.Add(shape);
      if (!definition.IsNull())
      {
        definitions.Bind(shape, definition);
      }
    }
    const Handle(XCAFDoc_ShapeTool) shape_tool = XCAFDoc_DocumentTool::ShapeTool(document->Main());
    for (int index = 1; index <= shapes().NbShapes(); ++index)
    {
      AddShape(shapes().Shape(index), shape_tool, products, definitions, other_files);
    }
    // A wrong color must not lose the names.
    run_protected([&] { ReadColors(session, document); });
    run_protected([&] { ReadNames(session, document, other_files); });
  }

  std::vector<Part> read_document()
  {
    const Handle(TDocStd_Document) document =
        make_handle<TDocStd_Document>(TCollection_ExtendedString("BinXCAF"));
    fill(document);
    std::vector<Part> parts;
    for (XCAFPrs_DocumentExplorer explorer(document, XCAFPrs_DocumentExplorerFlags_OnlyLeafNodes);
         explorer.More(); explorer.Next())
    {
      add_parts(explorer, parts);
    }
    return parts;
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

  // From the whole model to the part. A shape without a name takes the name above it.
  static std::vector<std::string> read_names(const XCAFPrs_DocumentExplorer &explorer)
  {
    std::vector<std::string> names;
    for (int depth = 0; depth <= explorer.CurrentDepth(); ++depth)
    {
      const XCAFPrs_DocumentNode &node = explorer.Current(depth);
      const std::string product = read_name(node.RefLabel);
      const std::string use = read_use_name(node.Label);
      // The part has the name of its product, which is the same for all its uses.
      const bool is_part = depth == explorer.CurrentDepth();
      const std::string &name = use.empty() || (is_part && !product.empty()) ? product : use;
      if (!name.empty())
      {
        names.push_back(name);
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
    NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> faces;
    TopExp::MapShapes(shape, TopAbs_FACE, faces);
    std::vector<int> numbers;
    for (const TopoDS_Shape &face : faces)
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

  // A part with several solids gives one part for each of them, and one for the other faces.
  static std::vector<TopoDS_Shape> find_solids(const TopoDS_Shape &shape)
  {
    NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> solids;
    TopExp::MapShapes(shape, TopAbs_SOLID, solids);
    if (solids.Extent() < 2)
    {
      return {};
    }
    return {solids.begin(), solids.end()};
  }

  void add_parts(const XCAFPrs_DocumentExplorer &explorer, std::vector<Part> &parts)
  {
    const XCAFPrs_DocumentNode &node = explorer.Current();
    const TopoDS_Shape shape = XCAFDoc_ShapeTool::GetShape(node.RefLabel).Located(node.Location);
    if (shape.IsNull())
    {
      return;
    }
    Part part;
    part.path = read_names(explorer);
    if (!part.path.empty())
    {
      part.name = std::move(part.path.back());
      part.path.pop_back();
    }
    const std::vector<int> faces = find_faces(shape);
    const FaceColors colors = read_colors(node, faces);
    for (const TopoDS_Shape &solid : find_solids(shape))
    {
      add_part(part, find_faces(solid), colors, parts);
    }
    add_part(part, faces, colors, parts);
  }

  // Add the part if one of these faces is in no other part.
  void add_part(Part part, const std::vector<int> &faces, const FaceColors &colors,
                std::vector<Part> &parts)
  {
    _is_used.resize(static_cast<std::size_t>(_faces.Extent()));
    for (const int face : faces)
    {
      if (!_is_used.at(static_cast<std::size_t>(face)))
      {
        _is_used.at(static_cast<std::size_t>(face)) = true;
        part.faces.push_back(face);
      }
    }
    if (part.faces.empty())
    {
      return;
    }
    std::sort(part.faces.begin(), part.faces.end());
    set_colors(part, colors);
    parts.push_back(std::move(part));
  }

  // The part has the color of most of its faces: some programs give the color to each face.
  static void set_colors(Part &part, const FaceColors &colors)
  {
    const auto find_color = [&](int face) {
      const auto color = colors.find(face);
      return color == colors.end() ? std::nullopt : std::optional(color->second);
    };
    std::map<std::optional<FileColor>, std::size_t> counts;
    for (const int face : part.faces)
    {
      ++counts[find_color(face)];
    }
    part.color =
        std::max_element(counts.begin(), counts.end(), [](const auto &first, const auto &second) {
          return first.second < second.second;
        })->first;
    for (const int face : part.faces)
    {
      if (const auto color = find_color(face); color != part.color)
      {
        part.face_colors[face] = color;
      }
    }
  }

  void add_other_faces(std::vector<Part> &parts)
  {
    // A failure can leave marks on the faces of parts that are lost.
    _is_used.assign(static_cast<std::size_t>(_faces.Extent()), false);
    for (const Part &part : parts)
    {
      for (const int face : part.faces)
      {
        _is_used.at(static_cast<std::size_t>(face)) = true;
      }
    }
    std::vector<int> all(static_cast<std::size_t>(_faces.Extent()));
    std::iota(all.begin(), all.end(), 0);
    add_part({}, all, {}, parts);
  }

  NCollection_IndexedMap<TopoDS_Shape, TopTools_ShapeMapHasher> _faces;
  std::vector<bool> _is_used;
};

} // namespace composeui_cad
