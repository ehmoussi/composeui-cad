#include "core/display_data.h"

#include "core/triangles.h"
#include "model/edge_lines.h"
#include "model/model.h"
#include "model/model_edges.h"
#include "model/number.h"
#include "model/occt_handle.h"
#include "model/part_faces.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iterator>
#include <limits>
#include <optional>
#include <utility>
#include <vector>

#include <BRepBndLib.hxx>
#include <BRepLib_ToolTriangulatedShape.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <Poly_Triangulation.hxx>
#include <Standard_Handle.hxx>
#include <TopAbs_Orientation.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>
#include <gp_XYZ.hxx>

namespace composeui_cad
{
namespace
{

// Of the faces if the model has some: an infinite line can be far from them.
gp_XYZ find_middle(const CadModel &model)
{
  Bnd_Box box;
  for (const TopoDS_Shape &face : model.faces().shapes())
  {
    BRepBndLib::Add(face, box);
  }
  if (box.IsVoid())
  {
    BRepBndLib::Add(model.shape(), box);
  }
  const Bnd_Box finite = box.FinitePart();
  constexpr double half = 0.5;
  return finite.IsVoid() ? gp_XYZ() : (finite.CornerMin().XYZ() + finite.CornerMax().XYZ()) * half;
}

FloatPoint to_float(const gp_XYZ &point)
{
  return {
      static_cast<float>(point.X()),
      static_cast<float>(point.Y()),
      static_cast<float>(point.Z()),
  };
}

std::array<std::int16_t, 3> to_short(const gp_Dir &direction)
{
  const auto convert = [](double coordinate) {
    return static_cast<std::int16_t>(
        std::lround(coordinate * std::numeric_limits<std::int16_t>::max()));
  };
  return {convert(direction.X()), convert(direction.Y()), convert(direction.Z())};
}

// The same triangles with the normals of the surface. OCCT writes the normals in the triangles that
// it receives, and another thread can read those of the model. `Poly_Triangulation::Copy` would
// also read the normals, which a viewer can write at the same time.
Handle(Poly_Triangulation) add_normals(const TopoDS_Face &face, const Poly_Triangulation &triangles)
{
  const Handle(Poly_Triangulation) copy =
      make_handle<Poly_Triangulation>(triangles.NbNodes(), triangles.NbTriangles(), true);
  for (int node = 1; node <= triangles.NbNodes(); ++node)
  {
    copy->SetNode(node, triangles.Node(node));
    copy->SetUVNode(node, triangles.UVNode(node));
  }
  for (int number = 1; number <= triangles.NbTriangles(); ++number)
  {
    copy->SetTriangle(number, triangles.Triangle(number));
  }
  BRepLib_ToolTriangulatedShape::ComputeNormals(face, copy);
  return copy;
}

void add_face(DisplayData &data, const TopoDS_Face &face, const gp_XYZ &middle)
{
  TopLoc_Location location;
  const Handle(Poly_Triangulation) found = BRep_Tool::Triangulation(face, location);
  if (found.IsNull())
  {
    return;
  }
  // Without an exact surface, the model already has the normals: see `create_triangles`.
  const Handle(Poly_Triangulation) triangles =
      has_exact_normals(face, *found) ? add_normals(face, *found) : found;
  const gp_Trsf &placement = location.Transformation();
  const bool is_reversed = face.Orientation() == TopAbs_REVERSED;
  // A mirror turns the triangles over, but moves the normals as it moves the points.
  const bool is_turned = is_reversed != (placement.VectorialPart().Determinant() < 0.0);
  const auto first_point = static_cast<std::uint32_t>(data.points.size());
  for (int node = 1; node <= triangles->NbNodes(); ++node)
  {
    data.points.push_back(to_float(triangles->Node(node).Transformed(placement).XYZ() - middle));
    const gp_Dir normal = triangles->Normal(node);
    data.normals.push_back(
        to_short((is_reversed ? normal.Reversed() : normal).Transformed(placement)));
  }
  const auto find_place = [&](int node) {
    return first_point + static_cast<std::uint32_t>(node - 1);
  };
  for (int number = 1; number <= triangles->NbTriangles(); ++number)
  {
    int first = 0;
    int second = 0;
    int third = 0;
    triangles->Triangle(number).Get(first, second, third);
    if (is_turned)
    {
      std::swap(second, third);
    }
    data.triangles.push_back({find_place(first), find_place(second), find_place(third)});
  }
}

std::array<std::uint8_t, 4> find_rgba(const CadModel &model, FaceNumber face)
{
  const std::optional<FileColor> color = find_shown_color(model, face);
  if (!color)
  {
    return {};
  }
  const auto [red, green, blue] = *color;
  return {red, green, blue, std::numeric_limits<std::uint8_t>::max()};
}

void add_faces(DisplayData &data, const CadModel &model, const gp_XYZ &middle)
{
  const FaceShapes &faces = model.faces();
  for (FaceNumber face; faces.has(face); ++face)
  {
    data.face_starts.push_back(static_cast<std::uint32_t>(data.triangles.size()));
    data.face_colors.push_back(find_rgba(model, face));
    add_face(data, TopoDS::Face(faces.get(face)), middle);
  }
  data.face_starts.push_back(static_cast<std::uint32_t>(data.triangles.size()));
}

void add_numbers(std::vector<std::uint32_t> &list, const std::vector<FaceNumber> &faces)
{
  std::transform(faces.begin(), faces.end(), std::back_inserter(list),
                 [](FaceNumber face) { return static_cast<std::uint32_t>(face.value()); });
}

void add_edges(DisplayData &data, const EdgeIndex &edges, const gp_XYZ &middle)
{
  for (const TopoDS_Shape &shape : edges.shapes())
  {
    const TopoDS_Edge &edge = TopoDS::Edge(shape);
    data.edge_starts.push_back(static_cast<std::uint32_t>(data.edge_points.size()));
    data.smooth_edges.push_back(is_smooth(edge) ? 1 : 0);
    for (const gp_Pnt &point : list_points(edge))
    {
      data.edge_points.push_back(to_float(point.XYZ() - middle));
    }
  }
  data.edge_starts.push_back(static_cast<std::uint32_t>(data.edge_points.size()));
}

void add_vertices(DisplayData &data, const VertexIndex &vertices, const gp_XYZ &middle)
{
  for (const TopoDS_Shape &vertex : vertices.shapes())
  {
    data.vertices.push_back(to_float(BRep_Tool::Pnt(TopoDS::Vertex(vertex)).XYZ() - middle));
  }
}

// Which faces have each edge and each vertex: an edge shows with its faces.
void add_neighbors(DisplayData &data, const Boundaries &boundaries)
{
  for (EdgeNumber edge; boundaries.edges().has(edge); ++edge)
  {
    data.edge_face_starts.push_back(static_cast<std::uint32_t>(data.edge_faces.size()));
    add_numbers(data.edge_faces, boundaries.faces_of_edge(edge));
  }
  data.edge_face_starts.push_back(static_cast<std::uint32_t>(data.edge_faces.size()));
  for (VertexNumber vertex; boundaries.vertices().has(vertex); ++vertex)
  {
    data.vertex_face_starts.push_back(static_cast<std::uint32_t>(data.vertex_faces.size()));
    add_numbers(data.vertex_faces, boundaries.faces_of_vertex(vertex));
  }
  data.vertex_face_starts.push_back(static_cast<std::uint32_t>(data.vertex_faces.size()));
}

} // namespace

DisplayData make_display_data(const CadModel &model)
{
  const gp_XYZ middle = find_middle(model);
  DisplayData data;
  data.middle = {middle.X(), middle.Y(), middle.Z()};
  add_faces(data, model, middle);
  add_edges(data, model.boundaries().edges(), middle);
  add_vertices(data, model.boundaries().vertices(), middle);
  add_neighbors(data, model.boundaries());
  return data;
}

} // namespace composeui_cad
