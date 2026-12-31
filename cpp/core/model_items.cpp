#include "core/model_items.h"

#include "model/model.h"
#include "model/model_edges.h"

#include <nanobind/nanobind.h>

namespace composeui_cad
{

const Boundaries &load_boundaries(const CadModel &model)
{
  if (!model.has_boundaries())
  {
    const nanobind::gil_scoped_release release;
    return model.boundaries();
  }
  return model.boundaries();
}

} // namespace composeui_cad
