#include "core/missing_shapes.h"

#include "model/model.h"

#include <algorithm>
#include <set>
#include <string_view>
#include <utility>

#include <Interface_Check.hxx>
#include <Interface_EntityIterator.hxx>
#include <Interface_Graph.hxx>
#include <Interface_InterfaceModel.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_Handle.hxx>
#include <Standard_Transient.hxx>
#include <Standard_Type.hxx>
#include <StepRepr_RepresentationItem.hxx>
#include <StepShape_ConnectedFaceSet.hxx>
#include <StepShape_EdgeCurve.hxx>
#include <StepShape_EdgeLoop.hxx>
#include <StepShape_Face.hxx>
#include <StepShape_FaceBasedSurfaceModel.hxx>
#include <StepShape_FaceBound.hxx>
#include <StepShape_OrientedEdge.hxx>
#include <StepShape_ShapeRepresentation.hxx>
#include <StepShape_ShellBasedSurfaceModel.hxx>
#include <StepShape_SolidModel.hxx>
#include <TransferBRep.hxx>
#include <Transfer_TransientProcess.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>

namespace composeui_cad
{
namespace
{

// Tell whether the file defines the whole boundary. An edge that exists but has no curve is a
// missing edge, and is not checked here.
bool is_boundary_complete(const Handle(StepShape_FaceBound) & boundary)
{
  if (boundary.IsNull() || boundary->Bound().IsNull())
  {
    return false;
  }
  const Handle(StepShape_EdgeLoop) loop = Handle(StepShape_EdgeLoop)::DownCast(boundary->Bound());
  if (loop.IsNull())
  {
    return true; // A vertex loop or a polygon.
  }
  const auto edges = loop->EdgeList();
  return !edges.IsNull() && !edges->IsEmpty() &&
         std::all_of(edges->begin(), edges->end(), [](const Handle(StepShape_OrientedEdge) &edge) {
           return !edge.IsNull() && !edge->EdgeElement().IsNull();
         });
}

// OCCT keeps a face without its boundary and gives it the limits of its surface.
int count_missing_boundaries(const Handle(StepShape_Face) & face)
{
  const auto boundaries = face->Bounds();
  if (boundaries.IsNull() || boundaries->IsEmpty())
  {
    return 1;
  }
  return static_cast<int>(std::count_if(
      boundaries->begin(), boundaries->end(),
      [](const Handle(StepShape_FaceBound) &boundary) { return !is_boundary_complete(boundary); }));
}

// A shell can refer to a face that the file does not define.
int count_undefined_faces(const Handle(StepShape_ConnectedFaceSet) & shell)
{
  const auto faces = shell->CfsFaces();
  if (faces.IsNull())
  {
    return 0;
  }
  return static_cast<int>(
      std::count_if(faces->begin(), faces->end(),
                    [](const Handle(StepShape_Face) &face) { return face.IsNull(); }));
}

bool has_result(const Handle(Transfer_TransientProcess) & process,
                const Handle(Standard_Transient) & entity)
{
  return !TransferBRep::ShapeResult(process, entity).IsNull();
}

// OCCT skips on purpose the entities that no part uses, such as construction planes. These have no
// binder. The faces and edges of a solid get one when their conversion fails.
bool has_failed(const Handle(Transfer_TransientProcess) & process,
                const Handle(Standard_Transient) & entity)
{
  return !process->Find(entity).IsNull() && !has_result(process, entity);
}

bool is_surface(const Handle(StepRepr_RepresentationItem) & item)
{
  return item->IsKind(STANDARD_TYPE(StepShape_ShellBasedSurfaceModel)) ||
         item->IsKind(STANDARD_TYPE(StepShape_FaceBasedSurfaceModel));
}

// OCCT's own messages do not say reliably what is lost: it reports a lost solid as a warning.
// Compare the STEP entities with their results instead.
class MissingShapeCounter
{
public:
  explicit MissingShapeCounter(const Handle(XSControl_WorkSession) & session)
      : _session(session), _process(session->TransferReader()->TransientProcess())
  {
  }

  MissingShapes count()
  {
    const Handle(Interface_InterfaceModel) entities = _session->Model();
    for (int index = 1; index <= entities->NbEntities(); ++index)
    {
      visit(entities->Value(index));
    }
    add("solid", static_cast<int>(_solids.size()));
    add("surface", static_cast<int>(_surfaces.size()));
    return std::move(_missing);
  }

private:
  // A type without a missing shape must have no entry.
  void add(const char *type, int count)
  {
    if (count > 0)
    {
      _missing[type] += count;
    }
  }

  void visit(const Handle(Standard_Transient) & entity)
  {
    if (const auto face = Handle(StepShape_Face)::DownCast(entity); !face.IsNull())
    {
      visit_face(face);
    }
    else if (entity->IsKind(STANDARD_TYPE(StepShape_EdgeCurve)))
    {
      add("edge", has_failed(_process, entity) ? 1 : 0);
    }
    else if (const auto shell = Handle(StepShape_ConnectedFaceSet)::DownCast(entity);
             !shell.IsNull())
    {
      // Without a result, the shell is unused or its whole solid or surface is missing.
      add("face", has_result(_process, shell) ? count_undefined_faces(shell) : 0);
    }
    else if (const auto representation = Handle(StepShape_ShapeRepresentation)::DownCast(entity);
             !representation.IsNull())
    {
      visit_representation(representation);
    }
  }

  void visit_face(const Handle(StepShape_Face) & face)
  {
    if (has_failed(_process, face))
    {
      add("face", 1);
    }
    else if (has_result(_process, face))
    {
      add("boundary", count_missing_boundaries(face));
    }
  }

  // A lost solid or surface can have no binder, so look for those of the representations in use.
  void visit_representation(const Handle(StepShape_ShapeRepresentation) & representation)
  {
    if (representation->Items().IsNull() ||
        _session->Graph().Sharings(representation).NbEntities() == 0)
    {
      return;
    }
    for (int index = 1; index <= representation->NbItems(); ++index)
    {
      const Handle(StepRepr_RepresentationItem) item = representation->ItemsValue(index);
      if (item.IsNull() || has_result(_process, item))
      {
        continue;
      }
      if (item->IsKind(STANDARD_TYPE(StepShape_SolidModel)))
      {
        _solids.insert(item.get());
      }
      else if (is_surface(item))
      {
        _surfaces.insert(item.get());
      }
    }
  }

  Handle(XSControl_WorkSession) _session;
  Handle(Transfer_TransientProcess) _process;
  MissingShapes _missing;
  // Two representations can share a solid or a surface.
  std::set<const Standard_Transient *> _solids;
  std::set<const Standard_Transient *> _surfaces;
};

} // namespace

MissingShapes count_missing_shapes(const STEPControl_Reader &reader)
{
  return MissingShapeCounter(reader.WS()).count();
}

// The reader reports each reference to an entity that the file does not define. The original form
// of its message is constant: the final form adds the identifiers.
int count_undefined_references(const STEPControl_Reader &reader)
{
  const Handle(Interface_Check) check = reader.WS()->Model()->GlobalCheck();
  int count = 0;
  for (int index = 1; index <= check->NbFails(); ++index)
  {
    count += std::string_view(check->CFail(index, false)) == "Unresolved Reference" ? 1 : 0;
  }
  return count;
}

} // namespace composeui_cad
