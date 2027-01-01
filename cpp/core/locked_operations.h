#pragma once

#include "core/part_measures.h"
#include "core/part_operations.h"
#include "model/model.h"
#include "model/number.h"

#include <optional>
#include <string>
#include <vector>

#include <gp_Trsf.hxx>

// The operations on a model, one at a time. They run without the GIL: they must not use a Python
// object.
namespace composeui_cad::locked
{

CadModel fuse_parts(const CadModel &model, const std::vector<PartGroup> &groups);
CadModel split_parts(const CadModel &model);
CadModel move_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                    const gp_Trsf &movement);
CadModel cut_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                   const std::vector<PartNumber> &tools);
CadModel remove_parts(const CadModel &model, const std::vector<PartNumber> &parts);
std::vector<PartNumber> find_invalid_parts(const CadModel &model);

double measure_area(const CadModel &model, const std::vector<FaceNumber> &faces);
double measure_length(const CadModel &model, const std::vector<EdgeNumber> &edges);
std::optional<double> measure_volume(const CadModel &model, PartNumber part);
NearestPoints measure_distance(const CadModel &model, const Measured &first,
                               const Measured &second);

void write_step(const CadModel &model, const std::string &path,
                const std::vector<std::vector<std::string>> &assemblies);
void write_brep(const CadModel &model, const std::string &path);

// It throws `nanobind::value_error` for a file that OCCT cannot read, or without a shape.
CadModel read_step(const std::string &path);

} // namespace composeui_cad::locked
