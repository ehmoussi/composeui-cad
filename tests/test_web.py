"""Check the view for ComposeUI in a real browser, which draws without a graphics card."""

from __future__ import annotations

import gc
import io
import itertools
import struct
import weakref
from http import HTTPStatus
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlencode

import composeui as cui
import pytest
from PIL import Image, ImageChops

import composeui_cad as cad
from composeui_cad import _core
from tests.approx import approx
from tests.web import WebMainView, look_from, open_page

if TYPE_CHECKING:
    from collections.abc import Callable

    from playwright.sync_api import Browser, Route

    from composeui_cad.app import GeometryPick
    from tests.web import Color, WebPage

STEP_FILES = Path(__file__).parent / "data" / "step"
NO_WEBGL = """
const getContext = HTMLCanvasElement.prototype.getContext;
HTMLCanvasElement.prototype.getContext = function (kind, ...others) {
  return kind.startsWith("webgl") ? null : getContext.call(this, kind, ...others);
};
"""
NO_LABELS_SCRIPT = """
Object.defineProperty(window, "ComposeUICad", { get: () => undefined, set: () => {} });
"""
WATCH_LISTS = """() => {
  window.lists = [];
  window.answers = [];
  const { scenes } = window.ComposeUI;
  const unpackRows = scenes.unpackRows;
  scenes.unpackRows = (...values) => {
    const list = unpackRows(...values);
    window.lists.push(new WeakRef(list));
    window.answers.push(new WeakRef(values[1]));
    return list;
  };
}"""


@pytest.fixture(scope="module")
def blocks() -> cad.CadModel:
    """Give several blocks. The first one is a cube of 10 mm, with a corner at the origin."""
    return cad.read_step(STEP_FILES / "blocks.step")


@pytest.fixture(scope="module")
def cube(blocks: cad.CadModel) -> cad.CadModel:
    """Give the cube alone."""
    return cad.remove_parts(blocks, blocks.parts[1:])


def _is_blue(color: Color) -> bool:
    return color[2] > color[0] + 30


def _is_orange(color: Color) -> bool:
    return color[0] > color[2] + 60


def _look_at_cube(model: cad.CadModel, **attributes: object) -> Callable[[WebMainView], None]:
    """Show the cube of 10 mm at the origin, from the front, in the middle of the page."""

    def prepare(main_view: WebMainView) -> None:
        view = main_view.geometry
        view.cad_model = model
        view.file_colors = False
        view.camera = look_from((0, -1, 0), (5, 5, 5), 60)
        for name, value in attributes.items():
            setattr(view, name, value)

    return prepare


def _find_face(model: cad.CadModel, axis: int, place: float) -> cad.Face:
    """Find the face of the first cube in the plane at a place along an axis."""
    (face,) = [
        face
        for face in model.parts[0].faces
        if all(vertex.get_point()[axis] == approx(place) for vertex in face.list_vertices())
    ]
    return face


def _is_red(color: Color) -> bool:
    return color[0] > color[1] + color[2]


def test_model_shows_and_a_click_gives_its_face(browser: Browser, cube: cad.CadModel) -> None:
    groups = {"First": cube.parts[0].faces}
    with open_page(browser, _look_at_cube(cube, groups=groups)) as web:
        assert _is_blue(web.read_color())
        pick = web.click_model(*web.project((7, 0, 4)))
    assert pick.item == _find_face(cube, 1, 0)
    assert pick.point == approx((7, 0, 4), abs=0.1)
    assert (pick.part, pick.group, pick.groups) == (cube.parts[0], None, ("First",))


def test_click_beside_the_model_gives_nothing(browser: Browser, cube: cad.CadModel) -> None:
    picks: list[GeometryPick] = []
    with open_page(browser, _look_at_cube(cube)) as web:
        web.view.clicked.connect(picks.append)
        web.page.mouse.click(*web.place(*web.project((5, 0, 20))))
        # The second click proves that the page sent the first one before, if it did.
        web.page.mouse.click(*web.place(*web.project((5, 0, 5))))
        web.wait_until(lambda: bool(picks))
    assert [pick.point for pick in picks] == [approx((5, 0, 5), abs=0.1)]


