#pragma once

#include "model/model.h"
#include "model/model_edges.h"
#include "model/model_keys.h"
#include "model/number.h"
#include "model/part_faces.h"

#include <map>
#include <optional>
#include <string>
#include <vector>

#include <NCollection_DataMap.hxx>
#include <NCollection_Map.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_Handle.hxx>
#include <Standard_Transient.hxx>
#include <StepBasic_ProductDefinition.hxx>
#include <StepData_StepModel.hxx>
#include <StepShape_ShapeRepresentation.hxx>
#include <TDF_Label.hxx>
#include <TDocStd_Document.hxx>
#include <TopTools_ShapeMapHasher.hxx>
#include <TopoDS_Shape.hxx>
#include <Transfer_TransientProcess.hxx>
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
  PartList read(const TopoDS_Shape &shape);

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
  void find_products(ShapeSet &products, Definitions &definitions);

  // OCCT's own steps, as in `STEPCAFControl_Reader::Transfer`
  void fill(const Handle(TDocStd_Document) & document);

  [[nodiscard]] int find_number(const Handle(Standard_Transient) & entity)
  {
    const auto model = Handle(StepData_StepModel)::DownCast(shapes().WS()->Model());
    return model.IsNull() ? 0 : model->IdentLabel(entity);
  }

  // Find the entity of each face and solid. An assembly can repeat them at several places.
  void find_entities();

  [[nodiscard]] int find_shape_entity(const TopoDS_Shape &shape) const;

  // Find the entity of each product and of each use of a component in an assembly. A file places a
  // component with an "assembly usage", or with a "mapped item" in the shape of the assembly.
  void find_label_entities(const Definitions &definitions);

  // Find the entities of the components that this shape of an assembly places with a mapped item.
  void add_mapped_items(const Handle(Transfer_TransientProcess) & process,
                        const Handle(StepShape_ShapeRepresentation) & assembly,
                        Assemblies &assemblies);

  // Give the entity of a use to the first component that has this shape and no entity: two uses can
  // be at the same place.
  void add_use(const TopoDS_Shape &assembly, const TopoDS_Shape &component, int entity,
               Assemblies &assemblies);

  // `AddShape` gave a label to each component, in this order.
  [[nodiscard]] Components find_components(const TopoDS_Shape &assembly) const;

  // The step of a key for a use of a component, or for a whole model. Without the entity of the
  // use, take the one of what it places, with its place in the assembly.
  [[nodiscard]] std::string make_step(const XCAFPrs_DocumentNode &node) const;

  Document read_document();

  // Add the assemblies above a part that are not in the file yet. Return the one that contains the
  // part. `known` has the number of each assembly by the identifier of its node.
  std::optional<AssemblyNumber> add_assemblies(const XCAFPrs_DocumentExplorer &explorer,
                                               std::map<std::string, AssemblyNumber> &known,
                                               FileStructure &file) const;

  // The faces of a shape
  [[nodiscard]] std::vector<FaceNumber> find_faces(const TopoDS_Shape &shape) const;

  // The color of each face: its own, else the one of its shell, of its solid, and of the part.
  [[nodiscard]] FaceColors read_colors(const XCAFPrs_DocumentNode &node,
                                       const std::vector<FaceNumber> &faces) const;

  void add_parts(const XCAFPrs_DocumentExplorer &explorer,
                 const std::optional<AssemblyNumber> &assembly, Document &document);

  void mark_used(const std::vector<FaceNumber> &faces);

  void add_part(Part part, const std::string &key, const TopoDS_Shape &shape,
                std::vector<FaceNumber> faces, const FaceColors &colors, Document &document);

  // Add a part with those of these faces that are in no part.
  void add_part_of_faces(const Part &part, const std::string &key,
                         const std::vector<FaceNumber> &faces, const FaceColors &colors,
                         Document &document);

  void add_other_faces(Document &document);

  // The place of each face in the file. A face that several parts share has one in each of them.
  [[nodiscard]] FaceOrigins::Entries find_origins(const std::vector<Part> &parts) const;

  FaceShapes _faces;
  std::vector<bool> _is_used;
  // The number in the file of the faces and solids, without their place in the model
  NCollection_DataMap<TopoDS_Shape, int, TopTools_ShapeMapHasher> _entities;
  // The same for the products and the uses of a component
  NCollection_DataMap<TDF_Label, int> _label_entities;
};

} // namespace composeui_cad
