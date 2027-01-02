#include <nanobind/nanobind.h>
#include <nanobind/ndarray.h>
#include <nanobind/stl/array.h>
#include <nanobind/stl/map.h>
#include <nanobind/stl/optional.h>
#include <nanobind/stl/pair.h>
#include <nanobind/stl/string.h>
#include <nanobind/stl/vector.h>

#include "core/display_data.h"
#include "core/item_bindings.h"
#include "core/label_points.h"
#include "core/locked_operations.h"
#include "core/model_items.h"
#include "core/packed_rows.h"
#include "core/part_measures.h"
#include "core/part_operations.h"
#include "core/shape_geometry.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/model_history.h"
#include "model/number.h"
#include "model/number_caster.h" // IWYU pragma: keep

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <optional>
#include <stdexcept>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

#include <BRep_Tool.hxx>
#include <Message.hxx>
#include <Message_Printer.hxx>
#include <TopoDS.hxx>
#include <gp_Ax1.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>
#include <gp_Vec.hxx>

namespace nb = nanobind;
namespace locked = composeui_cad::locked;
using composeui_cad::AssemblyItem;
using composeui_cad::AssemblyNumber;
using composeui_cad::bind_copies;
using composeui_cad::bind_item;
using composeui_cad::bind_sequence;
using composeui_cad::CadModel;
using composeui_cad::check_related;
using composeui_cad::DisplayData;
using composeui_cad::EdgeItem;
using composeui_cad::EdgeNumber;
using composeui_cad::FaceItem;
using composeui_cad::FaceNumber;
using composeui_cad::FilePartNumber;
using composeui_cad::find_by_item;
using composeui_cad::find_by_key;
using composeui_cad::find_key;
using composeui_cad::ItemSequence;
using composeui_cad::list_all;
using composeui_cad::list_loops;
using composeui_cad::LoopItem;
using composeui_cad::make_boundary_items;
using composeui_cad::make_items;
using composeui_cad::Measured;
using composeui_cad::NearestPoints;
using composeui_cad::pack_rows;
using composeui_cad::PartGroup;
using composeui_cad::PartItem;
using composeui_cad::PartNumber;
using composeui_cad::Rows;
using composeui_cad::to_text;
using composeui_cad::to_tuple;
using composeui_cad::VertexItem;
using composeui_cad::VertexNumber;

