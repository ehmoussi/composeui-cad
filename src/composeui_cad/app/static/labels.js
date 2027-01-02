/* Draws the labels and the distances over the model of a `GeometryView`.

   It chooses the places of the texts as `_labels.py` does for Qt, which explains each rule: change
   both together. `tests/test_web_labels.py` compares them. The same code draws them over the page
   and in the saved image. */
(() => {
  /* as in `_labels.py`, in pixels for those on the screen */
  const REACHES = [44, 70, 100, 140, 190];
  const TURNS = [0, 25, -25, 50, -50, 80, -80, 115, -115, 150, -150]
    .map((turn) => turn * Math.PI / 180);
  const GAP = 4;
  const ARROW_LENGTH = 11;
  const ROOM = 2 * ARROW_LENGTH;
  const MARGIN = 0.04;
  const OVER = 0.08;
  const SKEW = 0.3;
  const AWAY = 0.1;
  /* as in `_label_layer.py` */
  const MARGIN_X = 7;
  const MARGIN_Y = 3;
  const LINE_WIDTH = 1.5;
  const EXTENSION_WIDTH = 1;
  const ARROW_WIDTH = 4;
  const DOT_RADIUS = 3.5;
  const END_RADIUS = 2.5;
  const HALO = 2.5;
  const HIDDEN_OPACITY = 0.6;
  const CORNER_RADIUS = 4;
  /* how much nearer than a point a face hides it, as a share of the way: the point is on a face */
  const SAME_DEPTH = 1e-5;
  /* how long each image can search for the points that the camera sees, in milliseconds */
  const SEARCH_TIME = 6;

  /* ---- vectors and places ---- */

  const add = (a, b) => a.map((value, axis) => value + b[axis]);
  const subtract = (a, b) => a.map((value, axis) => value - b[axis]);
  const scale = (a, factor) => a.map((value) => value * factor);
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const normalize = (a) => scale(a, 1 / Math.hypot(...a));
  const distance = (a, b) => Math.hypot(...subtract(a, b));
  const findMiddle = (start, end) => [(start[0] + end[0]) / 2, (start[1] + end[1]) / 2];

  /* ---- boxes: [left, top, width, height] ---- */

  const centerOf = ([left, top, width, height]) => [left + width / 2, top + height / 2];
  const grow = ([left, top, width, height], x, y = x) =>
    [left - x, top - y, width + 2 * x, height + 2 * y];

  /* what the box hides of a line through its center */
  function measureAlong(box, start, end) {
    const x = Math.abs(end[0] - start[0]);
    const y = Math.abs(end[1] - start[1]);
    const length = Math.hypot(x, y);
    return length * Math.min(x ? box[2] / x : Infinity, y ? box[3] / y : Infinity);
  }

  /* where a line from outside to the center enters the box */
  function findSide(box, start) {
    const center = centerOf(box);
    const length = distance(start, center);
    const share = length ? Math.min(measureAlong(box, start, center) / 2 / length, 1) : 1;
    return add(center, scale(subtract(start, center), share));
  }

  /* the part of a line that is in the box, or null. It runs thousands of times for each image, so
     it makes no list before it has a result */
  function clip(box, start, end) {
    let first = 0;
    let last = 1;
    for (let axis = 0; axis < 2; axis++) {
      const low = box[axis];
      const high = low + box[axis + 2];
      const from = start[axis];
      const to = end[axis];
      if ((from < low && to < low) || (from > high && to > high)) return null;
      if (from === to) continue;
      const a = (low - from) / (to - from);
      const b = (high - from) / (to - from);
      first = Math.max(first, Math.min(a, b));
      last = Math.min(last, Math.max(a, b));
    }
    if (first > last) return null;
    const way = subtract(end, start);
    return [add(start, scale(way, first)), add(start, scale(way, last))];
  }

  function overlaps(box, others) {
    const right = box[0] + box[2];
    const bottom = box[1] + box[3];
    return others.some((other) => other[0] < right && other[1] < bottom &&
      box[0] < other[0] + other[2] && box[1] < other[1] + other[3]);
  }

  /* ---- the places of the texts ---- */

  /* gives for each mark a box for its text, the dots, and the lines. `marks` have a `size`, the
     `points` to show, and `isHidden`. `view` has `find(point)`, which gives a place of the screen
     or null, `eye`, `width`, and `height`. `shape` is the lowest and the highest corner */
  function placeLabels(marks, view, shape) {
    const placed = []; // those of the distances cannot move: they come first
    const beside = [];
    const frame = [0, 0, view.width, view.height];
    for (const mark of marks) {
      const dots = mark.points.map(view.find);
      if (dots.includes(null)) continue;
      let isHidden = mark.isHidden;
      let dimension = null;
      let shown = isShown(view, dots[0]) ? [dots[0], dots[0]] : null;
      if (dots.length > 1 && distance(mark.points[0], mark.points[1]) > 0) {
        dimension = findDimension(mark.points, dots, view, shape);
        shown = clip(frame, ...dimension.line);
        isHidden = false; // the lines show where the points are
      }
      if (shown === null) continue;
      const source = findMiddle(...shown);
      const [width, height] = mark.size;
      const box = [source[0] - width / 2, source[1] - height / 2, width, height];
      const label = { mark, box, dots, source: null, dimension, isHidden };
      if (dimension !== null && distance(...shown) > measureAlong(box, ...shown) + ROOM) {
        placed.push(label);
      } else {
        beside.push({ label, source });
      }
    }
    const dots = [...placed, ...beside.map(({ label }) => label)].flatMap((label) => label.dots);
    const lines = placed.flatMap(listLines);
    for (const { label, source } of beside) {
      const taken = findNear(source, label.box, placed.map(({ box }) => box), dots, lines);
      label.box = findBox(source, listBoxes(source, label.box, view), taken);
      label.source = source;
      placed.push(label);
      lines.push(...listLines(label));
    }
    return placed;
  }

  const isShown = (view, [x, y]) => x >= 0 && x <= view.width && y >= 0 && y <= view.height;

  function findDimension(points, dots, view, shape) {
    const sides = shape === null ? [] : listSides(points, view, shape);
    for (const side of sides.sort((a, b) => a.length - b.length)) {
      for (const share of [1, 0.6, 0.3]) {
        const line = findLine(points, side.way, share, view);
        if (line === null || !isShown(view, findMiddle(...line))) continue;
        const over = findLine(points, side.way, share + OVER * Math.max(share, 0.5), view);
        const near = findLine(points, side.way, 0, view);
        if (over === null || near === null) continue;
        return {
          line, extensions: near.map((place, end) => [place, over[end]]),
          hasOuterArrows: distance(...line) < 3 * ARROW_LENGTH,
        };
      }
    }
    return { line: dots, extensions: [], hasOuterArrows: false };
  }

  function findLine(points, way, share, view) {
    const line = points.map((point) => view.find(add(point, scale(way, share))));
    return line.includes(null) ? null : line;
  }

  function listSides(points, view, [low, high]) {
    const along = normalize(subtract(points[1], points[0]));
    const margin = MARGIN * distance(low, high);
    const sides = [];
    for (const axis of [0, 1, 2]) {
      for (const sign of [-1, 1]) {
        const vector = [0, 0, 0];
        vector[axis] = sign;
        const direction = subtract(vector, scale(along, dot(vector, along)));
        if (Math.hypot(...direction) < SKEW) continue; // almost along the distance
        const out = normalize(direction);
        // the corner of the box that is the farthest in this direction
        const corner = out.map((value, place) => (value > 0 ? high : low)[place]);
        const reach = dot(subtract(corner, points[0]), out);
        const way = scale(out, Math.max(reach, 0) + margin);
        const near = findLine(points, way, 0, view);
        const line = findLine(points, way, 1, view);
        if (near === null || line === null || !isOpen(near, line)) continue;
        // on the other side of the model, the lines would seem to go through it
        const isBehind = dot(out, normalize(subtract(points[0], view.eye))) > AWAY;
        sides.push({ way, length: distance(near[0], line[0]) * (isBehind ? 3 : 1) });
      }
    }
    return sides;
  }

  /* whether the way and the line make an angle that the user can see */
  function isOpen(near, line) {
    const way = subtract(line[0], near[0]);
    const along = subtract(line[1], line[0]);
    const lengths = Math.hypot(...way) * Math.hypot(...along);
    return lengths > 0 && Math.abs(way[0] * along[1] - way[1] * along[0]) > SKEW * lengths;
  }

  /* what a text can meet: it has many places to try, and a model can have many labels */
  function findNear(source, [, , width, height], boxes, dots, lines) {
    const reach = REACHES[REACHES.length - 1];
    const area = grow([...source, 0, 0], reach + width, reach + height);
    return {
      boxes: boxes.filter((box) => overlaps(area, [box])),
      dots: dots.filter((place) => overlaps(area, [[...place, 0, 0]])),
      lines: lines.filter((line) => clip(area, ...line) !== null),
    };
  }

  /* the first box that covers nothing, or the first one of all */
  function findBox(source, boxes, taken) {
    const others = taken.boxes.map((box) => grow(box, GAP));
    const frames = [...others, ...taken.dots.map((place) => grow([...place, 0, 0], GAP))];
    let first = null;
    for (const box of boxes) {
      first ??= box;
      if (overlaps(box, frames)) continue;
      const center = centerOf(box);
      const wide = grow(box, GAP);
      if (!others.some((other) => clip(other, source, center) !== null) &&
          !taken.lines.some((line) => clip(wide, ...line) !== null)) return box;
    }
    return first;
  }

  function listLines({ source, box, dimension }) {
    const lines = source === null ? [] : [[source, centerOf(box)]];
    return dimension === null ? lines : [...lines, dimension.line, ...dimension.extensions];
  }

  /* the boxes that a text can take in the view, the best first */
  function* listBoxes(source, [, , width, height], view) {
    const x = source[0] - view.width / 2;
    const y = source[1] - view.height / 2;
    const angle = Math.hypot(x, y) > 1 ? Math.atan2(y, x) : -Math.PI / 4;
    const keep = (place, size, room) =>
      Math.min(Math.max(place, GAP), Math.max(room - size - GAP, 0));
    for (const reach of REACHES) {
      for (const turn of TURNS) {
        const outX = Math.cos(angle + turn);
        const outY = Math.sin(angle + turn);
        // `reach` is the length of the line that shows, out of the box
        const inside = Math.min(
          outX ? width / 2 / Math.abs(outX) : Infinity,
          outY ? height / 2 / Math.abs(outY) : Infinity);
        yield [
          keep(source[0] + outX * (reach + inside) - width / 2, width, view.width),
          keep(source[1] + outY * (reach + inside) - height / 2, height, view.height),
          width, height,
        ];
      }
    }
  }

  /* ---- what hides a point ---- */

  /* the opaque faces, each with its box: most boxes are not on the way to a point, so a search
     reads few triangles */
  class Walls {
    constructor(points, { triangles, starts }, nearestTriangle) {
      this.points = points;
      this.nearestTriangle = nearestTriangle;
      this.last = -1; // the face that hides a point often hides the next one too
      this.faces = [];
      for (let face = 0; face + 1 < starts.length; face++) {
        if (starts[face] === starts[face + 1]) continue;
        const corners = triangles.subarray(3 * starts[face], 3 * starts[face + 1]);
        const box = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
        for (const corner of corners) {
          for (let axis = 0; axis < 3; axis++) {
            const value = points[3 * corner + axis];
            if (value < box[axis]) box[axis] = value;
            if (value > box[axis + 3]) box[axis + 3] = value;
          }
        }
        this.faces.push({ corners, box });
      }
    }

    hides(eye, point) {
      const way = subtract(point, eye);
      const isOnWay = (face) => this.meets(this.faces[face].box, eye, way) &&
        this.isCrossed(this.faces[face].corners, eye, way);
      if (this.last >= 0 && isOnWay(this.last)) return true;
      this.last = this.faces.findIndex((_, face) => isOnWay(face));
      return this.last >= 0;
    }

    /* whether the way from the eye to the point goes through a box */
    meets(box, eye, way) {
      let first = 0;
      let last = 1;
      for (let axis = 0; axis < 3; axis++) {
        if (way[axis] === 0) {
          if (eye[axis] < box[axis] || eye[axis] > box[axis + 3]) return false;
          continue;
        }
        const a = (box[axis] - eye[axis]) / way[axis];
        const b = (box[axis + 3] - eye[axis]) / way[axis];
        first = Math.max(first, Math.min(a, b));
        last = Math.min(last, Math.max(a, b));
      }
      return first <= last;
    }

    isCrossed(corners, eye, way) {
      const hit = this.nearestTriangle(this.points, corners, { from: eye, toward: way, near: 0 });
      return hit !== null && hit.depth < 1 - SAME_DEPTH;
    }
  }

  /* ---- the drawing ---- */

  /* draws the labels placed, the hidden ones under the others, and the texts over all the lines */
  function paint(context, placed, { background, ink, font }) {
    const labels = [...placed].sort((a, b) => b.isHidden - a.isHidden);
    context.save();
    context.font = font;
    context.textAlign = "center";
    context.textBaseline = "alphabetic";
    context.lineCap = "square";
    context.lineJoin = "bevel"; // a sharp corner would make the arrows longer
    for (const draw of [paintLines, paintText]) {
      for (const label of labels) {
        context.globalAlpha = label.isHidden ? HIDDEN_OPACITY : 1;
        draw(context, label, { background, ink, color: label.mark.color ?? ink });
      }
    }
    context.restore();
  }

  function paintLine(context, [start, end], width) {
    context.lineWidth = width;
    context.beginPath();
    context.moveTo(...start);
    context.lineTo(...end);
    context.stroke();
  }

  /* each line has one of the background's color around it, so that it shows on each part */
  function paintLines(context, { box, dots, source, dimension, isHidden }, { background, color }) {
    for (const [ink, more] of [[background, isHidden ? 0 : HALO], [color, 0]]) {
      context.strokeStyle = ink;
      context.fillStyle = ink;
      if (source !== null) {
        paintLine(context, [source, findSide(box, source)], LINE_WIDTH + more);
      }
      if (dimension !== null) paintDimension(context, dimension, more);
      const radius = (dimension === null ? DOT_RADIUS : END_RADIUS) + more / 2;
      for (const place of dots) {
        context.beginPath();
        context.arc(...place, radius, 0, 2 * Math.PI);
        context.fill();
      }
    }
  }

  function paintDimension(context, { line, extensions, hasOuterArrows }, more) {
    extensions.forEach((extension) => paintLine(context, extension, EXTENSION_WIDTH + more));
    const [start, end] = line;
    const length = distance(start, end);
    if (length === 0) return; // the camera looks along the distance
    const along = scale(subtract(end, start), (hasOuterArrows ? -1 : 1) / length);
    if (hasOuterArrows) {
      const out = scale(along, 2 * ARROW_LENGTH);
      paintLine(context, [start, add(start, out)], LINE_WIDTH + more);
      paintLine(context, [end, subtract(end, out)], LINE_WIDTH + more);
    }
    paintLine(context, line, LINE_WIDTH + more);
    const across = [-along[1] * ARROW_WIDTH, along[0] * ARROW_WIDTH];
    for (const [tip, back] of [
      [start, scale(along, ARROW_LENGTH)], [end, scale(along, -ARROW_LENGTH)]]) {
      context.beginPath();
      context.moveTo(...tip);
      context.lineTo(...add(add(tip, back), across));
      context.lineTo(...subtract(add(tip, back), across));
      context.closePath();
      context.fill();
      if (more > 0) {
        context.lineWidth = more;
        context.stroke();
      }
    }
  }

  function paintText(context, { mark, box }, { background, ink, color }) {
    context.beginPath();
    context.roundRect(...box, CORNER_RADIUS);
    context.fillStyle = background;
    context.fill();
    context.strokeStyle = color;
    context.lineWidth = 1;
    context.stroke();
    context.fillStyle = ink;
    mark.lines.forEach((line, place) => {
      context.fillText(
        line, box[0] + box[2] / 2, box[1] + MARGIN_Y + place * mark.lineHeight + mark.ascent);
    });
  }

  /* ---- the labels of a view ---- */

  class Labels {
    constructor(view) {
      this.view = view; // it gives `scene`, `scenes`, and `element`
      this.canvas = null;
      this.marks = [];
      this.faces = null; // those of `setFaces`
      this.camera = null; // the one of the last drawing
      this.sight = ""; // the camera for which the marks know what hides them
      this.next = 0; // the mark from which the next search starts
      this.frame = 0;
      this.font = "";
      // a text measured before the font of the page came has another size
      document.fonts.ready.then(() => {
        this.font = "";
        if (this.canvas !== null) this.draw();
      });
    }

    /* shows these labels instead of the others */
    setMarks(marks) {
      this.marks = marks.map((mark) => ({
        ...mark, lines: mark.text.split("\n"),
        visible: 0, isHidden: false, // what the last search found
        isKnown: false, next: 0, sight: "", // and where the one that runs is
      }));
      this.font = "";
    }

    /* follows another image of the model. `faces` has its `points`, which count from the same place
       as those of the labels, the faces that it shows, `seen`, and those that hide a label,
       `opaque`. It keeps what is found in them. Each label shows as before until its search ends */
    setFaces(faces) {
      if (this.marks.some((mark) => mark.isDistance)) {
        faces.shape ??= findBounds(faces.points, faces.seen.triangles);
      }
      if (this.marks.some((mark) => !mark.isDistance)) {
        faces.walls ??= new Walls(faces.points, faces.opaque, this.view.scenes.nearestTriangle);
      }
      this.faces = faces;
      for (const mark of this.marks) Object.assign(mark, { isKnown: false, next: 0, sight: "" });
    }

    remove() {
      cancelAnimationFrame(this.frame);
      this.marks = [];
    }

    /* follows an image of the scene */
    draw() {
      cancelAnimationFrame(this.frame);
      if (this.marks.length === 0) {
        this.canvas?.remove();
        this.canvas = null;
        return;
      }
      const { clientWidth: width, clientHeight: height } = this.view.element;
      if (width === 0 || height === 0) return;
      if (this.canvas === null) {
        this.canvas = document.createElement("canvas");
        this.canvas.style.cssText = "position: absolute; inset: 0; width: 100%; height: 100%";
        this.view.scene.overlay().appendChild(this.canvas);
      }
      const ratio = window.devicePixelRatio || 1;
      this.canvas.width = Math.round(width * ratio); // it also clears the canvas
      this.canvas.height = Math.round(height * ratio);
      this.camera = this.view.scene.camera();
      const isDone = this.search(performance.now() + SEARCH_TIME);
      const context = this.canvas.getContext("2d");
      context.scale(ratio, ratio);
      const { color } = getComputedStyle(this.view.element);
      this.paint(context, color);
      if (isDone) return;
      this.frame = requestAnimationFrame(() => {
        // after a move of the camera, the scene draws in this same frame, then the labels
        if (this.view.scene.camera() === this.camera) this.draw();
      });
    }

    /* draws them in the saved image, in the page's pixels */
    drawOver(context) {
      this.search(Infinity);
      this.paint(context, context.fillStyle); // the ink of the image, which ComposeUI sets
    }

    paint(context, ink) {
      const { clientWidth: width, clientHeight: height } = this.view.element;
      const { scene } = this.view;
      this.measure(context);
      const eye = scene.camera().position;
      const find = (point) => {
        const spot = scene.spotAt(point);
        return spot === null ? null : [spot.x, spot.y];
      };
      const marks = this.marks.map((mark) => ({
        ...mark, points: mark.isDistance ? mark.points : [mark.points[mark.visible]],
      }));
      paint(context, placeLabels(marks, { find, eye, width, height }, this.faces.shape ?? null), {
        ink, background: `rgb(${this.view.background.join(",")})`, font: this.font,
      });
    }

    /* the sizes of the texts, in the font of the page */
    measure(context) {
      const { fontSize, fontFamily } = getComputedStyle(this.view.element);
      const font = `${fontSize} ${fontFamily}`;
      if (font === this.font) return;
      this.font = font;
      context.save();
      context.font = font;
      context.textBaseline = "alphabetic"; // the image that ComposeUI saves has another one
      for (const mark of this.marks) {
        const sizes = mark.lines.map((line) => context.measureText(line));
        const { fontBoundingBoxAscent, fontBoundingBoxDescent } = sizes[0];
        mark.ascent = fontBoundingBoxAscent;
        mark.lineHeight = fontBoundingBoxAscent + fontBoundingBoxDescent;
        mark.size = [
          Math.max(...sizes.map(({ width }) => width)) + 2 * MARGIN_X,
          mark.lineHeight * mark.lines.length + 2 * MARGIN_Y,
        ];
      }
      context.restore();
    }

    /* finds the first point of each label that the camera sees, until this time. Returns whether
       it is done: the labels keep what they had until then. The next call continues, also in the
       middle of a label. If the camera moved since its first point, its search starts again later:
       in a drag, each label thus still gets its turn */
    search(end) {
      const { position, focalPoint } = this.view.scene.camera();
      const sight = [...position, ...focalPoint].join(",");
      if (sight !== this.sight) {
        this.sight = sight;
        this.marks.forEach((mark) => { mark.isKnown = false; });
      }
      // a label whose search is not done with this camera: twice each at most
      for (let left = 2 * this.marks.length; left > 0; left--) {
        const mark = this.marks[this.next % this.marks.length];
        if (!mark.isKnown && !mark.isDistance) {
          if (mark.next === 0) mark.sight = sight;
          let isSeen = false;
          while (!isSeen && mark.next < mark.points.length) {
            if (performance.now() > end) return false;
            isSeen = !this.faces.walls.hides(position, mark.points[mark.next]);
            mark.next += 1;
          }
          mark.visible = isSeen ? mark.next - 1 : 0;
          mark.isHidden = !isSeen;
          mark.isKnown = mark.sight === sight;
          mark.next = 0;
        }
        this.next = (this.next + 1) % this.marks.length;
      }
      return true;
    }
  }

  /* the lowest and the highest corner of these triangles, or null without one */
  function findBounds(points, triangles) {
    const low = [Infinity, Infinity, Infinity];
    const high = [-Infinity, -Infinity, -Infinity];
    for (const corner of triangles) {
      for (let axis = 0; axis < 3; axis++) {
        const value = points[3 * corner + axis];
        if (value < low[axis]) low[axis] = value;
        if (value > high[axis]) high[axis] = value;
      }
    }
    return triangles.length === 0 ? null : [low, high];
  }

  window.ComposeUICad = { Labels };
})();
