"""Check the labels of the 3D view in a real browser, and compare their places with those of Qt."""

from __future__ import annotations

import io
import math
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, Optional

import composeui as cui
import pytest
from PIL import Image, ImageColor

import composeui_cad as cad
from composeui_cad._labels import ARROW_LENGTH, Projection, Shape, make_mark, place_labels
from tests.approx import approx
from tests.web import look_from, open_page

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from playwright.sync_api import Browser, Route

    from composeui_cad._labels import Mark, PlacedLabel
    from composeui_cad.viewer import Vector
    from tests.web import Color, WebMainView, WebPage

STEP_FILES = Path(__file__).parent / "data" / "step"
# What the script draws last over the page: the boxes with their texts, and the ends of the lines
RECORD = """
window.drawn = { boxes: [], places: [] };
window.images = []; // the opacities of each image
const wrap = (name, record) => {
  const draw = CanvasRenderingContext2D.prototype[name];
  CanvasRenderingContext2D.prototype[name] = function (...values) {
    if (this.canvas.isConnected) record(this, values);
    return draw.apply(this, values);
  };
};
wrap("scale", () => {
  window.drawn = { boxes: [], places: [] };
  window.opacities = new Set();
  window.images.push(window.opacities);
});
wrap("roundRect", (context, [x, y, width, height]) => {
  window.drawn.boxes.push({
    text: [], opacity: context.globalAlpha, box: [x, y, width, height],
  });
});
wrap("fill", (context) => {
  // The lines and the dots come before the boxes.
  if (window.drawn.boxes.length > 0) window.drawn.boxes.at(-1).ground = context.fillStyle;
});
wrap("fillText", (context, [text]) => {
  const box = window.drawn.boxes.at(-1);
  box.text.push(text);
  box.ink = context.fillStyle;
  window.opacities.add(box.opacity);
});
wrap("arc", (context, [x, y]) => { window.drawn.places.push([x, y]); });
wrap("moveTo", (context, [x, y]) => { window.drawn.places.push([x, y]); });
wrap("lineTo", (context, [x, y]) => { window.drawn.places.push([x, y]); });
"""
PALE = 0.6
PINK = "#ff00ff"


class Drawn(NamedTuple):
    """A text that the browser shows."""

    box: tuple[float, ...]
    opacity: float


@pytest.fixture(scope="module")
def blocks() -> cad.CadModel:
    """Give cubes of 10 mm. The first one has a corner at the origin."""
    return cad.read_step(STEP_FILES / "blocks.step")


@pytest.fixture(scope="module")
def cube(blocks: cad.CadModel) -> cad.CadModel:
    """Give the first cube alone."""
    return cad.remove_parts(blocks, blocks.parts[1:])


def _look(
    model: Optional[cad.CadModel],
    labels: Sequence[cad.Label | cad.DistanceLabel],
    camera: cui.MeshCamera,
    **attributes: object,
) -> Callable[[WebMainView], None]:
    def prepare(main_view: WebMainView) -> None:
        view = main_view.geometry
        view.cad_model = model
        view.labels = list(labels)
        view.camera = camera
        for name, value in attributes.items():
            setattr(view, name, value)

    return prepare


def _list_drawn(web: WebPage) -> dict[str, Drawn]:
    return {
        "\n".join(label["text"]): Drawn(tuple(label["box"]), label["opacity"])
        for label in web.page.evaluate("window.drawn.boxes")
    }


def _list_places(web: WebPage) -> list[tuple[float, float]]:
    """Return the ends of the lines and the dots, in pixels from the middle."""
    box = web.read_box()
    return [
        (x - box["width"] / 2, y - box["height"] / 2)
        for x, y in web.page.evaluate("window.drawn.places")
    ]


def _is_near(place: Sequence[float], places: Sequence[tuple[float, float]]) -> bool:
    return any(math.dist(place, other) < 0.05 for other in places)  # noqa: PLR2004  # In pixels


def _wait_for_place(web: WebPage, place: Sequence[float]) -> None:
    web.wait_until(lambda: _is_near(place, _list_places(web)))


