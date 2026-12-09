"use client";
// The network in 3D: the ink grid, each conv layer a fanned deck of maps -
// one card a pass - then the dense layers and the ten digits.
//
// It moves with the board. The pass being asked slides down out of its deck and
// the channels it reads light up; every question sends a spark from each
// window it reads to the cell it fills, which flashes yellow if the relay
// fired and blue if not; a dense neuron draws its nine inputs in as it is
// asked; and the readout's bar slides along the digits as it rises. The
// camera follows the reading from layer to layer and steps back when it is
// done. Drag to turn (which stops the following), scroll to zoom,
// right-drag to move.
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { layerColour, OFF, type RGB, sumColour, YELLOW } from "@/lib/colour";
import type { ConvTap, Net } from "@/lib/net";
import type { Cursor, Scene, View } from "@/lib/scene";

const UNIT = 3; // the input card is this wide; every card is to scale
const BG = 0x0b0f24;
const EDGE = 0x2a3566;
const READ_EDGE = 0x21918c; // a card the window is on
const FIRED = new THREE.Color(0xfde725);
const QUIET = new THREE.Color(0x3b6fd8);
const SPARK_S = 0.22; // a spark's flight, window to cell
const FLASH_S = 0.3;
const LINES_S = 0.7; // a dense neuron's inputs, drawn in
const OTHER_DIGIT: RGB = [38, 130, 142]; // viridis 0.45
const DROP = 0.35; // the gap between a deck and the pass slid out below it
// At speed a burst of sparks every question would pile into a haze: one
// question's worth this often at most, from three of its windows.
const BURST_S = 0.05;
const BURST_WINDOWS = 3;

type Camera = "follow" | "whole" | "free";

interface Card {
  holder: THREE.Group; // moves; the map and its edge ride on it
  tex: THREE.DataTexture;
  edges: THREE.LineSegments;
  res: number; // cells across, unpooled
  size: number;
  home: THREE.Vector3;
}

interface Glow {
  sprite: THREE.Sprite;
  from: THREE.Vector3;
  to: THREE.Vector3;
  t0: number;
  kind: "spark" | "flash";
  size: number;
}

