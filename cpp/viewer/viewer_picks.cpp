#include "viewer/native_viewer.h"

#include "model/edge_lines.h"
#include "model/model_edges.h"
#include "model/number.h"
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
#include <Bnd_Box.hxx>
#include <Graphic3d_Camera.hxx>
#include <OpenGl_Context.hxx>
#include <Poly_Triangulation.hxx>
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
template <typename ItemNumber>
std::set<ItemNumber> list_marked(const std::vector<MarkGroup> &groups,
                                 const std::vector<ItemNumber> MarkGroup::*items)
{
  std::set<ItemNumber> marked;
  for (const MarkGroup &group : groups)
  {
    const std::vector<ItemNumber> &numbers = group.*items;
    marked.insert(numbers.begin(), numbers.end());
  }
  return marked;
}

// An edge or a vertex shows with one of its faces. No style hides one that is in no face.
bool is_shown(const std::vector<FaceNumber> &faces, const std::vector<bool> &shown)
{
  return faces.empty() || std::any_of(faces.begin(), faces.end(),
                                      [&](FaceNumber face) { return shown.at(face.index()); });
}

// A transparent face hides nothing that is behind it.
Style hide_transparent(Style style)
{
  if (style.other_opacity < 1.0)
  {
    style.other_opacity = 0.0;
  }
  return style;
}

const FaceWall *find_wall(const std::vector<FaceWall> &walls, const Sight &sight)
{
  const auto found = std::find_if(walls.begin(), walls.end(),
                                  [&](const FaceWall &wall) { return wall.hides(sight); });
  return found == walls.end() ? nullptr : &*found;
}

} // namespace

template <typename ItemNumber>
std::optional<Pick<ItemNumber>> Viewer::find_visible(std::vector<NearItem<ItemNumber>> items)
{
  std::sort(items.begin(), items.end(), is_nearer<ItemNumber>);
  const gp_Pnt eye = _view->Camera()->Eye();
  const auto item =
      std::find_if(items.begin(), items.end(), [&](const NearItem<ItemNumber> &candidate) {
        return !is_hidden({eye, candidate.place.point});
      });
  if (item == items.end())
  {
    return std::nullopt;
  }
  return Pick<ItemNumber>{item->number, item->place.point};
}

std::optional<Pick<FaceNumber>> Viewer::pick(int x, int y)
{
  return run_operation([&] { return find_pick(x, y); });
}

std::optional<Pick<EdgeNumber>> Viewer::pick_edge(const std::array<int, 2> &place, double reach)
{
  return run_operation(
      [&] { return _shape ? find_visible(find_near_edges(place, reach)) : std::nullopt; });
}

std::optional<Pick<VertexNumber>> Viewer::pick_vertex(const std::array<int, 2> &place, double reach)
{
  return run_operation(
      [&] { return _shape ? find_visible(find_near_vertices(place, reach)) : std::nullopt; });
}

std::optional<Pick<FaceNumber>> Viewer::find_pick(int x, int y)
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
  const std::optional<FaceNumber> face =
      owner.IsNull() ? std::nullopt : _scene.faces->find(owner->Shape());
  return face ? std::optional(Pick<FaceNumber>{*face, selector->PickedPoint(1)}) : std::nullopt;
}

Screen Viewer::make_screen(const std::array<int, 2> &place) const
{
  int width = 0;
  int height = 0;
  _window->Size(width, height);
  return {_view->Camera(), {{width, height}, place}};
}

std::vector<NearItem<EdgeNumber>> Viewer::find_near_edges(const std::array<int, 2> &place,
                                                          double reach) const
{
  const Boundaries &boundaries = _scene.boundaries->get();
  const Screen screen = make_screen(place);
  const std::vector<bool> shown = list_shown_faces(*_scene.faces, _style);
  const auto marked = list_marked(_style.marks, &MarkGroup::edges);
  std::vector<NearItem<EdgeNumber>> items;
  for (EdgeNumber number; boundaries.edges().has(number); ++number)
  {
    const TopoDS_Edge &edge = TopoDS::Edge(boundaries.edges().get(number));
    if (marked.count(number) > 0 ||
        (!is_smooth(edge) && is_shown(boundaries.faces_of_edge(number), shown)))
    {
      for (const NearPoint &point : screen.find_line_points(list_points(edge), reach))
      {
        items.push_back({number, point});
      }
    }
  }
  return items;
}

std::vector<NearItem<VertexNumber>> Viewer::find_near_vertices(const std::array<int, 2> &place,
                                                               double reach) const
{
  const Boundaries &boundaries = _scene.boundaries->get();
  const Screen screen = make_screen(place);
  const std::vector<bool> shown = list_shown_faces(*_scene.faces, _style);
  const auto marked = list_marked(_style.marks, &MarkGroup::vertices);
  std::vector<NearItem<VertexNumber>> items;
  for (VertexNumber number; boundaries.vertices().has(number); ++number)
  {
    const TopoDS_Vertex &vertex = TopoDS::Vertex(boundaries.vertices().get(number));
    const auto point = screen.find_point(BRep_Tool::Pnt(vertex));
    if (point && point->gap <= reach &&
        (marked.count(number) > 0 || is_shown(boundaries.faces_of_vertex(number), shown)))
    {
      items.push_back({number, *point});
    }
  }
  return items;
}

bool Viewer::is_hidden(const Sight &sight)
{
  if (!_scene.walls)
  {
    _scene.walls = make_walls(_style);
  }
  return find_wall(*_scene.walls, sight) != nullptr;
}

std::vector<FaceWall> Viewer::make_walls(const Style &style) const
{
  std::vector<FaceWall> walls;
  for (const Mesh &mesh : find_shown_meshes(*_scene.faces, style))
  {
    walls.emplace_back(mesh.triangles, mesh.location);
  }
  return walls;
}

std::optional<std::size_t> Viewer::find_visible_point(const std::vector<gp_Pnt> &points)
{
  return run_operation([&]() -> std::optional<std::size_t> {
    if (!_scene.opaque_walls)
    {
      _scene.opaque_walls = make_walls(hide_transparent(_style));
    }
    const gp_Pnt eye = _view->Camera()->Eye();
    // The face that hides a point often hides the next one too.
    const FaceWall *last = nullptr;
    const auto visible = std::find_if(points.begin(), points.end(), [&](const gp_Pnt &point) {
      const Sight sight{eye, point};
      if (last == nullptr || !last->hides(sight))
      {
        last = find_wall(*_scene.opaque_walls, sight);
      }
      return last == nullptr;
    });
    return visible == points.end()
               ? std::nullopt
               : std::optional(static_cast<std::size_t>(visible - points.begin()));
  });
}

Bnd_Box Viewer::find_box()
{
  return run_operation([&] {
    if (!_scene.box)
    {
      _scene.box.emplace();
      for (const Mesh &mesh : find_shown_meshes(*_scene.faces, _style))
      {
        if (mesh.triangles)
        {
          mesh.triangles->MinMax(*_scene.box, mesh.location.Transformation());
        }
      }
    }
    return *_scene.box;
  });
}

} // namespace composeui_cad
