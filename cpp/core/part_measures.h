#pragma once

#include "model/model.h"
#include "model/number.h"

#include <cstdint>
#include <optional>
#include <vector>

#include <gp_Pnt.hxx>

namespace composeui_cad
{

// These functions throw `std::runtime_error` for a shape that OCCT would ignore, such as a face
// without a surface: the result would be wrong without an error.

double measure_area(const CadModel &model, const std::vector<FaceNumber> &faces);

double measure_length(const CadModel &model, const std::vector<EdgeNumber> &edges);

// Nothing if the part is not a closed solid
std::optional<double> measure_volume(const CadModel &model, PartNumber part);

enum class ItemType : std::uint8_t
{
  part,
  face,
  edge,
  vertex,
};

// An item of a model, by its number
struct Measured
{
  ItemType type;
  int number;
};

// The point of each of two shapes where their distance is the smallest
struct NearestPoints
{
  gp_Pnt start;
  gp_Pnt end;
  double distance = 0.0;
};

// The distance is 0 if the shapes touch, overlap, or if one is inside a part.
NearestPoints measure_distance(const CadModel &model, const Measured &first,
                               const Measured &second);

} // namespace composeui_cad
