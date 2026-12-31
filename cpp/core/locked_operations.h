#pragma once

#include "core/missing_shapes.h"
#include "core/part_measures.h"
#include "core/part_operations.h"
#include "core/part_reader.h"
#include "core/part_writer.h"
#include "core/segfault_guard.h"
#include "core/triangles.h"
#include "model/model.h"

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

#include <nanobind/nanobind.h>

// The operations on a model, one at a time. They run without the GIL: they must not use a Python
// object.
namespace composeui_cad::locked
{

// One read or operation runs at a time. The first reader initializes global data of OCCT without a
// lock, and `SegfaultGuard` handles the crashes of the whole process.
inline std::mutex &get_mutex()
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

inline bool has_displayable_shape(const TopoDS_Shape &shape)
{
  // A tessellated face can have no edge and no vertex, so test each type.
  return !shape.IsNull() && (TopExp_Explorer(shape, TopAbs_FACE).More() ||
                             TopExp_Explorer(shape, TopAbs_EDGE).More() ||
                             TopExp_Explorer(shape, TopAbs_VERTEX).More());
}

inline CadModel fuse_parts(const CadModel &model, const std::vector<PartGroup> &groups)
{
  return run_operation([&] { return composeui_cad::fuse_parts(model, groups); });
}

inline CadModel split_parts(const CadModel &model)
{
  return run_operation([&] { return composeui_cad::split_parts(model); });
}

inline std::vector<int> find_invalid_parts(const CadModel &model)
{
  return run_operation([&] { return composeui_cad::find_invalid_parts(model); });
}

inline double measure_area(const CadModel &model, const std::vector<int> &faces)
{
  return run_operation([&] { return composeui_cad::measure_area(model, faces); });
}

inline std::optional<double> measure_volume(const CadModel &model, int part)
{
  return run_operation([&] { return composeui_cad::measure_volume(model, part); });
}

inline double measure_length(const CadModel &model, const std::vector<int> &edges)
{
  return run_operation([&] { return composeui_cad::measure_length(model, edges); });
}

inline Distance measure_distance(const CadModel &model, const Measured &first,
                                 const Measured &second)
{
  return run_operation([&] { return composeui_cad::measure_distance(model, first, second); });
}

inline void write_step(const CadModel &model, const std::string &path,
                       const std::vector<std::vector<std::string>> &assemblies)
{
  run_operation([&] { PartWriter().write(model, assemblies, path); });
}

inline void write_brep(const CadModel &model, const std::string &path)
{
  run_operation([&] { composeui_cad::write_brep(model, path); });
}

// This function runs without the GIL, so that a thread can read a file while the others run. It
// must not use a Python object.
inline CadModel read_step(const std::string &path)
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
  MissingShapes missing_shapes = MissingShapeCounter(reader.WS()).count();
  const int undefined_references = count_undefined_references(reader);
  PartList parts = part_reader->read(shape);
  // The data of the file use a lot of memory: release them before the triangles need more.
  part_reader.reset();
  create_triangles(shape);
  return {shape, std::move(parts), std::move(missing_shapes), undefined_references};
}

} // namespace composeui_cad::locked
