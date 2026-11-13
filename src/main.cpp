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

#include <AIS_InteractiveContext.hxx>
#include <AIS_Shape.hxx>

namespace nb = nanobind;

class Model
{
public:
  explicit Model(const TopoDS_Shape &shape) : _shape(shape) {}
  const TopoDS_Shape &shape() const
  {
    return _shape;
  }

private:
  TopoDS_Shape _shape;
};

class Viewer
{
public:
  explicit Viewer(unsigned long window_id)
  {
    // Initialize the viewer
    _display = new Aspect_DisplayConnection();
    _driver = new OpenGl_GraphicDriver(_display);
    _viewer = new V3d_Viewer(_driver);
    _view = _viewer->CreateView();
    _window = new Xw_Window(_display, window_id);
    _view->SetWindow(_window);

    // Initialize lighting and context
    _viewer->SetDefaultLights();
    _viewer->SetLightOn();
    _context = new AIS_InteractiveContext(_viewer);
  }

  void display(const Model &model)
  {
    if (_shape)
    {
      _context->Remove(_shape, false);
    }
    _shape = new AIS_Shape(model.shape());
    _context->SetDisplayMode(_shape, AIS_Shaded, false);
    _context->Display(_shape, false);
    _view->FitAll();
  }

  void start_rotation(int x, int y)
  {
    _view->StartRotation(x, y);
  }

  void rotate(int x, int y)
  {
    _view->Rotation(x, y);
  }

  void zoom(double factor)
  {
    if (factor <= 0.0)
    {
      throw nb::value_error("Zoom factor must be positive");
    }
    _view->SetZoom(factor);
  }

  void pan(int dx, int dy)
  {
    _view->Pan(dx, dy);
  }

  void fit_all()
  {
    _view->FitAll();
  }

  bool select_at(int x, int y)
  {
    _context->MoveTo(x, y, _view, false);
    _context->SelectDetected();
    return _context->NbSelected() > 0;
  }

  void redraw()
  {
    _view->Redraw();
  }

  void resize()
  {
    _view->MustBeResized();
  }

private:
  Handle(Aspect_DisplayConnection) _display;
  Handle(OpenGl_GraphicDriver) _driver;
  Handle(V3d_Viewer) _viewer;
  Handle(V3d_View) _view;
  Handle(Xw_Window) _window;

  Handle(AIS_InteractiveContext) _context;
  Handle(AIS_Shape) _shape;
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
      .def("display", &Viewer::display)
      .def("start_rotation", &Viewer::start_rotation)
      .def("rotate", &Viewer::rotate)
      .def("zoom", &Viewer::zoom)
      .def("pan", &Viewer::pan)
      .def("fit_all", &Viewer::fit_all)
      .def("select_at", &Viewer::select_at)
      .def("redraw", &Viewer::redraw)
      .def("resize", &Viewer::resize);

  m.def("check_step_path", &check_step_path, R"pbdoc(
      Read and check a STEP file.
  )pbdoc");
}
