#include "core/item_bindings.h"

#include "core/model_items.h"
#include "core/shape_geometry.h"
#include "model/model.h"

#include <cstdint>
#include <iomanip>
#include <ios>
#include <optional>
#include <sstream>
#include <string>

#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>

#include <nanobind/nanobind.h>
#include <nanobind/stl/string.h>

namespace composeui_cad
{

std::optional<std::string> to_text(const std::optional<FileColor> &color)
{
  if (!color)
  {
    return std::nullopt;
  }
  std::ostringstream text;
  text << '#' << std::hex << std::setfill('0');
  for (const std::uint8_t share : *color)
  {
    text << std::setw(2) << static_cast<int>(share);
  }
  return text.str();
}

nanobind::tuple list_loops(const FaceItem &face)
{
  const TopoDS_Face &shape = TopoDS::Face(face.shape());
  const FaceLimits limits = find_limits(shape);
  nanobind::list loops;
  int rank = 0;
  for (const TopoDS_Shape &wire : list_wires(shape))
  {
    loops.append(LoopItem(face, rank, wire, limits));
    ++rank;
  }
  return nanobind::tuple(loops);
}

} // namespace composeui_cad
