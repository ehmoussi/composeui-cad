#include "core/triangles.h"

#include "core/occt_threads.h"
#include "model/occt_handle.h"

#include <BRepMesh_IncrementalMesh.hxx>
#include <BRep_Tool.hxx>
#include <NCollection_Vec3.hxx>
#include <Poly.hxx>
#include <Poly_Triangle.hxx>
#include <Poly_Triangulation.hxx>
#include <Prs3d_Drawer.hxx>
#include <Standard_Handle.hxx>
#include <StdPrs_ToolTriangulatedShape.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>

namespace composeui_cad
{
namespace
{

// A damaged file can name points that do not exist. OCCT would read and write there without a
// check.
void remove_wrong_triangles(Poly_Triangulation &triangles)
{
  const auto is_wrong = [&](int node) { return node < 1 || node > triangles.NbNodes(); };
  int kept = 0;
  for (int number = 1; number <= triangles.NbTriangles(); ++number)
  {
    const Poly_Triangle triangle = triangles.Triangle(number);
    if (!is_wrong(triangle.Value(1)) && !is_wrong(triangle.Value(2)) &&
        !is_wrong(triangle.Value(3)))
    {
      ++kept;
      triangles.SetTriangle(kept, triangle);
    }
  }
  if (kept < triangles.NbTriangles())
  {
    triangles.ResizeTriangles(kept, true);
  }
}

// OCCT keeps zeros where it cannot read the normals of a file.
bool has_usable_normals(const Poly_Triangulation &triangles)
{
  if (!triangles.HasNormals())
  {
    return false;
  }
  constexpr float smallest = 0.5F; // The others have a length of 1.
  for (int node = 1; node <= triangles.NbNodes(); ++node)
  {
    NCollection_Vec3<float> normal;
    triangles.Normal(node, normal);
    if (!(normal.SquareModulus() > smallest)) // Also for a value that is not a number
    {
      return false;
    }
  }
  return true;
}

} // namespace

void create_triangles(const TopoDS_Shape &shape)
{
  BRepMesh_IncrementalMesh::SetParallelDefault(can_use_threads());
  StdPrs_ToolTriangulatedShape::Tessellate(shape, make_handle<Prs3d_Drawer>());
  for (TopExp_Explorer explorer(shape, TopAbs_FACE); explorer.More(); explorer.Next())
  {
    const TopoDS_Face &face = TopoDS::Face(explorer.Current());
    TopLoc_Location location;
    const Handle(Poly_Triangulation) triangles = BRep_Tool::Triangulation(face, location);
    if (triangles.IsNull() || has_exact_normals(face, *triangles))
    {
      continue;
    }
    remove_wrong_triangles(*triangles);
    if (!has_usable_normals(*triangles))
    {
      Poly::ComputeNormals(triangles);
    }
  }
}

// As `BRepLib_ToolTriangulatedShape::ComputeNormals` decides it
bool has_exact_normals(const TopoDS_Face &face, const Poly_Triangulation &triangles)
{
  TopLoc_Location location;
  return triangles.HasUVNodes() && !BRep_Tool::Surface(face, location).IsNull();
}

} // namespace composeui_cad