// The macro and the class wrappers of nanobind generate code that these checks reject.
// NOLINTBEGIN(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
namespace
{

// OCCT describes each file that it writes on the standard output. Keep its warnings and errors.
void silence_occt()
{
  for (const Handle(Message_Printer) &printer : Message::DefaultMessenger()->Printers())
  {
    printer->SetTraceLevel(Message_Warning);
  }
}

void bind_sequences(nb::module_ &m)
{
  bind_sequence<PartItem>(m, "PartSequence");
  bind_sequence<FaceItem>(m, "FaceSequence");
  bind_sequence<EdgeItem>(m, "EdgeSequence");
  bind_sequence<VertexItem>(m, "VertexSequence");
  bind_sequence<AssemblyItem>(m, "AssemblySequence");
}

void bind_part_identity(nb::class_<PartItem> &part)
{
  part.def("__repr__",
           [](const nb::object &self) {
             return nb::str("Part(name={!r}, path={!r}, color={!r}, {} faces)")
                 .format(self.attr("name"), self.attr("path"), self.attr("color"),
                         nb::len(nb::object(self.attr("faces"))));
           })
      .def_prop_ro(
          "index", [](const PartItem &item) { return item.number(); }, R"pbdoc(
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
      .def_prop_ro("path", [](const PartItem &item) { return to_tuple(item.part().path); }, R"pbdoc(
      The names of the assemblies that contain the part, from the whole model. It omits those without
      a name, and the one whose name the part takes. It is empty for a part that ``fuse_parts``
      made.
  )pbdoc");
}

void bind_part_content(nb::class_<PartItem> &part)
{
  part.def_prop_ro(
          "assembly",
          [](const PartItem &item) -> std::optional<AssemblyItem> {
            const std::optional<AssemblyNumber> number = item.part().assembly;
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
            for (const FilePartNumber source : item.part().sources)
            {
              keys.append(item.model().file()->part_keys.get(source));
            }
            return nb::tuple(keys);
          },
          R"pbdoc(
      The keys of the parts of the file that an operation, such as ``fuse_parts``, made this one
      from, also after several operations. It is empty for a part that ``read_step`` gave.
  )pbdoc")
      .def_prop_ro(
          "color", [](const PartItem &item) { return to_text(item.part().color); }, R"pbdoc(
      The color of most of its faces in the file, as ``#rrggbb``, or ``None``. ``Face.color`` gives
      the one of each face.
  )pbdoc");
}

void bind_part_boundaries(nb::class_<PartItem> &part)
{
  part.def(
          "list_edges",
          [](const PartItem &item) {
            return make_boundary_items<EdgeItem>(item,
                                                 composeui_cad::list_edges(item.part().shape));
          },
          R"pbdoc(
      List its edges. An edge that several of its faces have comes once.
  )pbdoc")
      .def(
          "list_vertices",
          [](const PartItem &item) {
            return make_boundary_items<VertexItem>(item,
                                                   composeui_cad::list_vertices(item.part().shape));
          },
          R"pbdoc(
      List its vertices, each once.
  )pbdoc");
}

void bind_part(nb::module_ &m)
{
  auto part = bind_item<PartItem>(m, "Part", R"pbdoc(
      A part of a model. Two objects are equal if they are the same part of the same model.
  )pbdoc");
  bind_part_identity(part);
  bind_part_content(part);
  bind_part_boundaries(part);
}

void bind_face_identity(nb::class_<FaceItem> &face)
{
  face.def("__repr__",
           [](const FaceItem &item) { return nb::str("Face(index={})").format(item.number()); })
      .def_prop_ro(
          "index", [](const FaceItem &item) { return item.number(); }, R"pbdoc(
      Its place in ``CadModel.faces``, from 0. The same file gives the same numbers with one version
      of ``composeui-cad``. An operation gives other numbers to the faces of the new model.
  )pbdoc")
      .def_prop_ro(
          "key", [](const FaceItem &item) { return item.model().face_key(item.number()); }, R"pbdoc(
      A text that identifies the face in its file, to save. ``CadModel.find_faces`` finds the face
      again in a model that comes from the same file. Two faces of a file have different keys. After
      an operation, each piece of a face has its key. A piece that comes from several faces, such as
      one that two parts share, has the key of the one whose part is first in the file.
      ``find_faces`` finds it with the key of each of them.
  )pbdoc")
      .def_prop_ro(
          "color", [](const FaceItem &item) { return to_text(item.color()); }, R"pbdoc(
      The color of the face in the file, as ``#rrggbb``, or ``None``. A face that several parts
      share has the color that it has in the first one. A face that ``cut_parts`` created has the
      color of its part.
  )pbdoc")
      .def(
          "list_parts",
          [](const FaceItem &item) {
            return make_items<PartItem>(item.owner(), item.model(),
                                        item.model().parts_of_face(item.number()));
          },
          R"pbdoc(
      List the parts that have the face. It is one part, or several that share the face after
      ``split_parts``.
  )pbdoc");
}

void bind_face_geometry(nb::class_<FaceItem> &face)
{
  face.def("list_loops", &list_loops, R"pbdoc(
      List the outlines of the face. The first one is the outer one. Each other one goes around a
      hole, or is the other end of a face that goes all around, such as the side of a tube. A face
      that has no outline gives an empty tuple.
  )pbdoc")
      .def(
          "list_edges",
          [](const FaceItem &item) {
            return make_boundary_items<EdgeItem>(item, composeui_cad::list_edges(item.shape()));
          },
          R"pbdoc(
      List its edges, each once. ``Loop.list_edges`` gives those of one outline, in order.
  )pbdoc")
      .def(
          "list_vertices",
          [](const FaceItem &item) {
            return make_boundary_items<VertexItem>(item,
                                                   composeui_cad::list_vertices(item.shape()));
          },
          R"pbdoc(
      List its vertices, each once.
  )pbdoc")
      .def(
          "get_surface",
          [](const FaceItem &item) {
            return composeui_cad::read_surface(TopoDS::Face(item.shape()));
          },
          R"pbdoc(
      Return the surface that the face is on: a ``Plane``, ``Cylinder``, ``Cone``, ``Sphere``,
      ``Torus``, or ``OtherSurface``. It is at the place of the face in the model, in millimeters.
      Some programs write a simple surface as a free-form one, which gives an ``OtherSurface``.
  )pbdoc");
}

void bind_face(nb::module_ &m)
{
  auto face = bind_item<FaceItem>(m, "Face", R"pbdoc(
      A face of a model. Two objects are equal if they are the same face of the same model.
  )pbdoc");
  bind_face_identity(face);
  bind_face_geometry(face);
}

void bind_loop(nb::module_ &m)
{
  bind_item<LoopItem>(m, "Loop", R"pbdoc(
      An outline of a face: the outer one, or the one of a hole. Two objects are equal if they are
      the same outline of the same face. It has no key: find its face, or its edges.
  )pbdoc")
      .def("__repr__",
           [](const nb::object &self) {
             return nb::str("Loop(face={!r}, is_outer={!r})")
                 .format(self.attr("face"), self.attr("is_outer"));
           })
      .def_prop_ro(
          "face", [](const LoopItem &item) { return item.face(); },
          R"pbdoc(
      The face that has it.
  )pbdoc")
      .def_prop_ro(
          "is_outer", [](const LoopItem &item) { return item.rank() == 0; }, R"pbdoc(
      ``False`` for the outline of a hole. A face that goes all around, such as the side of a tube,
      can have an outline at each end: one of them is then the outer one.
  )pbdoc")
      .def(
          "list_edges",
          [](const LoopItem &item) {
            const auto &face = TopoDS::Face(item.face().shape());
            return make_boundary_items<EdgeItem>(
                item, composeui_cad::list_wire_edges(face, item.wire(), item.limits()));
          },
          R"pbdoc(
      List its edges, in the order of the outline. An edge comes once, also the one that closes the
      side of a cylinder, which the outline follows twice.
  )pbdoc");
}

void bind_edge_identity(nb::class_<EdgeItem> &edge)
{
  edge.def("__repr__",
           [](const EdgeItem &item) { return nb::str("Edge(index={})").format(item.number()); })
      .def_prop_ro(
          "index", [](const EdgeItem &item) { return item.number(); }, R"pbdoc(
      Its place in ``CadModel.list_edges()``, from 0. An operation gives other numbers to the edges
      of the new model.
  )pbdoc")
      .def_prop_ro("key", &find_key<EdgeItem>, R"pbdoc(
      A text that identifies the edge in its file, to save. ``CadModel.find_edges`` finds the edge
      again in a model that comes from the same file, also after an operation, as for ``Face.key``.
      ``None`` for an edge that is not in the file: an operation, such as ``split_parts``, created
      it where two faces cross.
  )pbdoc")
      .def(
          "list_faces",
          [](const EdgeItem &item) {
            return make_items<FaceItem>(item.owner(), item.model(),
                                        item.model().boundaries().faces_of_edge(item.number()));
          },
          R"pbdoc(
      List the faces that have the edge: two in most solids, one at the end of a surface or where
      the side of a cylinder closes, and none for a wire. It can be more after ``split_parts``,
      where parts share a face.
  )pbdoc")
      .def(
          "list_parts",
          [](const EdgeItem &item) {
            return make_items<PartItem>(item.owner(), item.model(), item.list_parts());
          },
          R"pbdoc(
      List the parts whose faces have the edge.
  )pbdoc");
}

void bind_edge_geometry(nb::class_<EdgeItem> &edge)
{
  edge.def(
          "list_vertices",
          [](const EdgeItem &item) {
            return make_boundary_items<VertexItem>(
                item, composeui_cad::list_ends(TopoDS::Edge(item.shape())));
          },
          R"pbdoc(
      List its ends: two vertices, or one if the edge is closed, such as a circle.
  )pbdoc")
      .def(
          "get_curve",
          [](const EdgeItem &item) {
            return composeui_cad::read_curve(TopoDS::Edge(item.shape()));
          },
          R"pbdoc(
      Return the curve that the edge is on: a ``Line``, ``Circle``, ``Ellipse``, or ``OtherCurve``.
      It is at the place of the edge in the model, in millimeters. The edge can be only a part of
      it: ``list_vertices`` gives its ends, and ``measure_length`` its length.
  )pbdoc");
}

void bind_edge(nb::module_ &m)
{
  auto edge = bind_item<EdgeItem>(m, "Edge", R"pbdoc(
      An edge of a model: the curve where faces meet, or where a surface ends. Two objects are equal
      if they are the same edge of the same model.
  )pbdoc");
  bind_edge_identity(edge);
  bind_edge_geometry(edge);
}

void bind_vertex_identity(nb::class_<VertexItem> &vertex)
{
  vertex
      .def("__repr__",
           [](const VertexItem &item) { return nb::str("Vertex(index={})").format(item.number()); })
      .def_prop_ro(
          "index", [](const VertexItem &item) { return item.number(); }, R"pbdoc(
      Its place in ``CadModel.list_vertices()``, from 0. An operation gives other numbers to the
      vertices of the new model.
  )pbdoc")
      .def_prop_ro("key", &find_key<VertexItem>, R"pbdoc(
      A text that identifies the vertex in its file, to save, or ``None``. It works as ``Edge.key``,
      with ``CadModel.find_vertices``.
  )pbdoc");
}

void bind_vertex_geometry(nb::class_<VertexItem> &vertex)
{
  vertex
      .def(
          "list_edges",
          [](const VertexItem &item) {
            return make_items<EdgeItem>(item.owner(), item.model(),
                                        item.model().boundaries().edges_of_vertex(item.number()));
          },
          R"pbdoc(
      List the edges that end at the vertex.
  )pbdoc")
      .def(
          "list_parts",
          [](const VertexItem &item) {
            return make_items<PartItem>(item.owner(), item.model(), item.list_parts());
          },
          R"pbdoc(
      List the parts whose faces have the vertex.
  )pbdoc")
      .def(
          "get_point",
          [](const VertexItem &item) {
            return composeui_cad::to_tuple(BRep_Tool::Pnt(TopoDS::Vertex(item.shape())).XYZ());
          },
          R"pbdoc(
      Return its place in the model: x, y, and z, in millimeters.
  )pbdoc");
}

void bind_vertex(nb::module_ &m)
{
  auto vertex = bind_item<VertexItem>(m, "Vertex", R"pbdoc(
      A vertex of a model: a point where edges end. Two objects are equal if they are the same
      vertex of the same model.
  )pbdoc");
  bind_vertex_identity(vertex);
  bind_vertex_geometry(vertex);
}

void bind_assembly_identity(nb::class_<AssemblyItem> &assembly)
{
  assembly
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
            const std::optional<AssemblyNumber> number = item.assembly().parent;
            return number ? std::optional(AssemblyItem(item.owner(), item.model(), *number))
                          : std::nullopt;
          },
          R"pbdoc(
      The assembly that contains this one, or ``None`` for one of ``CadModel.assemblies``.
  )pbdoc");
}