def _list_ends(item: cad.Face | cad.Edge | cad.Vertex) -> set[tuple[float, ...]]:
    vertices = [item] if isinstance(item, cad.Vertex) else item.list_vertices()
    return {tuple(round(number, 6) for number in vertex.get_point()) for vertex in vertices}


@pytest.mark.parametrize(
    ("place", "pickable", "ends"),
    [
        ((0, 0, 0), ("faces", "edges", "vertices"), {(0, 0, 0)}),
        ((10, 0, 10), ("faces", "edges", "vertices"), {(10, 0, 10)}),
        ((0, 0, 5), ("faces", "edges", "vertices"), {(0, 0, 0), (0, 0, 10)}),
        ((5, 0, 10), ("faces", "edges"), {(0, 0, 10), (10, 0, 10)}),
        ((0.1, 0, 5), ("faces",), {(0, 0, 0), (10, 0, 0), (0, 0, 10), (10, 0, 10)}),
        # The front face hides the edge at the back right, which is here.
        ((10, 10, 5), ("faces", "edges"), {(0, 0, 0), (10, 0, 0), (0, 0, 10), (10, 0, 10)}),
    ],
)
def test_click_finds_the_vertex_then_the_edge_then_the_face(
    browser: Browser,
    cube: cad.CadModel,
    place: tuple[float, float, float],
    pickable: tuple[str, ...],
    ends: set[tuple[float, ...]],
) -> None:
    with open_page(browser, _look_at_cube(cube, pickable=pickable)) as web:
        pick = web.click_model(*web.project(place))
    assert _list_ends(pick.item) == ends


def test_text_shows_where_the_mouse_rests(browser: Browser, cube: cad.CadModel) -> None:
    with open_page(browser, _look_at_cube(cube)) as web:
        web.page.mouse.move(*web.place())
        text = web.page.locator("[role=status]").get_by_text("Point:")
        text.wait_for()
        part, face, point = text.inner_text().splitlines()
        assert part == f"Part: {cube.parts[0].name}"
        assert face == f"Face: {_find_face(cube, 1, 0).index}"
        x, y, z = (float(number) for number in point[len("Point: ") :].split(", "))
        assert (x, y, z) == approx((5, 0, 5), abs=0.1)
        web.change(hover_texts={"face": "No. {number}"})
        web.page.mouse.move(*web.place(5, 5))
        number = _find_face(cube, 1, 0).index
        web.page.get_by_text(f"No. {number}", exact=True).wait_for()


def test_page_follows_the_groups_and_the_camera(browser: Browser, cube: cad.CadModel) -> None:
    front, top = _find_face(cube, 1, 0), _find_face(cube, 2, 10)
    # From the front and above: the front face is in the lower half, and the top one in the upper.
    camera = look_from((0, -0.7, 0.7), (5, 5, 5), 60)
    low, high = (0, 40), (0, -40)
    with open_page(browser, _look_at_cube(cube, camera=camera)) as web:
        background = web.read_color(-250, 0)
        web.change(
            groups={"Front": [front], "Top": [top]},
            shown_groups=["Front", "Top"],
            other_faces=cui.OtherCells.HIDDEN,
        )
        web.wait_until(lambda: _is_orange(web.read_color(*high)))
        assert _is_blue(web.read_color(*low))
        # The same names with other faces
        web.change(groups={"Front": [top], "Top": [front]})
        web.wait_until(lambda: _is_orange(web.read_color(*low)))
        assert _is_blue(web.read_color(*high))
        web.change(shown_groups=["Front"])
        web.wait_until(lambda: web.read_color(*low) == background)
        assert _is_blue(web.read_color(*high))
        web.change(other_faces=cui.OtherCells.SHOWN)
        web.wait_until(lambda: web.read_color(*low) != background)
        assert not _is_blue(web.read_color(*low))
        web.change(camera=cui.CameraPreset.TOP)
        web.wait_until(lambda: _is_blue(web.read_color(*low)))


