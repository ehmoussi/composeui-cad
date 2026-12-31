#include "viewer/native_viewer.h"

#include "model/model_edges.h"
#include "viewer/face_wall.h"
#include "viewer/meshes.h"
#include "viewer/near_items.h"
#include "viewer/style.h"

#include <algorithm>
#include <array>
#include <cstddef>
#include <optional>
#include <set>
#include <vector>

#include <AIS_InteractiveContext.hxx>
#include <AIS_Shape.hxx>
#include <Aspect_NeutralWindow.hxx>
#include <BRep_Tool.hxx>
#include <Graphic3d_Camera.hxx>
#include <OpenGl_Context.hxx>
#include <Standard_Handle.hxx>
#include <StdSelect_BRepOwner.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Vertex.hxx>
#include <V3d_View.hxx>
#include <V3d_Viewer.hxx>
#include <gp_Pnt.hxx>
#include <gp_Vec.hxx>

namespace composeui_cad
{
namespace
{

// The items that the groups draw, also on hidden faces
std::set<int> list_marked(const std::vector<MarkGroup> &groups,
                          const std::vector<int> MarkGroup::*items)
{
  std::set<int> marked;
  for (const MarkGroup &group : groups)
  {
    const std::vector<int> &numbers = group.*items;
    marked.insert(numbers.begin(), numbers.end());
  }
  return marked;
}

// An edge or a vertex shows with one of its faces. No style hides one that is in no face.
bool is_shown(const std::vector<int> &faces, const std::vector<bool> &shown)
{
  return faces.empty() || std::any_of(faces.begin(), faces.end(), [&](int face) {
           return shown.at(static_cast<std::size_t>(face));
         });
}

} // namespace

std::optional<Pick> Viewer::pick(int x, int y)
{
  return run_operation([&] { return find_pick(x, y); });
}

std::optional<Pick> Viewer::pick_edge(const std::array<int, 2> &place, double reach)
{
  return run_operation(
      [&] { return _shape ? find_visible(find_near_edges(place, reach)) : std::nullopt; });
}

std::optional<Pick> Viewer::pick_vertex(const std::array<int, 2> &place, double reach)
{
  return run_operation(
      [&] { return _shape ? find_visible(find_near_vertices(place, reach)) : std::nullopt; });
}

std::optional<Pick> Viewer::find_pick(int x, int y)
{
  if (!_shape)
  {
    return std::nullopt;
  }
  if (!_scene.is_pickable)
  {
    // Only for a user who points at the model: it takes time and memory for a large one.
    _context->SelectionManager()->Load(_shape); // `Display` leaves it to a selection mode.
    _context->Activate(_shape, AIS_Shape::SelectionMode(TopAbs_FACE));
    _scene.is_pickable = true;
  }
  // A zoom moves the camera, but only a paint brings the depths that the selection sees up to
  // date.
  _view->AutoZFit();
  const auto &selector = _context->MainSelector();
  selector->Pick(x, y, _view);
  if (selector->NbPicked() == 0)
  {
    return std::nullopt;
  }
  const Handle(StdSelect_BRepOwner) owner =
      Handle(StdSelect_BRepOwner)::DownCast(selector->Picked(1));
  const int face = owner.IsNull() ? 0 : _scene.faces->FindIndex(owner->Shape());
  if (face == 0)
  {
    return std::nullopt;
  }
  return Pick{face - 1, selector->PickedPoint(1)};
}

Screen Viewer::make_screen(const std::array<int, 2> &place) const
{
  int width = 0;
  int height = 0;
  _window->Size(width, height);
  return {_view->Camera(), {{width, height}, place}};
}

std::vector<NearItem> Viewer::find_near_edges(const std::array<int, 2> &place, double reach) const
{
  const Boundaries &boundaries = _scene.boundaries->get();
  const Screen screen = make_screen(place);
  const std::vector<bool> shown = list_shown_faces(*_scene.faces, _style);
  const std::set<int> marked = list_marked(_style.marks, &MarkGroup::edges);
  std::vector<NearItem> items;
  for (int number = 0; number < boundaries.edges().size(); ++number)
  {
    const TopoDS_Edge &edge = TopoDS::Edge(boundaries.edges().get(number));
    if (marked.count(number) > 0 ||
        (!is_smooth(edge) && is_shown(boundaries.faces_of_edge(number), shown)))
    {
      screen.add_line(items, number, list_points(edge), reach);
    }
  }
  return items;
}

std::vector<NearItem> Viewer::find_near_vertices(const std::array<int, 2> &place,
                                                 double reach) const
{
  const Boundaries &boundaries = _scene.boundaries->get();
  const Screen screen = make_screen(place);
  const std::vector<bool> shown = list_shown_faces(*_scene.faces, _style);
  const std::set<int> marked = list_marked(_style.marks, &MarkGroup::vertices);
  std::vector<NearItem> items;
  for (int number = 0; number < boundaries.vertices().size(); ++number)
  {
    const TopoDS_Vertex &vertex = TopoDS::Vertex(boundaries.vertices().get(number));
    const auto item = screen.find_vertex(BRep_Tool::Pnt(vertex), number);
    if (item && item->gap <= reach &&
        (marked.count(number) > 0 || is_shown(boundaries.faces_of_vertex(number), shown)))
    {
      items.push_back(*item);
    }
  }
  return items;
}

std::optional<Pick> Viewer::find_visible(std::vector<NearItem> items)
{
  std::sort(items.begin(), items.end(), is_nearer);
  const gp_Pnt eye = _view->Camera()->Eye();
  const auto item = std::find_if(items.begin(), items.end(), [&](const NearItem &candidate) {
    return !is_hidden({eye, candidate.point});
  });
  if (item == items.end())
  {
    return std::nullopt;
  }
  return Pick{item->number, item->point};
}

bool Viewer::is_hidden(const Sight &sight)
{
  if (!_scene.walls)
  {
    _scene.walls.emplace();
    for (const Mesh &mesh : find_shown_meshes(*_scene.faces, _style))
    {
      _scene.walls->emplace_back(mesh.triangles, mesh.location);
    }
  }
  return std::any_of(_scene.walls->begin(), _scene.walls->end(),
                     [&](const FaceWall &wall) { return wall.hides(sight); });
}

} // namespace composeui_cad