void bind_assembly_content(nb::class_<AssemblyItem> &assembly)
{
  assembly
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
                                          item.model().parts_of_assembly(item.number()));
          },
          R"pbdoc(
      The parts directly in this assembly, in the order of ``CadModel.parts``. It can be empty, for
      example if the assembly contains only other assemblies, or after an operation.
  )pbdoc")
      .def(
          "list_all_parts",
          [](const AssemblyItem &item) {
            return make_items<PartItem>(item.owner(), item.model(),
                                        item.model().all_parts_of_assembly(item.number()));
          },
          R"pbdoc(
      List the parts in this assembly and in those that it contains, in the order of
      ``CadModel.parts``.
  )pbdoc");
}

void bind_assembly(nb::module_ &m)
{
  auto assembly = bind_item<AssemblyItem>(m, "Assembly", R"pbdoc(
      An assembly of a model: a group of parts and of other assemblies, which the file defines. Two
      objects are equal if they are the same assembly of the same model.
  )pbdoc");
  bind_assembly_identity(assembly);
  bind_assembly_content(assembly);
}

void bind_model_content(nb::class_<CadModel> &model)
{
  model
      .def_prop_ro(
          "parts",
          [](const nb::object &self) {
            const auto &model = nb::cast<const CadModel &>(self);
            return ItemSequence<PartItem>(self, model, model.parts().size());
          },
          R"pbdoc(
      The parts of the model, in the order of the file. After an operation, a new part is at the
      place of the first part that it comes from. Each face belongs to one part, or to those that
      share it.
  )pbdoc")
      .def_prop_ro(
          "faces",
          [](const nb::object &self) {
            const auto &model = nb::cast<const CadModel &>(self);
            return ItemSequence<FaceItem>(self, model,
                                          static_cast<std::size_t>(model.faces().size()));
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
  )pbdoc");
}

void bind_model_search(nb::class_<CadModel> &model)
{
  model
      .def(
          "find_parts",
          [](const nb::object &self, const std::string &key) {
            const auto &model = nb::cast<const CadModel &>(self);
            return make_items<PartItem>(self, model, model.find_parts(key));
          },
          nb::arg("key"), R"pbdoc(
      Find what a part of the file became, from its ``Part.key``. It gives one part, or several if
      ``split_parts`` or ``cut_parts`` cut it. A part that ``fuse_parts`` made is found with the
      key of each of its ``sources``. The result is empty if the part is gone or if the key is
      unknown. The key must come from the same file: one from another file can give a wrong part.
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
            const std::optional<AssemblyNumber> number = model.file()->assembly_keys.find(key);
            return make_items<AssemblyItem>(self, model,
                                            number ? std::vector<AssemblyNumber>{*number}
                                                   : std::vector<AssemblyNumber>());
          },
          nb::arg("key"), R"pbdoc(
      Find an assembly of the file from its ``Assembly.key``. The result has one assembly, or none
      if the key is unknown. The key must come from the same file, as in ``find_parts``.
  )pbdoc");
}