export default function Stack({ scene, view }: { scene: Scene; view: View }) {
  const wrap = useRef<HTMLDivElement>(null);
  const caption = useRef<HTMLDivElement>(null);
  const viewRef = useRef(view);
  viewRef.current = view;
  const [camera, setCamera] = useState<Camera>("follow");
  const cameraRef = useRef(camera);
  cameraRef.current = camera;

  useEffect(() => {
    const net = scene.net;
    const el = wrap.current!;
    if (!net) return;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(window.devicePixelRatio || 1);
    renderer.setClearColor(BG);
    el.prepend(renderer.domElement);
    const cam = new THREE.PerspectiveCamera(32, 1, 0.1, 400);
    const controls = new OrbitControls(cam, renderer.domElement);
    controls.enableDamping = true;
    controls.addEventListener("start", () => setCamera("free"));
    const world = new THREE.Scene();
    world.background = new THREE.Color(BG);
    const fog = new THREE.Fog(BG, 10, 40); // deeper is dimmer
    world.fog = fog;
    const b = build(net, world);

    // Seen from the front left, a little above. Seen at that slant a box
    // looks bigger than it is face on, so it fits when its corners do, as
    // the camera will see them.
    const dir = new THREE.Vector3(-0.42, 0.34, 1).normalize();
    const tanV = Math.tan(THREE.MathUtils.degToRad(cam.fov / 2));
    const right = new THREE.Vector3().crossVectors(new THREE.Vector3(0, 1, 0), dir).normalize();
    const up = new THREE.Vector3().crossVectors(dir, right);
    const distanceFor = (box: THREE.Box3) => {
      const c = box.getCenter(new THREE.Vector3());
      let need = 0;
      for (let i = 0; i < 8; i++) {
        const p = new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y,
          i & 4 ? box.max.z : box.min.z).sub(c);
        const depth = p.dot(dir); // towards the camera
        need = Math.max(need, Math.abs(p.dot(right)) / (tanV * cam.aspect) + depth, Math.abs(p.dot(up)) / tanV + depth);
      }
      return need * 0.95; // the corners are the extremes; the cards rarely reach them
    };
    const goal = { target: new THREE.Vector3(), distance: 1 };
    const aim = (box: THREE.Box3) => {
      box.getCenter(goal.target);
      goal.distance = distanceFor(box);
    };
    const resize = () => {
      const w = el.clientWidth;
      const h = el.clientHeight;
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = `${w}px`;
      renderer.domElement.style.height = `${h}px`;
      cam.aspect = w / Math.max(h, 1);
      cam.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(el);
    resize();
    aim(b.whole);
    controls.target.copy(goal.target);
    cam.position.copy(goal.target).addScaledVector(dir, goal.distance);

    const fx = new Effects(world);
    let raf = 0;
    let seen = -1;
    let seenView = "";
    let seenAsked = 0;
    let burst = 0; // when the last question's sparks went
    let seenCaption = "";
    let last = performance.now();
    const loop = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.1);
      last = now;
      // A scene already on another network is waiting for this stack to go.
      if (scene.net === net) {
        if (scene.version !== seen || viewRef.current !== seenView) {
          seen = scene.version;
          seenView = viewRef.current;
          paint(net, scene, viewRef.current, b);
        }
        if (scene.asked > seenAsked && scene.cursor && now / 1000 - burst >= BURST_S) {
          burst = now / 1000;
          question(net, scene, b, fx, scene.cursor, burst);
        }
        seenAsked = scene.asked;
        animate(net, scene, b, fx, dt, now / 1000);

        // The camera: on the layer being asked and the one it reads, on the
        // readout once a digit is read, or on the whole network.
        const mode = cameraRef.current;
        if (mode !== "free") {
          const n = b.boxes.length;
          aim(mode !== "follow" ? b.whole
            : scene.cursor ? focus(b, net, scene.cursor)
            : scene.digit !== null ? b.boxes[n - 1].clone().union(b.boxes[n - 2]).expandByScalar(0.3)
            : b.whole);
          const k = 1 - Math.exp(-dt * 2.2);
          controls.target.lerp(goal.target, k);
          const want = goal.target.clone().addScaledVector(dir, goal.distance);
          cam.position.lerp(want, k);
        }
        const away = cam.position.distanceTo(controls.target);
        fog.near = away * 0.9;
        fog.far = away * 2.8;

        const text = describe(net, scene);
        if (text !== seenCaption && caption.current) {
          seenCaption = text;
          caption.current.textContent = text;
        }
      }
      controls.update();
      renderer.render(world, cam);
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);

    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
      controls.dispose();
      world.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose();
        const mats = Array.isArray(m.material) ? m.material : m.material ? [m.material] : [];
        for (const mat of mats) {
          (mat as THREE.MeshBasicMaterial).map?.dispose();
          mat.dispose();
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [scene, scene.net]);

  return (
    <div ref={wrap} className="stack">
      <div ref={caption} className="caption" />
      <div className="camera" role="group" aria-label="Camera">
        <button className={camera === "follow" ? "on" : ""} title="the camera goes where the board is asking"
          onClick={() => setCamera("follow")}>follow</button>
        <button className={camera === "whole" ? "on" : ""} title="the whole network in view"
          onClick={() => setCamera("whole")}>whole network</button>
      </div>
      <div className="legend">
        <span>below threshold</span>
        <i />
        <span>fires</span>
      </div>
    </div>
  );
}

interface Built {
  input: Card;
  convs: Card[][];
  dense: THREE.InstancedMesh[];
  denseAt: THREE.Vector3[][];
  digits: THREE.InstancedMesh;
  digitAt: THREE.Vector3[];
  windows: THREE.LineLoop[];
  link: THREE.Line;
  taps: THREE.LineSegments; // a dense neuron's nine inputs
  bar: THREE.Mesh; // the readout's bar, across the ten digits
  boxes: THREE.Box3[]; // each layer: input, convs, denses, readout
  whole: THREE.Box3;
  // What eases from frame to frame.
  digitLen: number[];
  digitWant: number[];
  barX: number;
  barWant: number | null;
  pulse: Map<string, number>; // "li:j" of a dense neuron just asked, when
  tapsAt: number;
}

