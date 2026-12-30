#include <nanobind/nanobind.h>
#include <nanobind/stl/array.h>
#include <nanobind/stl/map.h>
#include <nanobind/stl/optional.h>
#include <nanobind/stl/pair.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/vector.h>

#include "model.h"
#include "model_items.h"
#include "model_keys.h"
#include "part_measures.h"
#include "part_operations.h"
#include "part_reader.h"
#include "part_writer.h"
#include "segfault_guard.h"
#include "triangles.h"

#include <cstddef>
#include <cstdint>
#include <iomanip>
#include <ios>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

#include <IFSelect_ReturnStatus.hxx>
#include <Interface_Check.hxx>
#include <Interface_EntityIterator.hxx>
#include <Interface_Graph.hxx>
#include <Interface_InterfaceModel.hxx>
#include <Message.hxx>
#include <Message_Gravity.hxx>
#include <Message_Messenger.hxx>
#include <Message_Printer.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_Failure.hxx>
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
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS_Shape.hxx>
#include <TransferBRep.hxx>
#include <Transfer_TransientProcess.hxx>
#include <XSControl_TransferReader.hxx>
#include <XSControl_WorkSession.hxx>

namespace nb = nanobind;
using composeui_cad::AssemblyItem;
using composeui_cad::CadModel;
using composeui_cad::FaceItem;
using composeui_cad::FileColor;
using composeui_cad::ItemSequence;
using composeui_cad::MissingShapes;
using composeui_cad::PartDistance;
using composeui_cad::PartGroup;
using composeui_cad::PartItem;
using composeui_cad::PartOperation;
using composeui_cad::PartReader;
using composeui_cad::PartWriter;

namespace
{

bool has_displayable_shape(const TopoDS_Shape &shape)
{
  // A tessellated face can have no edge and no vertex, so test each type.
  return !shape.IsNull() && (TopExp_Explorer(shape, TopAbs_FACE).More() ||
                             TopExp_Explorer(shape, TopAbs_EDGE).More() ||
                             TopExp_Explorer(shape, TopAbs_VERTEX).More());
}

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
  if (loop->EdgeList().IsNull() || loop->NbEdgeList() == 0)
  {
    return false;
  }
  for (int index = 1; index <= loop->NbEdgeList(); ++index)
  {
    const Handle(StepShape_OrientedEdge) edge = loop->EdgeListValue(index);
    if (edge.IsNull() || edge->EdgeElement().IsNull())
    {
      return false;
    }
  }
  return true;
}

// OCCT keeps a face without its boundary and gives it the limits of its surface.
int count_missing_boundaries(const Handle(StepShape_Face) & face)
{
  if (face->Bounds().IsNull() || face->NbBounds() == 0)
  {
    return 1;
  }
  int count = 0;
  for (int index = 1; index <= face->NbBounds(); ++index)
  {
    count += is_boundary_complete(face->BoundsValue(index)) ? 0 : 1;
  }
  return count;
}