void bind_model_boundaries(nb::class_<CadModel> &model)
{
  model
      .def("list_edges", &list_all<EdgeItem>, R"pbdoc(
      List the edges of the model, each once. The result is a sequence that creates each ``Edge``
      when it is read. The first call for an edge or a vertex of a model takes a little longer: it
      finds them all.
  )pbdoc")
      .def("list_vertices", &list_all<VertexItem>, R"pbdoc(
      List the vertices of the model, each once, as ``list_edges`` does.
  )pbdoc")
      .def("find_edges", &find_by_key<EdgeItem>, nb::arg("key"), R"pbdoc(
      Find what an edge of the file became, from its ``Edge.key``. It works as ``find_faces``.
  )pbdoc")
      .def("find_vertices", &find_by_key<VertexItem>, nb::arg("key"), R"pbdoc(
      Find what a vertex of the file became, from its ``Vertex.key``. It works as ``find_faces``.
  )pbdoc");
}

// The same searches, with an item of an earlier or a later model instead of a key
void bind_model_links(nb::class_<CadModel> &model)
{
  model
      .def("find_parts", &find_by_item<PartItem>, nb::arg("part"), R"pbdoc(
      Find what a part of another model became in this one, or what it was. The part can come from
      an earlier model, which operations changed into this one, or from a later one. Only this exact
      part counts, not the others that have its key. The result is empty if the part is not in this
      model. It raises ``ValueError`` if neither model comes from the other, for example for two
      results of the same model, or after you read the file again: then use the key.
  )pbdoc")
      .def("find_faces", &find_by_item<FaceItem>, nb::arg("face"), R"pbdoc(
      Find what a face of another model became in this one, or what it was. It works as
      ``find_parts``. A piece of a face finds what this piece became, not the other pieces, and finds
      the whole face in a model before the cut. A face that two parts share finds the face of each
      part in a model before they shared it.
  )pbdoc")
      .def(
          "find_assemblies",
          [](const nb::object &self, const AssemblyItem &assembly) {
            const auto &model = nb::cast<const CadModel &>(self);
            // An operation does not change the assemblies.
            check_related(model.history(), assembly.model().history());
            return make_items<AssemblyItem>(self, model, {assembly.number()});
          },
          nb::arg("assembly"), R"pbdoc(
      Find an assembly of another model in this one. The result always has one assembly, as an
      operation does not change them. It raises ``ValueError`` as ``find_parts`` does.
  )pbdoc")
      .def("find_edges", &find_by_item<EdgeItem>, nb::arg("edge"), R"pbdoc(
      Find what an edge of another model became in this one, or what it was. It works as
      ``find_faces``, also for an edge that an operation created, which has no key.
  )pbdoc")
      .def("find_vertices", &find_by_item<VertexItem>, nb::arg("vertex"), R"pbdoc(
      Find what a vertex of another model became in this one, or what it was. It works as
      ``find_edges``.
  )pbdoc");
}

