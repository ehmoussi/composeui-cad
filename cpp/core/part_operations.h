#pragma once

#include "model/model.h"

#include <string>
#include <utility>
#include <vector>

namespace composeui_cad
{

// The name of a group and the numbers of its parts
using PartGroup = std::pair<std::string, std::vector<int>>;

// Each group gives one part for the parts that touch each other by a face or overlap.
CadModel fuse_parts(const CadModel &model, const std::vector<PartGroup> &groups);

// The parts that touch each other share their faces, and an overlap becomes a part.
CadModel split_parts(const CadModel &model);

// The numbers of the parts whose shape breaks a rule of OCCT, or is not precise
std::vector<int> find_invalid_parts(const CadModel &model);

} // namespace composeui_cad