// A shell can refer to a face that the file does not define.
int count_undefined_faces(const Handle(StepShape_ConnectedFaceSet) & shell)
{
  if (shell->CfsFaces().IsNull())
  {
    return 0;
  }
  int count = 0;
  for (int index = 1; index <= shell->NbCfsFaces(); ++index)
  {
    count += shell->CfsFacesValue(index).IsNull() ? 1 : 0;
  }
  return count;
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

// One read or operation runs at a time. The first reader initializes global data of OCCT without a
// lock, and `SegfaultGuard` handles the crashes of the whole process.
std::mutex &get_mutex()
{
  static std::mutex mutex;
  return mutex;
}

// Run an operation of OCCT without the GIL. It must not use a Python object.
template <typename Operation> auto run_operation(const Operation &operation)
{
  const std::scoped_lock lock(get_mutex());
  try
  {
    return operation();
  }
  catch (const Standard_Failure &error)
  {
    throw std::runtime_error(std::string("OCCT failed: ") + error.what());
  }
}

CadModel fuse_parts(const CadModel &model, const std::vector<PartGroup> &groups)
{
  return run_operation([&] { return PartOperation(model).fuse(groups); });
}

CadModel split_parts(const CadModel &model)
{
  return run_operation([&] { return PartOperation(model).split(); });
}

std::vector<int> find_invalid_parts(const CadModel &model)
{
  return run_operation([&] { return composeui_cad::find_invalid_parts(model); });
}

double measure_area(const CadModel &model, const std::vector<int> &faces)
{
  return run_operation([&] { return composeui_cad::measure_area(model, faces); });
}

std::optional<double> measure_volume(const CadModel &model, int part)
{
  return run_operation([&] { return composeui_cad::measure_volume(model, part); });
}

PartDistance measure_distance(const CadModel &model, int first, int second)
{
  return run_operation([&] { return composeui_cad::measure_distance(model, first, second); });
}

void write_step(const CadModel &model, const std::string &path,
                const std::vector<std::vector<std::string>> &assemblies)
{
  run_operation([&] { PartWriter().write(model, assemblies, path); });
}

void write_brep(const CadModel &model, const std::string &path)
{
  run_operation([&] { composeui_cad::write_brep(model, path); });
}

// This function runs without the GIL, so that a thread can read a file while the others run. It
// must not use a Python object.
CadModel read_step(const std::string &path)
{
  const std::scoped_lock lock(get_mutex());
  PartReader part_reader;
  STEPControl_Reader &reader = part_reader.shapes();
  if (reader.ReadFile(path.c_str()) != IFSelect_RetDone)
  {
    const std::string message = "Failed to read the step file: " + path;
    throw nb::value_error(message.c_str());
  }
  const SegfaultGuard guard;
  if (reader.TransferRoots() == 0)
  {
    const std::string message = "Failed to transfer shapes from the STEP file: " + path;
    throw nb::value_error(message.c_str());
  }
  const TopoDS_Shape shape = reader.OneShape();
  if (!has_displayable_shape(shape))
  {
    const std::string message = "The STEP file produced nothing to display: " + path;
    throw nb::value_error(message.c_str());
  }
  MissingShapes missing_shapes = MissingShapeCounter(reader.WS()).count();
  composeui_cad::create_triangles(shape);
  const int undefined_references = count_undefined_references(reader);
  return {shape, part_reader.read(shape), std::move(missing_shapes), undefined_references};
}

template <typename T> nb::tuple to_tuple(const std::vector<T> &values)
{
  nb::list items;
  for (const T &value : values)
  {
    items.append(value);
  }
  return nb::tuple(items);
}

std::optional<std::string> to_text(const std::optional<FileColor> &color)
{
  if (!color)
  {
    return std::nullopt;
  }
  std::ostringstream text;
  text << '#' << std::hex << std::setfill('0');
  for (const std::uint8_t share : *color)
  {
    text << std::setw(2) << static_cast<int>(share);
  }
  return text.str();
}

template <typename Item>
nb::tuple make_items(const nb::object &owner, const CadModel &model,
                     const std::vector<int> &numbers)
{
  nb::list items;
  for (const int number : numbers)
  {
    items.append(Item(owner, model, number));
  }
  return nb::tuple(items);
}

// What the items of a model have in common. Two objects are equal if they are the same item of the
// same model. Python cannot change them, so a copy can be the same object.
template <typename Item>
nb::class_<Item> bind_item(nb::module_ &m, const char *name, const char *doc)
{
  return nb::class_<Item>(m, name, doc)
      .def("__copy__", [](const nb::object &self) { return self; })
      .def("__deepcopy__", [](const nb::object &self, const nb::handle & /*memo*/) { return self; })
      .def(
          "__eq__", [](const Item &item, const Item &other) { return item.is_same(other); },
          nb::is_operator())
      .def("__hash__", [](const Item &item) { return item.hash(); })
      .def_prop_ro("model", [](const Item &item) { return item.owner(); }, R"pbdoc(
      The model that has it. The model stays in memory as long as this object.
  )pbdoc");
}

// The methods of `collections.abc.Sequence`. Python iterates with `__getitem__` and its error.
template <typename Item> void bind_sequence(nb::module_ &m, const char *name)
{
  using Items = ItemSequence<Item>;
  nb::class_<Items>(m, name)
      .def("__copy__", [](const nb::object &self) { return self; })
      .def("__deepcopy__", [](const nb::object &self, const nb::handle & /*memo*/) { return self; })
      .def("__repr__", [](const nb::object &self) { return nb::repr(nb::tuple(self)); })
      .def(
          "__eq__", [](const Items &items, const Items &other) { return items.is_same(other); },
          nb::is_operator())
      .def("__hash__", &Items::hash)
      .def("__len__", &Items::size)
      .def("__getitem__",
           [](const Items &items, std::ptrdiff_t place) {
             const auto size = static_cast<std::ptrdiff_t>(items.size());
             if (place < -size || place >= size)
             {
               throw nb::index_error("There is no item at this index");
             }
             return items.get(static_cast<std::size_t>(place < 0 ? place + size : place));
           })
      .def("__getitem__",
           [](const Items &items, const nb::slice &slice) {
             const auto [start, stop, step, length] = slice.compute(items.size());
             nb::list result;
             for (std::size_t count = 0; count < length; ++count)
             {
               const auto place = start + static_cast<std::ptrdiff_t>(count) * step;
               result.append(items.get(static_cast<std::size_t>(place)));
             }
             return nb::tuple(result);
           })
      .def(
          "__contains__",
          [](const Items &items, const nb::handle &other) {
            return nb::isinstance<Item>(other) && items.find(nb::cast<const Item &>(other));
          },
          nb::arg().none())
      .def("count", [](const Items &items, const Item &item) { return items.find(item) ? 1 : 0; })
      .def("index", [](const Items &items, const Item &item) {
        const std::optional<std::size_t> place = items.find(item);
        if (!place)
        {
          throw nb::value_error("The item is not here");
        }
        return *place;
      });
}

} // namespace