void bind_model_losses(nb::class_<CadModel> &model)
{
  model
      .def_prop_ro("missing_shapes", &CadModel::missing_shapes, R"pbdoc(
      The number of missing shapes, by type: ``"boundary"``, ``"edge"``, ``"face"``, ``"solid"``, or
      ``"surface"``. A type without a missing shape has no key. Other losses can go unreported.
  )pbdoc")
      .def_prop_ro("undefined_references", &CadModel::undefined_references, R"pbdoc(
      The number of references in the file to an entity that the file does not define.
  )pbdoc");
}

void bind_model(const nb::module_ &m)
{
  auto model = nb::class_<CadModel>(m, "CadModel", nb::is_weak_referenceable(), R"pbdoc(
      A model that ``read_step`` or an operation gives: its parts, assemblies, and faces.

      It does not change: an operation gives a new one. Two models are never equal, also for the
      same file.
  )pbdoc");
  bind_copies(model); // ComposeUI copies the default values of a view.
  bind_model_content(model);
  bind_model_search(model);
  bind_model_boundaries(model);
  bind_model_links(model);
  bind_model_losses(model);
}

enum class ItemType : std::uint8_t
{
  part,
  face,
  edge,
  vertex,
};

// The type of an item and its number, as Python gives them
using MeasuredTuple = std::pair<ItemType, int>;

