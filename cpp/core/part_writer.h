#pragma once

#include "model/model.h"

#include <string>
#include <vector>

namespace composeui_cad
{

// Write the parts with their names and colors. `assemblies` has the names of those of each part.
void write_step(const CadModel &model, const std::vector<std::vector<std::string>> &assemblies,
                const std::string &file);

// The file has the shapes alone, and the parts still share their faces.
void write_brep(const CadModel &model, const std::string &file);

} // namespace composeui_cad
