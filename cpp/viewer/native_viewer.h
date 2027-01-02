#pragma once

// Before the headers that include OCCT: gl_context.h explains why, where it includes windows.h.
#include "viewer/gl_context.h"

#include "model/model.h"
#include "model/model_edges.h"
#include "model/number.h"
#include "viewer/face_wall.h"
#include "viewer/gl_operation.h"
#include "viewer/marked_shape.h"
#include "viewer/meshes.h"
#include "viewer/near_items.h"
#include "viewer/style.h"

#include <array>
#include <exception>
#include <memory>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>

#include <AIS_InteractiveContext.hxx>
#include <Aspect_NeutralWindow.hxx>
#include <Bnd_Box.hxx>
#include <OpenGl_Context.hxx>
#include <V3d_View.hxx>
#include <V3d_Viewer.hxx>
#include <gp_Dir.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>
#include <gp_XYZ.hxx>

#include <nanobind/nanobind.h>

namespace composeui_cad
{

// What a camera looks at, and from where, in the space of the model
struct Camera
{
  gp_Pnt position;
  gp_Pnt focal_point;
  // The direction that is up on the screen
  gp_Vec view_up;
};

class ViewerInvalidError : public std::runtime_error
{
public:
  using std::runtime_error::runtime_error;
};

struct ViewerResources
{
  Handle(BorrowedContextDriver) _driver;
  Handle(V3d_Viewer) _viewer;
  Handle(V3d_View) _view;
  Handle(Aspect_NeutralWindow) _window;
  Handle(AIS_InteractiveContext) _context;
  Handle(MarkedShape) _shape;
};

// The last rotation that started with the whole model in the view: its center of gravity, and how
// far this center was. Other faces shown have another center.
struct WholeView
{
  gp_Pnt center;
  double depth;
};

// What the viewer knows of the model that it displays, beside its shape
struct Scene
{
  std::shared_ptr<const FaceShapes> faces = std::make_shared<const FaceShapes>();
  // While there is a shape
  std::shared_ptr<LazyBoundaries> boundaries;
  std::vector<FaceGroup> file_colors;
  bool has_loose_parts = false;
  // Once the user points at a face
  bool is_pickable = false;
  // The faces shown, once the user points at an edge or a vertex
  std::optional<std::vector<FaceWall>> walls;
  // Those of them that are not transparent, once a label needs them
  std::optional<std::vector<FaceWall>> opaque_walls;
  // Around the faces shown, once the label of a distance needs it
  std::optional<Bnd_Box> box;
  // Of the faces shown, once a fit or a rotation needs it
  std::optional<gp_Pnt> gravity_center;
  // Since the last fit. A viewer that replaces this one starts without it.
  std::optional<WholeView> whole_view;
};

// An item of the model under the pointer, and its point there
template <typename ItemNumber> struct Pick
{
  ItemNumber number;
  gp_Pnt point;
};

class Viewer : private ViewerResources
{
public:
  explicit Viewer(int width, int height);

  ~Viewer();

  Viewer(const Viewer &) = delete;
  Viewer &operator=(const Viewer &) = delete;
  Viewer(Viewer &&) = delete;
  Viewer &operator=(Viewer &&) = delete;

  [[nodiscard]] bool is_valid() const
  {
    return _valid;
  }

  [[nodiscard]] bool owner_context_is_current() const
  {
    return _owner.exists() && has_owner_context();
  }

  void invalidate()
  {
    _valid = false;
  }

  void close();

  void close_on_context_destruction();

  // The numbers of the faces in the groups of the style are those of one model. A new model can
  // come with its own groups: the previous ones would color other faces.
  void display(const CadModel &model, std::optional<std::vector<FaceGroup>> groups,
               std::optional<std::vector<MarkGroup>> marks);

  void clear();

  void set_background(const Color &color);

  void set_style(Style style);

  // Rotate around the center of gravity if the view shows the whole model, or if it shows this
  // center and the camera did not come nearer since the last rotation of the whole model. Else,
  // rotate around the point of the model under the pixel: neither leaves the screen. Beside the
  // model, there is no such point: rotate around the center of gravity, even outside the view.
  // The model turns around the vertical, which stays up on the screen. A camera that leans
  // straightens up first.
  void start_rotation(int x, int y, const gp_Vec &vertical);

  // Nothing before the start
  void rotate(int x, int y);

  void zoom(double factor);

  void pan(int dx, int dy);

  void fit_all();