Measured to_measured(const MeasuredTuple &item)
{
  const auto &[type, number] = item;
  switch (type)
  {
  case ItemType::face:
    return FaceNumber(number);
  case ItemType::edge:
    return EdgeNumber(number);
  case ItemType::vertex:
    return VertexNumber(number);
  case ItemType::part:
    break;
  }
  return PartNumber(number);
}

using Point = std::array<double, 3>;

Point to_array(const gp_Pnt &point)
{
  return {point.X(), point.Y(), point.Z()};
}

// It runs without the GIL: it must not use a Python object.
std::pair<double, std::pair<Point, Point>> measure_distance(const CadModel &model,
                                                            const MeasuredTuple &first,
                                                            const MeasuredTuple &second)
{
  const NearestPoints nearest =
      locked::measure_distance(model, to_measured(first), to_measured(second));
  return {nearest.distance, {to_array(nearest.start), to_array(nearest.end)}};
}

// It runs without the GIL: it must not use a Python object.
std::vector<Point> list_label_points(const CadModel &model, const MeasuredTuple &item)
{
  const std::vector<gp_Pnt> found = composeui_cad::list_label_points(model, to_measured(item));
  std::vector<Point> points(found.size());
  std::transform(found.begin(), found.end(), points.begin(), to_array);
  return points;
}

