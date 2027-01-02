"""Labels of the 3D view, without a toolkit: their texts, and where they go on the screen.

``app/static/labels.js`` chooses the same places in a browser: change both together.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from itertools import chain
from typing import TYPE_CHECKING, NamedTuple, Protocol, Union, cast, runtime_checkable

from composeui_cad import _core
from composeui_cad._measures import describe

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Sequence

    from composeui_cad._core import CadModel, Edge, Face, Part, Vertex
    from composeui_cad._measures import Distance

_Vector = tuple[float, float, float]
_Place = tuple[float, float]
# What the viewer sees from the bottom to the top, as in `viewer_camera.cpp`
_VIEW_ANGLE = math.radians(30)
# How far a text goes from its point, in pixels: the first distance without another text there
_REACHES = (44, 70, 100, 140, 190)
# The angles from the direction that leaves the center of the view, the best first
_TURNS = tuple(math.radians(turn) for turn in (0, 25, -25, 50, -50, 80, -80, 115, -115, 150, -150))
# The space around a text, in pixels
_GAP = 4
# The length of an arrow, in pixels
ARROW_LENGTH = 11.0
# What the line of a distance shows beside its text, in pixels
_ROOM = 2 * ARROW_LENGTH
# How far from the model the line of a distance is, as a share of the size of the model
_MARGIN = 0.04
# How far the lines from the points go beyond it, as a share of their length
_OVER = 0.08
# The sine of the angle below which two lines are too close to one another
_SKEW = 0.3
# The cosine from which a direction goes away from the camera
_AWAY = 0.1


@runtime_checkable
class _TranslatedText(Protocol):
    """A text of ComposeUI that follows the language, such as ``cui.T("Gap")``."""

    def translated(self, translate: Callable[[str], str]) -> str: ...


def _translate(text: str, translate: Callable[[str], str]) -> str:
    """Translate a text again if it follows the language. Another one stays as it is."""
    value = cast("object", text)  # It is also a `str`, which a type checker cannot know.
    return value.translated(translate) if isinstance(value, _TranslatedText) else text


def _check_color(color: str | None) -> None:
    if color is not None and re.fullmatch(r"#[0-9a-fA-F]{6}", color) is None:
        msg = f"The color of a label must be written as #rrggbb, not {color!r}"
        raise ValueError(msg)


@dataclass(frozen=True, init=False)
class Label:
    """A text in the 3D view, with a line to what it names."""

    #: the text, which can have several lines
    text: str
    #: what it names. For a part, the line goes to the largest of its faces that the camera sees
    at: Union[Part, Face, Edge, Vertex, _Vector]
    #: the color of the line, as ``#rrggbb``, or ``None`` for the one of the text
    color: str | None

    def __init__(
        self, text: str, *, at: Part | Face | Edge | Vertex | _Vector, color: str | None = None
    ) -> None:
        """Name a part, a face, an edge, a vertex, or a point: x, y, and z, in millimeters."""
        _check_color(color)
        object.__setattr__(self, "text", text)
        object.__setattr__(self, "at", at)
        object.__setattr__(self, "color", color)

    def translated(self, translate: Callable[[str], str]) -> Label:
        """Return it in another language. ComposeUI calls it for a text like ``cui.T("Base")``."""
        text = _translate(self.text, translate)
        return self if text is self.text else Label(text, at=self.at, color=self.color)


@dataclass(frozen=True)
class DistanceLabel:
    """The line of a distance, beside the model, with its value."""

    #: what ``measure_distance`` gives
    distance: Distance
    #: the text, or ``None`` for the value in millimeters
    text: str | None = None
    #: the color of the line, as ``#rrggbb``, or ``None`` for the one of the text
    color: str | None = None

    def __post_init__(self) -> None:
        """Refuse a color that no toolkit could read."""
        _check_color(self.color)

    def translated(self, translate: Callable[[str], str]) -> DistanceLabel:
        """Return it in another language, as ``Label.translated`` does."""
        if self.text is None:
            return self
        text = _translate(self.text, translate)
        return self if text is self.text else replace(self, text=text)


class Mark(NamedTuple):
    """A label with its points in the model: the two ends of a distance, or those of an item."""

    text: str
    #: for an item, those that the label can show, the best first. ``show_point`` keeps one
    points: tuple[_Vector, ...]
    color: str | None
    is_distance: bool
    #: the model of the item that it names, or ``None`` for a point
    model: CadModel | None

    def show_point(self, index: int | None) -> Mark:
        """Keep the point that the camera sees, or the best one if it sees none.

        What draws it does not need the model, and must not keep it in memory.
        """
        return self._replace(points=(self.points[index or 0],), model=None)


def make_mark(label: Label | DistanceLabel) -> Mark | None:
    """Find the points of a label, or nothing for an item that OCCT could not draw."""
    if isinstance(label, DistanceLabel):
        text = _write_length(label.distance.value) if label.text is None else label.text
        return Mark(text, label.distance.points, label.color, is_distance=True, model=None)
    if isinstance(label.at, tuple):
        return Mark(label.text, (label.at,), label.color, is_distance=False, model=None)
    found = _core.list_label_points(label.at.model, describe(label.at))
    if not found:
        return None
    points = tuple((x, y, z) for x, y, z in found)
    return Mark(label.text, points, label.color, is_distance=False, model=label.at.model)


def _write_length(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".") if value >= 1 else f"{value:.3g}"
    return f"{text} mm"


class Projection:
    """Where the points of the model are on the screen, in pixels from the top left corner."""

    def __init__(self, camera: tuple[_Vector, _Vector, _Vector], size: tuple[float, float]) -> None:
        """Take the position, the focal point, and the vertical direction of the camera."""
        self._eye, focal_point, view_up = camera
        self._forward = _normalize(_subtract(focal_point, self._eye))
        self._right = _normalize(_cross(self._forward, view_up))
        self._up = _cross(self._right, self._forward)
        self.width, self.height = size

    def find_place(self, point: _Vector) -> _Place | None:
        """Return the place of a point, or nothing if it is behind the camera."""
        gap = _subtract(point, self._eye)
        depth = _dot(gap, self._forward)
        if depth <= 0:
            return None
        scale = self.height / 2 / math.tan(_VIEW_ANGLE / 2) / depth
        return (
            self.width / 2 + _dot(gap, self._right) * scale,
            self.height / 2 - _dot(gap, self._up) * scale,
        )

    def looks_along(self, direction: _Vector, point: _Vector) -> bool:
        """Tell whether a direction goes away from the camera."""
        return _dot(direction, _normalize(_subtract(point, self._eye))) > _AWAY

    def shows(self, place: _Place) -> bool:
        return 0 <= place[0] <= self.width and 0 <= place[1] <= self.height

    def clip(self, start: _Place, end: _Place) -> tuple[_Place, _Place] | None:
        """Return the part of a line that is in the view."""
        return Box(0, 0, self.width, self.height).clip(start, end)


class Box(NamedTuple):
    """The frame of a text on the screen."""

    left: float
    top: float
    width: float
    height: float

    @property
    def center(self) -> _Place:
        return self.left + self.width / 2, self.top + self.height / 2

    def find_side(self, start: _Place) -> _Place:
        """Return where a line from outside to the center enters the frame."""
        x, y = self.center
        length = math.dist(start, (x, y))
        share = min(self.measure_along(start, (x, y)) / 2 / length, 1.0) if length else 1.0
        return x + (start[0] - x) * share, y + (start[1] - y) * share

    def measure_along(self, start: _Place, end: _Place) -> float:
        """Return what the frame hides of a line through its center."""
        x, y = abs(end[0] - start[0]), abs(end[1] - start[1])
        length = math.hypot(x, y)
        return length * min(self.width / x if x else math.inf, self.height / y if y else math.inf)

    def grow(self, width: float, height: float) -> Box:
        """Add a space on each side."""
        return Box(
            self.left - width, self.top - height, self.width + 2 * width, self.height + 2 * height
        )

    def clip(self, start: _Place, end: _Place) -> tuple[_Place, _Place] | None:
        """Return the part of a line that is in the frame."""
        right, bottom = self.left + self.width, self.top + self.height
        if (
            max(start[0], end[0]) < self.left
            or min(start[0], end[0]) > right
            or max(start[1], end[1]) < self.top
            or min(start[1], end[1]) > bottom
        ):
            return None
        first, last = 0.0, 1.0
        x, y = end[0] - start[0], end[1] - start[1]
        for from_, step, low, high in (
            (start[0], x, self.left, right),
            (start[1], y, self.top, bottom),
        ):
            if step != 0:
                near, far = sorted(((low - from_) / step, (high - from_) / step))
                first, last = max(first, near), min(last, far)
        if first > last:
            return None
        return (
            (start[0] + x * first, start[1] + y * first),
            (start[0] + x * last, start[1] + y * last),
        )


class Dimension(NamedTuple):
    """The drawing of a distance: a line between two arrows, beside the two points."""

    #: where the line starts and ends
    line: tuple[_Place, _Place]
    #: from each point to beyond the line, or nothing if the line joins the points themselves
    extensions: tuple[tuple[_Place, _Place], ...]
    #: whether the arrows are outside of the line, which is too short for them
    has_outer_arrows: bool


class PlacedLabel(NamedTuple):
    """What to draw for a label: a text in its frame, and its lines."""

    text: str
    color: str | None
    box: Box
    #: the places of the points of the model: one, or the two ends of a distance
    dots: tuple[_Place, ...]
    #: where the line to the text starts, or ``None`` if the text is on the line of a distance
    source: _Place | None
    dimension: Dimension | None = None
    #: whether a part hides the point
    is_hidden: bool = False


class Shape(NamedTuple):
    """The box around the model, which the lines of the distances leave."""

    low: _Vector
    high: _Vector


def place_labels(
    marks: Sequence[tuple[Mark, tuple[float, float], bool]],
    projection: Projection,
    shape: Shape | None,
) -> list[PlacedLabel]:
    """Choose the places of the texts so that they do not cover each other.

    Each label comes with the size of its text, and whether a part hides its point. A label whose
    point is not in the view is left out. The first labels choose first.
    """
    placed: list[PlacedLabel] = []
    # Each text that can move, and where its line starts
    beside: list[tuple[PlacedLabel, _Place]] = []
    for mark, size, is_hidden in marks:
        places = (projection.find_place(point) for point in mark.points)
        dots = tuple(place for place in places if place is not None)
        source = next(iter(dots), None)
        if source is None or len(dots) < len(mark.points):
            continue
        dimension = None
        shown = (source, source) if projection.shows(source) else None
        if len(dots) > 1 and mark.points[0] != mark.points[-1]:
            dimension = _find_dimension(mark.points, (dots[0], dots[-1]), projection, shape)
            shown = projection.clip(*dimension.line)
            is_hidden = False  # noqa: PLW2901  # The lines show where the points are.
        if shown is None:
            continue
        source = _find_middle(*shown)
        box = Box(source[0] - size[0] / 2, source[1] - size[1] / 2, *size)
        label = PlacedLabel(mark.text, mark.color, box, dots, None, dimension, is_hidden)
        if dimension is not None and math.dist(*shown) > box.measure_along(*shown) + _ROOM:
            placed.append(label)  # These texts cannot move: place them first.
        else:
            beside.append((label, source))
    labels = [*placed, *(label for label, _source in beside)]
    dots_taken = [dot for label in labels for dot in label.dots]
    lines = [line for label in placed for line in _list_lines(label)]
    for label, source in beside:
        size = label.box.width, label.box.height
        near = _find_near(source, size, _Taken([other.box for other in placed], dots_taken, lines))
        box = _find_box(source, _list_boxes(source, size, projection), near)
        placed.append(label._replace(box=box, source=source))
        lines += _list_lines(placed[-1])
    return placed


def _find_middle(start: _Place, end: _Place) -> _Place:
    return (start[0] + end[0]) / 2, (start[1] + end[1]) / 2


def _find_dimension(
    points: tuple[_Vector, ...],
    dots: tuple[_Place, _Place],
    projection: Projection,
    shape: Shape | None,
) -> Dimension:
    """Find the line of a distance beside the model, on the side where it is the nearest.

    When this line is out of the view, such as after a zoom, it comes back toward the points.
    """
    sides = [] if shape is None else _list_sides(points, projection, shape)
    for side in sorted(sides, key=lambda side: side.length):
        for share in (1.0, 0.6, 0.3):
            line = side.find_line(share, projection)
            if line is not None and projection.shows(_find_middle(*line)):
                over = side.find_line(share + _OVER * max(share, 0.5), projection)
                near = side.find_line(0.0, projection)
                if over is not None and near is not None:
                    is_short = math.dist(*line) < 3 * ARROW_LENGTH
                    return Dimension(line, tuple(zip(near, over)), has_outer_arrows=is_short)
    return Dimension(dots, (), has_outer_arrows=False)


class _Side(NamedTuple):
    """A direction in which the line of a distance can leave the model."""

    points: tuple[_Vector, ...]
    #: from a point of the model to the line, at a right angle with the distance
    way: _Vector
    #: of this way on the screen, in pixels
    length: float

    def find_line(self, share: float, projection: Projection) -> tuple[_Place, _Place] | None:
        """Return the line at a share of the way from the points, if the camera sees it."""
        start, end = (
            projection.find_place(_add(point, _scale(self.way, share)))
            for point in (self.points[0], self.points[-1])
        )
        return None if start is None or end is None else (start, end)


def _list_sides(points: tuple[_Vector, ...], projection: Projection, shape: Shape) -> list[_Side]:
    along = _normalize(_subtract(points[-1], points[0]))
    margin = _MARGIN * math.dist(shape.low, shape.high)
    corners = [
        (x, y, z)
        for x in (shape.low[0], shape.high[0])
        for y in (shape.low[1], shape.high[1])
        for z in (shape.low[2], shape.high[2])
    ]
    sides: list[_Side] = []
    for axis in range(3):
        for sign in (-1.0, 1.0):
            vector = [0.0, 0.0, 0.0]
            vector[axis] = sign
            x, y, z = vector
            direction = _subtract((x, y, z), _scale(along, _dot((x, y, z), along)))
            if math.hypot(*direction) < _SKEW:
                continue  # almost along the distance
            direction = _normalize(direction)
            reach = max(_dot(_subtract(corner, points[0]), direction) for corner in corners)
            way = _scale(direction, max(reach, 0.0) + margin)
            side = _Side(points, way, 0.0)
            near, line = side.find_line(0.0, projection), side.find_line(1.0, projection)
            if near is None or line is None or not _is_open(near, line):
                continue
            length = math.dist(near[0], line[0])
            # On the other side of the model, the lines would seem to go through it.
            is_behind = projection.looks_along(direction, points[0])
            sides.append(side._replace(length=length * (3 if is_behind else 1)))
    return sides


def _is_open(near: tuple[_Place, _Place], line: tuple[_Place, _Place]) -> bool:
    """Tell whether the way and the line make an angle that the user can see."""
    way = line[0][0] - near[0][0], line[0][1] - near[0][1]
    along = line[1][0] - line[0][0], line[1][1] - line[0][1]
    lengths = math.hypot(*way) * math.hypot(*along)
    return lengths > 0 and abs(way[0] * along[1] - way[1] * along[0]) > _SKEW * lengths


class _Taken(NamedTuple):
    """What a new text must not cover."""

    boxes: Sequence[Box]
    dots: Sequence[_Place]
    lines: Sequence[tuple[_Place, _Place]]


def _find_near(source: _Place, size: tuple[float, float], taken: _Taken) -> _Taken:
    """Keep what a text can meet: it has many places to try, and a model can have many labels."""
    width, height = (_REACHES[-1] + side for side in size)
    area = Box(*source, 0, 0).grow(width, height)
    return _Taken(
        [box for box in taken.boxes if _overlap(area, [box])],
        [dot for dot in taken.dots if _overlap(area, [Box(*dot, 0, 0)])],
        [line for line in taken.lines if area.clip(*line) is not None],
    )


def _overlap(box: Box, others: Sequence[Box]) -> bool:
    """Tell whether a frame meets one of the others. It runs thousands of times for each picture."""
    left, top, width, height = box
    right, bottom = left + width, top + height
    for other_left, other_top, other_width, other_height in others:
        if (
            other_left < right
            and other_top < bottom
            and left < other_left + other_width
            and top < other_top + other_height
        ):
            return True
    return False


def _find_box(source: _Place, boxes: Iterator[Box], taken: _Taken) -> Box:
    """Choose the first frame that covers nothing, or the first one of all."""
    first = next(boxes)
    others = [box.grow(_GAP, _GAP) for box in taken.boxes]
    frames = [*others, *(Box(*dot, 0, 0).grow(_GAP, _GAP) for dot in taken.dots)]
    for box in chain([first], boxes):
        if _overlap(box, frames):
            continue
        center, wide = box.center, box.grow(_GAP, _GAP)
        if not (
            any(other.clip(source, center) for other in others)
            or any(wide.clip(start, end) for start, end in taken.lines)
        ):
            return box
    return first


def _list_lines(label: PlacedLabel) -> Iterator[tuple[_Place, _Place]]:
    if label.source is not None:
        yield label.source, label.box.center
    if label.dimension is not None:
        yield label.dimension.line
        yield from label.dimension.extensions


def _list_boxes(source: _Place, size: tuple[float, float], projection: Projection) -> Iterator[Box]:
    """Give the frames that a text can take in the view, the best first."""
    width, height = size
    out_x, out_y = source[0] - projection.width / 2, source[1] - projection.height / 2
    angle = math.atan2(out_y, out_x) if math.hypot(out_x, out_y) > 1 else -math.pi / 4
    for reach in _REACHES:
        for turn in _TURNS:
            x, y = math.cos(angle + turn), math.sin(angle + turn)
            # `reach` is the length of the line that shows, out of the frame.
            inside = min(
                width / 2 / abs(x) if x else math.inf, height / 2 / abs(y) if y else math.inf
            )
            left = source[0] + x * (reach + inside) - width / 2
            top = source[1] + y * (reach + inside) - height / 2
            yield Box(
                min(max(left, _GAP), max(projection.width - width - _GAP, 0)),
                min(max(top, _GAP), max(projection.height - height - _GAP, 0)),
                width,
                height,
            )


def _add(a: _Vector, b: _Vector) -> _Vector:
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


def _scale(vector: _Vector, factor: float) -> _Vector:
    return vector[0] * factor, vector[1] * factor, vector[2] * factor


def _subtract(a: _Vector, b: _Vector) -> _Vector:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _dot(a: _Vector, b: _Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: _Vector, b: _Vector) -> _Vector:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _normalize(vector: _Vector) -> _Vector:
    length = math.hypot(*vector)
    return vector[0] / length, vector[1] / length, vector[2] / length
