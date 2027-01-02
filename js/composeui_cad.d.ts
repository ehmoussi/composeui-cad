/* The types of the scripts of the web view (`src/composeui_cad/app/static`), for `make js-check`:
   the JSON and the lists that the server gives them, and what they share. The page and its 3D
   scenes have theirs in ComposeUI's `composeui.d.ts`. */

interface Window {
  /* given by `labels.js`, unless it did not come */
  ComposeUICad?: ComposeUICad;
}
interface ComposeUICad {
  Labels: new (view: CadLabelsView) => CadLabels;
}

/* ---- what the server sends ---- */

/* a color on a light page, and on a dark one, as #rrggbb */
type CadColors = [string, string];
interface CadCamera {
  position: SceneVector;
  focal_point: SceneVector;
  view_up: SceneVector;
}
/* a side of the model: the camera stands where it shows all of it */
interface CadSide {
  direction: SceneVector;
  view_up: SceneVector;
}
/* the JSON of the element (`WebGeometryRenderer`) */
interface CadSpec {
  /* the names of the data, in their addresses; null without it */
  model: string | null;
  groups: string | null;
  labels: string | null;
  group_colors: CadColors[];
  model_colors: CadColors;
  other_colors: CadColors;
  other_opacity: number;
  file_colors: boolean;
  edges: boolean;
  edge_width: number;
  edge_color: string;
  pickable: string[];
  hover_texts: Record<string, string>;
  title: string;
  angle: number;
  ambient: number;
  lamp: SceneVector;
  axis_colors: string[] | null;
  up: SceneVector;
  back: SceneVector;
  camera: CadCamera | CadSide;
  /* the last move of the camera that the server knows */
  move: number;
  enabled: boolean;
}
/* the lists of `encode_model`. The item `n` of a list has the places from `starts[n]` to the one
   before `starts[n + 1]`. The points count from `middle` */
interface CadModel {
  middle: SceneVector;
  faceCount: number;
  edgeCount: number;
  vertexCount: number;
  points: Float32Array;
  normals: Int16Array;
  triangles: Uint32Array;
  faceStarts: Uint32Array;
  /* red, green, blue, and whether the file gives them */
  faceColors: Uint8Array;
  edgePoints: Float32Array;
  edgeStarts: Uint32Array;
  edgeFaces: Uint32Array;
  edgeFaceStarts: Uint32Array;
  smoothEdges: Uint8Array;
  vertices: Float32Array;
  vertexStarts: Uint32Array;
  vertexFaces: Uint32Array;
  vertexFaceStarts: Uint32Array;
}
/* the group of each item that has one */
interface CadGroups {
  colorsFaces: boolean;
  faces: Map<number, number>;
  edges: Map<number, number>;
  vertices: Map<number, number>;
}
/* a label or a distance (`_encode_labels`): a label can show at any of its points */
interface CadMark {
  text: string;
  points: SceneVector[];
  color: string | null;
  isDistance: boolean;
}

/* ---- what `geometry.js` keeps ---- */

/* triangles in the order of their faces. `faces` has their numbers; null for all of the model */
interface CadWall {
  triangles: Uint32Array;
  starts: Uint32Array;
  faces: number[] | null;
}
/* the image of a view */
interface CadDrawn {
  model: CadModel | null;
  groups: CadGroups;
  labels: CadMark[] | null;
  name: string | null;
  look: string;
  /* the faces that it shows, and whether it hides others */
  wall: CadWall;
  hidesFaces: boolean;
  /* found when they are needed */
  faces?: CadLabelFaces;
  center?: SceneVector | null;
}
interface CadPoints {
  faces: ScenePoints;
  edges: ScenePoints;
  vertices: ScenePoints;
}
interface CadShape {
  shape: SceneShape;
  colors: number[][];
  opacity: number;
}
/* an item under the pointer: its place is `depth` times `toward` from the camera */
interface CadHit {
  item: number;
  depth: number;
  toward: SceneVector;
}
interface CadPick extends Record<string, string> {
  model: string;
  kind: string;
  number: string;
  point: string;
}

/* ---- what `labels.js` keeps ---- */

/* a place of the screen, in pixels; a line; and left, top, width, and height */
type ScreenPoint = [number, number];
type ScreenLine = [ScreenPoint, ScreenPoint];
type ScreenBox = [number, number, number, number];
/* the lowest and the highest corner */
type CadBounds = [SceneVector, SceneVector];
type CadInk = CanvasRenderingContext2D["fillStyle"];

/* the view that has the labels */
interface CadLabelsView {
  element: HTMLElement;
  scene: Scene3D;
  scenes: Scenes;
  background: number[];
}
interface CadLabels {
  setMarks(marks: CadMark[]): void;
  setFaces(faces: CadLabelFaces | null): void;
  draw(): void;
  drawOver(context: CanvasRenderingContext2D): void;
  remove(): void;
}
/* the faces that the view shows, `seen`, and those that hide a label */
interface CadLabelFaces {
  points: Float32Array;
  seen: CadWall;
  opaque: CadWall;
  /* found when they are needed */
  shape?: CadBounds | null;
  walls?: { hides(eye: SceneVector, point: SceneVector): boolean };
}
/* the search of `scenes.js`, which reads only this of a ray */
type CadSearch = (
  points: Float32Array, triangles: Uint32Array, ray: Pick<SceneRay, "from" | "toward" | "near">,
) => { index: number; depth: number } | null;

interface CadShownMark extends CadMark {
  lines: string[];
  size: ScreenPoint;
  ascent: number;
  lineHeight: number;
  /* what the last search found: the point to show, and whether a face hides them all */
  visible: number;
  isHidden: boolean;
  /* the search that runs: whether it ended, its next point, and the camera at its first one */
  isKnown: boolean;
  next: number;
  sight: string;
}
/* what a place for the texts needs: see `placeLabels` */
interface CadScreen {
  find(point: SceneVector): ScreenPoint | null;
  eye: SceneVector;
  width: number;
  height: number;
}
interface CadDimension {
  line: ScreenLine;
  extensions: ScreenLine[];
  hasOuterArrows: boolean;
}
interface CadPlacedLabel {
  mark: CadShownMark;
  box: ScreenBox;
  dots: ScreenPoint[];
  source: ScreenPoint | null;
  dimension: CadDimension | null;
  isHidden: boolean;
}
