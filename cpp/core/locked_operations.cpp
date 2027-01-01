#include "core/locked_operations.h"

#include "core/missing_shapes.h"
#include "core/part_measures.h"
#include "core/part_operations.h"
#include "core/part_reader.h"
#include "core/part_writer.h"
#include "core/segfault_guard.h"
#include "core/triangles.h"
#include "model/model.h"
#include "model/number.h"

#include <mutex>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <IFSelect_ReturnStatus.hxx>
#include <STEPControl_Reader.hxx>
#include <Standard_Failure.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Trsf.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad::locked
{
namespace
{

// One read or operation runs at a time. The first reader initializes global data of OCCT without a
// lock, and `SegfaultGuard` handles the crashes of the whole process.
std::mutex &get_mutex()
{
  static std::mutex mutex;
  return mutex;
}

// Run an operation of OCCT without the GIL. It must not use a Python object.
template <typename Operation> auto run_operation(const Operation &operation)
{
  const std::scoped_lock lock(get_mutex());
  try
  {
    return operation();
  }
  catch (const Standard_Failure &error)
  {
    throw std::runtime_error(std::string("OCCT failed: ") + error.what());
  }
}

bool has_displayable_shape(const TopoDS_Shape &shape)
{
  // A tessellated face can have no edge and no vertex, so test each type.
  return !shape.IsNull() && (TopExp_Explorer(shape, TopAbs_FACE).More() ||
                             TopExp_Explorer(shape, TopAbs_EDGE).More() ||
                             TopExp_Explorer(shape, TopAbs_VERTEX).More());
}

} // namespace

CadModel fuse_parts(const CadModel &model, const std::vector<PartGroup> &groups)
{
  return run_operation([&] { return composeui_cad::fuse_parts(model, groups); });
}

CadModel split_parts(const CadModel &model)
{
  return run_operation([&] { return composeui_cad::split_parts(model); });
}

CadModel move_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                    const gp_Trsf &movement)
{
  return run_operation([&] { return composeui_cad::move_parts(model, parts, movement); });
}

CadModel cut_parts(const CadModel &model, const std::vector<PartNumber> &parts,
                   const std::vector<PartNumber> &tools)
{
  return run_operation([&] { return composeui_cad::cut_parts(model, parts, tools); });
}

CadModel remove_parts(const CadModel &model, const std::vector<PartNumber> &parts)
{
  return run_operation([&] { return composeui_cad::remove_parts(model, parts); });
}

std::vector<PartNumber> find_invalid_parts(const CadModel &model)
{
  return run_operation([&] { return composeui_cad::find_invalid_parts(model); });
}

double measure_area(const CadModel &model, const std::vector<FaceNumber> &faces)
{
  return run_operation([&] { return composeui_cad::measure_area(model, faces); });
}

std::optional<double> measure_volume(const CadModel &model, PartNumber part)
{
  return run_operation([&] { return composeui_cad::measure_volume(model, part); });
}

double measure_length(const CadModel &model, const std::vector<EdgeNumber> &edges)
{
  return run_operation([&] { return composeui_cad::measure_length(model, edges); });
}

NearestPoints measure_distance(const CadModel &model, const Measured &first, const Measured &second)
{
  return run_operation([&] { return composeui_cad::measure_distance(model, first, second); });
}

void write_step(const CadModel &model, const std::string &path,
                const std::vector<std::vector<std::string>> &assemblies)
{
  run_operation([&] { composeui_cad::write_step(model, assemblies, path); });
}

void write_brep(const CadModel &model, const std::string &path)
{
  run_operation([&] { composeui_cad::write_brep(model, path); });
}

CadModel read_step(const std::string &path)
{
  const std::scoped_lock lock(get_mutex());
  std::optional<PartReader> part_reader(std::in_place);
  STEPControl_Reader &reader = part_reader->shapes();
  if (reader.ReadFile(path.c_str()) != IFSelect_RetDone)
  {
    const std::string message = "Failed to read the step file: " + path;
    throw nanobind::value_error(message.c_str());
  }
  const SegfaultGuard guard;
  if (reader.TransferRoots() == 0)
  {
    const std::string message = "Failed to transfer shapes from the STEP file: " + path;
    throw nanobind::value_error(message.c_str());
  }
  const TopoDS_Shape shape = reader.OneShape();
  if (!has_displayable_shape(shape))
  {
    const std::string message = "The STEP file produced nothing to display: " + path;
    throw nanobind::value_error(message.c_str());
  }
  MissingShapes missing_shapes = count_missing_shapes(reader);
  const int undefined_references = count_undefined_references(reader);
  PartList parts = part_reader->read(shape);
  // The data of the file use a lot of memory: release them before the triangles need more.
  part_reader.reset();
  create_triangles(shape);
  return {shape, std::move(parts), std::move(missing_shapes), undefined_references};
}

} // namespace composeui_cad::locked