function card(world: THREE.Scene, res: number, size: number, at: THREE.Vector3): Card {
  const data = new Uint8Array(res * res * 4);
  const tex = new THREE.DataTexture(data, res, res, THREE.RGBAFormat);
  tex.magFilter = THREE.NearestFilter;
  tex.minFilter = THREE.NearestFilter;
  tex.colorSpace = THREE.SRGBColorSpace;
  const holder = new THREE.Group();
  holder.position.copy(at);
  const mesh = new THREE.Mesh(
    new THREE.PlaneGeometry(size, size),
    new THREE.MeshBasicMaterial({ map: tex, side: THREE.DoubleSide }),
  );
  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.PlaneGeometry(size * 1.02, size * 1.02)),
    new THREE.LineBasicMaterial({ color: EDGE }),
  );
  edges.position.z = 0.002;
  holder.add(mesh, edges);
  world.add(holder);
  return { holder, tex, edges, res, size, home: at.clone() };
}

function label(world: THREE.Scene, text: string, x: number, y: number) {
  const c = document.createElement("canvas");
  c.width = 512;
  c.height = 64;
  const ctx = c.getContext("2d")!;
  ctx.font = "600 44px system-ui, sans-serif";
  ctx.fillStyle = "#aab4d4";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, 256, 32);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, fog: false, depthTest: false }));
  s.position.set(x, y, 0);
  s.scale.set(3.2, 0.4, 1);
  world.add(s);
}

function build(net: Net, world: THREE.Scene): Built {
  const g = net.grid;
  const boxes: THREE.Box3[] = [];
  const boxOf = (objects: THREE.Object3D[]) => {
    const box = new THREE.Box3();
    for (const o of objects) box.expandByObject(o);
    return box;
  };
  let x = 0;
  const input = card(world, g, UNIT, new THREE.Vector3(x + UNIT / 2, 0, 0));
  boxes.push(boxOf([input.holder]));
  label(world, `input, ${g} x ${g}`, x + UNIT / 2, UNIT / 2 + 0.6);
  x += UNIT + 1.2;

  const convs: Card[][] = [];
  let side = g;
  for (const conv of net.convs) {
    const size = (UNIT * side) / g;
    const k = conv.neurons.length;
    const dx = Math.min(0.42, 4.2 / k) * (size / UNIT + 0.4);
    const dz = Math.min(0.5, 5 / k);
    const deck = conv.neurons.map((_, i) => card(world, side, size, new THREE.Vector3(x + size / 2 + i * dx, 0, -i * dz)));
    convs.push(deck);
    boxes.push(boxOf(deck.map((c) => c.holder)));
    label(world, `${conv.name}, ${k} passes`, x + (size + (k - 1) * dx) / 2, UNIT / 2 + 0.6);
    x += size + (k - 1) * dx + 1.2;
    side /= 2;
  }

  const dense: THREE.InstancedMesh[] = [];
  const denseAt: THREE.Vector3[][] = [];
  const cube = new THREE.BoxGeometry(0.11, 0.11, 0.11);
  for (const layer of net.denses) {
    const n = layer.neurons.length;
    const rows = Math.min(n, 32);
    const cols = Math.ceil(n / rows);
    const mesh = new THREE.InstancedMesh(cube, new THREE.MeshBasicMaterial(), n);
    const at: THREE.Vector3[] = [];
    const m = new THREE.Matrix4();
    for (let j = 0; j < n; j++) {
      const p = new THREE.Vector3(x + Math.floor(j / rows) * 0.15, ((rows - 1) / 2 - (j % rows)) * 0.15, 0);
      m.setPosition(p);
      mesh.setMatrixAt(j, m);
      mesh.setColorAt(j, new THREE.Color(0, 0, 0));
      at.push(p);
    }
    world.add(mesh);
    dense.push(mesh);
    denseAt.push(at);
    mesh.computeBoundingBox();
    boxes.push(mesh.boundingBox!.clone());
    label(world, `${layer.name}, ${n}`, x + ((cols - 1) * 0.15) / 2, Math.max(mesh.boundingBox!.max.y, UNIT / 2) + 0.6);
    x += cols * 0.15 + 1.0;
  }

  const digits = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 0.26, 0.26), new THREE.MeshBasicMaterial(), 10);
  const digitAt: THREE.Vector3[] = [];
  for (let c = 0; c < 10; c++) {
    const p = new THREE.Vector3(x + 0.5, (4.5 - c) * 0.34, 0);
    digitAt.push(p);
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: digitLabel(String(c)), transparent: true, fog: false }));
    s.position.set(x - 0.2, p.y, 0);
    s.scale.set(0.3, 0.3, 1);
    world.add(s);
  }
  digits.setColorAt(0, new THREE.Color(0, 0, 0));
  world.add(digits);
  boxes.push(new THREE.Box3(new THREE.Vector3(x - 0.4, -1.8, -0.2), new THREE.Vector3(x + 1.8, 1.8, 0.2)));
  label(world, "readout", x + 0.7, 2.4);

  const bar = new THREE.Mesh(
    new THREE.PlaneGeometry(0.035, 10 * 0.34 + 0.15),
    new THREE.MeshBasicMaterial({ color: 0xfde725, transparent: true, opacity: 0.9, depthTest: false, fog: false }),
  );
  bar.renderOrder = 12;
  bar.visible = false;
  world.add(bar);

  // Drawn over everything, so a window on a card deep in its deck shows.
  const yellow = new THREE.LineBasicMaterial({ color: 0xfde725, depthTest: false, fog: false });
  const windows: THREE.LineLoop[] = [];
  for (let i = 0; i < 9; i++) {
    const loop = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(
      [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]].map(([a, bb]) => new THREE.Vector3(a, bb, 0))), yellow);
    loop.visible = false;
    loop.renderOrder = 10;
    world.add(loop);
    windows.push(loop);
  }
  const link = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
    new THREE.LineBasicMaterial({ color: 0xfde725, transparent: true, opacity: 0.35, depthTest: false, fog: false }));
  link.visible = false;
  link.renderOrder = 10;
  world.add(link);
  const taps = new THREE.LineSegments(
    new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(new Float32Array(9 * 6), 3)),
    new THREE.LineBasicMaterial({
      color: 0x5ec962, transparent: true, opacity: 0, depthTest: false, fog: false, blending: THREE.AdditiveBlending,
    }),
  );
  taps.renderOrder = 10;
  taps.frustumCulled = false;
  world.add(taps);

  const whole = new THREE.Box3();
  for (const box of boxes) whole.union(box);
  const start = Array(10).fill(0.26);
  return {
    input, convs, dense, denseAt, digits, digitAt, windows, link, taps, bar, boxes, whole,
    digitLen: [...start], digitWant: [...start], barX: digitAt[0].x - 0.5, barWant: null, pulse: new Map(), tapsAt: -1,
  };
}