def test_edges_follow_the_view(browser: Browser, cube: cad.CadModel) -> None:
    with open_page(browser, _look_at_cube(cube, edge_color="#ff0000")) as web:
        thin = web.count_pixels(_is_red)
        assert thin > 0
        web.change(edge_width=4)
        web.wait_until(lambda: web.count_pixels(_is_red) > 2 * thin)
        web.change(edges=False)
        web.wait_until(lambda: web.count_pixels(_is_red) == 0)


def test_groups_of_edges_and_vertices_leave_the_faces_alone(
    browser: Browser, cube: cad.CadModel
) -> None:
    front = _find_face(cube, 1, 0)
    groups = {"Edges": front.list_edges(), "Corners": front.list_vertices()}
    with open_page(browser, _look_at_cube(cube, groups=groups, edge_width=3)) as web:
        edge, corner = web.project((0, 0, 5)), web.project((0, 0, 10))
        web.change(shown_groups=["Edges"])
        web.wait_until(lambda: _is_blue(web.read_color(*edge)))
        web.change(shown_groups=["Edges", "Corners"])
        web.wait_until(lambda: _is_orange(web.read_color(*corner)))
        assert _is_blue(web.read_color(*edge))
        web.change(shown_groups=["Corners", "Edges"])
        web.wait_until(lambda: _is_orange(web.read_color(*edge)))
        assert _is_blue(web.read_color(*corner))
        assert _is_blue(web.read_color())


def test_file_colors_show_unless_the_view_has_its_own(browser: Browser) -> None:
    def prepare(main_view: WebMainView) -> None:
        main_view.geometry.cad_model = cad.read_step(STEP_FILES / "assembly.step")
        main_view.geometry.camera = cui.CameraPreset.TOP

    with open_page(browser, prepare) as web:
        pick = web.click_model()
        assert pick.part is not None
        assert pick.part.name == "bolt"
        web.page.mouse.move(0, 0)
        red, _green, blue = web.read_color()
        assert red > blue
        web.change(file_colors=False)
        web.wait_until(lambda: _is_blue(web.read_color()))


@pytest.mark.parametrize(
    ("camera", "up", "side"),
    [
        (cui.CameraPreset.TOP, "z", (2, 10)),
        (cui.CameraPreset.TOP, "y", (1, 10)),
        (cui.CameraPreset.FRONT, "z", (1, 0)),
        (cui.CameraSide(direction=(1, 0, 0)), "y", (0, 10)),
    ],
)
def test_view_fits_the_model_from_its_side(
    browser: Browser, cube: cad.CadModel, camera: object, up: str, side: tuple[int, float]
) -> None:
    with open_page(browser, _look_at_cube(cube)) as web:
        web.change(camera=camera, up=up)
        web.wait_until(lambda: _fits(web))
        assert web.click_model().item == _find_face(cube, *side)


def _fits(web: WebPage) -> bool:
    """Tell whether a cube in front of the camera takes most of the height, and not all of it."""
    height = web.read_box()["height"]
    return _is_blue(web.read_color(0, 0.35 * height)) and not _is_blue(
        web.read_color(0, 0.49 * height)
    )


def test_fit_follows_the_faces_and_the_size(browser: Browser, blocks: cad.CadModel) -> None:
    groups = {"Cube": blocks.parts[0].faces}
    front = cui.CameraPreset.FRONT
    with open_page(browser, _look_at_cube(blocks, groups=groups, camera=front)) as web:
        assert not _fits(web)
        web.change(shown_groups=["Cube"], other_faces=cui.OtherCells.HIDDEN)
        web.wait_until(lambda: _fits(web))
        web.change(height=250)
        web.wait_until(lambda: web.read_box()["height"] == approx(250))
        web.wait_until(lambda: _fits(web))
        # The same model again, in a view that changed its size without it
        web.change(cad_model=None)
        web.wait_until(lambda: web.count_pixels(_is_blue) == 0)
        web.change(height=350)
        web.wait_until(lambda: web.read_box()["height"] == approx(350))
        web.change(cad_model=blocks)
        web.wait_until(lambda: _fits(web))


