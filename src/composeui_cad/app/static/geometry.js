/* Draws the model of each `GeometryView` of the page, with the 3D scenes of ComposeUI.

   The server renders an element with the style and the camera as JSON (`WebGeometryRenderer`), and
   gives the data of the model (`_display_data.py`), of the groups, and of the labels at addresses
   of their own. `labels.js` draws the labels.
   Each answer of the server can replace the element: the scene then moves into the new one. */
(() => {
  const { ComposeUI, ComposeUICad } = window;

  /* how near an edge or a vertex is to the pointer when it wins over the face, in pixels */
  const REACH = 5;
  /* how much farther than a face a point still shows, as a share of its distance: the lines lie
     exactly on the triangles, but for the rounding of 32-bit numbers */
  const SAME_DEPTH = 1e-5;
  /* how much nearer a camera can be that did not zoom: each turn rounds its place */
  const TURN_ROUNDING = 1e-3;
  /* two places nearer than this on the screen are the same, in pixels */
  const SAME_PLACE = 0.5;
  /* an edge of a group is wider than the others, and a vertex is a larger disk */
  const MARK_WIDTH_SHARE = 3;
  const MARK_SIZE_SHARE = 7;
  /* the user's moves post the camera once they stop for this long, in milliseconds */
  const POST_DELAY = 150;
  /* how long to wait before a second request, and how many times; each wait is twice the last */
  const RETRY_DELAY = 500;
  const MAX_RETRIES = 4;

  /* each widget's view, by the id of the widget */
  /** @type {Map<string, View>} */
  const views = new Map();

  /* ---- the data ---- */

  /* reads the bytes of `encode_model`: the lists follow each other in the same order */
  /** @param {ArrayBuffer} buffer @param {Scenes} scenes @returns {CadModel} */
  function readModel(buffer, scenes) {
    const header = new DataView(buffer);
    /** @param {number} place */
    const count = (place) => header.getUint32(24 + 4 * place, true);
    const [points, triangles, faces, edgePoints] = [count(0), count(1), count(2), count(3)];
    const [edges, vertices, edgeFaces, vertexFaces] = [count(4), count(5), count(6), count(7)];
    let at = 56;
    /**
     * @template {Float32Array | Uint32Array | Int16Array} T
     * @param {new (length: number) => T} Type @param {number} rows @param {number} width
     */
    const unpack = (Type, rows, width = 1) => {
      const list = scenes.unpackRows(Type, buffer, at, rows, width);
      at += list.byteLength;
      return list;
    };
    /* a copy, so that nothing keeps the packed bytes of the other lists */
    /** @param {number} length */
    const copy = (length) => new Uint8Array(buffer.slice(at, at += length));
    return {
      middle: [header.getFloat64(0, true), header.getFloat64(8, true), header.getFloat64(16, true)],
      faceCount: faces, edgeCount: edges, vertexCount: vertices,
      points: unpack(Float32Array, points, 3),
      triangles: unpack(Uint32Array, triangles, 3),
      faceStarts: unpack(Uint32Array, faces + 1),
      edgePoints: unpack(Float32Array, edgePoints, 3),
      edgeStarts: unpack(Uint32Array, edges + 1),
      edgeFaces: unpack(Uint32Array, edgeFaces),
      edgeFaceStarts: unpack(Uint32Array, edges + 1),
      vertices: unpack(Float32Array, vertices, 3),
      vertexFaces: unpack(Uint32Array, vertexFaces),
      vertexFaceStarts: unpack(Uint32Array, vertices + 1),
      vertexStarts: Uint32Array.from({ length: vertices + 1 }, (_, place) => place),
      normals: unpack(Int16Array, points, 3),
      faceColors: copy(4 * faces),
      smoothEdges: copy(edges),
    };
  }

  /* reads the bytes of `encode_groups` */
  /** @param {ArrayBuffer} buffer @returns {CadGroups} */
  function readGroups(buffer) {
    const numbers = new Uint32Array(buffer);
    let at = 4;
    /* for the faces, the edges, or the vertices: the items, then the group of each one */
    /** @param {number} place @returns {Map<number, number>} */
    const read = (place) => {
      const count = numbers[place] ?? 0;
      const items = numbers.subarray(at, at + count);
      const groups = numbers.subarray(at + count, at + 2 * count);
      at += 2 * count;
      return new Map(Array.from(items, (item, rank) => [item, groups[rank] ?? 0]));
    };
    return {
      colorsFaces: numbers[0] === 1, faces: read(1), edges: read(2), vertices: read(3),
    };
  }
  /** @type {CadGroups} */
  const NO_GROUPS = { colorsFaces: false, faces: new Map(), edges: new Map(), vertices: new Map() };

  /* reads the JSON of `_encode_labels` */
  /** @param {ArrayBuffer} buffer @returns {CadMark[]} */
  function readLabels(buffer) {
    return JSON.parse(new TextDecoder().decode(buffer));
  }

  /* a list that one address gives. `name` is the one of the JSON, `value` what came for it */
  /** @template T */
  class Load {
    /* without a value to use after a failure, `fallback`, the view fails */
    /**
     * @param {View} view @param {string} route @param {(buffer: ArrayBuffer) => T} read
     * @param {T | null} fallback
     */
    constructor(view, route, read, fallback = null) {
      this.view = view;
      this.route = route;
      this.read = read;
      this.fallback = fallback;
      /** @type {string | null} */
      this.name = null;
      /** @type {T | null} */
      this.value = null;
      this.retries = 0;
      this.timer = 0;
      this.hasFailed = false;
      /** @type {AbortController | undefined} */
      this.request = undefined;
    }

    /** @param {string | null} name */
    want(name) {
      if (name === this.name) return;
      this.stop();
      this.name = name;
      this.value = null;
      this.retries = 0;
      this.hasFailed = false;
      if (name !== null) this.ask();
    }

    get isReady() {
      return this.name === null || this.value !== null;
    }

    stop() {
      clearTimeout(this.timer);
      this.request?.abort();
      this.request = undefined;
    }

    async ask() {
      const request = this.request = new AbortController();
      try {
        const answer = await ComposeUI.fetch(
          `${this.view.address}/data/${this.route}?version=${this.name}`, request.signal);
        // 204: the view shows another model already, and the answer that says so is on its way. If
        // it never comes, the page asks for it, and for this data in case the view is back to it
        if (answer.status === 204) {
          this.retry(request, () => { this.view.askAgain(); this.ask(); });
          return;
        }
        if (!answer.ok) throw new Error(`The server answers ${answer.status}`);
        const value = this.read(await answer.arrayBuffer());
        if (this.request !== request) return; // another one is wanted since
        this.value = value;
        this.view.show();
      } catch (error) {
        if (this.request === request) console.error(error); // else this data is not wanted anymore
        this.retry(request, () => this.ask());
      }
    }

    /** @param {AbortController} request @param {() => void} again */
    retry(request, again) {
      if (this.request !== request) return;
      if (this.retries === MAX_RETRIES && this.fallback !== null) {
        console.error(`The page has no ${this.route}: the server did not give them`);
        this.value = this.fallback;
        this.view.show();
        return;
      }
      if (this.retries === MAX_RETRIES) {
        this.hasFailed = true;
        this.view.fail("data");
        return;
      }
      this.timer = window.setTimeout(again, RETRY_DELAY * 2 ** this.retries);
      this.retries += 1;
    }
  }

  /* ---- what the user points at ---- */

  /** @param {SceneVector} a @param {SceneVector} b */
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

  /* the place of the last start that is not after `place` */
  /**
   * @param {any} starts a Uint32Array: a type would ask for a check at each number
   * @param {number} place
   */
  function findItem(starts, place) {
    let low = 0;
    let high = starts.length - 1;
    while (high - low > 1) {
      const half = (low + high) >> 1;
      if (starts[half] <= place) low = half;
      else high = half;
    }
    return low;
  }

  /* the lines within reach of the pointer, each at its nearest place, the nearest one first. A line
     goes from the point `starts[n]` to the one before `starts[n + 1]`; one point alone is a dot.
     This reads each point at each rest of the mouse, so it makes no object for the far ones */
  /**
   * @param {any} points a Float32Array
   * @param {any} starts a Uint32Array: a type would ask for a check at each number
   * @param {(item: number) => boolean} isShown
   * @param {SceneRay} ray
   */
  function findNear(points, starts, isShown, ray) {
    const [fx, fy, fz] = ray.from;
    const [[sx, sy, sz], [rx, ry, rz], [ux, uy, uz]] = [ray.sight, ray.right, ray.up];
    const across = dot(ray.toward, ray.right);
    const above = dot(ray.toward, ray.up);
    const { near, pixel } = ray;
    const found = [];
    for (let item = 0; item + 1 < starts.length; item++) {
      let best = REACH * REACH;
      /** @type {{ x: number, y: number, depth: number } | null} */
      let place = null; // the best one, from the pointer in pixels, and its depth
      let lastX = 0;
      let lastY = 0;
      let lastDepth = -1; // behind the camera
      for (let at = starts[item]; at < starts[item + 1]; at++) {
        const x = points[3 * at] - fx;
        const y = points[3 * at + 1] - fy;
        const z = points[3 * at + 2] - fz;
        const depth = x * sx + y * sy + z * sz;
        const right = x * rx + y * ry + z * rz - depth * across;
        const up = x * ux + y * uy + z * uz - depth * above;
        const isFirst = at === starts[item];
        // the segment from the last point, cut where the image starts
        let [ax, ay, a] = [lastX, lastY, lastDepth];
        let [bx, by, b] = [right, up, depth];
        [lastX, lastY, lastDepth] = [right, up, depth];
        if (isFirst) [ax, ay, a] = [bx, by, b];
        if (a < near && b < near) continue;
        if (a < near) {
          const share = (near - a) / (b - a);
          [ax, ay, a] = [ax + share * (bx - ax), ay + share * (by - ay), near];
        } else if (b < near) {
          const share = (near - b) / (a - b);
          [bx, by, b] = [bx + share * (ax - bx), by + share * (ay - by), near];
        }
        const startX = ax / a / pixel;
        const startY = ay / a / pixel;
        const wayX = bx / b / pixel - startX;
        const wayY = by / b / pixel - startY;
        const length = wayX * wayX + wayY * wayY;
        const share = length > 0
          ? Math.min(1, Math.max(0, -(startX * wayX + startY * wayY) / length)) : 0;
        const gapX = startX + share * wayX;
        const gapY = startY + share * wayY;
        const gap = gapX * gapX + gapY * gapY;
        if (gap > best || (gap === best && place !== null)) continue;
        best = gap;
        place = { x: gapX * pixel, y: gapY * pixel, depth: 1 / ((1 - share) / a + share / b) };
      }
      if (place === null || !isShown(item)) continue;
      const { x, y, depth } = place;
      const [wx, wy, wz] = ray.toward;
      /** @type {SceneVector} */
      const toward = [wx + x * rx + y * ux, wy + x * ry + y * uy, wz + x * rz + y * uz];
      found.push({ item, depth, toward, step: Math.floor(Math.sqrt(best) / SAME_PLACE) });
    }
    // as in Qt: of two at the same place of the screen, the one in front comes first
    return found.sort((a, b) => a.step - b.step || a.depth - b.depth || a.item - b.item);
  }

  /* the triangles that can hide a place within reach of the pointer: many edges can be there, and
     each one searches only in these */
  /**
   * @param {any} points a Float32Array
   * @param {any} triangles a Uint32Array: a type would ask for a check at each number
   * @param {SceneRay} ray
   */
  function findTriangles(points, triangles, ray) {
    const reach = REACH * ray.pixel;
    const [fx, fy, fz] = ray.from;
    const [[sx, sy, sz], [rx, ry, rz], [ux, uy, uz]] = [ray.sight, ray.right, ray.up];
    const across = dot(ray.toward, ray.right);
    const above = dot(ray.toward, ray.up);
    const found = [];
    for (let first = 0; first < triangles.length; first += 3) {
      let sides = 15; // a bit for each side of the square that has all the corners beyond it
      for (let corner = first; corner < first + 3; corner++) {
        const at = 3 * triangles[corner];
        const x = points[at] - fx;
        const y = points[at + 1] - fy;
        const z = points[at + 2] - fz;
        const depth = x * sx + y * sy + z * sz;
        const right = x * rx + y * ry + z * rz - depth * across;
        const up = x * ux + y * uy + z * uz - depth * above;
        const limit = reach * depth;
        sides &= (right > limit ? 1 : 0) | (right < -limit ? 2 : 0) |
          (up > limit ? 4 : 0) | (up < -limit ? 8 : 0);
      }
      if (sides === 0) found.push(triangles[first], triangles[first + 1], triangles[first + 2]);
    }
    return Uint32Array.from(found);
  }

  /* the center of gravity of the surface, as in the Qt view: the one of the box can be far from the
     matter. Null without a surface */
  /**
   * @param {any} points a Float32Array
   * @param {any} triangles a Uint32Array: a type would ask for a check at each number
   * @returns {SceneVector | null}
   */
  function findCenter(points, triangles) {
    let [x, y, z] = [0, 0, 0];
    let weight = 0;
    for (let first = 0; first < triangles.length; first += 3) {
      const a = 3 * triangles[first];
      const b = 3 * triangles[first + 1];
      const c = 3 * triangles[first + 2];
      const ux = points[b] - points[a];
      const uy = points[b + 1] - points[a + 1];
      const uz = points[b + 2] - points[a + 2];
      const vx = points[c] - points[a];
      const vy = points[c + 1] - points[a + 1];
      const vz = points[c + 2] - points[a + 2];
      const area = Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx);
      x += area * (points[a] + points[b] + points[c]) / 3;
      y += area * (points[a + 1] + points[b + 1] + points[c + 1]) / 3;
      z += area * (points[a + 2] + points[b + 2] + points[c + 2]) / 3;
      weight += area;
    }
    return weight > 0 ? [x / weight, y / weight, z / weight] : null;
  }

  /* whether the view shows all these triangles. `ray` goes through its middle */
  /**
   * @param {any} points a Float32Array: a type would ask for a check at each number
   * @param {Uint32Array} triangles
   * @param {SceneRay} ray
   * @param {number} width
   * @param {number} height
   */
  function isWhole(points, triangles, ray, width, height) {
    const [fx, fy, fz] = ray.from;
    const [[sx, sy, sz], [rx, ry, rz], [ux, uy, uz]] = [ray.sight, ray.right, ray.up];
    const across = width / 2 * ray.pixel;
    const above = height / 2 * ray.pixel;
    return triangles.every((corner) => {
      const x = points[3 * corner] - fx;
      const y = points[3 * corner + 1] - fy;
      const z = points[3 * corner + 2] - fz;
      const depth = x * sx + y * sy + z * sz; // negative behind the camera, so outside
      return Math.abs(x * rx + y * ry + z * rz) <= across * depth &&
        Math.abs(x * ux + y * uy + z * uz) <= above * depth;
    });
  }

  /* ---- a view ---- */

  class View {
    /** @param {HTMLElement} element @param {Scenes} scenes @param {ComposeUICad} parts */
    constructor(element, scenes, { Labels }) {
      this.id = nameWidget(element);
      this.address = `/_composeui/widget/${this.id}`;
      this.scenes = scenes;
      this.model = new Load(this, "model", (buffer) => readModel(buffer, scenes));
      this.groups = new Load(this, "groups", readGroups);
      this.labels = new Load(this, "labels", readLabels, []); // without them, the model still shows
      /** @type {number[]} */
      this.background = [255, 255, 255]; // until `dress`
      this.layer = new Labels(this);
      /** @type {CadShape[]} */
      this.shapes = [];
      /** @type {CadPoints | null} */
      this.points = null; // those that the shapes share
      /** @type {CadDrawn | null} */
      this.drawn = null; // the data and the JSON of the image
      /** @type {SceneVector} */
      this.middle = [0, 0, 0];
      /** @type {string | null} */
      this.camera = null; // what names the camera shown
      this.isFitted = false;
      /** @type {{ name: string, depth: number } | null} */
      this.whole = null; // how far the middle was when a turn last started with the whole model
      this.isMoving = false; // the user moved the camera, and the server does not know it yet
      this.timer = 0;
      this.element = element;
      this.spec = readSpec(element);
      this.moves = this.spec.move;
      this.scene = scenes.create(element, {
        ambient: this.spec.ambient, lamp: this.spec.lamp, hasMiddlePan: true,
      }, {
        moveStarted: () => { this.isFitted = false; this.isMoving = true; },
        moved: () => this.postCamera(),
        clicked: (x, y) => this.click(x, y),
        textAt: (x, y, signal) => this.writeText(x, y, signal),
        pivotAt: (x, y) => this.findPivot(x, y),
        resized: () => { if (this.isFitted) this.placeCamera(); },
        themed: () => { this.dress(); this.scene.draw(); },
        // it also draws while `create` runs, before the scene is there
        drawn: () => { if (this.scene !== undefined) this.layer.draw(); },
      });
      this.dress(); // the background alone, until the data comes
      this.take(element);
    }

    /* the first element of the widget, or the one that replaces it */
    /** @param {HTMLElement} element */
    take(element) {
      if (element !== this.element) {
        this.element = element;
        this.scene.moveInto(element);
      }
      this.spec = readSpec(element);
      const isOther = this.model.name !== null && this.spec.model !== this.model.name;
      const { spec, scene } = this;
      findPart(element, "[data-geometry-save]").onclick = () => this.saveImage();
      scene.setEnabled(spec.enabled);
      scene.setVertical({ up: spec.up, back: spec.back });
      scene.showAxes(spec.axis_colors);
      if (!spec.enabled || isOther) { // a move of the last model is not one of the new model
        clearTimeout(this.timer);
        if (this.isMoving) this.camera = null; // the move is lost: the server's camera counts
        this.isMoving = false;
      } else if (spec.move === this.moves && !scene.isMoving()) {
        this.isMoving = false;
      }
      this.model.want(spec.model);
      this.groups.want(spec.groups);
      this.labels.want(spec.labels);
      if (this.model.hasFailed || this.groups.hasFailed) this.fail("data");
      this.show();
      scene.restAgain(); // its text can have changed
    }

    remove() {
      this.model.stop();
      this.groups.stop();
      this.labels.stop();
      this.layer.remove();
      this.scene.remove(); // before the timer: the end of a drag starts it
      clearTimeout(this.timer);
      views.delete(this.id);
    }

    /* draws the image of the JSON once all its data came. The last one stays until then */
    show() {
      if (!this.model.isReady || !this.groups.isReady) return;
      const { spec } = this;
      const model = this.model.value;
      const isOther = this.drawn === null || this.drawn.model !== model;
      // the last labels stay until the new ones come, but not on another model
      if (!this.labels.isReady && isOther) return;
      const groups = this.groups.value ?? NO_GROUPS;
      const look = JSON.stringify([
        spec.group_colors, spec.model_colors, spec.other_colors, spec.other_opacity,
        spec.file_colors, spec.edges, spec.edge_width, spec.edge_color,
      ]);
      let { drawn } = this;
      let isNew = false;
      if (drawn === null || drawn.model !== model || drawn.groups !== groups ||
          drawn.look !== look) {
        drawn = this.drawn = {
          model, groups, look, name: spec.model, labels: drawn?.labels ?? null,
          wall: NO_WALL, hidesFaces: false,
        };
        this.rebuild(drawn, isOther);
        isNew = true;
      }
      const labels = this.labels.isReady ? this.labels.value : drawn.labels;
      if (isNew || drawn.labels !== labels) this.showLabels(drawn, labels, isOther);
      if (model === null) {
        this.camera = null; // the next model gets its own, also if it is the same one again
        this.isFitted = false;
      } else if (this.camera === null || !this.isMoving) {
        this.showCamera(isNew);
      }
      this.dress();
      this.scene.draw();
    }

    /** @param {string} reason */
    fail(reason) {
      showFailure(this.element);
      report(this.element, reason);
    }

    /* the server has another view than the page, such as after a change in another tab */
    askAgain() {
      const figure = findFigure(this.element);
      htmx.ajax("get", this.address, { source: figure, target: figure, swap: "outerHTML" });
    }

    /** @param {CadDrawn} drawn @param {CadMark[] | null} labels @param {boolean} isOther */
    showLabels(drawn, labels, isOther) {
      const { model, groups } = drawn;
      const isSame = labels === drawn.labels && !isOther;
      drawn.labels = labels;
      if (!isSame) {
        this.layer.setMarks((labels ?? []).map((mark) => ({
          ...mark, points: mark.points.map((point) => this.scenes.along(point, -1, this.middle)),
        })));
      }
      if (model === null) {
        this.layer.setFaces(null); // nothing keeps the last model
        return;
      }
      if (drawn.faces === undefined) {
        // as in Qt, a transparent part hides nothing
        const isClear = groups.colorsFaces && this.spec.other_opacity < 1;
        const inGroups = () => [...groups.faces.keys()].sort((a, b) => a - b);
        drawn.faces = {
          points: model.points, seen: drawn.wall,
          opaque: isClear ? gather(model, inGroups()) : drawn.wall,
        };
      }
      this.layer.setFaces(drawn.faces);
    }

    /* ---- the shapes ---- */

    /** @param {CadDrawn} drawn @param {boolean} isOther */
    rebuild(drawn, isOther) {
      const { model, groups } = drawn;
      const last = this.shapes;
      this.shapes = [];
      if (isOther) {
        const camera = this.camera === null ? null : this.readCamera();
        this.middle = model === null ? [0, 0, 0] : model.middle;
        if (camera !== null) this.setCamera(camera); // where it was in the model's own coordinates
        this.points = model === null ? null : {
          faces: this.scenes.newPoints(model.points),
          edges: this.scenes.newPoints(model.edgePoints),
          vertices: this.scenes.newPoints(model.vertices),
        };
      }
      if (model !== null && this.points !== null) {
        this.addFaces(model, drawn, this.points.faces);
        this.addEdges(model, groups, this.points.edges);
        this.addMarks(model, groups, this.points);
      }
      last.forEach(({ shape }) => shape.remove()); // after the new ones: they share the points
    }

    /* keeps a shape with its two colors, for a light and a dark background */
    /** @param {SceneShape} shape @param {CadColors} colors */
    add(shape, colors, opacity = 1) {
      this.shapes.push({ shape, colors: colors.map((color) => this.scenes.rgb(color)), opacity });
    }

    /* one shape for each color */
    /** @param {CadModel} model @param {CadDrawn} drawn @param {ScenePoints} points */
    addFaces(model, drawn, points) {
      const { spec } = this;
      const { groups } = drawn;
      /** @type {Map<string, { colors: CadColors, opacity: number, faces: number[] }>} */
      const looks = new Map();
      /** @type {number[]} */
      const shown = [];
      for (let face = 0; face < model.faceCount; face++) {
        const look = this.findLook(face, model, groups);
        if (look.opacity === 0) continue;
        shown.push(face);
        const key = `${look.colors} ${look.opacity}`;
        const same = looks.get(key);
        if (same === undefined) looks.set(key, { ...look, faces: [face] });
        else same.faces.push(face);
      }
      for (const { colors, opacity, faces } of looks.values()) {
        const { triangles } = gather(model, faces);
        if (triangles.length > 0) {
          const shape = this.scene.addFaces(points, triangles, model.normals);
          this.add(shape, colors, opacity);
        }
      }
      drawn.hidesFaces = groups.colorsFaces && spec.other_opacity === 0;
      // what the user can point at, and what hides the edges
      drawn.wall = drawn.hidesFaces
        ? gather(model, shown)
        : { triangles: model.triangles, starts: model.faceStarts, faces: null };
    }

    /**
     * @param {number} face
     * @param {CadModel} model
     * @param {CadGroups} groups
     * @returns {{ colors: CadColors, opacity: number }}
     */
    findLook(face, model, groups) {
      const { spec } = this;
      if (groups.colorsFaces) {
        const group = groups.faces.get(face);
        const colors = group === undefined ? undefined : spec.group_colors[group];
        return colors === undefined
          ? { colors: spec.other_colors, opacity: spec.other_opacity } : { colors, opacity: 1 };
      }
      const isSet = model.faceColors[4 * face + 3] !== 0;
      if (!spec.file_colors || !isSet) return { colors: spec.model_colors, opacity: 1 };
      const channels = Array.from(model.faceColors.subarray(4 * face, 4 * face + 3));
      const color = "#" + channels.map((value) => value.toString(16).padStart(2, "0")).join("");
      return { colors: [color, color], opacity: 1 };
    }

    /* the edges of the faces, but for those in no group; an edge of no face always shows */
    /** @param {CadModel} model @param {CadGroups} groups @param {ScenePoints} points */
    addEdges(model, groups, points) {
      const { spec } = this;
      /** @type {number[]} */
      const borders = [];
      /** @type {number[]} */
      const loose = [];
      for (let edge = 0; edge < model.edgeCount; edge++) {
        const faces = model.edgeFaces.subarray(
          model.edgeFaceStarts[edge], model.edgeFaceStarts[edge + 1]);
        if (faces.length === 0) loose.push(edge);
        else if (spec.edges && model.smoothEdges[edge] === 0 &&
                 (!groups.colorsFaces || faces.some((face) => groups.faces.has(face)))) {
          borders.push(edge);
        }
      }
      const colors = groups.colorsFaces ? spec.other_colors : spec.model_colors;
      this.addLines(model, points, borders, [spec.edge_color, spec.edge_color], spec.edge_width);
      this.addLines(model, points, loose, colors, spec.edge_width);
    }

    /**
     * @param {CadModel} model
     * @param {ScenePoints} points
     * @param {number[]} edges
     * @param {CadColors} colors
     * @param {number} width
     */
    addLines({ edgeStarts }, points, edges, colors, width) {
      const segments = [];
      for (const edge of edges) {
        const end = edgeStarts[edge + 1] ?? 0;
        for (let point = edgeStarts[edge] ?? end; point + 1 < end; point++) {
          segments.push(point, point + 1);
        }
      }
      if (segments.length === 0) return;
      const shape = this.scene.addLines(points, Uint32Array.from(segments));
      shape.setLit(false);
      shape.width = width;
      this.add(shape, colors);
    }

    /* the edges and the vertices of the groups */
    /** @param {CadModel} model @param {CadGroups} groups @param {CadPoints} points */
    addMarks(model, groups, points) {
      const { spec } = this;
      spec.group_colors.forEach((colors, group) => {
        /** @param {Map<number, number>} items @param {number} count */
        const list = (items, count) => [...items.keys()].filter(
          (item) => items.get(item) === group && item < count);
        this.addLines(
          model, points.edges, list(groups.edges, model.edgeCount), colors,
          MARK_WIDTH_SHARE * spec.edge_width);
        const vertices = list(groups.vertices, model.vertexCount);
        if (vertices.length === 0) return;
        const shape = this.scene.addDots(points.vertices, Uint32Array.from(vertices));
        shape.width = MARK_SIZE_SHARE * spec.edge_width;
        this.add(shape, colors);
      });
    }

    /* the colors on this background, or on the one of the page */
    dress(background = this.scenes.backgroundOf(this.element)) {
      const isDark = this.scenes.isDark(background);
      this.background = background;
      this.scene.setBackground(background.map((value) => value / 255));
      this.shapes.forEach(({ shape, colors, opacity }) => {
        shape.setColor(colors[isDark ? 1 : 0] ?? [], opacity);
      });
    }

    saveImage() {
      if (this.drawn === null || this.drawn.model === null) return;
      this.scene.saveImage({
        title: this.spec.title, name: "model", dress: (background) => this.dress(background),
        over: (context) => this.layer.drawOver(context), under: null,
      });
    }

    /* ---- the camera ---- */

    /* the scene counts from the middle of the model, and the server from its origin */
    /** @param {CadCamera} camera */
    setCamera({ position, focal_point, view_up }) {
      const { along } = this.scenes;
      this.scene.setCamera({
        position: along(position, -1, this.middle), focalPoint: along(focal_point, -1, this.middle),
        viewUp: view_up,
      }, this.spec.angle);
    }

    /** @returns {CadCamera} */
    readCamera() {
      const { along } = this.scenes;
      const { position, focalPoint, viewUp } = this.scene.camera();
      return {
        position: along(position, 1, this.middle), focal_point: along(focalPoint, 1, this.middle),
        view_up: viewUp,
      };
    }

    /* the camera of the JSON, unless it shows already: the user's own comes back in each answer */
    /** @param {boolean} isNew */
    showCamera(isNew) {
      const { camera, model } = this.spec;
      const name = "position" in camera ? nameCamera(camera) : JSON.stringify([camera, model]);
      // a new image can show other faces
      if (name === this.camera && !(isNew && this.isFitted)) return;
      this.camera = name;
      this.placeCamera();
    }

    placeCamera() {
      const { camera, angle } = this.spec;
      this.isFitted = !("position" in camera);
      if ("position" in camera) {
        this.setCamera(camera);
      } else {
        this.scene.setCamera(this.scene.fitted({
          direction: camera.direction, viewUp: camera.view_up, angle,
          center: this.findMiddle() ?? undefined,
        }), angle);
        this.whole = null; // a zoom now counts from this view
      }
    }

    postCamera() {
      clearTimeout(this.timer);
      if (!this.spec.enabled || this.drawn === null || this.drawn.model === null) {
        this.isMoving = false; // a move of nothing: the camera of the next model counts
        this.camera = null;
        return;
      }
      this.isMoving = true;
      this.isFitted = false; // also when the model came during the move
      const { model } = this.spec;
      const camera = this.readCamera();
      this.camera = nameCamera(camera);
      const move = ++this.moves;
      const settle = () => { if (this.moves === move) this.isMoving = this.scene.isMoving(); };
      this.timer = window.setTimeout(() => {
        htmx.ajax("post", this.address, {
          source: this.element, swap: "none",
          values: {
            event: "camera", model, move, position: camera.position.join(","),
            focal_point: camera.focal_point.join(","), view_up: camera.view_up.join(","),
          },
        }).then(settle, settle);
      }, POST_DELAY);
    }

    /* ---- the pointer ---- */

    /* the nearest triangle that shows, its face, and the depth; null beside the model */
    /**
     * @param {CadModel} model @param {CadWall} wall @param {SceneRay} ray
     * @returns {CadHit | null}
     */
    findFace({ points }, { triangles, starts, faces }, ray) {
      const hit = this.scenes.nearestTriangle(points, triangles, ray);
      if (hit === null) return null;
      const place = findItem(starts, hit.index);
      return { item: faces?.[place] ?? place, depth: hit.depth, toward: ray.toward };
    }

    /* the first of these places that no face hides */
    /**
     * @param {CadHit[]} near @param {CadModel} model @param {CadWall} wall @param {SceneRay} ray
     * @returns {CadHit | null}
     */
    findVisible(near, { points }, { triangles }, ray) {
      if (near.length === 0) return null;
      const walls = findTriangles(points, triangles, ray);
      return near.find(({ depth, toward }) => {
        const hit = this.scenes.nearestTriangle(points, walls, { ...ray, toward });
        return hit === null || hit.depth >= depth * (1 - SAME_DEPTH);
      }) ?? null;
    }

    /* the vertex, else the edge, else the face at a place of the page, as `pickable` has them */
    /** @param {number} clientX @param {number} clientY @returns {CadPick | null} */
    findPick(clientX, clientY) {
      const { drawn, spec } = this;
      if (drawn === null || drawn.model === null || drawn.name === null ||
          drawn.name !== spec.model || this.scene.isLost()) return null;
      const { model, groups, wall, hidesFaces } = drawn;
      const ray = this.scene.rayAt(clientX, clientY);
      // an item shows with one of its faces. No style hides one that is in no face
      /** @param {number} item @param {Uint32Array} faces @param {Uint32Array} starts */
      const isShown = (item, faces, starts) => {
        if (!hidesFaces || starts[item] === starts[item + 1]) return true;
        return faces.subarray(starts[item], starts[item + 1])
          .some((face) => groups.faces.has(face));
      };
      /** @type {[string, string, () => CadHit | null][]} */
      const finders = [
        ["vertex", "vertices", () => this.findVisible(findNear(
          model.vertices, model.vertexStarts,
          (item) => groups.vertices.has(item) ||
            isShown(item, model.vertexFaces, model.vertexFaceStarts), ray), model, wall, ray)],
        ["edge", "edges", () => this.findVisible(findNear(
          model.edgePoints, model.edgeStarts,
          (item) => groups.edges.has(item) || model.smoothEdges[item] === 0 &&
            isShown(item, model.edgeFaces, model.edgeFaceStarts), ray), model, wall, ray)],
        ["face", "faces", () => this.findFace(model, wall, ray)],
      ];
      for (const [kind, name, find] of finders) {
        const hit = spec.pickable.includes(name) ? find() : null;
        if (hit !== null) {
          const point = this.scenes.along(
            this.scenes.along(ray.from, hit.depth, hit.toward), 1, this.middle);
          return { model: drawn.name, kind, number: String(hit.item), point: point.join(",") };
        }
      }
      return null;
    }

    /* the point in the middle of a fitted view, around which a whole model turns */
    /** @returns {SceneVector | null} */
    findMiddle() {
      const { drawn } = this;
      if (drawn === null || drawn.model === null) return null;
      if (drawn.center === undefined) {
        drawn.center = findCenter(drawn.model.points, drawn.wall.triangles);
      }
      return drawn.center;
    }

    /* whether the model turns around its middle, which the view shows. A turn can move a corner of
       the model out of the view: the center stays the same until the camera comes nearer. `ray`
       goes through the middle of the view */
    /**
     * @param {SceneRay} ray @param {boolean} showsAll
     * @param {number} width @param {number} height
     */
    turnsAroundMiddle(ray, showsAll, width, height) {
      const center = this.findMiddle();
      if (this.drawn === null || center === null) return showsAll;
      const way = this.scenes.along(center, -1, ray.from);
      /** @param {SceneVector} side */
      const along = (side) => way[0] * side[0] + way[1] * side[1] + way[2] * side[2];
      const depth = along(ray.sight);
      // other faces shown have another center, and a new color has the same one
      const name = JSON.stringify([this.drawn.name, center]);
      const last = this.whole?.name === name ? this.whole.depth : null;
      if (showsAll) {
        this.whole = { name, depth };
        return true;
      }
      const reach = ray.pixel * depth / 2;
      return last !== null && depth >= last * (1 - TURN_ROUNDING) &&
        Math.abs(along(ray.right)) <= width * reach && Math.abs(along(ray.up)) <= height * reach;
    }

    /** @param {number} clientX @param {number} clientY @returns {SceneVector | null} */
    findPivot(clientX, clientY) {
      if (this.drawn === null || this.drawn.model === null) return null;
      const { model, wall } = this.drawn;
      const { x, y, width, height } = this.element.getBoundingClientRect();
      const middle = this.scene.rayAt(x + width / 2, y + height / 2);
      const showsAll = isWhole(model.points, wall.triangles, middle, width, height);
      if (this.turnsAroundMiddle(middle, showsAll, width, height)) return this.findMiddle();
      const ray = this.scene.rayAt(clientX, clientY);
      const hit = this.findFace(model, wall, ray);
      return hit === null ? this.findMiddle() : this.scenes.along(ray.from, hit.depth, hit.toward);
    }

    /** @param {number} clientX @param {number} clientY */
    click(clientX, clientY) {
      const pick = this.findPick(clientX, clientY);
      if (pick === null) return;
      htmx.ajax("post", this.address, {
        source: this.element, swap: "none", values: { event: "click", ...pick },
      });
    }

    /** @param {number} clientX @param {number} clientY @param {AbortSignal} signal */
    writeText(clientX, clientY, signal) {
      if (Object.keys(this.spec.hover_texts).length === 0) return null;
      const pick = this.findPick(clientX, clientY);
      if (pick === null) return null;
      return ComposeUI.fetch(`${this.address}/place-text?${new URLSearchParams(pick)}`, signal)
        .then((answer) => answer.status === 200 ? answer.text() : "");
    }
  }

  /** @param {CadCamera} camera */
  function nameCamera({ position, focal_point, view_up }) {
    return [...position, ...focal_point, ...view_up].join(",");
  }

  /** @type {CadWall} */
  const NO_WALL = { triangles: new Uint32Array(), starts: new Uint32Array(1), faces: [] };

  /* the triangles of these faces, and the place of the first one of each */
  /** @param {CadModel} model @param {number[]} faces @returns {CadWall} */
  function gather(model, faces) {
    const parts = faces.map((face) => model.triangles.subarray(
      3 * (model.faceStarts[face] ?? 0), 3 * (model.faceStarts[face + 1] ?? 0)));
    const starts = new Uint32Array(faces.length + 1);
    const triangles = new Uint32Array(parts.reduce((sum, { length }) => sum + length, 0));
    let at = 0;
    parts.forEach((part, place) => {
      triangles.set(part, at);
      at += part.length;
      starts[place + 1] = at / 3;
    });
    return { triangles, starts, faces };
  }

  /* ---- the elements of the page ---- */

  /* the template of `WebGeometryRenderer` gives each element all of these */
  /** @param {HTMLElement} element */
  const nameWidget = (element) => /** @type {string} */ (element.dataset.widget);
  /** @param {HTMLElement} element @returns {CadSpec} */
  const readSpec = (element) => JSON.parse(/** @type {string} */ (element.dataset.geometry));
  /** @param {HTMLElement} element */
  const findFigure = (element) => /** @type {HTMLElement} */ (element.closest("figure"));
  /** @param {HTMLElement} element @param {string} selector */
  const findPart = (element, selector) => /** @type {HTMLElement} */ (
    findFigure(element).querySelector(selector));

  /** @param {HTMLElement} element */
  function showFailure(element) {
    element.hidden = true;
    findPart(element, "[data-geometry-save]").hidden = true;
    findPart(element, "[data-geometry-failure]").hidden = false;
    document.getElementById(element.getAttribute("aria-describedby") ?? "")
      ?.classList.remove("sr-only");
  }

  /** @param {HTMLElement} element @param {string} reason */
  function report(element, reason) {
    const { model, enabled } = readSpec(element);
    if (model === null || !enabled) return;
    htmx.ajax("post", `/_composeui/widget/${nameWidget(element)}`, {
      source: element, swap: "none", values: { event: "failed", model, reason },
    });
  }

  /* the elements that wait for the 3D scripts, or for a width: a hidden tab has none */
  /** @type {Set<HTMLElement>} */
  const waiting = new Set();
  const watched = new WeakSet(); // to watch one again calls back, which would never end
  const sizes = new ResizeObserver(() => sync());

  /** @param {HTMLElement} element */
  async function create(element) {
    if (waiting.has(element)) return;
    waiting.add(element);
    let scenes = null;
    for (let retries = 0; scenes === null; retries++) {
      try {
        scenes = await ComposeUI.loadScenes();
      } catch {
        if (!element.isConnected) return;
        if (retries === MAX_RETRIES) {
          showFailure(element);
          report(element, "data");
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY * 2 ** retries));
      }
    }
    if (ComposeUICad === undefined) { // `labels.js` did not come
      showFailure(element);
      report(element, "data");
      return;
    }
    try {
      if (!element.isConnected || views.has(nameWidget(element))) return;
      if (!scenes.isAvailable()) throw new Error("No WebGL 2");
      views.set(nameWidget(element), new View(element, scenes, ComposeUICad));
    } catch {
      showFailure(element);
      report(element, "webgl");
    }
  }

  /* gives each new element its view, and ends the views whose widget left the page */
  function sync() {
    const shown = new Set();
    /** @type {NodeListOf<HTMLElement>} */
    const elements = document.querySelectorAll("[data-geometry]");
    elements.forEach((element) => {
      const id = nameWidget(element);
      const view = views.get(id);
      shown.add(id);
      if (view === undefined) {
        if (!watched.has(element)) {
          watched.add(element);
          sizes.observe(element);
        }
        if (element.clientWidth > 0) create(element);
      } else if (view.element !== element) {
        view.take(element);
      }
    });
    views.forEach((view, id) => { if (!shown.has(id)) view.remove(); });
    waiting.forEach((element) => { if (!element.isConnected) waiting.delete(element); });
  }

  new MutationObserver(sync).observe(document.body, { childList: true, subtree: true });
  sync();
})();
