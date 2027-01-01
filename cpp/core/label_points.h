#pragma once

#include "core/part_measures.h"
#include "model/model.h"

#include <vector>

#include <gp_Pnt.hxx>

namespace composeui_cad
{

// The points that a label of this item can show, always on the item, the best first: near the
// middle of a face, of an edge, or of each of the largest faces of a part, then others far from
// them. A vertex has one. Nothing if OCCT gave the item no triangles or no curve. It only reads the
// model.
std::vector<gp_Pnt> list_label_points(const CadModel &model, const Measured &item);

} // namespace composeui_cad