  // Show the whole model from a side: `direction` goes from the model to the camera.
  void fit(const gp_Vec &direction, const gp_Vec &view_up);

  void set_camera(const Camera &camera);

  Camera camera();

  // The face under a pixel
  std::optional<Pick<FaceNumber>> pick(int x, int y);

  // The nearest edge within `reach` pixels of a pixel that no face hides
  std::optional<Pick<EdgeNumber>> pick_edge(const std::array<int, 2> &place, double reach);

  // The same for a vertex
  std::optional<Pick<VertexNumber>> pick_vertex(const std::array<int, 2> &place, double reach);

  // The first of these points that no face hides from the camera, except a transparent one. Nothing
  // if all are hidden
  std::optional<std::size_t> find_visible_point(const std::vector<gp_Pnt> &points);

  // The box around the faces shown. It is void without a face.
  Bnd_Box find_box();

  void redraw();

  void resize(int width, int height);

private:
  void create(int width, int height);

  // Release what a failed creation left. It needs the owning context.
  void release();

  void create_driver();

  void create_view(int width, int height);

  // The light turns with the camera, from above its left: each side of a box has its shade.
  void add_lights();

  // Display a shape beside the current one, or leave the display as it was.
  void add_shape(const Handle(MarkedShape) & shape);

  // Remove the current shape, and keep this one, which is already displayed.
  void replace_shape(Handle(MarkedShape) shape, Scene scene, Style style);

  // The context of the caller can be another one: run_viewer_operation gives it back.
  const Handle(OpenGl_Context) & make_context_current();

  struct Rotation
  {
    // The pixel where it starts
    int x;
    int y;
    // The size of the view then: another one must not change the turn already made.
    int width;
    int height;
    gp_Pnt pivot;
    // The direction of the model that points up
    gp_Dir vertical;
    // Where it starts, without a lean
    Camera camera;
  };

  [[nodiscard]] Camera get_camera() const;

  // Show the whole model around the center of gravity of the faces shown. The model then turns in
  // place, but can leave more space on one side.
  void fit_shown();

  std::optional<gp_Pnt> find_center(const std::vector<Mesh> &meshes);

  gp_Pnt find_pivot(int x, int y);
  bool turns_around(const gp_Pnt &center, const std::vector<Mesh> &meshes);

  std::optional<Pick<FaceNumber>> find_pick(int x, int y);

  [[nodiscard]] Screen make_screen(const std::array<int, 2> &place) const;

  // An edge that the view does not draw counts only in a mark.
  [[nodiscard]] std::vector<NearItem<EdgeNumber>> find_near_edges(const std::array<int, 2> &place,
                                                                  double reach) const;

  [[nodiscard]] std::vector<NearItem<VertexNumber>> find_near_vertices(
      const std::array<int, 2> &place, double reach) const;

  // The nearest item that no face hides. OCCT can choose an edge behind a thin wall: it compares
  // depths to within a few pixels.
  template <typename ItemNumber>
  std::optional<Pick<ItemNumber>> find_visible(std::vector<NearItem<ItemNumber>> items);

  bool is_hidden(const Sight &sight);

  [[nodiscard]] std::vector<FaceWall> make_walls(const Style &style) const;

  // OCCT applies its angle to the width of a view that is higher than wide. Keep the same angle
  // from top to bottom at each size, as the meshes of ComposeUI do: a camera then shows the same
  // height.
  void set_view_angle();

  void look(const gp_Pnt &eye, const gp_Pnt &center, const gp_Vec &view_up);

  void ensure_valid() const;

  template <typename Operation>
  auto run_operation(Operation &&operation, bool invalidate_on_failure = true)
      -> decltype(operation())
  {
    ensure_valid();
    try
    {
      return run_viewer_operation(std::forward<Operation>(operation));
    }
    catch (const ContextRestoreError &)
    {
      _valid = false;
      throw;
    }
    catch (const nanobind::builtin_exception &)
    {
      throw;
    }
    catch (...)
    {
      if (!invalidate_on_failure)
      {
        throw;
      }
      _valid = false;
      throw ViewerInvalidError("Viewer operation failed: " +
                               exception_message(std::current_exception()));
    }
  }

  [[nodiscard]] bool has_owner_context() const
  {
    return _owner.is_current();
  }

  void quarantine_if_unsafe();

  bool _valid = true;
  GlContext _owner;
  Style _style;
  Scene _scene;
  std::optional<Rotation> _rotation;
};

inline bool context_is_current()
{
  return GlContext::get_current().exists();
}

} // namespace composeui_cad