// It runs without the GIL: it must not use a Python object.
CadModel fuse_parts(const CadModel &model,
                    const std::vector<std::pair<std::string, std::vector<PartNumber>>> &groups)
{
  std::vector<PartGroup> part_groups;
  part_groups.reserve(groups.size());
  for (const auto &[name, parts] : groups)
  {
    part_groups.push_back({name, parts});
  }
  return locked::fuse_parts(model, part_groups);
}

// A point, a vector, or a direction of OCCT
template <typename Coordinates> Coordinates to_occt(const Point &point)
{
  return {point.at(0), point.at(1), point.at(2)};
}

// It runs without the GIL: it must not use a Python object.
CadModel move_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                    const Point &offset)
{
  gp_Trsf movement;
  movement.SetTranslation(to_occt<gp_Vec>(offset));
  return locked::move_parts(model, parts, movement);
}

// The axis is a point and a unit vector. It runs without the GIL: it must not use a Python object.
CadModel rotate_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                      const std::pair<Point, Point> &axis, double angle)
{
  gp_Trsf movement;
  movement.SetRotation(gp_Ax1(to_occt<gp_Pnt>(axis.first), to_occt<gp_Dir>(axis.second)), angle);
  return locked::move_parts(model, parts, movement);
}

// The numbers of a list, which Python reads in place. They keep the object that has the list.
template <auto LIST> auto view_numbers(const DisplayData &data)
{
  const auto &numbers = data.*LIST;
  using Item = typename std::decay_t<decltype(numbers)>::value_type;
  if constexpr (std::is_arithmetic_v<Item>)
  {
    return nb::ndarray<nb::memview, const Item, nb::ndim<1>>(numbers.data(), {numbers.size()});
  }
  else
  {
    using Coordinate = typename Item::value_type;
    constexpr std::size_t size = std::tuple_size_v<Item>;
    return nb::ndarray<nb::memview, const Coordinate, nb::ndim<2>>(numbers.data(),
                                                                   {numbers.size(), size});
  }
}

template <auto LIST> void bind_numbers(nb::class_<DisplayData> &data, const char *name)
{
  data.def_prop_ro(name, &view_numbers<LIST>, nb::rv_policy::reference_internal);
}

// A list of numbers, or of rows of numbers
using NumberView = nb::ndarray<nb::ro, nb::c_contig, nb::device::cpu>;

template <typename Bits> nb::bytes pack_numbers(const NumberView &view)
{
  Rows<Bits> rows{std::vector<Bits>(view.size()), view.ndim() == 2 ? view.shape(1) : 1};
  if (!rows.numbers.empty())
  {
    std::memcpy(rows.numbers.data(), view.data(), view.nbytes());
  }
  std::string packed;
  {
    const nb::gil_scoped_release release;
    packed = pack_rows(rows);
  }
  return nb::bytes(packed.data(), packed.size());
}

nb::bytes pack_view(const NumberView &view)
{
  if (view.ndim() != 1 && view.ndim() != 2)
  {
    throw std::invalid_argument("expected a list of numbers or of rows of numbers");
  }
  switch (view.itemsize())
  {
  case sizeof(std::uint16_t):
    return pack_numbers<std::uint16_t>(view);
  case sizeof(std::uint32_t):
    return pack_numbers<std::uint32_t>(view);
  default:
    throw std::invalid_argument("expected numbers of 2 or 4 bytes");
  }
}