def _make_distance(start: Vector, end: Vector, text: str) -> cad.DistanceLabel:
    return cad.DistanceLabel(cad.Distance(math.dist(start, end), (start, end)), text=text)


# The same places as in Qt


def _place_as_qt(
    web: WebPage, labels: Sequence[cad.Label | cad.DistanceLabel], shape: Shape
) -> list[PlacedLabel]:
    """Place the labels with the code of the Qt widget, for the sizes of the texts on the page."""
    camera = web.view.camera
    assert isinstance(camera, cui.MeshCamera)
    (x, y, z), (a, b, c), (d, e, f) = camera.position, camera.focal_point, camera.view_up
    drawn = _list_drawn(web)
    box = web.read_box()

    def size(mark: Mark) -> tuple[Mark, tuple[float, float], bool]:
        # A label that the page does not show gets any size: Qt must leave it out too.
        shown = drawn.get(mark.text, Drawn((0, 0, 50, 20), 1))
        return mark, (shown.box[2], shown.box[3]), shown.opacity == approx(PALE)

    marks = [mark for mark in map(make_mark, labels) if mark is not None]
    projection = Projection(((x, y, z), (a, b, c), (d, e, f)), (box["width"], box["height"]))
    return place_labels([size(mark) for mark in marks], projection, shape)


@pytest.mark.parametrize(
    ("side", "distance"),
    [
        ((0.0, -1.0, 0.0), 60.0),  # along the axes
        ((0.48, -0.6, 0.64), 60.0),
        ((-0.6, 0.48, 0.64), 35.0),  # some points are out of the view
        ((0.48, -0.6, 0.64), 16.0),  # and some behind the camera
        ((0.48, -0.6, 0.64), 600.0),  # all in a few pixels: no room, and short distances
        ((1.0, 0.0, 0.0), 60.0),  # along two of the distances
    ],
    ids=["front", "corner", "near", "inside", "far", "end"],
)
def test_texts_and_lines_are_where_qt_puts_them(
    browser: Browser, cube: cad.CadModel, side: Vector, distance: float
) -> None:
    labels: list[cad.Label | cad.DistanceLabel] = [
        *(
            cad.Label(f"{x:g} {y:g} {z:g}" + "\nsecond line" * (z > 5), at=(x, y, z))  # noqa: PLR2004
            for x in (0.0, 4.0, 10.0)
            for y in (0.0, 10.0)
            for z in (0.0, 7.0, 10.0)
        ),
        _make_distance((0, 0, 0), (10, 0, 0), "width"),
        _make_distance((0, 3, 0), (0, 3, 10), "height"),
        _make_distance((1, 1, 1), (9, 8, 7), "through"),
        _make_distance((3, 6, 2), (3.5, 6, 2), "short"),
        _make_distance((5, 5, 10), (5, 5, 10), "nothing"),
    ]
    camera = look_from(side, (5, 5, 5), distance)
    with open_page(browser, _look(cube, labels, camera), script=RECORD) as web:
        web.wait_until(lambda: bool(_list_drawn(web)))
        expected = _place_as_qt(web, labels, Shape((0, 0, 0), (10, 10, 10)))
        drawn, places = _list_drawn(web), _list_places(web)
        box = web.read_box()
    assert set(drawn) == {label.text for label in expected}
    for label in expected:
        assert drawn[label.text].box == approx(tuple(label.box), abs=0.05), label.text
        ends = [*label.dots]
        if label.source is not None:
            ends += [label.source, label.box.find_side(label.source)]
        if label.dimension is not None:
            ends += [
                *label.dimension.line,
                *(end for line in label.dimension.extensions for end in line),
            ]
            (start, end), width = label.dimension.line, math.dist(*label.dimension.line)
            if width > 0:
                out = 2 * ARROW_LENGTH / width
                x, y = start[0] + (start[0] - end[0]) * out, start[1] + (start[1] - end[1]) * out
                has_outer_arrows = _is_near((x - box["width"] / 2, y - box["height"] / 2), places)
                assert has_outer_arrows == label.dimension.has_outer_arrows, label.text
        for x, y in ends:
            assert _is_near((x - box["width"] / 2, y - box["height"] / 2), places), label.text


# What a label points at


