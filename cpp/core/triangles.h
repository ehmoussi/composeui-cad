#pragma once

#include "core/occt_threads.h"
#include "model/occt_handle.h"

#include <BRepMesh_IncrementalMesh.hxx>
#include <Prs3d_Drawer.hxx>
#include <StdPrs_ToolTriangulatedShape.hxx>
#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

// Create the triangles that the viewer displays. It would otherwise create them on the thread of
// the window. The setting belongs to the whole process: the caller must hold the common lock.
inline void create_triangles(const TopoDS_Shape &shape)
{
  BRepMesh_IncrementalMesh::SetParallelDefault(can_use_threads());
  StdPrs_ToolTriangulatedShape::Tessellate(shape, make_handle<Prs3d_Drawer>());
}

} // namespace composeui_cad