// The macro and the class wrappers of nanobind generate code that these checks reject.
// NOLINTBEGIN(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
NB_MODULE(_core, m)
{
  m.doc() = "Geometry of composeui-cad, without OpenGL";

  // OCCT describes each file that it writes on the standard output. Keep its warnings and errors.
  for (const Handle(Message_Printer) &printer : Message::DefaultMessenger()->Printers())
  {
    printer->SetTraceLevel(Message_Warning);
  }

  bind_sequence<PartItem>(m, "PartSequence");
  bind_sequence<FaceItem>(m, "FaceSequence");
  bind_sequence<AssemblyItem>(m, "AssemblySequence");

  bind_item<PartItem>(m, "Part", R"pbdoc(
      A part of a model. Two objects are equal if they are the same part of the same model.
  )pbdoc")
      .def("__repr__",
           [](const nb::object &self) {
             return nb::str("Part(name={!r}, path={!r}, color={!r}, {} faces)")
                 .format(self.attr("name"), self.attr("path"), self.attr("color"),
                         nb::len(nb::object(self.attr("faces"))));
           })
      .def_prop_ro(
          "index", [](const PartItem &item) { return item.index(); }, R"pbdoc(
      Its place in ``CadModel.parts``, from 0. The same file gives the same numbers with one version
      of ``composeui-cad``. An operation gives other numbers to the parts of the new model.
  )pbdoc")
      .def_prop_ro(
          "key",
          [](const PartItem &item) { return item.model().file()->part_keys.get(item.part().key); },
          R"pbdoc(
      A text that identifies the part in its file, to save. ``CadModel.find_parts`` finds the part
      again in a model that comes from the same file. Two parts of a file have different keys. After
      an operation, a part has the key of the first of its ``sources``, so several can have the same
      one.
  )pbdoc")
      .def_prop_ro(
          "name", [](const PartItem &item) { return item.part().name; }, R"pbdoc(
      The name of the part in the file. Several parts can have the same name. A part without a name
      takes the one of the assembly above it. ``None`` if none of them has a name. A part that
      ``fuse_parts`` made has the name of its group.
  )pbdoc")
      .def_prop_ro(
          "path", [](const PartItem &item) { return to_tuple(item.part().path); }, R"pbdoc(
      The names of the assemblies that contain the part, from the whole model. It omits those without
      a name, and the one whose name the part takes. It is empty for a part that ``fuse_parts``
      made.
  )pbdoc")
      .def_prop_ro(
          "assembly",
          [](const PartItem &item) -> std::optional<AssemblyItem> {
            const std::optional<int> number = item.part().assembly;
            return number ? std::optional(AssemblyItem(item.owner(), item.model(), *number))
                          : std::nullopt;
          },
          R"pbdoc(
      The assembly that contains the part, or ``None``. A part that ``fuse_parts`` made is in no
      assembly.
  )pbdoc")
      .def_prop_ro(
          "faces",
          [](const PartItem &item) {
            return ItemSequence<FaceItem>(item.owner(), item.model(), item.part().faces);
          },
          R"pbdoc(
      Its faces, in the order of ``CadModel.faces``.
  )pbdoc")
      .def_prop_ro(
          "sources",
          [](const PartItem &item) {
            nb::list keys;
            for (const int source : item.part().sources)
            {
              keys.append(item.model().file()->part_keys.get(source));
            }
            return nb::tuple(keys);
          },
          R"pbdoc(
      The keys of the parts of the file that ``fuse_parts`` or ``split_parts`` made this one from,
      also after several operations. It is empty for a part that ``read_step`` gave.
  )pbdoc")
      .def_prop_ro(
          "color", [](const PartItem &item) { return to_text(item.part().color); }, R"pbdoc(
      The color of most of its faces in the file, as ``#rrggbb``, or ``None``. ``Face.color`` gives
      the one of each face.
  )pbdoc");

  bind_item<FaceItem>(m, "Face", R"pbdoc(
      A face of a model. Two objects are equal if they are the same face of the same model.
  )pbdoc")
      .def("__repr__",
           [](const FaceItem &item) { return nb::str("Face(index={})").format(item.index()); })
      .def_prop_ro(
          "index", [](const FaceItem &item) { return item.index(); }, R"pbdoc(
      Its place in ``CadModel.faces``, from 0. The same file gives the same numbers with one version
      of ``composeui-cad``. An operation gives other numbers to the faces of the new model.
  )pbdoc")
      .def_prop_ro(
          "key", [](const FaceItem &item) { return item.model().face_key(item.index()); }, R"pbdoc(
      A text that identifies the face in its file, to save. ``CadModel.find_faces`` finds the face
      again in a model that comes from the same file. Two faces of a file have different keys. After
      an operation, each piece of a face has its key. A piece that comes from several faces, such as
      one that two parts share, has the key of the one whose part is first in the file.
      ``find_faces`` finds it with the key of each of them.
  )pbdoc")
      .def_prop_ro(
          "color", [](const FaceItem &item) { return to_text(item.color()); }, R"pbdoc(
      The color of the face in the file, as ``#rrggbb``, or ``None``. A face that several parts
      share has the color that it has in the first one.
  )pbdoc")
      .def(
          "list_parts",
          [](const FaceItem &item) {
            return make_items<PartItem>(item.owner(), item.model(),
                                        item.model().parts_of_face(item.index()));
          },
          R"pbdoc(
      List the parts that have the face. It is one part, or several that share the face after
      ``split_parts``.
  )pbdoc");

  bind_item<AssemblyItem>(m, "Assembly", R"pbdoc(
      An assembly of a model: a group of parts and of other assemblies, which the file defines. Two
      objects are equal if they are the same assembly of the same model.
  )pbdoc")
      .def("__repr__",
           [](const nb::object &self) {
             return nb::str("Assembly(name={!r}, {} assemblies, {} parts)")
                 .format(self.attr("name"), nb::len(nb::object(self.attr("assemblies"))),
                         nb::len(nb::object(self.attr("parts"))));
           })
      .def_prop_ro("key", &AssemblyItem::key, R"pbdoc(
      A text that identifies the assembly in its file, to save. ``CadModel.find_assemblies`` finds
      the assembly again in a model that comes from the same file. An operation does not change it.
  )pbdoc")
      .def_prop_ro(
          "name", [](const AssemblyItem &item) { return item.assembly().name; }, R"pbdoc(
      The name of the assembly in the file, or ``None``. Several assemblies can have the same name.
  )pbdoc")
      .def_prop_ro(
          "parent",
          [](const AssemblyItem &item) -> std::optional<AssemblyItem> {
            const std::optional<int> number = item.assembly().parent;
            return number ? std::optional(AssemblyItem(item.owner(), item.model(), *number))
                          : std::nullopt;
          },
          R"pbdoc(
      The assembly that contains this one, or ``None`` for one of ``CadModel.assemblies``.
  )pbdoc")
      .def_prop_ro(
          "assemblies",
          [](const AssemblyItem &item) {
            return ItemSequence<AssemblyItem>(item.owner(), item.model(),
                                              item.assembly().assemblies);
          },
          R"pbdoc(
      The assemblies directly in this one, in the order of the file.
  )pbdoc")
      .def_prop_ro(
          "parts",
          [](const AssemblyItem &item) {
            return ItemSequence<PartItem>(item.owner(), item.model(),
                                          item.model().parts_of_assembly(item.index()));
          },
          R"pbdoc(
      The parts directly in this assembly, in the order of ``CadModel.parts``. It can be
      empty, for example if the assembly contains only other assemblies, or after ``fuse_parts``.
  )pbdoc")
      .def(
          "list_all_parts",
          [](const AssemblyItem &item) {
            return make_items<PartItem>(item.owner(), item.model(),
                                        item.model().all_parts_of_assembly(item.index()));
          },
          R"pbdoc(
      List the parts in this assembly and in those that it contains, in the order of
      ``CadModel.parts``.
  )pbdoc");

  nb::class_<CadModel>(m, "CadModel", nb::is_weak_referenceable())
      // Python cannot change a model, so a copy can be the same object. ComposeUI copies the
      // default values of a view.
      .def("__copy__", [](const nb::object &self) { return self; })
      .def("__deepcopy__", [](const nb::object &self, const nb::handle & /*memo*/) { return self; })
      .def_prop_ro(
          "parts",
          [](const nb::object &self) {
            const auto &model = nb::cast<const CadModel &>(self);
            return ItemSequence<PartItem>(self, model, model.parts().size());
          },
          R"pbdoc(
      The parts of the model, in the order of the file. After ``fuse_parts`` or ``split_parts``, a
      new part is at the place of the first part that it comes from. Each face belongs to one part,
      or to those that share it.
  )pbdoc")
      .def_prop_ro(
          "faces",
          [](const nb::object &self) {
            const auto &model = nb::cast<const CadModel &>(self);
            return ItemSequence<FaceItem>(self, model,
                                          static_cast<std::size_t>(model.faces().Extent()));
          },
          R"pbdoc(
      The faces of the model. A face that several parts share comes once.
  )pbdoc")
      .def_prop_ro(
          "assemblies",
          [](const nb::object &self) {
            const auto &model = nb::cast<const CadModel &>(self);
            return ItemSequence<AssemblyItem>(self, model, model.file()->top_assemblies);
          },
          R"pbdoc(
      The assemblies that no other one contains, in the order of the file. Many files have one.
      It is empty if the file has no assembly, which is common for a single part.
  )pbdoc")
      .def(
          "find_parts",
          [](const nb::object &self, const std::string &key) {
            const auto &model = nb::cast<const CadModel &>(self);
            return make_items<PartItem>(self, model, model.find_parts(key));
          },
          nb::arg("key"), R"pbdoc(
      Find what a part of the file became, from its ``Part.key``. It gives one part, or several if
      ``split_parts`` cut it. A part that ``fuse_parts`` made is found with the key of each of its
      ``sources``. The result is empty if the key is unknown. The key must come from the same file:
      one from another file can give a wrong part.
  )pbdoc")
      .def(
          "find_faces",
          [](const nb::object &self, const std::string &key) {
            const auto &model = nb::cast<const CadModel &>(self);
            return make_items<FaceItem>(self, model, model.find_faces(key));
          },
          nb::arg("key"), R"pbdoc(
      Find what a face of the file became, from its ``Face.key``. It gives one face, or several if
      an operation cut it. The result is empty if the face is gone or if the key is unknown. The key
      must come from the same file, as in ``find_parts``.
  )pbdoc")
      .def(
          "find_assemblies",
          [](const nb::object &self, const std::string &key) {
            const auto &model = nb::cast<const CadModel &>(self);
            const std::optional<int> number = model.file()->assembly_keys.find(key);
            return make_items<AssemblyItem>(
                self, model, number ? std::vector<int>{*number} : std::vector<int>());
          },
          nb::arg("key"), R"pbdoc(
      Find an assembly of the file from its ``Assembly.key``. The result has one assembly, or none
      if the key is unknown. The key must come from the same file, as in ``find_parts``.
  )pbdoc")
      .def_prop_ro("missing_shapes", &CadModel::missing_shapes, R"pbdoc(
      The number of missing shapes, by type: ``"boundary"``, ``"edge"``, ``"face"``, ``"solid"``, or
      ``"surface"``. A type without a missing shape has no key. Other losses can go unreported.
  )pbdoc")
      .def_prop_ro("undefined_references", &CadModel::undefined_references, R"pbdoc(
      The number of references in the file to an entity that the file does not define.
  )pbdoc");

  m.def("fuse_parts", &fuse_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("split_parts", &split_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("find_invalid_parts", &find_invalid_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("measure_area", &measure_area, nb::call_guard<nb::gil_scoped_release>());
  m.def("measure_volume", &measure_volume, nb::call_guard<nb::gil_scoped_release>());
  m.def("measure_distance", &measure_distance, nb::call_guard<nb::gil_scoped_release>());
  m.def("write_step", &write_step, nb::call_guard<nb::gil_scoped_release>());
  m.def("write_brep", &write_brep, nb::call_guard<nb::gil_scoped_release>());
  m.def("read_step", &read_step, nb::call_guard<nb::gil_scoped_release>(), R"pbdoc(
      Read a STEP file.
  )pbdoc");
}
// NOLINTEND(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
