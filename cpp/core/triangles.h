#pragma once

#include <Poly_Triangulation.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

// Create the triangles that the viewer displays. It would otherwise create them on the thread of
// the window. The setting belongs to the whole process: the caller must hold the common lock.
//
// The triangles without an exact surface get their normals here, unless the file gives them. OCCT
// then never writes these normals again, so each thread can read them. An operation shares these
// triangles with the previous model: change only what `read_step` could not leave.
void create_triangles(const TopoDS_Shape &shape);

// Whether the surface of the face gives the normals of its triangles
bool has_exact_normals(const TopoDS_Face &face, const Poly_Triangulation &triangles);

} // namespace composeui_cad