def test_model_that_comes_during_a_drag_is_in_sight(browser: Browser, cube: cad.CadModel) -> None:
    waiting: list[Route] = []

    def hold(route: Route) -> None:
        waiting.append(route)

    with open_page(browser, _look_at_cube(cube, cad_model=None, camera=None)) as web:
        web.page.route("**/data/model?version=*", hold)
        web.change(cad_model=cube)
        web.wait_until(lambda: bool(waiting))
        web.page.mouse.move(*web.place(-200, 0))
        web.page.mouse.down()
        web.page.mouse.move(*web.place(-190, 0), steps=2)
        waiting[0].continue_()
        web.wait_for_model()
        web.page.mouse.up()
        web.wait_until(lambda: web.view.camera is not None)
        assert web.project((5, 5, 5)) == approx((0, 0), abs=1)
        # From inside the cube, it would fill the view.
        area = web.read_box()["width"] * web.read_box()["height"]
        assert 0.05 * area < web.count_pixels(_is_blue) < 0.5 * area


def test_click_on_an_axis_looks_from_it(browser: Browser, cube: cad.CadModel) -> None:
    with open_page(browser, _look_at_cube(cube, camera=None, up="y")) as web:
        web.change(orientation_axes=True)
        # The green dot of y, the axis that points up, is the highest one.
        box = web.read_box()
        left = round(box["width"]) - 120

        def find_dot() -> list[tuple[int, int]]:
            image = web.read_image()
            return [
                (x, y)
                for y in range(120)
                for x in range(left, image.width)
                if image.getpixel((x, y)) == (0x4A, 0xDE, 0x80)
            ]

        web.wait_until(lambda: bool(find_dot()))
        x, y = find_dot()[0]
        web.page.mouse.click(box["x"] + x, box["y"] + y + 5)
        web.wait_until(lambda: isinstance(web.view.camera, cui.MeshCamera))
        assert web.click_model().item == _find_face(cube, 1, 10)


def _drag(web: WebPage, start: tuple[float, float], end: tuple[float, float]) -> None:
    moves: list[object] = []
    web.view.camera_changed.connect(lambda: moves.append(None))
    web.page.mouse.move(*web.place(*start))
    web.page.mouse.down()
    web.page.mouse.move(*web.place(*end), steps=4)
    web.page.mouse.up()
    web.wait_until(lambda: bool(moves))


def test_drag_turns_the_model_which_stays_upright(browser: Browser, cube: cad.CadModel) -> None:
    with open_page(browser, _look_at_cube(cube, up="y", camera=None)) as web:
        _drag(web, (0, 0), (90, 50))
        camera = web.view.camera
        assert isinstance(camera, cui.MeshCamera)
        # The sight, the vertical, and the top of the screen are in the same plane.
        sight = [at - eye for eye, at in zip(camera.position, camera.focal_point)]
        side = (sight[2], 0, -sight[0])  # across the sight and y
        assert sum(a * b for a, b in zip(side, camera.view_up)) == approx(0, abs=1e-3)
        assert camera.view_up[1] > 0
        # The page shows the same image when it opens again.
        web.page.mouse.move(0, 0)  # The text at the mouse would cover the model.
        web.page.locator("[data-geometry]").get_by_text("Face:").wait_for(state="hidden")
        before = web.read_image()
        web.reload()

        def is_same() -> bool:
            # The camera goes through the coordinates of the file, which rounds it.
            gaps = ImageChops.difference(web.read_image(), before).convert("L").getextrema()
            return gaps[1] == approx(0, abs=10)  # Of 255

        web.wait_until(is_same)


def test_whole_model_turns_around_its_center_of_gravity(
    browser: Browser, cube: cad.CadModel
) -> None:
    with open_page(browser, _look_at_cube(cube)) as web:
        _drag(web, web.project((1, 0, 1)), (60, 40))
        assert web.project((5, 5, 5)) == approx((0, 0), abs=1)


