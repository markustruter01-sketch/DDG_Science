import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { N, type Fine, type PlaceDetail } from '@/data/places';

// The real landscape at one watched place, as a cut block of earth: true terrain heights, an aerial photo, sun and shadow.
// Ground movement is shown twice: as colour on the surface, and as the surface itself rising and sinking (drawn far bigger than life).
// Heights: Terrain Tiles on AWS (terrarium encoding). Photo: USGS National Map, United States only; elsewhere tinted relief.
const HEIGHTS = (z: number, x: number, y: number) => `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/${z}/${x}/${y}.png`;
const PHOTO = 'https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/export';
const VIEW_KM = 10.5, GRID = 256, ROW = GRID + 1, BASE = 0.7;
export const LIFT = 2;          // hills are drawn twice as tall; the caption says so
export const BULGE_M = 140;     // movement at full colour is drawn as this many metres of rise or sink; the caption says so
const M = N * 16;               // the movement field: one value per 30 m
const SUN = new THREE.Vector3(-6, 4.2, -5).normalize();

type Box = { x0: number; y0: number; size: number };     // web-mercator, world = 0..1
const mx = (lon: number) => (lon + 180) / 360;
const my = (lat: number) => { const s = Math.sin((lat * Math.PI) / 180); return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); };

function image(url: string, ms: number): Promise<HTMLImageElement | null> {
  return new Promise((done) => {
    const im = new Image();
    const t = window.setTimeout(() => { im.src = ''; done(null); }, ms);
    im.crossOrigin = 'anonymous';
    im.onload = () => { window.clearTimeout(t); done(im); };
    im.onerror = () => { window.clearTimeout(t); done(null); };
    im.src = url;
  });
}

/** Height tiles covering the box, as metres on a PX x PX grid. Few tiles, each tried three times: one slow tile must not flatten the land. */
async function heights(b: Box, PX: number, tick: (got: number, of: number) => void): Promise<Float32Array | null> {
  let z = 14;
  while (z > 8 && b.size * 2 ** z > 2.6) z--;
  const n = 2 ** z, c = document.createElement('canvas');
  c.width = c.height = PX;
  const g = c.getContext('2d', { willReadFrequently: true })!;
  g.imageSmoothingEnabled = false;
  const todo: [number, number][] = [];
  for (let x = Math.floor(b.x0 * n); x <= Math.floor((b.x0 + b.size) * n); x++) for (let y = Math.floor(b.y0 * n); y <= Math.floor((b.y0 + b.size) * n); y++) todo.push([x, y]);
  let got = 0;
  tick(0, todo.length);
  const all = await Promise.all(todo.map(async ([x, y]) => {
    for (let k = 0; k < 3; k++) {
      const im = await image(HEIGHTS(z, x, y) + (k ? `?try=${k}` : ''), 40_000);
      if (!im) continue;
      const at = (v: number, o: number) => ((v / n - o) / b.size) * PX;
      g.drawImage(im, at(x, b.x0), at(y, b.y0), PX / n / b.size, PX / n / b.size);
      tick(++got, todo.length);
      return true;
    }
    return false;
  }));
  if (all.includes(false)) return null;
  const d = g.getImageData(0, 0, PX, PX).data, out = new Float32Array(PX * PX);
  for (let k = 0; k < out.length; k++) out[k] = d[k * 4] * 256 + d[k * 4 + 1] + d[k * 4 + 2] / 256 - 32768;
  return out;
}

