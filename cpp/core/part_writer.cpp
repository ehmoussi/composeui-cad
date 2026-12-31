#include "core/part_writer.h"

#include "core/nameless_shapes.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/number.h"
#include "model/occt_handle.h"
#include "model/part_faces.h"

#include <algorithm>
#include <cstddef>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <tuple>
#include <vector>

#include <BRepBuilderAPI_Copy.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepTools.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <NCollection_DataMap.hxx>
#include <Quantity_Color.hxx>
#include <Quantity_TypeOfColor.hxx>
#include <STEPCAFControl_Writer.hxx>
#include <STEPConstruct.hxx>
#include <STEPControl_StepModelType.hxx>
#include <Standard_Handle.hxx>
#include <TCollection_ExtendedString.hxx>
#include <TDF_Label.hxx>
#include <TDataStd_Name.hxx>
#include <TDocStd_Document.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS_Shape.hxx>
#include <Transfer_FinderProcess.hxx>
#include <XCAFDoc_ColorTool.hxx>
#include <XCAFDoc_ColorType.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>
#include <XSControl_TransferWriter.hxx>
#include <XSControl_WorkSession.hxx>

namespace composeui_cad
{
namespace
{

void set_name(const TDF_Label &label, const std::string &name)
{
  // OCCT would write its own name instead of an empty one.
  const std::string text = name.empty() ? " " : name;
  TDataStd_Name::Set(label, TCollection_ExtendedString(text.c_str(), true));
}

Quantity_Color to_color(const FileColor &color)
{
  constexpr double maximum = 255.0;
  const auto &[red, green, blue] = color;
  return {red / maximum, green / maximum, blue / maximum, Quantity_TOC_sRGB};
}

// Writes the parts of a model in a STEP file, with their names, colors, and assemblies.
class PartWriter
{
public:
  PartWriter()
      : _document(make_handle<TDocStd_Document>(TCollection_ExtendedString("BinXCAF"))),
        _shapes(XCAFDoc_DocumentTool::ShapeTool(_document->Main())),
        _colors(XCAFDoc_DocumentTool::ColorTool(_document->Main()))
  {
  }

  // Each part has the names of its assemblies in `paths`.
  void write(const CadModel &model, const std::vector<std::vector<std::string>> &paths,
             const std::string &file)
  {
    const NamelessShapes nameless_shapes;
    for (std::size_t number = 0; number < model.parts().size(); ++number)
    {
      add_part(model.parts().at(number), paths.at(number), model.faces());
    }
    _shapes->UpdateAssemblies();
    STEPCAFControl_Writer writer;
    writer.SetNameMode(true);
    writer.SetColorMode(true);
    if (!writer.Transfer(_document, STEPControl_AsIs))
    {
      throw std::runtime_error("OCCT cannot convert the parts to STEP");
    }
    check_faces(writer);
    if (writer.Write(file.c_str()) != IFSelect_RetDone)
    {
      throw std::runtime_error("OCCT cannot write the STEP file");
    }
  }

private:
  using Path = std::vector<std::string>;
  // What can differ between two parts that have the same shape: the name, and the color of each
  // face
  struct Look
  {
    std::string name;
    std::vector<std::optional<FileColor>> face_colors;

    friend bool operator<(const Look &first, const Look &second)
    {
      return std::tie(first.name, first.face_colors) < std::tie(second.name, second.face_colors);
    }
  };

  // The assembly at the end of this path, created with those above it if they are new
  TDF_Label find_assembly(const Path &path)
  {
    Path names;
    TDF_Label last;
    for (const std::string &name : path)
    {
      names.push_back(name);
      const auto [place, is_new] = _assemblies.try_emplace(names);
      if (is_new)
      {
        place->second = _shapes->NewShape();
        set_name(place->second, name);
        if (!last.IsNull())
        {
          set_name(_shapes->AddComponent(last, place->second, TopLoc_Location()), name);
        }
      }
      last = place->second;
    }
    return last;
  }

