#pragma once

#include "model/model.h"

#include <STEPControl_Reader.hxx>

namespace composeui_cad
{

// The shapes of the file that OCCT did not convert
MissingShapes count_missing_shapes(const STEPControl_Reader &reader);

// The references to an entity that the file does not define
int count_undefined_references(const STEPControl_Reader &reader);

} // namespace composeui_cad
