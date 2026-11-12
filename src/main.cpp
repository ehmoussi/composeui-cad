#include <nanobind/nanobind.h>
#include <nanobind/stl/string.h>

#include <string>

#include <STEPControl_Reader.hxx>
#include <TopoDS_Shape.hxx>

#include <Aspect_DisplayConnection.hxx>
#include <OpenGl_GraphicDriver.hxx>
#include <V3d_Viewer.hxx>
#include <V3d_View.hxx>
#include <Xw_Window.hxx>

namespace nb = nanobind;

class Model
{
public:
  explicit Model(const TopoDS_Shape &shape) : _shape(shape) {}

private:
  TopoDS_Shape _shape;
};

class Viewer
{
public:
  explicit Viewer(unsigned long window_id)
  {
    _display = new Aspect_DisplayConnection();
    _driver = new OpenGl_GraphicDriver(_display);
    _viewer = new V3d_Viewer(_driver);
    _view = _viewer->CreateView();
    _window = new Xw_Window(_display, window_id);
    _view->SetWindow(_window);
  }

  void redraw()
  {
    _view->Redraw();
  }

private:
  Handle(Aspect_DisplayConnection) _display;
  Handle(OpenGl_GraphicDriver) _driver;
  Handle(V3d_Viewer) _viewer;
  Handle(V3d_View) _view;
  Handle(Xw_Window) _window;
};

Model check_step_path(const std::string &path)
{
  STEPControl_Reader reader;
  if (reader.ReadFile(path.c_str()) != IFSelect_RetDone)
  {
    const std::string message = "Failed to read the step file: " + path;
    throw nb::value_error(message.c_str());
  }
  if (reader.TransferRoots() == 0)
  {
    const std::string message = "Failed to transfer shapes from the STEP file: " + path;
    throw nb::value_error(message.c_str());
  }
  const TopoDS_Shape shape = reader.OneShape();
  if (shape.IsNull())
  {
    const std::string message = "The STEP file produced an empty shape: " + path;
    throw nb::value_error(message.c_str());
  }
  return Model(shape);
}

NB_MODULE(_core, m)
{
  m.doc() = "composeui-cad module";

  nb::class_<Model>(m, "Model");

  nb::class_<Viewer>(m, "Viewer")
      .def(nb::init<unsigned long>())
      .def("redraw", &Viewer::redraw);

  m.def("check_step_path", &check_step_path, R"pbdoc(
      Read and check a STEP file.
  )pbdoc");
}