def test_turns_keep_the_center_until_the_user_zooms(browser: Browser, cube: cad.CadModel) -> None:
    # The view just shows the whole face in front.
    camera = look_from((0, -1, 0), (5, 5, 5), 24)
    with open_page(browser, _look_at_cube(cube, camera=camera)) as web:
        box = web.read_box()

        def is_cut() -> bool:
            corners = itertools.product((0, 10), (0, 10), (0, 10))
            places = [web.project(corner) for corner in corners]
            return any(abs(x) > box["width"] / 2 or abs(y) > box["height"] / 2 for x, y in places)

        assert not is_cut()
        _drag(web, (0, 0), (60, box["height"] / 5))
        assert is_cut()  # A corner left the view, without any zoom.
        # A click colors a face: the image is a new one, with the same center.
        web.change(groups={"top": [cube.faces[0]]}, shown_groups=["top"])
        for end in ((120, 90), (-100, 20)):
            _drag(web, (30, 60), end)
            assert web.project((5, 5, 5)) == approx((0, 0), abs=1)

        web.page.mouse.move(*web.place())
        turned = web.view.camera
        web.page.mouse.wheel(0, -500)
        web.wait_until(lambda: web.view.camera != turned)
        pick = web.click_model(40, 50)
        start = web.project(pick.point)
        assert start == approx((40, 50), abs=1)
        _drag(web, start, (start[0] + 60, start[1] + 40))
        assert web.project(pick.point) == approx(start, abs=1)
        assert web.project((5, 5, 5)) != approx((0, 0), abs=5)


def test_zoom_counts_from_the_last_fitted_view(browser: Browser) -> None:
    long = cad.read_step(STEP_FILES / "antenna.step")
    with open_page(browser, _look_at_cube(long, camera=cui.CameraPreset.TOP)) as web:
        _drag(web, (0, 0), (0, 20))  # The antenna points to the eye, which is near the center.
        web.page.mouse.move(0, 0)  # The text at the mouse would change the image.
        web.page.locator("[data-geometry]").get_by_text("Face:").wait_for(state="hidden")
        before = web.read_image().tobytes()
        web.change(camera=cui.CameraPreset.FRONT)
        web.wait_until(lambda: web.read_image().tobytes() != before)
        web.page.mouse.move(*web.place())
        web.page.mouse.wheel(0, -500)
        web.wait_until(lambda: isinstance(web.view.camera, cui.MeshCamera))
        end = web.project((0, 0, 200))
        assert end[1] < -web.read_box()["height"] / 2
        pick = web.click_model(0, -100)
        start = web.project(pick.point)
        _drag(web, start, (start[0] + 60, start[1] + 40))
        assert web.project(pick.point) == approx(start, abs=1)


def test_cut_model_turns_around_the_point_under_the_mouse(
    browser: Browser, cube: cad.CadModel
) -> None:
    near = look_from((0, -1, 0), (5, 5, 5), 15)
    with open_page(browser, _look_at_cube(cube, camera=near)) as web:
        start = web.project((4, 0, 6))
        _drag(web, start, (start[0] + 60, start[1] + 40))
        assert web.project((4, 0, 6)) == approx(start, abs=1)


def test_answer_of_the_server_does_not_stop_a_drag(browser: Browser, cube: cad.CadModel) -> None:
    with open_page(browser, _look_at_cube(cube)) as web:
        web.page.mouse.move(*web.place())
        web.page.mouse.down()
        web.page.mouse.move(*web.place(40, 0), steps=2)
        half = web.read_image()
        web.view.title = "Other title"
        web.view.camera = cui.CameraPreset.TOP
        web.page.evaluate(
            """() => {
              const element = document.querySelector("[data-geometry]");
              htmx.ajax("get", `/_composeui/widget/${element.dataset.widget}`,
                { target: element.closest("figure"), swap: "outerHTML" });
            }"""
        )
        web.page.get_by_text("Other title").wait_for()
        gaps = ImageChops.difference(web.read_image(), half).convert("L").getextrema()
        assert gaps[1] == approx(0, abs=10)  # Of 255
        web.page.mouse.up()
        web.wait_until(lambda: isinstance(web.view.camera, cui.MeshCamera))
        # The application can still move the camera afterwards.
        web.page.mouse.move(0, 0)
        turned = web.read_image().tobytes()
        web.change(camera=cui.CameraPreset.TOP)
        web.wait_until(lambda: web.read_image().tobytes() != turned)
        assert web.click_model().item == _find_face(cube, 2, 10)