function digitLabel(text: string): THREE.CanvasTexture {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const ctx = c.getContext("2d")!;
  ctx.font = "600 44px system-ui, sans-serif";
  ctx.fillStyle = "#e6ecf5";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, 32, 34);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

// A card's cells, row 0 at the top (a texture's row 0 is its bottom).
function fillCard(c: Card, colourAt: (r: number, col: number) => RGB) {
  const d = c.tex.image.data as Uint8Array;
  for (let r = 0; r < c.res; r++)
    for (let col = 0; col < c.res; col++) {
      const [R, G, B] = colourAt(r, col);
      const i = ((c.res - 1 - r) * c.res + col) * 4;
      d[i] = R;
      d[i + 1] = G;
      d[i + 2] = B;
      d[i + 3] = 255;
    }
  c.tex.needsUpdate = true;
}

// A point on a card at `at`, in cells from its top left.
const cellAt = (c: Card, at: THREE.Vector3, r: number, col: number) =>
  new THREE.Vector3(at.x - c.size / 2 + ((col + 0.5) * c.size) / c.res,
    at.y + c.size / 2 - ((r + 0.5) * c.size) / c.res, at.z + 0.01);

// ... on the card where it is now.
const onCard = (c: Card, r: number, col: number) => cellAt(c, c.holder.position, r, col);

// Where the pass being asked goes: straight down out of its deck, onto the
// clear space below, at the front.
const slid = (c: Card) => new THREE.Vector3(c.home.x, -(c.size + DROP), 0);

// The cards a conv question reads: the input, or the channels its taps use.
function readCards(net: Net, b: Built, cur: Cursor): Card[] {
  if (cur.li === 0) return [b.input];
  const ker = net.convs[cur.li].neurons[cur.index];
  return [...new Set(ker.taps.map((t) => (t as ConvTap)[0]))].map((ch) => b.convs[cur.li - 1][ch]);
}

// Where a conv question's windows sit on the cards it reads.
function windowsAt(net: Net, b: Built, cur: Cursor) {
  const scale = cur.li === 0 ? 1 : 2; // the cards below are drawn unpooled
  return readCards(net, b, cur).slice(0, b.windows.length).map((c) => ({
    card: c,
    centre: onCard(c, cur.y * scale + (scale - 1) / 2, cur.x * scale + (scale - 1) / 2),
    width: (3 * scale * c.size) / c.res,
  }));
}