void bind_display_data(nb::module_ &m)
{
  auto data = nb::class_<DisplayData>(m, "DisplayData");
  data.def_ro("middle", &DisplayData::middle);
  bind_numbers<&DisplayData::points>(data, "points");
  bind_numbers<&DisplayData::normals>(data, "normals");
  bind_numbers<&DisplayData::triangles>(data, "triangles");
  bind_numbers<&DisplayData::face_starts>(data, "face_starts");
  bind_numbers<&DisplayData::face_colors>(data, "face_colors");
  bind_numbers<&DisplayData::edge_points>(data, "edge_points");
  bind_numbers<&DisplayData::edge_starts>(data, "edge_starts");
  bind_numbers<&DisplayData::smooth_edges>(data, "smooth_edges");
  bind_numbers<&DisplayData::edge_faces>(data, "edge_faces");
  bind_numbers<&DisplayData::edge_face_starts>(data, "edge_face_starts");
  bind_numbers<&DisplayData::vertices>(data, "vertices");
  bind_numbers<&DisplayData::vertex_faces>(data, "vertex_faces");
  bind_numbers<&DisplayData::vertex_face_starts>(data, "vertex_face_starts");
  m.def("make_display_data", &composeui_cad::make_display_data,
        nb::call_guard<nb::gil_scoped_release>());
  m.def("pack_rows", &pack_view);
}

void bind_operations(nb::module_ &m)
{
  nb::enum_<ItemType>(m, "ItemType")
      .value("PART", ItemType::part)
      .value("FACE", ItemType::face)
      .value("EDGE", ItemType::edge)
      .value("VERTEX", ItemType::vertex);
  m.def("fuse_parts", &fuse_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("split_parts", &locked::split_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("move_parts", &move_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("rotate_parts", &rotate_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("cut_parts", &locked::cut_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("remove_parts", &locked::remove_parts, nb::call_guard<nb::gil_scoped_release>());
  m.def("find_invalid_parts", &locked::find_invalid_parts,
        nb::call_guard<nb::gil_scoped_release>());
  m.def("measure_area", &locked::measure_area, nb::call_guard<nb::gil_scoped_release>());
  m.def("measure_length", &locked::measure_length, nb::call_guard<nb::gil_scoped_release>());
  m.def("measure_volume", &locked::measure_volume, nb::call_guard<nb::gil_scoped_release>());
  m.def("measure_distance", &measure_distance, nb::call_guard<nb::gil_scoped_release>());
  m.def("list_label_points", &list_label_points, nb::call_guard<nb::gil_scoped_release>());
  m.def("write_step", &locked::write_step, nb::call_guard<nb::gil_scoped_release>());
  m.def("write_brep", &locked::write_brep, nb::call_guard<nb::gil_scoped_release>());
  m.def("read_step", &locked::read_step, nb::call_guard<nb::gil_scoped_release>(), R"pbdoc(
      Read a STEP file.
  )pbdoc");
}

} // namespace

NB_MODULE(_core, m)
{
  m.doc() = "Geometry of composeui-cad, without OpenGL";
  silence_occt();
  bind_sequences(m);
  bind_part(m);
  bind_face(m);
  bind_loop(m);
  bind_edge(m);
  bind_vertex(m);
  bind_assembly(m);
  bind_model(m);
  bind_operations(m);
  bind_display_data(m);
}
// NOLINTEND(bugprone-throw-keyword-missing,bugprone-unused-raii,clang-diagnostic-old-style-cast,cppcoreguidelines-avoid-non-const-global-variables,cppcoreguidelines-pro-bounds-array-to-pointer-decay,cppcoreguidelines-pro-type-cstyle-cast,cppcoreguidelines-pro-type-vararg,misc-include-cleaner,misc-use-anonymous-namespace,modernize-avoid-c-arrays)