def test_new_model_replaces_the_old_one(browser: Browser, blocks: cad.CadModel) -> None:
    with open_page(browser, lambda main: setattr(main.geometry, "cad_model", blocks)) as web:
        before = web.read_image().tobytes()
        other = cad.remove_parts(blocks, blocks.parts[1:])
        with web.page.expect_response("**/data/model?version=*") as answer:
            web.change(cad_model=other)
        assert answer.value.status == HTTPStatus.OK
        web.wait_until(lambda: web.read_image().tobytes() != before)
        assert web.page.locator("[data-geometry] canvas").count() == 1
        # The one cube is in the middle now.
        assert web.click_model().item.model is other


def test_open_page_releases_a_model_that_it_no_longer_shows(browser: Browser) -> None:
    models: list[weakref.ref[cad.CadModel]] = []

    def prepare(main_view: WebMainView) -> None:
        model = cad.read_step(STEP_FILES / "ring.step")
        models.append(weakref.ref(model))
        main_view.geometry.cad_model = model

    with open_page(browser, prepare) as web:
        web.change(cad_model=None)
        web.wait_until(lambda: web.count_pixels(_is_blue) == 0)

        def is_released() -> bool:
            gc.collect()
            return models[-1]() is None

        web.wait_until(is_released)


def test_view_takes_its_height_and_the_whole_window(browser: Browser, cube: cad.CadModel) -> None:
    with open_page(browser, _look_at_cube(cube, can_enlarge=True)) as web:
        web.change(height=300)
        web.wait_until(lambda: web.read_box()["height"] == approx(300))
        web.page.get_by_role("button", name="Enlarge").click()
        web.wait_until(lambda: web.read_box()["height"] > 500)  # noqa: PLR2004  # Of 720 pixels
        assert web.click_model().item == _find_face(cube, 1, 0)