/** One aerial photo of the whole box. Null where the service has no picture (outside the United States) or does not answer. */
async function photo(b: Box, px: number): Promise<HTMLImageElement | null> {
  const W = 2 * Math.PI * 6378137, X = (v: number) => (v - 0.5) * W, Y = (v: number) => (0.5 - v) * W;
  const im = await image(`${PHOTO}?bbox=${X(b.x0)},${Y(b.y0 + b.size)},${X(b.x0 + b.size)},${Y(b.y0)}&bboxSR=3857&imageSR=3857&size=${px},${px}&format=jpg&f=image`, 60_000);
  if (!im) return null;
  const c = document.createElement('canvas');
  c.width = c.height = 24;
  const g = c.getContext('2d', { willReadFrequently: true })!;
  g.drawImage(im, 0, 0, 24, 24);
  const d = g.getImageData(0, 0, 24, 24).data;
  let lo = 255, hi = 0;
  for (let k = 0; k < d.length; k += 4) { const v = (d[k] + d[k + 1] + d[k + 2]) / 3; lo = Math.min(lo, v); hi = Math.max(hi, v); }
  return hi - lo < 6 ? null : im;          // one flat colour means "no picture here"
}

const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const rgb = (name: string) => { const c = new THREE.Color(css(name)); return [Math.round(c.r * 255), Math.round(c.g * 255), Math.round(c.b * 255)] as const; };
const ease = (k: number) => 1 - (1 - k) ** 3;

export type TerrainState = 'loading' | 'photo' | 'relief' | 'flat' | 'no-webgl';

