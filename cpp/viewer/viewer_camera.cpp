#include "viewer/native_viewer.h"

#include "viewer/marked_shape.h"
#include "viewer/meshes.h"

#include <algorithm>
#include <cmath>
#include <optional>
#include <tuple>
#include <vector>

#include <AIS_InteractiveContext.hxx>
#include <Aspect_NeutralWindow.hxx>
#include <Graphic3d_Camera.hxx>
#include <OpenGl_Context.hxx>
#include <Standard_Handle.hxx>
#include <V3d_View.hxx>
#include <V3d_Viewer.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>
#include <gp_XYZ.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad
{
namespace
{

gp_Pnt to_point(const Vector &vector)
{
  return std::make_from_tuple<gp_Pnt>(vector);
}

// The sine of the angle below which two directions are parallel.
constexpr double PARALLEL = 1e-6;
// The angle that the camera sees from top to bottom, in degrees, as in the meshes of ComposeUI
constexpr double VIEW_ANGLE = 30.0;
constexpr double RADIAN = 57.29577951308232; // in degrees
constexpr double HALF_TURN = 180.0 / RADIAN;

void check_directions(const gp_Vec &sight, const gp_Vec &view_up)
{
  const double lengths = sight.Magnitude() * view_up.Magnitude();
  // Also false for a number that is not finite.
  if (!(sight.Crossed(view_up).Magnitude() > PARALLEL * lengths))
  {
    throw nanobind::value_error("The camera needs a direction, and another one across it for up");
  }
}

} // namespace

void Viewer::start_rotation(int x, int y)
{
  run_operation([&] { begin_rotation(x, y); });
}

void Viewer::rotate(int x, int y)
{
  run_operation([&] {
    if (!_rotation)
    {
      begin_rotation(x, y);
    }
    const auto &[start_x, start_y, width, height, pivot] = *_rotation;
    _view->Rotate(HALF_TURN * (x - start_x) / width, HALF_TURN * (start_y - y) / height, 0.0,
                  pivot.X(), pivot.Y(), pivot.Z(), false);
  });
}

void Viewer::zoom(double factor)
{
  run_operation([&] {
    if (factor <= 0.0)
    {
      throw nanobind::value_error("Zoom factor must be positive");
    }
    _view->SetZoom(factor);
  });
}

void Viewer::pan(int dx, int dy)
{
  run_operation([&] { _view->Pan(dx, dy); });
}

void Viewer::fit_all()
{
  run_operation([&] { fit_shown(); });
}

void Viewer::fit(const Vector &direction, const Vector &view_up)
{
  run_operation([&] {
    check_directions(to_vec(direction), to_vec(view_up));
    const Handle(Graphic3d_Camera) &camera = _view->Camera();
    const gp_Pnt center = camera->Center();
    look(center.Translated(to_vec(direction).Normalized() * camera->Distance()), center,
         to_vec(view_up));
    fit_shown();
  });
}

void Viewer::set_camera(const Camera &camera)
{
  const auto &[position, focal_point, view_up] = camera;
  const gp_Pnt eye = to_point(position);
  const gp_Pnt center = to_point(focal_point);
  const gp_Vec upward = to_vec(view_up);
  run_operation([&] {
    check_directions(gp_Vec(center, eye), upward);
    look(eye, center, upward);
    _view->AutoZFit();
  });
}

Camera Viewer::camera()
{
  return run_operation([&]() -> Camera {
    const Handle(Graphic3d_Camera) &camera = _view->Camera();
    const gp_Pnt eye = camera->Eye();
    const gp_Pnt &center = camera->Center();
    const gp_Dir &view_up = camera->Up();
    return {to_vector(eye.XYZ()), to_vector(center.XYZ()), to_vector(view_up.XYZ())};
  });
}

void Viewer::begin_rotation(int x, int y)
{
  const gp_Pnt pivot = find_pivot(x, y);
  int width = 0;
  int height = 0;
  _window->Size(width, height);
  _rotation = Rotation{x, y, width, height, pivot};
  _view->Rotate(0.0, 0.0, 0.0, pivot.X(), pivot.Y(), pivot.Z(), true);
}

void Viewer::fit_shown()
{
  const std::vector<Mesh> meshes = find_shown_meshes(*_scene.faces, _style);
  const auto center = find_center(meshes);
  if (!center)
  {
    _view->FitAll(FIT_MARGIN);
    return;
  }
  const CameraFrame frame = find_frame(*_view->Camera());
  FitDistance distance(frame, *center);
  for (const Mesh &mesh : meshes)
  {
    distance.include(mesh);
  }
  // A face can be hidden, and not its edge.
  for (const Mark &mark : _shape->marks())
  {
    distance.include(mark.points);
    for (const std::vector<gp_Pnt> &line : mark.lines)
    {
      distance.include(line);
    }
  }
  // OCCT draws the edges of a face that it could not divide into triangles.
  const bool draws_other_parts =
      _scene.has_loose_parts || std::any_of(meshes.begin(), meshes.end(), [](const Mesh &mesh) {
        return mesh.triangles.IsNull();
      });
  if (draws_other_parts)
  {
    for (const gp_XYZ &corner : find_corners(_view->View()->MinMaxValues()))
    {
      distance.include(corner);
    }
  }
  look(center->Translated(gp_Vec(frame.forward) * -distance.get()), *center, gp_Vec(frame.upward));
  _view->AutoZFit();
}

std::optional<gp_Pnt> Viewer::find_center(const std::vector<Mesh> &meshes)
{
  if (!_scene.gravity_center)
  {
    _scene.gravity_center = find_gravity_center(meshes);
  }
  return _scene.gravity_center;
}

gp_Pnt Viewer::find_pivot(int x, int y)
{
  const std::vector<Mesh> meshes = find_shown_meshes(*_scene.faces, _style);
  if (!is_whole(meshes, *_view->Camera()))
  {
    if (const auto picked = find_pick(x, y))
    {
      return picked->point;
    }
  }
  return find_center(meshes).value_or(_view->Camera()->Center());
}

void Viewer::set_view_angle()
{
  const Handle(Graphic3d_Camera) &camera = _view->Camera();
  constexpr double half_angle = VIEW_ANGLE / 2.0 / RADIAN;
  const double half = std::atan(std::tan(half_angle) * std::min(1.0, camera->Aspect()));
  camera->SetFOVy((half + half) * RADIAN);
}

void Viewer::look(const gp_Pnt &eye, const gp_Pnt &center, const gp_Vec &view_up)
{
  const Handle(Graphic3d_Camera) &camera = _view->Camera();
  camera->SetEyeAndCenter(eye, center);
  camera->SetUp(gp_Dir(view_up));
  camera->OrthogonalizeUp();
}

} // namespace composeui_cad