def test_label_of_a_part_goes_to_a_face_that_the_camera_sees(
    browser: Browser, cube: cad.CadModel
) -> None:
    labels = [cad.Label("cube", at=cube.parts[0])]
    sides: list[tuple[Vector, Vector]] = [
        ((0, -1, 0), (5, 0, 5)),
        ((0, 1, 0), (5, 10, 5)),
        ((1, 0, 0), (10, 5, 5)),
        ((0, 0, 1), (5, 5, 10)),
    ]
    # From this side, the center of the face is 5 mm to the right of the middle.
    with open_page(
        browser, _look(cube, labels, look_from((0, -1, 0), (0, 5, 5), 60)), script=RECORD
    ) as web:
        for side, center in sides:
            x, y, z = center
            middle = (x - 5, y, z) if x == approx(5) else (x, y - 5, z)
            web.change(camera=look_from(side, middle, 60))
            _wait_for_place(web, web.project(center))
            assert _list_drawn(web)["cube"].opacity == 1


def test_label_is_pale_only_behind_an_opaque_part(browser: Browser, blocks: cad.CadModel) -> None:
    labels: list[cad.Label | cad.DistanceLabel] = [
        cad.Label("front", at=(5, 0, 5)),
        cad.Label("back", at=(5, 10, 5)),
        _make_distance((2, 10, 2), (8, 10, 2), "behind"),
    ]
    groups = {"last": blocks.parts[-1].faces}
    with open_page(
        browser, _look(blocks, labels, look_from((0, -1, 0), (5, 5, 5), 60)), script=RECORD
    ) as web:
        web.wait_until(lambda: bool(_list_drawn(web)))

        def read_opacities() -> dict[str, float]:
            return {text: label.opacity for text, label in _list_drawn(web).items()}

        web.wait_until(lambda: read_opacities() == {"front": 1, "back": PALE, "behind": 1})
        web.change(groups=groups, shown_groups=["last"])  # The first cube is then transparent.
        web.wait_until(lambda: read_opacities() == {"front": 1, "back": 1, "behind": 1})
        web.change(other_faces=cui.OtherCells.SHOWN)
        web.wait_until(lambda: read_opacities() == {"front": 1, "back": PALE, "behind": 1})


def test_all_the_labels_of_a_large_list_find_what_hides_them(
    browser: Browser, blocks: cad.CadModel
) -> None:
    # One image has no time to search for all of them.
    labels = [cad.Label(str(number), at=(5, 10, number / 10)) for number in range(100)]
    script = RECORD + "performance.now = ((start) => () => start += 1)(0);"
    with open_page(
        browser, _look(blocks, labels, look_from((0, -1, 0), (5, 5, 5), 60)), script=script
    ) as web:
        web.wait_until(lambda: {label.opacity for label in _list_drawn(web).values()} == {PALE})
        assert len(_list_drawn(web)) == len(labels)
        # An image that did it all would stop a drag.
        assert web.page.evaluate("window.images.some((opacities) => opacities.size === 2)")
        # A new color changes nothing for them, so none shows as if the part did not hide it.
        web.page.evaluate("window.images = []")
        web.change(file_colors=False)
        web.wait_until(lambda: web.page.evaluate("window.images.length") > 2)  # noqa: PLR2004
        assert web.page.evaluate("window.images.every((opacities) => !opacities.has(1))")


# Changes


def test_labels_change_without_the_model(browser: Browser, blocks: cad.CadModel) -> None:
    asked: list[str] = []
    other = cad.remove_parts(blocks, blocks.parts[1:])
    label = cad.Label("Base", at=blocks.parts[0])
    with open_page(
        browser, _look(blocks, [label], look_from((0, -1, 0), (5, 5, 5), 60)), script=RECORD
    ) as web:
        web.wait_until(lambda: set(_list_drawn(web)) == {"Base"})
        web.page.on("request", lambda request: asked.append(request.url))
        point = cad.Label("point", at=(5, 0, 5))
        unseen = cad.Label("nowhere", at=(math.nan, 0, 0))
        web.change(labels=[point, unseen, cad.Label("of another model", at=other.parts[0])])
        web.wait_until(lambda: set(_list_drawn(web)) == {"point"})
        assert not any("/data/model" in url for url in asked)
        # A label of the last model goes with it. One of a point stays.
        web.change(labels=[point, label])
        web.wait_until(lambda: set(_list_drawn(web)) == {"point", "Base"})
        web.change(cad_model=other)
        web.wait_until(lambda: set(_list_drawn(web)) == {"point"})
        overlay = web.page.locator("[data-geometry] canvas")
        assert overlay.count() == 2  # noqa: PLR2004  # The model, and the labels over it
        web.change(labels=[])
        web.wait_until(lambda: overlay.count() == 1)


