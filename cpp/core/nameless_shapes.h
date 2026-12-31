#pragma once

#include <XCAFDoc_ShapeTool.hxx>

namespace composeui_cad
{

// Without this, OCCT names "SOLID" or "COMPOUND" a shape that has no name.
class NamelessShapes
{
public:
  NamelessShapes() : _names_shapes(XCAFDoc_ShapeTool::AutoNaming())
  {
    XCAFDoc_ShapeTool::SetAutoNaming(false);
  }
  ~NamelessShapes()
  {
    XCAFDoc_ShapeTool::SetAutoNaming(_names_shapes);
  }
  NamelessShapes(const NamelessShapes &) = delete;
  NamelessShapes &operator=(const NamelessShapes &) = delete;
  NamelessShapes(NamelessShapes &&) = delete;
  NamelessShapes &operator=(NamelessShapes &&) = delete;

private:
  bool _names_shapes;
};

} // namespace composeui_cad
