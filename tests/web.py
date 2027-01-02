"""A ComposeUI application with a CAD view, in a real browser."""

from __future__ import annotations

import io
import math
import socket
import threading
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING

import composeui as cui
import pytest
import uvicorn
from composeui.webcore.webapplication import WebApplication
from PIL import Image

from composeui_cad._up_axis import turn_up
from composeui_cad.app import GeometryPick, GeometryView

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Sequence

    from playwright.sync_api import Browser, FloatRect, Page

    from composeui_cad.viewer import Vector

Color = tuple[int, int, int]
# The background of the page is lighter than any model.
LIGHTEST = 0xF0


@cui.define_view
class WebMainView(cui.MainView):
    """The page: a CAD view under a button that runs what the test chooses."""

    act: cui.ButtonView = cui.child(cui.ButtonView, text="Act")
    geometry: GeometryView = cui.child(GeometryView, title="Model")


class WebPage:
    """A page of a browser, and the view that it shows."""

    def __init__(self, page: Page, main_view: WebMainView, errors: list[str]) -> None:
        """Keep what the tests read."""
        self.page = page
        self.view = main_view.geometry
        self._changes: dict[str, object] = {}
        self._picks: list[GeometryPick] = []
        main_view.act.clicked.connect(self._apply_changes)
        main_view.geometry.clicked.connect(self._picks.append)
        self.errors = errors

    def read_box(self) -> FloatRect:
        """Return the place of the element, which an answer of the server can replace."""
        x, y, width, height = self.page.evaluate(
            """() => {
              const box = document.querySelector("[data-geometry]").getBoundingClientRect();
              return [box.x, box.y, box.width, box.height];
            }"""
        )
        return {"x": x, "y": y, "width": width, "height": height}

    def change(self, **attributes: object) -> None:
        """Change the view while the page is open, as an application does in a click.

        The page can show the change later.
        """
        self._changes = attributes
        self.page.get_by_role("button", name="Act").click()
        self.wait_until(lambda: not self._changes)

    def _apply_changes(self) -> None:
        for name, value in self._changes.items():
            setattr(self.view, name, value)
        self._changes = {}

    def wait_for_model(self) -> None:
        """Wait until the page draws something else than its background."""
        self.page.wait_for_selector("[data-geometry] canvas")
        self.wait_until(lambda: self.count_pixels(lambda color: max(color) < LIGHTEST) > 0)

    def reload(self) -> None:
        """Open the page again, in the same session."""
        self.page.reload()
        self.wait_for_model()

    def click_model(self, x: float = 0, y: float = 0) -> GeometryPick:
        """Click at a place, in pixels from the middle, and return what the view emits."""
        self._picks.clear()
        self.page.mouse.click(*self.place(x, y))
        self.wait_until(lambda: bool(self._picks))
        (pick,) = self._picks
        self._picks.clear()  # A pick keeps its model in memory.
        return pick

    def place(self, x: float = 0, y: float = 0) -> tuple[float, float]:
        """Return a place of the page, in pixels from the middle of the model's element."""
        box = self.read_box()
        return box["x"] + box["width"] / 2 + x, box["y"] + box["height"] / 2 + y

    def read_image(self) -> Image.Image:
        """Return the pixels of the element."""
        box = self.read_box()
        return Image.open(io.BytesIO(self.page.screenshot(clip=box))).convert("RGB")

    def read_color(self, x: float = 0, y: float = 0) -> Color:
        """Return the color at a place, in pixels from the middle."""
        image = self.read_image()
        color = image.getpixel((round(image.width / 2 + x), round(image.height / 2 + y)))
        assert isinstance(color, tuple)
        red, green, blue = color
        return red, green, blue

    def count_pixels(self, is_wanted: Callable[[Color], bool]) -> int:
        """Return how many pixels have a wanted color."""
        image = self.read_image()
        colors = image.getcolors(image.width * image.height)
        assert colors is not None
        return sum(
            count
            for count, color in colors
            if isinstance(color, tuple) and is_wanted((color[0], color[1], color[2]))
        )

    def wait_until(self, condition: Callable[[], bool]) -> None:
        """Wait for what the page or the server does, for a limited time."""
        deadline = time.monotonic() + 10
        while not condition():
            assert time.monotonic() < deadline, f"The page never got there. {self.errors}"
            self.page.wait_for_timeout(20)

    def project(self, point: Vector) -> tuple[float, float]:
        """Return where a camera of the view shows a point, in pixels from the middle."""
        camera = self.view.camera
        assert isinstance(camera, cui.MeshCamera)
        forward = _unit(_subtract(camera.focal_point, camera.position))
        right = _unit(_cross(forward, _read(camera.view_up)))
        up = _cross(right, forward)
        gap = _subtract(point, camera.position)
        box = self.read_box()
        scale = box["height"] / 2 / math.tan(math.radians(15)) / _dot(gap, forward)
        return scale * _dot(gap, right), -scale * _dot(gap, up)


def look_from(side: Vector, center: Vector, distance: float) -> cui.MeshCamera:
    """Return a camera at a distance from a point, with z up on the screen if it can be."""
    x, y, z = (at + distance * way for at, way in zip(center, side))
    view_up = (0.0, 1.0, 0.0) if side[:2] == (0, 0) else turn_up((0.0, 0.0, 1.0), "z")
    return cui.MeshCamera(position=(x, y, z), focal_point=center, view_up=view_up)


def _read(vector: Sequence[float]) -> Vector:
    x, y, z = vector
    return x, y, z


def _subtract(first: Sequence[float], second: Sequence[float]) -> Vector:
    (a, b, c), (d, e, f) = _read(first), _read(second)
    return a - d, b - e, c - f


def _dot(first: Vector, second: Vector) -> float:
    return first[0] * second[0] + first[1] * second[1] + first[2] * second[2]


def _cross(first: Vector, second: Vector) -> Vector:
    (a, b, c), (d, e, f) = first, second
    return b * f - c * e, c * d - a * f, a * e - b * d


def _unit(vector: Vector) -> Vector:
    length = math.hypot(*vector)
    return vector[0] / length, vector[1] / length, vector[2] / length


@contextmanager
def _serve(build: Callable[[], cui.MainView]) -> Generator[str]:
    app = WebApplication(build_main_view=build).create_starlette_app()
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    # The server takes the open socket: another test process could take a port that it only names.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = int(listener.getsockname()[1])
        thread = threading.Thread(target=server.run, args=([listener],), daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline, "The server did not start"
            time.sleep(0.01)
        try:
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            thread.join()


@contextmanager
def open_page(
    browser: Browser,
    prepare: Callable[[WebMainView], None],
    *,
    script: str = "",
    is_shown: bool = True,
) -> Generator[WebPage]:
    """Open a page whose view ``prepare`` fills. ``script`` runs in the page before its own."""
    main_views: list[WebMainView] = []

    def build() -> WebMainView:
        main_view = WebMainView()
        prepare(main_view)
        main_views.append(main_view)
        return main_view

    errors: list[str] = []
    with _serve(build) as address, browser.new_context(base_url=address) as context:
        page = context.new_page()
        if script:
            page.add_init_script(script)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("/")
        shown = WebPage(page, main_views[-1], errors)
        if is_shown:
            page.wait_for_selector("[data-geometry] canvas")
            if shown.view.cad_model is not None:
                shown.wait_for_model()
        yield shown
        if errors:
            pytest.fail(f"The page has errors: {errors}")