def test_labels_follow_a_drag_and_let_a_click_through(browser: Browser, cube: cad.CadModel) -> None:
    corner = (10.0, 0.0, 10.0)
    labels = [cad.Label("corner", at=corner), cad.Label("x" * 30, at=(5, 0, 5))]
    camera = look_from((0, -1, 0), (5, 5, 5), 60)
    with open_page(browser, _look(cube, labels, camera), script=RECORD) as web:
        web.wait_until(lambda: bool(_list_drawn(web)))
        box, page = _list_drawn(web)["x" * 30].box, web.read_box()
        x = box[0] + box[2] / 2 - page["width"] / 2
        y = box[1] + box[3] / 2 - page["height"] / 2
        assert web.click_model(x, y).part == cube.parts[0]

        web.page.mouse.move(*web.place(-60, -20))
        web.page.mouse.down()
        web.page.mouse.move(*web.place(40, 30), steps=3)
        # The page draws once for all the moves before its next image.
        web.page.evaluate(
            "() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))"
        )
        moving = _list_places(web)
        web.page.mouse.up()
        web.wait_until(lambda: web.view.camera != camera)
        assert _is_near(web.project(corner), _list_places(web))
        assert _is_near(web.project(corner), moving)  # also before the end of the drag

        web.change(height=250)
        web.wait_until(lambda: web.read_box()["height"] == approx(250))
        _wait_for_place(web, web.project(corner))
        sizes = web.page.evaluate(
            """() => [...document.querySelectorAll("[data-geometry] canvas")]
              .map((canvas) => [canvas.width, canvas.height])"""
        )
        size = web.read_box()
        assert sizes[-1] == [size["width"], size["height"]]


def test_distance_leaves_only_the_faces_that_the_view_shows(
    browser: Browser, blocks: cad.CadModel
) -> None:
    labels = [_make_distance((2, 0, 0), (8, 0, 0), "width")]
    camera = look_from((0.48, -0.6, 0.64), (5, 5, 5), 90)
    groups = {"first": blocks.parts[0].faces}
    with open_page(
        browser,
        _look(blocks, labels, camera, groups=groups, shown_groups=["first"]),
        script=RECORD,
    ) as web:
        web.wait_until(lambda: bool(_list_drawn(web)))
        whole = _list_drawn(web)["width"].box
        web.change(other_faces=cui.OtherCells.HIDDEN)
        web.wait_until(lambda: _list_drawn(web)["width"].box != whole)
        (expected,) = _place_as_qt(web, labels, Shape((0, 0, 0), (10, 10, 10)))
        assert _list_drawn(web)["width"].box == approx(tuple(expected.box), abs=0.05)


def test_labels_on_their_way_do_not_hold_the_view(browser: Browser, blocks: cad.CadModel) -> None:
    held: list[Route] = []

    def hold(route: Route) -> None:
        held.append(route)

    camera = look_from((0, -1, 0), (5, 5, 5), 60)
    labels = [cad.Label("old", at=(10, 0, 10))]
    groups = {"all": blocks.faces}
    with open_page(browser, _look(blocks, labels, camera), script=RECORD) as web:
        web.wait_until(lambda: set(_list_drawn(web)) == {"old"})
        before = web.read_color(0, 0)
        web.page.route("**/data/labels?version=*", hold)
        web.change(labels=[cad.Label("new", at=(10, 0, 10))], groups=groups, shown_groups=["all"])
        web.wait_until(lambda: web.read_color(0, 0) != before)
        assert set(_list_drawn(web)) == {"old"}
        web.wait_until(lambda: bool(held))
        held[-1].continue_()
        web.wait_until(lambda: set(_list_drawn(web)) == {"new"})