// Where a dense neuron's nine inputs are.
function tapsAt(net: Net, scene: Scene, b: Built, li: number, j: number): THREE.Vector3[] {
  const taps = net.denses[li].neurons[j].taps as number[];
  if (li > 0) return taps.map((t) => b.denseAt[li - 1][t]);
  const lastConv = b.convs[b.convs.length - 1];
  const side = scene.sides[scene.sides.length - 1] / 2;
  return taps.map((t) => {
    const c = Math.floor(t / (side * side));
    const r = Math.floor((t % (side * side)) / side);
    return onCard(lastConv[c], r * 2 + 0.5, (t % side) * 2 + 0.5);
  });
}

// The layer being asked and the one it reads, for the camera to frame.
function focus(b: Built, net: Net, cur: Cursor): THREE.Box3 {
  const at = cur.kind === "conv" ? 1 + cur.li : cur.kind === "dense" ? 1 + net.convs.length + cur.li : b.boxes.length - 1;
  const box = b.boxes[at].clone().union(b.boxes[at - 1]);
  if (cur.kind === "conv") box.min.y -= b.convs[cur.li][0].size + DROP; // the pass slid out below
  return box.expandByScalar(0.3);
}

function describe(net: Net, scene: Scene): string {
  const cur = scene.cursor;
  if (!cur) return scene.digit !== null ? `read: it's a ${scene.digit}` : "drag to turn, scroll to zoom";
  const said = cur.answer ? "fired" : "quiet";
  if (cur.kind === "conv") {
    const conv = net.convs[cur.li];
    return `${conv.name}, pass ${cur.index + 1} of ${conv.neurons.length}: the window at row ${cur.y + 1}, column ${cur.x + 1} - ${said}`;
  }
  if (cur.kind === "dense") {
    const d = net.denses[cur.li];
    return `${d.name}, neuron ${cur.index + 1} of ${d.neurons.length}: nine inputs - ${said}`;
  }
  return `readout: is it a ${cur.index}? Raising the bar - ${cur.answer ? "yes" : "no"}`;
}

// Sparks and flashes: glowing points, drawn over everything and added up.
class Effects {
  private pool: Glow[] = [];
  private next = 0;

  constructor(world: THREE.Scene) {
    const c = document.createElement("canvas");
    c.width = c.height = 64;
    const ctx = c.getContext("2d")!;
    const grad = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
    grad.addColorStop(0, "rgba(255,255,255,1)");
    grad.addColorStop(0.3, "rgba(255,255,255,0.55)");
    grad.addColorStop(1, "rgba(255,255,255,0)");
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 64, 64);
    const tex = new THREE.CanvasTexture(c);
    for (let i = 0; i < 96; i++) {
      const sprite = new THREE.Sprite(new THREE.SpriteMaterial({
        map: tex, transparent: true, depthTest: false, fog: false, blending: THREE.AdditiveBlending,
      }));
      sprite.visible = false;
      sprite.renderOrder = 11;
      world.add(sprite);
      this.pool.push({ sprite, from: new THREE.Vector3(), to: new THREE.Vector3(), t0: 0, kind: "spark", size: 0 });
    }
  }

  // A spark from `from` to `to`, then a flash where it lands.
  send(from: THREE.Vector3, to: THREE.Vector3, colour: THREE.Color, size: number, t: number) {
    this.add("spark", from, to, colour, size, t);
    this.add("flash", to, to, colour, size * 1.3, t + SPARK_S);
  }

  flash(at: THREE.Vector3, colour: THREE.Color, size: number, t: number) {
    this.add("flash", at, at, colour, size, t);
  }

  private add(kind: Glow["kind"], from: THREE.Vector3, to: THREE.Vector3, colour: THREE.Color, size: number, t: number) {
    const g = this.pool[this.next];
    this.next = (this.next + 1) % this.pool.length;
    g.kind = kind;
    g.from.copy(from);
    g.to.copy(to);
    g.t0 = t;
    g.size = size;
    (g.sprite.material as THREE.SpriteMaterial).color.copy(colour);
  }

  update(t: number) {
    for (const g of this.pool) {
      const age = t - g.t0;
      const life = g.kind === "spark" ? SPARK_S : FLASH_S;
      if (g.size === 0 || age < 0 || age > life) {
        g.sprite.visible = false;
        if (age > life) g.size = 0;
        continue;
      }
      const f = age / life;
      const mat = g.sprite.material as THREE.SpriteMaterial;
      g.sprite.visible = true;
      if (g.kind === "spark") {
        const e = f * f * (3 - 2 * f);
        g.sprite.position.lerpVectors(g.from, g.to, e);
        g.sprite.scale.setScalar(g.size);
        mat.opacity = 0.6;
      } else {
        g.sprite.position.copy(g.to);
        g.sprite.scale.setScalar(g.size * (0.6 + f));
        mat.opacity = 0.5 * (1 - f) * (1 - f);
      }
    }
  }
}

