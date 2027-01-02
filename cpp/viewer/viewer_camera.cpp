#include "viewer/native_viewer.h"

#include "viewer/marked_shape.h"
#include "viewer/meshes.h"

#include <algorithm>
#include <cmath>
#include <optional>
#include <vector>

#include <AIS_InteractiveContext.hxx>
#include <Aspect_NeutralWindow.hxx>
#include <Graphic3d_Camera.hxx>
#include <OpenGl_Context.hxx>
#include <Standard_Handle.hxx>
#include <V3d_View.hxx>
#include <V3d_Viewer.hxx>
#include <gp.hxx>
#include <gp_Ax1.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>
#include <gp_Vec.hxx>
#include <gp_XY.hxx>
#include <gp_XYZ.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad
{
namespace
{

// The sine of the angle below which two directions are parallel.
constexpr double PARALLEL = 1e-6;
// The angle that the camera sees from top to bottom, in degrees, as in the meshes of ComposeUI
constexpr double VIEW_ANGLE = 30.0;
constexpr double RADIAN = 57.29577951308232; // in degrees
constexpr double HALF_TURN = 180.0 / RADIAN;
// How much nearer a camera can be that did not zoom: each turn rounds its place.
constexpr double SAME_DEPTH = 1e-3;

void check_directions(const gp_Vec &sight, const gp_Vec &view_up)
{
  const double lengths = sight.Magnitude() * view_up.Magnitude();
  // Also false for a number that is not finite.
  if (!(sight.Crossed(view_up).Magnitude() > PARALLEL * lengths))
  {
    throw nanobind::value_error("The camera needs a direction, and another one across it for up");
  }
}

// Turn the camera around its sight until the vertical is up on the screen. The pivot does not move
// there. A camera that looks along the vertical has no lean.
Camera straighten(const Camera &camera, const gp_Pnt &pivot, const gp_Dir &vertical)
{
  const gp_Dir sight(gp_Vec(camera.position, camera.focal_point));
  const gp_Vec right = gp_Vec(sight).Crossed(vertical);
  if (right.Magnitude() < PARALLEL)
  {
    return camera;
  }
  gp_Trsf roll;
  roll.SetRotation(gp_Ax1(pivot, sight), camera.view_up.AngleWithRef(right.Crossed(sight), sight));
  return {
      camera.position.Transformed(roll),
      camera.focal_point.Transformed(roll),
      camera.view_up.Transformed(roll),
  };
}

// Stop the camera above or below the model: further, the model would be upside down. The angle
// turns the camera around its right side, and a positive one goes down.
double limit_tilt(double angle, const Camera &camera, const gp_Dir &vertical)
{
  const gp_Dir sight(gp_Vec(camera.position, camera.focal_point));
  const double height = std::asin(std::clamp(-sight.Dot(vertical), -1.0, 1.0));
  constexpr double quarter_turn = HALF_TURN / 2.0;
  return std::clamp(angle, height - quarter_turn, height + quarter_turn);
}

} // namespace

void Viewer::start_rotation(int x, int y, const gp_Vec &vertical)
{
  run_operation([&] {
    const gp_Pnt pivot = find_pivot(x, y);
    int width = 0;
    int height = 0;
    _window->Size(width, height);
    const gp_Dir upward(vertical);
    _rotation =
        Rotation{x, y, width, height, pivot, upward, straighten(get_camera(), pivot, upward)};
  });
}

void Viewer::rotate(int x, int y)
{
  run_operation([&] {
    if (!_rotation)
    {
      return;
    }
    const auto &[start_x, start_y, width, height, pivot, vertical, camera] = *_rotation;
    const gp_XY drag(static_cast<double>(start_x - x) / width,
                     static_cast<double>(start_y - y) / height);
    const gp_Dir right(gp_Vec(camera.position, camera.focal_point).Crossed(camera.view_up));
    gp_Trsf tilt;
    tilt.SetRotation(gp_Ax1(pivot, right), limit_tilt(HALF_TURN * drag.Y(), camera, vertical));
    // Around the vertical of the model, not the one of the screen: else the model leans more at
    // each turn.
    gp_Trsf turn;
    turn.SetRotation(gp_Ax1(pivot, vertical), HALF_TURN * drag.X());
    turn.Multiply(tilt);
    look(camera.position.Transformed(turn), camera.focal_point.Transformed(turn),
         camera.view_up.Transformed(turn));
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

void Viewer::fit(const gp_Vec &direction, const gp_Vec &view_up)
{
  run_operation([&] {
    check_directions(direction, view_up);
    const Handle(Graphic3d_Camera) &camera = _view->Camera();
    const gp_Pnt center = camera->Center();
    look(center.Translated(direction.Normalized() * camera->Distance()), center, view_up);
    fit_shown();
  });
}

void Viewer::set_camera(const Camera &camera)
{
  run_operation([&] {
    check_directions(gp_Vec(camera.focal_point, camera.position), camera.view_up);
    look(camera.position, camera.focal_point, camera.view_up);
    _view->AutoZFit();
  });
}

Camera Viewer::camera()
{
  return run_operation([&] { return get_camera(); });
}

Camera Viewer::get_camera() const
{
  const Handle(Graphic3d_Camera) &camera = _view->Camera();
  return {camera->Eye(), camera->Center(), camera->Up()};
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
  _scene.whole_view.reset(); // A zoom now counts from this view.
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

// Whether the model turns around its center, which the view shows. A turn can move a corner of the
// model out of the view: the center stays the same until the camera comes nearer.
bool Viewer::turns_around(const gp_Pnt &center, const std::vector<Mesh> &meshes)
{
  const Graphic3d_Camera &camera = *_view->Camera();
  const double depth = gp_Vec(camera.Eye(), center).Dot(camera.Direction());
  if (is_whole(meshes, camera))
  {
    _scene.whole_view = WholeView{center, depth};
    return true;
  }
  const std::optional<WholeView> &last = _scene.whole_view;
  return last && last->center.IsEqual(center, gp::Resolution()) &&
         depth >= last->depth * (1.0 - SAME_DEPTH) && is_in_view(center, camera);
}

gp_Pnt Viewer::find_pivot(int x, int y)
{
  const std::vector<Mesh> meshes = find_shown_meshes(*_scene.faces, _style);
  const std::optional<gp_Pnt> center = find_center(meshes);
  if (!center)
  {
    return _view->Camera()->Center();
  }
  if (turns_around(*center, meshes))
  {
    return *center;
  }
  const auto picked = find_pick(x, y);
  return picked ? picked->point : *center;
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