def test_model_stays_without_the_labels_that_do_not_come(
    browser: Browser, cube: cad.CadModel
) -> None:
    failures: list[str] = []
    camera = look_from((0, -1, 0), (5, 5, 5), 60)
    # Without the delays between the requests
    script = (
        RECORD
        + """
const wait = window.setTimeout;
window.setTimeout = (run, delay, ...others) => wait(run, Math.min(delay ?? 0, 20), ...others);
"""
    )
    labels = [cad.Label("old", at=(10, 0, 10))]
    with open_page(browser, _look(cube, labels, camera), script=script) as web:
        web.view.failed.connect(failures.append)
        web.wait_until(lambda: set(_list_drawn(web)) == {"old"})
        web.page.route("**/data/labels?version=*", lambda route: route.abort())
        web.change(labels=[cad.Label("new", at=(10, 0, 10))])
        canvases = web.page.locator("[data-geometry] canvas")
        web.wait_until(lambda: canvases.count() == 1)
        web.wait_for_model()
    assert not failures


# The colors and the saved image


def _is_pink(color: Color) -> bool:
    return color[0] > color[1] + 150 and color[2] > color[1] + 150


def test_saved_image_has_the_labels_at_its_scale(browser: Browser, cube: cad.CadModel) -> None:
    labels = [cad.Label("corner", at=(10, 0, 10), color=PINK)]
    camera = look_from((0, -1, 0), (5, 5, 5), 60)
    with open_page(browser, _look(cube, labels, camera, title=""), script=RECORD) as web:
        web.wait_until(lambda: bool(_list_drawn(web)))
        size = web.read_box()
        left, top, _width, height = _list_drawn(web)["corner"].box
        x, y = web.project((10, 0, 10))
        with web.page.expect_download() as download:
            web.page.get_by_role("button", name="Save Image").click()
        image = Image.open(io.BytesIO(Path(download.value.path()).read_bytes())).convert("RGB")
    assert image.size == (2 * size["width"], 2 * size["height"])
    # Its point, then the left side of its frame
    for place in [(size["width"] / 2 + x, size["height"] / 2 + y), (left, top + height / 2)]:
        color = image.getpixel((math.floor(2 * place[0]), math.floor(2 * place[1])))
        assert isinstance(color, tuple)
        assert _is_pink((color[0], color[1], color[2]))


def test_labels_have_the_colors_of_the_page_and_a_saved_image_is_light(
    browser: Browser, cube: cad.CadModel
) -> None:
    labels = [cad.Label("corner", at=(10, 0, 10))]
    camera = look_from((0, -1, 0), (5, 5, 5), 60)

    def read_colors(web: WebPage) -> tuple[float, float]:
        """Return how light the box and its text are, from 0 to 255."""
        box = web.page.evaluate("window.drawn.boxes[0]")
        ground, ink = ImageColor.getrgb(box["ground"]), ImageColor.getrgb(box["ink"])
        return sum(ground[:3]) / 3, sum(ink[:3]) / 3

    with open_page(browser, _look(cube, labels, camera, title=""), script=RECORD) as web:
        web.wait_until(lambda: bool(_list_drawn(web)))
        ground, ink = read_colors(web)
        assert ground > 200  # noqa: PLR2004
        assert ink < 100  # noqa: PLR2004
        web.page.emulate_media(color_scheme="dark")
        web.wait_until(lambda: read_colors(web)[0] < 100)  # noqa: PLR2004
        assert read_colors(web)[1] > 150  # noqa: PLR2004
        left, top, _width, height = _list_drawn(web)["corner"].box
        with web.page.expect_download() as download:
            web.page.get_by_role("button", name="Save Image").click()
        image = Image.open(io.BytesIO(Path(download.value.path()).read_bytes())).convert("L")
    # Inside the box, beside its text
    light = image.getpixel((round(2 * left + 6), round(2 * top + height)))
    assert isinstance(light, int)
    assert light > 200  # noqa: PLR2004