// A question has just been answered: send it on its way.
function question(net: Net, scene: Scene, b: Built, fx: Effects, cur: Cursor, t: number) {
  const colour = cur.answer ? FIRED : QUIET;
  if (cur.kind === "conv") {
    const out = b.convs[cur.li][cur.index];
    const target = cellAt(out, slid(out), cur.y, cur.x); // where the card is going
    const cell = out.size / out.res;
    for (const w of windowsAt(net, b, cur).slice(0, BURST_WINDOWS)) fx.send(w.centre, target, colour, Math.max(cell * 1.6, 0.09), t);
  } else if (cur.kind === "dense") {
    const to = b.denseAt[cur.li][cur.index];
    const from = tapsAt(net, scene, b, cur.li, cur.index);
    const pos = b.taps.geometry.getAttribute("position") as THREE.BufferAttribute;
    from.forEach((p, i) => {
      pos.setXYZ(2 * i, p.x, p.y, p.z);
      pos.setXYZ(2 * i + 1, to.x, to.y, to.z);
    });
    for (let i = from.length; i < 9; i++) {
      pos.setXYZ(2 * i, to.x, to.y, to.z);
      pos.setXYZ(2 * i + 1, to.x, to.y, to.z);
    }
    pos.needsUpdate = true;
    b.tapsAt = t;
    b.pulse.set(`${cur.li}:${cur.index}`, t);
    fx.flash(to, colour, 0.25, t);
  } else {
    const p = b.digitAt[cur.index];
    fx.flash(new THREE.Vector3(b.barX, p.y, p.z + 0.15), colour, 0.3, t);
  }
}

function paint(net: Net, scene: Scene, view: View, b: Built) {
  const depth = 1 + net.convs.length + net.denses.length;
  const g = net.grid;
  fillCard(b.input, (r, c) => (scene.grid[r * g + c] ? layerColour(0, depth) : OFF));
  net.convs.forEach((conv, li) => {
    const side = scene.sides[li];
    b.convs[li].forEach((cardK, k) => {
      const ne = conv.neurons[k];
      if (view === "sums") {
        const sums = scene.convSums[li][k];
        fillCard(cardK, (r, c) => {
          const z = sums[r * side + c];
          return Number.isNaN(z) ? OFF : sumColour(ne, z);
        });
      } else {
        const pooled = scene.convPooled[li][k];
        fillCard(cardK, (r, c) => (pooled[(r >> 1) * (side / 2) + (c >> 1)] ? layerColour(li + 1, depth) : OFF));
      }
    });
  });
  const colour = new THREE.Color();
  const set = ([r, g2, bl]: RGB) => colour.setRGB(r / 255, g2 / 255, bl / 255, THREE.SRGBColorSpace);
  net.denses.forEach((layer, li) => {
    layer.neurons.forEach((ne, j) => {
      const z = scene.denseSums[li][j];
      set(view === "sums"
        ? Number.isNaN(z) ? OFF : sumColour(ne, z)
        : scene.denseBits[li][j] ? layerColour(1 + net.convs.length + li, depth) : OFF);
      b.dense[li].setColorAt(j, colour);
    });
    b.dense[li].instanceColor!.needsUpdate = true;
  });

  // The ten digits: asked, they light; read, each grows to its sum.
  const ns = net.readout.neurons;
  const lo = Math.min(...ns.map((ne) => ne.lo + ne.b));
  const hi = Math.max(...ns.map((ne) => ne.hi + ne.b));
  const along = (v: number) => 0.08 + (1.6 * (v - lo)) / Math.max(hi - lo, 1);
  const lastAsk = new Map<number, boolean>();
  for (const t of scene.ticks) lastAsk.set(t.c, t.yes);
  for (let c = 0; c < 10; c++) {
    b.digitWant[c] = scene.scores ? along(scene.scores[c]) : 0.26;
    const asking = scene.cursor?.kind === "readout" && scene.cursor.index === c;
    // The others a cooler green than the layers' last, so the one read stands out.
    set(scene.digit === c || asking ? YELLOW : scene.scores || lastAsk.get(c) ? OTHER_DIGIT : OFF);
    b.digits.setColorAt(c, colour);
  }
  b.digits.instanceColor!.needsUpdate = true;
  const tick = scene.ticks[scene.ticks.length - 1];
  b.barWant = tick ? b.digitAt[0].x - 0.5 + along(tick.bar) : null;
}