def test_user_saves_an_image(browser: Browser, cube: cad.CadModel) -> None:
    with open_page(browser, _look_at_cube(cube)) as web:
        with web.page.expect_download() as download:
            web.page.get_by_role("button", name="Save Image").click()
        content = download.value.path().read_bytes()
    image = Image.open(io.BytesIO(content)).convert("RGB")
    color = image.getpixel((image.width // 2, image.height // 2))
    assert isinstance(color, tuple)
    assert _is_blue((color[0], color[1], color[2]))


@pytest.mark.parametrize(
    ("script", "message"),
    [
        (NO_WEBGL, "The browser cannot draw in 3D: it has no WebGL 2"),
        (NO_LABELS_SCRIPT, "The browser cannot load the CAD model"),
    ],
    ids=["webgl", "script"],
)
def test_browser_that_cannot_show_the_view_says_why(
    browser: Browser, cube: cad.CadModel, script: str, message: str
) -> None:
    failures: list[str] = []

    def prepare(main_view: WebMainView) -> None:
        main_view.geometry.description = "A cube"
        main_view.geometry.cad_model = cube
        main_view.geometry.failed.connect(failures.append)

    with open_page(browser, prepare, script=script, is_shown=False) as web:
        web.page.get_by_text("This browser cannot show the 3D view.").wait_for()
        assert web.page.get_by_text("A cube").is_visible()
        web.wait_until(lambda: bool(failures))
    assert failures == [message]


def test_browser_reads_the_exact_numbers_of_the_model(
    browser: Browser, blocks: cad.CadModel
) -> None:
    with open_page(browser, _look_at_cube(blocks, cad_model=None)) as web:
        web.page.evaluate(WATCH_LISTS)
        web.change(cad_model=blocks)
        web.wait_for_model()
        lists = web.page.evaluate("window.lists.map((list) => Array.from(list.deref()))")
    data = _core.make_display_data(blocks)
    expected = (
        data.points,
        data.triangles,
        data.face_starts,
        data.edge_points,
        data.edge_starts,
        data.edge_faces,
        data.edge_face_starts,
        data.vertices,
        data.vertex_faces,
        data.vertex_face_starts,
        data.normals,
    )
    for numbers, view in zip(lists, expected):
        kind = f"<{view.nbytes // view.itemsize}{view.format}"
        assert numbers == list(struct.unpack(kind, view.tobytes()))
    assert len(lists) == len(expected)


def test_browser_releases_a_model_that_the_view_no_longer_shows(
    browser: Browser, cube: cad.CadModel
) -> None:
    with open_page(browser, _look_at_cube(cube, cad_model=None)) as web:
        web.page.evaluate(WATCH_LISTS)

        def count_kept(name: str) -> int:
            web.page.request_gc()
            count = web.page.evaluate(
                "(name) => window[name].filter((it) => it.deref()).length", name
            )
            assert isinstance(count, int)
            return count

        web.change(cad_model=cube)
        web.wait_for_model()
        assert count_kept("lists") > 0
        web.wait_until(lambda: count_kept("answers") == 0)  # It has the packed lists.
        web.change(cad_model=None)
        web.wait_until(lambda: count_kept("lists") == 0)


def test_page_asks_again_for_data_that_it_did_not_get(browser: Browser, cube: cad.CadModel) -> None:
    answers = [HTTPStatus.NO_CONTENT, HTTPStatus.INTERNAL_SERVER_ERROR]
    with open_page(browser, _look_at_cube(cube, cad_model=None)) as web:

        def answer(route: Route) -> None:
            if answers:
                route.fulfill(status=answers.pop(0))
            else:
                route.continue_()

        web.page.route("**/data/model?version=*", answer)
        web.change(cad_model=cube)
        web.wait_until(lambda: _is_blue(web.read_color()))
    assert not answers


def test_view_shows_the_next_model_after_a_failure(browser: Browser, cube: cad.CadModel) -> None:
    failures: list[str] = []
    message = "This browser cannot show the 3D view."
    with open_page(browser, _look_at_cube(cube, cad_model=None)) as web:
        web.view.failed.connect(failures.append)
        web.page.route("**/data/model?version=*", lambda route: route.fulfill(status=500))
        web.change(cad_model=cube)
        web.wait_until(lambda: bool(failures))
        web.page.get_by_text(message).wait_for()
        assert failures == ["The browser cannot load the CAD model"]
        web.page.unroute("**/data/model?version=*")
        web.change(cad_model=cad.remove_parts(cube, []))
        web.page.get_by_text(message).wait_for(state="hidden")
        web.wait_until(lambda: _is_blue(web.read_color()))


@pytest.mark.parametrize(
    "changes",
    [
        {"number": "18"},
        {"number": "-1"},
        {"number": "²"},
        {"kind": "part"},
        {"kind": "edge"},  # The view does not let the user click the edges.
        {"point": "1,2"},
        {"point": "1,2,nan"},
    ],
    ids=str,
)
def test_server_refuses_a_place_that_the_model_lacks(
    browser: Browser, cube: cad.CadModel, changes: dict[str, str]
) -> None:
    picks: list[GeometryPick] = []
    with open_page(browser, _look_at_cube(cube)) as web:
        web.view.clicked.connect(picks.append)
        place = {
            "event": "click",
            "model": _get_model_name(web),
            "kind": "face",
            "number": "0",
            "point": "1,2,3",
        }
        assert _post(web, place) == HTTPStatus.OK
        assert len(picks) == 1
        assert _post(web, {**place, **changes}) == HTTPStatus.BAD_REQUEST
        assert _ask_text(web, {**place, **changes}) == HTTPStatus.BAD_REQUEST
        assert _post(web, {**place, "model": "another"}) == HTTPStatus.OK
        assert len(picks) == 1


def test_page_with_an_old_model_gets_no_data(browser: Browser, cube: cad.CadModel) -> None:
    failures: list[str] = []
    groups = {"All": cube.faces}
    labels = [cad.Label("Cube", at=cube.parts[0])]
    prepare = _look_at_cube(cube, groups=groups, shown_groups=["All"], labels=labels)
    with open_page(browser, prepare) as web:
        web.view.failed.connect(failures.append)
        name = _get_model_name(web)
        assert _ask(web, f"/data/model?version={name}", None) == HTTPStatus.OK
        assert _ask(web, "/data/model?version=old", None) == HTTPStatus.NO_CONTENT
        assert _ask(web, "/data/groups?version=old", None) == HTTPStatus.NO_CONTENT
        assert _ask(web, "/data/labels?version=old", None) == HTTPStatus.NO_CONTENT
        assert _ask(web, "/data/other?version=old", None) == HTTPStatus.NOT_FOUND
        # Nor does its failure count, and the one of a model counts once.
        failure = {"event": "failed", "reason": "data"}
        for model in ("old", name, name):
            assert _post(web, {**failure, "model": model}) == HTTPStatus.OK
        assert failures == ["The browser cannot load the CAD model"]
        # The application can show the same model again, as with Qt.
        web.change(cad_model=None)
        web.change(cad_model=cube)
        assert _post(web, {**failure, "model": name}) == HTTPStatus.OK
        assert failures == ["The browser cannot load the CAD model"] * 2
        # A move of the camera around an old model does not change the one of this model.
        camera = web.view.camera
        place = {"position": "1,2,3", "focal_point": "0,0,0", "view_up": "0,0,1"}
        move = {"event": "camera", "move": "7", **place}
        assert _post(web, {**move, "model": "old"}) == HTTPStatus.OK
        assert web.view.camera == camera
        assert _post(web, {**move, "model": name}) == HTTPStatus.OK
        assert web.view.camera != camera


@pytest.mark.parametrize(
    "form",
    [
        {"event": "camera", "move": "1", "position": "1,2,3", "focal_point": "0,0,0"},
        {
            "event": "camera",
            "move": "-1",
            "position": "1,2,3",
            "focal_point": "0,0,0",
            "view_up": "0,0,1",
        },
        {"event": "failed", "reason": "anything"},
        {"event": "other"},
    ],
    ids=["no top", "wrong move", "unknown reason", "unknown event"],
)
def test_server_refuses_a_wrong_event(
    browser: Browser, cube: cad.CadModel, form: dict[str, str]
) -> None:
    with open_page(browser, _look_at_cube(cube)) as web:
        camera = web.view.camera
        assert _post(web, {"model": _get_model_name(web), **form}) == HTTPStatus.BAD_REQUEST
        assert web.view.camera == camera


def _get_model_name(web: WebPage) -> str:
    return str(
        web.page.evaluate(
            "JSON.parse(document.querySelector('[data-geometry]').dataset.geometry).model"
        )
    )


def _ask(web: WebPage, path: str, body: str | None) -> int:
    script = """async ([path, body]) => {
      const id = document.querySelector("[data-geometry]").dataset.widget;
      const headers = {
        "HX-Request": "true", "Content-Type": "application/x-www-form-urlencoded",
      };
      const answer = await fetch(
        `/_composeui/widget/${id}${path}`, body === null ? {} : { method: "POST", headers, body });
      return answer.status;
    }"""
    return int(web.page.evaluate(script, [path, body]))


def _post(web: WebPage, form: dict[str, str]) -> int:
    return _ask(web, "", urlencode(form))


def _ask_text(web: WebPage, place: dict[str, str]) -> int:
    return _ask(web, f"/place-text?{urlencode(place)}", None)