export function Terrain({ place, fine, at, scale, cell, onCell, onState, clear }:
  { place: PlaceDetail; fine: Fine | null; at: number; scale: number; cell: number; onCell: (c: number) => void; onState: (s: TerrainState) => void; clear: boolean }) {
  const mount = useRef<HTMLDivElement>(null);
  const paint = useRef<((at: number, cell: number, clear: boolean) => void) | null>(null);
  const live = useRef({ at, cell, clear, fine, onCell, onState });
  live.current = { at, cell, clear, fine, onCell, onState };
  const [wait, setWait] = useState<string | null>('Building the landscape…');

  useEffect(() => {
    const el = mount.current;
    if (!el) return;
    let dead = false;
    const trash: { dispose(): void }[] = [];
    const keep = <T extends { dispose(): void }>(x: T): T => (trash.push(x), x);
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false }); }
    catch { live.current.onState('no-webgl'); return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.3;
    el.appendChild(renderer.domElement);
    live.current.onState('loading');
    setWait('Building the landscape…');

    const [nw, ne, se, sw] = place.corners;
    const lat = (nw[1] + se[1]) / 2, lon = (nw[0] + se[0]) / 2;
    const size = VIEW_KM / (40075 * Math.cos((lat * Math.PI) / 180));
    const box: Box = { x0: mx(lon) - size / 2, y0: my(lat) - size / 2, size };
    const uv = ([lo, la]: [number, number]) => [(mx(lo) - box.x0) / size, (my(la) - box.y0) / size] as const;
    const A = uv(nw), B = uv(ne), C = uv(sw);            // the block is a slightly turned square: two edges fix it
    const e1 = [B[0] - A[0], B[1] - A[1]], e2 = [C[0] - A[0], C[1] - A[1]], det = e1[0] * e2[1] - e1[1] * e2[0];
    const spot = (i: number, j: number) => [A[0] + (j / N) * e1[0] + (i / N) * e2[0], A[1] + (j / N) * e1[1] + (i / N) * e2[1]] as const;
    const inBlock = (u: number, v: number) => [(((u - A[0]) * e2[1] - (v - A[1]) * e2[0]) / det) * N, ((e1[0] * (v - A[1]) - e1[1] * (u - A[0])) / det) * N] as const;   // -> [col, row] in squares

    const night = new THREE.Color(css('--ng-night')), ice = new THREE.Color(css('--ng-ice'));
    const scene = new THREE.Scene();
    const haze = night.clone().lerp(ice, 0.16);
    scene.fog = new THREE.FogExp2(haze, 0.022);
    const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 200);
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = !still;
    controls.minDistance = 1.6; controls.maxDistance = 24; controls.maxPolarAngle = Math.PI * 0.485;
    controls.enablePan = false;
    controls.autoRotateSpeed = 0.45;

    // Sky: a dome that glows faintly at the horizon, with a few stars. Night Glass, not a weather report.
    const dome = new THREE.Mesh(keep(new THREE.SphereGeometry(90, 32, 16)), keep(new THREE.ShaderMaterial({
      side: THREE.BackSide, depthWrite: false, fog: false,
      uniforms: { top: { value: night }, glow: { value: night.clone().lerp(ice, 0.3) } },
      vertexShader: 'varying float h; void main(){ h = normalize(position).y; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'uniform vec3 top; uniform vec3 glow; varying float h; void main(){ float k = exp(-abs(h) * 5.5); gl_FragColor = vec4(mix(top, glow, k), 1.0); }',
    })));
    scene.add(dome);
    const starAt = new Float32Array(700 * 3);
    for (let k = 0; k < 700; k++) {
      const a = Math.random() * Math.PI * 2, y = 0.08 + Math.random() * 0.92, r = Math.sqrt(1 - y * y);
      starAt.set([Math.cos(a) * r * 85, y * 85, Math.sin(a) * r * 85], k * 3);
    }
    const starGeo = keep(new THREE.BufferGeometry());
    starGeo.setAttribute('position', new THREE.BufferAttribute(starAt, 3));
    scene.add(new THREE.Points(starGeo, keep(new THREE.PointsMaterial({ color: 0xffffff, size: 1.4, sizeAttenuation: false, transparent: true, opacity: 0.55, fog: false, depthWrite: false }))));

    scene.add(new THREE.HemisphereLight(0xcfe3ff, 0x3a332b, 1.25));
    const sun = new THREE.DirectionalLight(0xffe6c4, 2.7);
    sun.position.copy(SUN).multiplyScalar(20);
    scene.add(sun);

    let dirty = true;                       // draw only when something changed
    const resize = () => {
      renderer.setSize(el.clientWidth, el.clientHeight, false);
      camera.aspect = el.clientWidth / Math.max(1, el.clientHeight);
      camera.updateProjectionMatrix();
      dirty = true;
    };
    const watch = new ResizeObserver(resize);
    watch.observe(el);
    let frame = 0;
    const ray = new THREE.Raycaster();
    let ground: THREE.Mesh | null = null, down: [number, number] | null = null;
    const onDown = (e: PointerEvent) => { down = [e.clientX, e.clientY]; controls.autoRotate = false; };
    const onUp = (e: PointerEvent) => {
      if (!ground || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const r = renderer.domElement.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), camera);
      const hit = ray.intersectObject(ground)[0];
      if (!hit?.uv) return;
      const [j, i] = inBlock(hit.uv.x, 1 - hit.uv.y).map(Math.floor);
      if (i >= 0 && j >= 0 && i < N && j < N) live.current.onCell(i * N + j);
    };
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointerup', onUp);
    renderer.domElement.addEventListener('wheel', onDown as unknown as EventListener, { passive: true });
    controls.addEventListener('change', () => { dirty = true; });

    (async () => {
      const PX = 512;
      const shot = photo(box, 2048);                        // starts now, never holds the land back
      const raw = await heights(box, PX, (got, of) => { if (!dead) setWait(`Loading the shape of the land… ${got} of ${of}`); });
      if (dead) return;

      // ---- the land ----
      const geo = keep(new THREE.PlaneGeometry(VIEW_KM, VIEW_KM, GRID, GRID));
      geo.rotateX(-Math.PI / 2);
      const pos = geo.attributes.position as THREE.BufferAttribute;
      const H = new Float32Array(ROW * ROW);                // drawn height of each point, km, before any movement
      if (raw) {
        const px = (x: number, y: number) => raw[Math.min(PX - 1, Math.max(0, y)) * PX + Math.min(PX - 1, Math.max(0, x))];
        let low = Infinity;
        for (let r = 0; r < ROW; r++) for (let c = 0; c < ROW; c++) {      // mean of 3 x 3 pixels, so tile pixels do not show as steps
          const x = Math.round((c / GRID) * (PX - 1)), y = Math.round((r / GRID) * (PX - 1));
          let s = 0;
          for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) s += px(x + a, y + b);
          H[r * ROW + c] = s / 9;
          low = Math.min(low, s / 9);
        }
        for (let k = 0; k < H.length; k++) H[k] = ((H[k] - low) / 1000) * LIFT;
      }
      for (let k = 0; k < H.length; k++) pos.setY(k, H[k]);
      geo.computeVertexNormals();
      const top = H.reduce((a, b) => Math.max(a, b), 0.001);

      // ---- its skin: photo or tinted relief, with the hills' own shadows laid in ----
      const shade = document.createElement('canvas');
      shade.width = shade.height = ROW;
      {
        const g = shade.getContext('2d')!, im = g.createImageData(ROW, ROW), sp = VIEW_KM / GRID;
        const hx = SUN.x / Math.hypot(SUN.x, SUN.z), hz = SUN.z / Math.hypot(SUN.x, SUN.z), rise = (SUN.y / Math.hypot(SUN.x, SUN.z)) * sp;
        for (let r = 0; r < ROW; r++) for (let c = 0; c < ROW; c++) {
          let dark = 0;
          const h0 = H[r * ROW + c];
          for (let s = 1.5; s < 90; s += 1.5) {             // walk towards the sun; anything taller than the ray shadows this point
            const x = Math.round(c + hx * s), y = Math.round(r + hz * s);
            if (x < 0 || y < 0 || x > GRID || y > GRID) break;
            const over = H[y * ROW + x] - (h0 + rise * s);
            if (over > 0) dark = Math.max(dark, Math.min(1, over / 0.05));
          }
          const v = Math.round(255 * (1 - 0.5 * dark)), k = (r * ROW + c) * 4;
          im.data[k] = v; im.data[k + 1] = v; im.data[k + 2] = Math.min(255, v + 10); im.data[k + 3] = 255;
        }
        g.putImageData(im, 0, 0);
      }
      const tint = document.createElement('canvas');        // used until, or instead of, the photo
      tint.width = tint.height = ROW;
      {
        const g = tint.getContext('2d')!, im = g.createImageData(ROW, ROW), nor = geo.attributes.normal;
        const stops: [number, number[]][] = [[0, [52, 70, 56]], [0.35, [96, 104, 74]], [0.65, [132, 120, 98]], [0.88, [168, 164, 158]], [1, [236, 240, 244]]];
        for (let k = 0; k < H.length; k++) {
          const t = H[k] / top;
          let a = stops[0], b = stops[stops.length - 1];
          for (let s = 0; s < stops.length - 1; s++) if (t >= stops[s][0] && t <= stops[s + 1][0]) { a = stops[s]; b = stops[s + 1]; }
          const f = (t - a[0]) / Math.max(1e-6, b[0] - a[0]), steep = Math.min(1, Math.max(0, (0.93 - nor.getY(k)) / 0.3));
          for (let q = 0; q < 3; q++) im.data[k * 4 + q] = (a[1][q] + (b[1][q] - a[1][q]) * f) * (1 - steep) + [104, 100, 96][q] * steep;
          im.data[k * 4 + 3] = 255;
        }
        g.putImageData(im, 0, 0);
      }
      const skin = document.createElement('canvas');
      const map = keep(new THREE.CanvasTexture(skin));
      map.colorSpace = THREE.SRGBColorSpace;
      map.anisotropy = renderer.capabilities.getMaxAnisotropy();
      const dress = (im: HTMLImageElement | null) => {
        skin.width = skin.height = im ? 2048 : 1024;
        const g = skin.getContext('2d')!;
        g.imageSmoothingQuality = 'high';
        if (im) { g.filter = 'brightness(1.18) saturate(1.12) contrast(1.04)'; g.drawImage(im, 0, 0, skin.width, skin.height); g.filter = 'none'; }
        else g.drawImage(tint, 0, 0, skin.width, skin.height);
        g.globalCompositeOperation = 'multiply';
        g.drawImage(shade, 0, 0, skin.width, skin.height);
        g.globalCompositeOperation = 'source-over';
        map.needsUpdate = true;
        dirty = true;
      };
      dress(null);
      ground = new THREE.Mesh(geo, keep(new THREE.MeshStandardMaterial({ map, roughness: 0.96, metalness: 0 })));
      scene.add(ground);

      // ---- the cut sides of the block, and the glass it stands on ----
      {
        const edge: number[] = [];
        for (let c = 0; c <= GRID; c++) edge.push(c);                                 // north
        for (let r = 1; r <= GRID; r++) edge.push(r * ROW + GRID);                    // east
        for (let c = GRID - 1; c >= 0; c--) edge.push(GRID * ROW + c);                // south
        for (let r = GRID - 1; r >= 0; r--) edge.push(r * ROW);                       // west, back to the start
        const LAYERS = 7, at3: number[] = [], col: number[] = [], idx: number[] = [];
        const soil = new THREE.Color(0x6b5744), deep = new THREE.Color(0x0d0e12), band = new THREE.Color();
        edge.forEach((k) => {
          for (let l = 0; l <= LAYERS; l++) {
            const f = l / LAYERS;
            at3.push(pos.getX(k), H[k] + (-BASE - H[k]) * f, pos.getZ(k));
            band.copy(soil).lerp(deep, Math.min(1, f * 1.15)).multiplyScalar(l % 2 ? 0.82 : 1);
            col.push(band.r, band.g, band.b);
          }
        });
        for (let e = 0; e < edge.length - 1; e++) for (let l = 0; l < LAYERS; l++) {
          const a = e * (LAYERS + 1) + l, b = a + LAYERS + 1;
          idx.push(a, a + 1, b, b, a + 1, b + 1);
        }
        const wall = keep(new THREE.BufferGeometry());
        wall.setAttribute('position', new THREE.Float32BufferAttribute(at3, 3));
        wall.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
        wall.setIndex(idx);
        wall.computeVertexNormals();
        scene.add(new THREE.Mesh(wall, keep(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 1, side: THREE.DoubleSide }))));
        const pad = document.createElement('canvas');
        pad.width = pad.height = 256;
        const g = pad.getContext('2d')!, glow = g.createRadialGradient(128, 128, 20, 128, 128, 128), [r, gr, b] = rgb('--ng-ice');
        glow.addColorStop(0, `rgba(${r},${gr},${b},0.20)`); glow.addColorStop(0.55, `rgba(${r},${gr},${b},0.06)`); glow.addColorStop(1, `rgba(${r},${gr},${b},0)`);
        g.fillStyle = glow; g.fillRect(0, 0, 256, 256);
        const floor = new THREE.Mesh(keep(new THREE.PlaneGeometry(VIEW_KM * 3.4, VIEW_KM * 3.4)), keep(new THREE.MeshBasicMaterial({ map: keep(new THREE.CanvasTexture(pad)), transparent: true, depthWrite: false, fog: false })));
        floor.rotation.x = -Math.PI / 2; floor.position.y = -BASE - 0.01;
        scene.add(floor);
      }

      // ---- movement: one smooth field, used for both the colour and the rise and sink ----
      const W3 = [0, 1, 2].map((o) => Float32Array.from({ length: 16 }, (_, s) => Math.exp(-(((s + 0.5) / 16 - 0.5 - (o - 1)) ** 2) / (2 * 0.42 ** 2))));
      type Field = { v: Float32Array; w: Float32Array };
      const made = new Map<string, Field>();
      const still0: Field = { v: new Float32Array(M * M), w: new Float32Array(M * M) };
      const field = (t: number): Field => {
        const f = live.current.fine, fq = f ? f.quarters.indexOf(place.quarters[t]) : -1, key = `${t}:${fq}`;
        const old = made.get(key);
        if (old) return old;
        const mm = place.mm[t] ?? [], out: Field = { v: new Float32Array(M * M), w: new Float32Array(M * M) };
        for (let py = 0; py < M; py++) for (let px = 0; px < M; px++) {      // each 480 m square blends softly into its neighbours
          const ci = py >> 4, cj = px >> 4;
          let sum = 0, seen = 0, all = 0;
          for (let a = 0; a < 3; a++) for (let b = 0; b < 3; b++) {
            const i = ci + a - 1, j = cj + b - 1;
            if (i < 0 || j < 0 || i >= N || j >= N) continue;
            const g = W3[a][py & 15] * W3[b][px & 15], val = mm[i * N + j];
            all += g;
            if (val != null) { sum += g * val; seen += g; }
          }
          out.v[py * M + px] = seen ? sum / seen : 0;
          out.w[py * M + px] = all ? seen / all : 0;
        }
        const now = f && fq >= 0 ? f.mm[fq] : null;
        if (f && now) f.rows.forEach((r, k) => {             // inside the outline the finer readings replace the blend
          const val = now[k], c = f.cols[k];
          for (let y = r * f.size_px; y < Math.min(M, (r + 1) * f.size_px); y++) for (let x = c * f.size_px; x < Math.min(M, (c + 1) * f.size_px); x++) {
            out.v[y * M + x] = val ?? 0; out.w[y * M + x] = val == null ? 0 : 1;
          }
        });
        if (made.size > 48) made.clear();
        made.set(key, out);
        return out;
      };
      const cur: Field = { v: new Float32Array(M * M), w: new Float32Array(M * M) };
      let from: Field = still0, to: Field = still0, t0 = -1e9, moving = false;

      const spotOf = new Int32Array(ROW * ROW).fill(-1);     // which field value sits under each point of the land
      for (let r = 0; r < ROW; r++) for (let c = 0; c < ROW; c++) {
        const [j, i] = inBlock(c / GRID, r / GRID), x = Math.floor(j * 16), y = Math.floor(i * 16);
        if (x >= 0 && y >= 0 && x < M && y < M) spotOf[r * ROW + c] = y * M + x;
      }
      const K = BULGE_M / 1000 / scale;                      // km drawn per mm measured

      const S = 1024, cover = document.createElement('canvas'), small = document.createElement('canvas');
      cover.width = cover.height = S; small.width = small.height = M;
      const g = cover.getContext('2d')!, gs = small.getContext('2d')!, bits = gs.createImageData(M, M);
      g.imageSmoothingQuality = 'high';
      const layer = keep(new THREE.CanvasTexture(cover));
      layer.colorSpace = THREE.SRGBColorSpace;
      layer.anisotropy = renderer.capabilities.getMaxAnisotropy();
      scene.add(new THREE.Mesh(geo, keep(new THREE.MeshBasicMaterial({ map: layer, transparent: true, depthWrite: false, toneMapped: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }))));
      const up = rgb('--ng-ice'), dn = rgb('--ng-violet'), white = css('--ng-text');
      const path = (pts: (readonly [number, number])[]) => { g.beginPath(); pts.forEach(([x, y], k) => (k ? g.lineTo(x * S, y * S) : g.moveTo(x * S, y * S))); g.closePath(); };
      let sel = live.current.cell;
      const show = () => {
        for (let k = 0; k < M * M; k++) {
          const v = cur.v[k], c = v > 0 ? up : dn, q = k * 4;
          bits.data[q] = c[0]; bits.data[q + 1] = c[1]; bits.data[q + 2] = c[2];
          bits.data[q + 3] = 255 * cur.w[k] * 0.66 * Math.min(1, Math.abs(v) / scale) ** 1.25;
        }
        gs.putImageData(bits, 0, 0);
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.clearRect(0, 0, S, S);
        g.setTransform((e1[0] * S) / M, (e1[1] * S) / M, (e2[0] * S) / M, (e2[1] * S) / M, A[0] * S, A[1] * S);
        g.drawImage(small, 0, 0);
        g.setTransform(1, 0, 0, 1, 0, 0);
        g.globalAlpha = 0.45; g.strokeStyle = white; g.lineWidth = 1.5; g.setLineDash([8, 7]);
        path([spot(0, 0), spot(0, N), spot(N, N), spot(N, 0)]); g.stroke();
        g.setLineDash([]); g.globalAlpha = 1; g.lineWidth = 3;
        (place.outline ?? []).forEach((r) => { path(r.map(uv)); g.stroke(); });
        g.lineWidth = 4; const i = Math.floor(sel / N), j = sel % N;
        path([spot(i, j), spot(i, j + 1), spot(i + 1, j + 1), spot(i + 1, j)]); g.stroke();
        layer.needsUpdate = true;
        for (let k = 0; k < spotOf.length; k++) { const s = spotOf[k]; if (s >= 0) pos.setY(k, H[k] + cur.v[s] * cur.w[s] * K); }
        pos.needsUpdate = true;
        geo.computeVertexNormals();
        dirty = true;
      };
      const step = (now: number) => {
        if (!moving) return;
        const k = still ? 1 : Math.min(1, (now - t0) / 240), e = ease(k);
        for (let q = 0; q < M * M; q++) { cur.v[q] = from.v[q] + (to.v[q] - from.v[q]) * e; cur.w[q] = from.w[q] + (to.w[q] - from.w[q]) * e; }
        if (k === 1) moving = false;
        show();
      };
      paint.current = (t, cellNow, hide) => {
        const next = hide ? still0 : field(t);
        sel = cellNow;
        if (next === to && !moving) { show(); return; }       // only the picked square changed
        from = { v: cur.v.slice(), w: cur.w.slice() }; to = next; t0 = performance.now(); moving = true;
      };
      paint.current(live.current.at, live.current.cell, live.current.clear);

      // Look at the watched square, not the middle of the block.
      const [hu, hv] = spot(place.site_cell[0] + 0.5, place.site_cell[1] + 0.5);
      const mid = H[Math.round(hv * GRID) * ROW + Math.round(hu * GRID)] || 0;
      const look = new THREE.Vector3((hu - 0.5) * VIEW_KM, mid, (hv - 0.5) * VIEW_KM);
      controls.target.copy(look);
      const back = el.clientWidth < 600 ? 1.4 : 1;
      const end = look.clone().add(new THREE.Vector3(2.6 * back, 2.6 * back, 5.4 * back));
      const under = (p: THREE.Vector3) => H[Math.min(GRID, Math.max(0, Math.round((p.z / VIEW_KM + 0.5) * GRID))) * ROW + Math.min(GRID, Math.max(0, Math.round((p.x / VIEW_KM + 0.5) * GRID)))];
      for (let k = 0; k <= 10; k++) {          // never start inside a hill: lift the view until the line to the target clears the land
        const p = end.clone().lerp(look, k / 12), need = under(p) + 0.35 - p.y;
        if (need > 0) end.y += need * (12 / (12 - k));
      }
      const start = look.clone().add(new THREE.Vector3(0.4, 19, 1.2));
      const born = performance.now(), run = still ? 1 : 2200;
      let arriving = true;
      controls.enabled = false;
      const loop = (now: number) => {
        step(now);
        if (arriving) {
          const k = Math.min(1, (now - born) / run);
          camera.position.lerpVectors(start, end, ease(k));
          camera.lookAt(controls.target);
          dirty = true;
          if (k === 1) { arriving = false; controls.enabled = true; controls.autoRotate = !still; }
        } else controls.update();
        if (dirty) { dirty = false; renderer.render(scene, camera); }
        frame = requestAnimationFrame(loop);
      };
      resize();
      frame = requestAnimationFrame(loop);
      setWait(null);
      live.current.onState(raw ? 'relief' : 'flat');
      const im = await shot;
      if (dead || !im) return;
      dress(im);
      if (raw) live.current.onState('photo');
    })();

    return () => {
      dead = true;
      paint.current = null;
      cancelAnimationFrame(frame);
      watch.disconnect();
      controls.dispose();
      trash.forEach((x) => x.dispose());
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [place, scale]);

  useEffect(() => { paint.current?.(at, cell, clear); }, [at, cell, clear, fine]);

  return (
    <div className="terrain-wrap">
      <div ref={mount} className="terrain" role="img" aria-label={`3D landscape at ${place.title}, with ground movement shown on the land`} />
      {wait && <p className="terrain-wait">{wait}</p>}
    </div>
  );
}