// Everything that moves between answers.
function animate(net: Net, scene: Scene, b: Built, fx: Effects, dt: number, t: number) {
  const k = 1 - Math.exp(-dt * 9);
  const cur = scene.cursor;
  const conv = cur?.kind === "conv" ? cur : null;
  const read = new Set(conv ? readCards(net, b, conv) : []);

  // The pass being asked slides out below its deck; the cards it reads are edged.
  b.convs.forEach((deck, li) =>
    deck.forEach((c, i) => {
      const active = conv !== null && conv.li === li && conv.index === i;
      const want = active ? slid(c) : c.home;
      c.holder.position.lerp(want, k);
      (c.edges.material as THREE.LineBasicMaterial).color.set(active ? 0xfde725 : read.has(c) ? READ_EDGE : EDGE);
    }));
  (b.input.edges.material as THREE.LineBasicMaterial).color.set(read.has(b.input) ? READ_EDGE : EDGE);

  // The windows on the cards being read, and a thread to the cell filled.
  for (const w of b.windows) w.visible = false;
  b.link.visible = false;
  if (conv) {
    const at = windowsAt(net, b, conv);
    at.forEach((a, i) => {
      const w = b.windows[i];
      w.position.copy(a.centre);
      w.scale.set(a.width, a.width, 1);
      w.visible = true;
    });
    const out = b.convs[conv.li][conv.index];
    (b.link.geometry as THREE.BufferGeometry).setFromPoints([at[0].centre, onCard(out, conv.y, conv.x)]);
    b.link.visible = true;
  } else if (cur?.kind === "dense") {
    const w = b.windows[0];
    w.position.copy(b.denseAt[cur.li][cur.index]).add(new THREE.Vector3(0, 0, 0.07));
    w.scale.set(0.2, 0.2, 1);
    w.visible = true;
  }

  // A dense neuron's inputs fade once drawn in; it swells as it is asked.
  (b.taps.material as THREE.LineBasicMaterial).opacity = b.tapsAt < 0 ? 0 : Math.max(0, 1 - (t - b.tapsAt) / LINES_S) * 0.8;
  const m = new THREE.Matrix4();
  const one = new THREE.Quaternion();
  for (const [key, t0] of b.pulse) {
    const [li, j] = key.split(":").map(Number);
    const f = Math.min((t - t0) / 0.4, 1);
    m.compose(b.denseAt[li][j], one, new THREE.Vector3().setScalar(1 + 1.4 * (1 - f)));
    b.dense[li].setMatrixAt(j, m);
    b.dense[li].instanceMatrix.needsUpdate = true;
    if (f >= 1) b.pulse.delete(key);
  }

  // The digits grow to their sums, and the one read beats.
  const beat = scene.digit !== null ? 1 + 0.12 * Math.sin(t * 6) : 1;
  for (let c = 0; c < 10; c++) {
    b.digitLen[c] += (b.digitWant[c] - b.digitLen[c]) * k * 0.6;
    const len = b.digitLen[c];
    const p = b.digitAt[c];
    const s = scene.digit === c ? beat : 1;
    m.compose(new THREE.Vector3(p.x - 0.5 + len / 2, p.y, p.z), one, new THREE.Vector3(len, s, s));
    b.digits.setMatrixAt(c, m);
  }
  b.digits.instanceMatrix.needsUpdate = true;

  // The bar, sliding as the readout raises it.
  b.bar.visible = b.barWant !== null;
  if (b.barWant !== null) {
    b.barX += (b.barWant - b.barX) * k;
    b.bar.position.set(b.barX, (b.digitAt[0].y + b.digitAt[9].y) / 2, 0.16);
  }

  fx.update(t);
}
