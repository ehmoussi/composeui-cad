#pragma once

#include <map>
#include <string>
#include <utility>

#include <TopoDS_Shape.hxx>

namespace composeui_cad
{

// The number of missing shapes of each type. A type without a missing shape has no entry.
using MissingShapes = std::map<std::string, int>;

// `_core` creates a model and `_viewer` displays it: they share this type. nanobind finds a type by
// its C++ name in all the extensions of the process, so a namespace keeps it apart from a type of
// the same name in another package.
class CadModel
{
public:
  CadModel(TopoDS_Shape shape, MissingShapes missing_shapes, int undefined_references)
      : _shape(std::move(shape)), _missing_shapes(std::move(missing_shapes)),
        _undefined_references(undefined_references)
  {
  }
  [[nodiscard]] const TopoDS_Shape &shape() const
  {
    return _shape;
  }
  [[nodiscard]] const MissingShapes &missing_shapes() const
  {
    return _missing_shapes;
  }
  [[nodiscard]] int undefined_references() const
  {
    return _undefined_references;
  }

private:
  TopoDS_Shape _shape;
  MissingShapes _missing_shapes;
  int _undefined_references;
};

} // namespace composeui_cad
