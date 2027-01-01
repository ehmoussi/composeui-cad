#pragma once

#include "model/model.h"
#include "model/number.h"

#include <string>
#include <vector>

#include <gp_Trsf.hxx>

namespace composeui_cad
{

struct PartGroup
{
  std::string name;
  std::vector<PartNumber> parts;
};

// Each group gives one part for the parts that touch each other by a face or overlap.
CadModel fuse_parts(const CadModel &model, const std::vector<PartGroup> &groups);

// The parts that touch each other share their faces, and an overlap becomes a part.
CadModel split_parts(const CadModel &model);

// A movement changes the place of these parts, and not their shape.
CadModel move_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                    const gp_Trsf &movement);

// The volume of the tools is removed from the parts. The tools do not change. It throws
// `std::invalid_argument` for a part or a tool that is not one solid.
CadModel cut_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                   const std::vector<PartNumber> &tools);

CadModel remove_parts(const CadModel &model, const std::vector<PartNumber> &parts);

// The parts whose shape breaks a rule of OCCT, or is not precise
std::vector<PartNumber> find_invalid_parts(const CadModel &model);

} // namespace composeui_cad