  void add_part(const Part &part, const Path &path, const FaceShapes &faces)
  {
    Look look{part.name.value_or(""), {}};
    for (const TopoDS_Shape &face : list_shapes(part.shape, TopAbs_FACE))
    {
      const std::optional<FaceNumber> number = faces.find(face);
      look.face_colors.push_back(number ? find_color(part, *number) : part.color);
    }
    const TopLoc_Location &place = part.shape.Location();
    const TopoDS_Shape shape = part.shape.Located(TopLoc_Location());
    if (path.empty())
    {
      // Only an assembly can give a place to a part, so move the shape itself. The part is alone:
      // OCCT does not write a product at the top of the file if an assembly also uses it.
      add_product(BRepBuilderAPI_Transform(shape, place.Transformation(), true).Shape(), look);
      return;
    }
    set_name(_shapes->AddComponent(find_assembly(path), find_product(shape, look), place),
             look.name);
  }

  // Parts with the same shape and the same look are one product, which the file has once.
  TDF_Label find_product(const TopoDS_Shape &shape, const Look &look)
  {
    const auto [product, is_new] = _products.TryBound(shape, {}).try_emplace(look);
    if (is_new)
    {
      // OCCT can change a surface that it writes. It would also mix the colors of two products that
      // share a face.
      product->second = add_product(BRepBuilderAPI_Copy(shape, true).Shape(), look);
    }
    return product->second;
  }

  // The product owns this shape.
  TDF_Label add_product(const TopoDS_Shape &shape, const Look &look)
  {
    const TDF_Label product = _shapes->AddShape(shape, false);
    _written_shapes.push_back(shape);
    set_name(product, look.name);
    const auto &colors = look.face_colors;
    const std::optional<FileColor> first = colors.empty() ? std::nullopt : colors.front();
    if (std::all_of(colors.begin(), colors.end(),
                    [&](const auto &color) { return color == first; }))
    {
      if (first)
      {
        _colors->SetColor(product, to_color(*first), XCAFDoc_ColorSurf);
      }
    }
    else
    {
      // A face without a color would have the one of the part, so give each face its own.
      set_face_colors(product, shape, colors);
    }
    return product;
  }

  // OCCT only warns when it cannot convert a face.
  void check_faces(STEPCAFControl_Writer &writer) const
  {
    const Handle(Transfer_FinderProcess) process =
        writer.ChangeWriter().WS()->TransferWriter()->FinderProcess();
    for (const TopoDS_Shape &shape : _written_shapes)
    {
      for (const TopoDS_Shape &face : list_shapes(shape, TopAbs_FACE))
      {
        TopLoc_Location place;
        if (STEPConstruct::FindEntity(process, face, place).IsNull())
        {
          throw std::runtime_error("OCCT cannot convert a face to STEP");
        }
      }
    }
  }

  void set_face_colors(const TDF_Label &product, const TopoDS_Shape &shape,
                       const std::vector<std::optional<FileColor>> &colors)
  {
    const ShapeIndex faces = list_shapes(shape, TopAbs_FACE);
    for (int face = 1; face <= faces.Extent(); ++face)
    {
      if (const auto &color = colors.at(static_cast<std::size_t>(face) - 1); color)
      {
        _colors->SetColor(_shapes->AddSubShape(product, faces(face)), to_color(*color),
                          XCAFDoc_ColorSurf);
      }
    }
  }

  Handle(TDocStd_Document) _document;
  Handle(XCAFDoc_ShapeTool) _shapes;
  Handle(XCAFDoc_ColorTool) _colors;
  std::map<Path, TDF_Label> _assemblies;
  std::vector<TopoDS_Shape> _written_shapes;
  NCollection_DataMap<TopoDS_Shape, std::map<Look, TDF_Label>, TopTools_ShapeMapHasher> _products;
};

} // namespace

void write_step(const CadModel &model, const std::vector<std::vector<std::string>> &assemblies,
                const std::string &file)
{
  PartWriter().write(model, assemblies, file);
}

void write_brep(const CadModel &model, const std::string &file)
{
  if (!BRepTools::Write(model.shape(), file.c_str()))
  {
    throw std::runtime_error("OCCT cannot write the BREP file");
  }
}

} // namespace composeui_cad
