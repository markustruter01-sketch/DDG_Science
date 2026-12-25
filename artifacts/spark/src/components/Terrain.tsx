import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { N, type Fine, type PlaceDetail } from '@/data/places';

// The real landscape at one watched place: terrain heights and an aerial photo, with ground movement draped on top.
// Heights: Terrain Tiles on AWS (terrarium encoding). Photo: USGS National Map, United States only; elsewhere plain shaded relief.
const HEIGHTS = (z: number, x: number, y: number) => `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/${z}/${x}/${y}.png`;
const PHOTO = (z: number, x: number, y: number) => `https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/${z}/${y}/${x}`;
const VIEW_KM = 10.5, GRID = 220;
export const LIFT = 1.5;    // heights are drawn 1.5 times taller; the caption says so

type Box = { x0: number; y0: number; size: number };     // web-mercator, world = 0..1
const mx = (lon: number) => (lon + 180) / 360;
const my = (lat: number) => { const s = Math.sin((lat * Math.PI) / 180); return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); };

function image(url: string): Promise<HTMLImageElement | null> {
  return new Promise((done) => {
    const im = new Image();
    const t = window.setTimeout(() => done(null), 15_000);
    im.crossOrigin = 'anonymous';
    im.onload = () => { window.clearTimeout(t); done(im); };
    im.onerror = () => { window.clearTimeout(t); done(null); };
    im.src = url;
  });
}

/** Tiles covering the box, drawn onto one square canvas. ok = share of tiles that arrived. */
async function mosaic(url: typeof HEIGHTS, z: number, b: Box, px: number, smooth: boolean) {
  const n = 2 ** z, c = document.createElement('canvas');
  c.width = c.height = px;
  const g = c.getContext('2d', { willReadFrequently: !smooth })!;
  g.imageSmoothingEnabled = smooth;
  const jobs: Promise<boolean>[] = [];
  for (let x = Math.floor(b.x0 * n); x <= Math.floor((b.x0 + b.size) * n); x++) {
    for (let y = Math.floor(b.y0 * n); y <= Math.floor((b.y0 + b.size) * n); y++) {
      jobs.push(image(url(z, x, y)).then((im) => {
        if (!im) return false;
        const at = (v: number, o: number) => ((v / n - o) / b.size) * px;
        g.drawImage(im, at(x, b.x0), at(y, b.y0), px / n / b.size + (smooth ? 0.7 : 0), px / n / b.size + (smooth ? 0.7 : 0));
        return true;
      }));
    }
  }
  const got = await Promise.all(jobs);
  return { c, g, ok: got.filter(Boolean).length / got.length };
}

const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export type TerrainState = 'loading' | 'photo' | 'relief' | 'flat' | 'no-webgl';

export function Terrain({ place, fine, at, scale, cell, onCell, onState, clear }:
  { place: PlaceDetail; fine: Fine | null; at: number; scale: number; cell: number; onCell: (c: number) => void; onState: (s: TerrainState) => void; clear: boolean }) {
  const mount = useRef<HTMLDivElement>(null);
  const paint = useRef<((at: number, cell: number, clear: boolean) => void) | null>(null);
  const live = useRef({ at, cell, clear, fine, onCell, onState });
  live.current = { at, cell, clear, fine, onCell, onState };

  useEffect(() => {
    const el = mount.current;
    if (!el) return;
    let dead = false;
    const trash: { dispose(): void }[] = [];
    const keep = <T extends { dispose(): void }>(x: T): T => (trash.push(x), x);
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); }
    catch { live.current.onState('no-webgl'); return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(renderer.domElement);
    live.current.onState('loading');

    const [nw, ne, se, sw] = place.corners;
    const lat = (nw[1] + se[1]) / 2, lon = (nw[0] + se[0]) / 2;
    const size = VIEW_KM / (40075 * Math.cos((lat * Math.PI) / 180));
    const box: Box = { x0: mx(lon) - size / 2, y0: my(lat) - size / 2, size };
    const uv = ([lo, la]: [number, number]) => [(mx(lo) - box.x0) / size, (my(la) - box.y0) / size] as const;
    const A = uv(nw), B = uv(ne), C = uv(sw);            // the block is a slightly turned square: two edges fix it
    const spot = (i: number, j: number) => [A[0] + (j / N) * (B[0] - A[0]) + (i / N) * (C[0] - A[0]), A[1] + (j / N) * (B[1] - A[1]) + (i / N) * (C[1] - A[1])] as const;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 1, 0.05, 80);
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = !still;
    controls.minDistance = 3; controls.maxDistance = 22; controls.maxPolarAngle = Math.PI * 0.47;
    controls.enablePan = false;
    scene.add(new THREE.HemisphereLight(0xffffff, new THREE.Color(css('--ng-night')), 1.7));
    const sun = new THREE.DirectionalLight(0xffffff, 1.9);
    sun.position.set(-6, 8, -5);
    scene.add(sun);
    const draw = () => renderer.render(scene, camera);
    const resize = () => {
      renderer.setSize(el.clientWidth, el.clientHeight, false);
      camera.aspect = el.clientWidth / el.clientHeight;
      camera.updateProjectionMatrix();
      draw();
    };
    const watch = new ResizeObserver(resize);
    watch.observe(el);
    let frame = 0;
    const ray = new THREE.Raycaster();
    let ground: THREE.Mesh | null = null, down: [number, number] | null = null;
    const onDown = (e: PointerEvent) => { down = [e.clientX, e.clientY]; };
    const onUp = (e: PointerEvent) => {
      if (!ground || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const r = renderer.domElement.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), camera);
      const hit = ray.intersectObject(ground)[0];
      if (!hit?.uv) return;
      const u = hit.uv.x - A[0], v = 1 - hit.uv.y - A[1];
      const e1 = [B[0] - A[0], B[1] - A[1]], e2 = [C[0] - A[0], C[1] - A[1]], det = e1[0] * e2[1] - e1[1] * e2[0];
      const j = Math.floor(((u * e2[1] - v * e2[0]) / det) * N), i = Math.floor(((e1[0] * v - e1[1] * u) / det) * N);
      if (i >= 0 && j >= 0 && i < N && j < N) live.current.onCell(i * N + j);
    };
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointerup', onUp);

    (async () => {
      const PX = 512;
      const [h, photo] = await Promise.all([mosaic(HEIGHTS, 13, box, PX, false), mosaic(PHOTO, 15, box, 2048, true)]);
      if (dead) return;
      const geo = keep(new THREE.PlaneGeometry(VIEW_KM, VIEW_KM, GRID, GRID));
      geo.rotateX(-Math.PI / 2);
      const pos = geo.attributes.position, tex = geo.attributes.uv;
      if (h.ok === 1) {
        const d = h.g.getImageData(0, 0, PX, PX).data;
        const px = (x: number, y: number) => {
          const k = (Math.min(PX - 1, Math.max(0, y)) * PX + Math.min(PX - 1, Math.max(0, x))) * 4;
          return d[k] * 256 + d[k + 1] + d[k + 2] / 256 - 32768;
        };
        const m = Array.from({ length: pos.count }, (_, k) => {        // mean of 3 x 3 pixels, so tile pixels do not show as steps
          const x = Math.round(tex.getX(k) * (PX - 1)), y = Math.round((1 - tex.getY(k)) * (PX - 1));
          let s = 0;
          for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) s += px(x + a, y + b);
          return s / 9;
        });
        const low = m.reduce((a, b) => Math.min(a, b), Infinity);
        m.forEach((v, k) => pos.setY(k, ((v - low) / 1000) * LIFT));
      }
      geo.computeVertexNormals();
      const good = photo.ok > 0.9;
      const base = keep(new THREE.MeshLambertMaterial({ color: good ? 0xffffff : new THREE.Color(css('--ng-text-3')) }));
      if (good) {
        const t = keep(new THREE.CanvasTexture(photo.c));
        t.colorSpace = THREE.SRGBColorSpace;
        t.anisotropy = renderer.capabilities.getMaxAnisotropy();
        base.map = t;
      }
      ground = new THREE.Mesh(geo, base);
      scene.add(ground);

      const S = 1536, cover = document.createElement('canvas');
      cover.width = cover.height = S;
      const g = cover.getContext('2d')!;
      const layer = keep(new THREE.CanvasTexture(cover));
      layer.colorSpace = THREE.SRGBColorSpace;
      layer.anisotropy = renderer.capabilities.getMaxAnisotropy();
      const drape = new THREE.Mesh(geo, keep(new THREE.MeshBasicMaterial({ map: layer, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 })));
      scene.add(drape);
      const ice = css('--ng-ice'), violet = css('--ng-violet'), white = css('--ng-text');
      const path = (pts: (readonly [number, number])[]) => { g.beginPath(); pts.forEach(([x, y], k) => (k ? g.lineTo(x * S, y * S) : g.moveTo(x * S, y * S))); g.closePath(); };
      const square = (i: number, j: number) => path([spot(i, j), spot(i, j + 1), spot(i + 1, j + 1), spot(i + 1, j)]);
      paint.current = (t, sel, hide) => {
        g.clearRect(0, 0, S, S);
        const tint = (v: number | null | undefined) => {
          if (!v) return;
          g.globalAlpha = 0.08 + 0.77 * Math.min(1, Math.abs(v) / scale);
          g.fillStyle = v > 0 ? ice : violet;
          g.fill();
        };
        if (!hide) {
          (place.mm[t] ?? []).forEach((v, k) => { square(Math.floor(k / N), k % N); tint(v); });
          const f = live.current.fine, now = f?.mm[f.quarters.indexOf(place.quarters[t])];
          if (f && now) {                       // inside the outline the finer squares replace the big ones
            const s = f.size_px / 16;           // 16 pixels of 30 m to one 480 m square
            f.rows.forEach((r, k) => {
              const c = f.cols[k];
              path([spot(r * s, c * s), spot(r * s, (c + 1) * s), spot((r + 1) * s, (c + 1) * s), spot((r + 1) * s, c * s)]);
              g.globalAlpha = 1; g.globalCompositeOperation = 'destination-out'; g.fill(); g.globalCompositeOperation = 'source-over';
              tint(now[k]);
            });
          }
        }
        g.globalAlpha = 0.5; g.strokeStyle = white; g.lineWidth = 2; g.setLineDash([10, 8]);
        path([spot(0, 0), spot(0, N), spot(N, N), spot(N, 0)]); g.stroke();
        g.setLineDash([]); g.globalAlpha = 1; g.lineWidth = 4;
        (place.outline ?? []).forEach((r) => { path(r.map(uv)); g.stroke(); });
        g.lineWidth = 6; square(Math.floor(sel / N), sel % N); g.stroke();
        layer.needsUpdate = true;
        draw();
      };
      paint.current(live.current.at, live.current.cell, live.current.clear);

      // Look at the watched square, not the middle of the block.
      const [hu, hv] = spot(place.site_cell[0] + 0.5, place.site_cell[1] + 0.5);
      const hx = Math.round(hu * GRID), hy = Math.round(hv * GRID), mid = pos.getY(hy * (GRID + 1) + hx) || 0;
      const look = new THREE.Vector3((hu - 0.5) * VIEW_KM, mid, (hv - 0.5) * VIEW_KM);
      controls.target.copy(look);
      const back = el.clientWidth < 600 ? 1.35 : 1;
      const end = look.clone().add(new THREE.Vector3(2.4 * back, 3.6 * back, 5.4 * back));
      const start = look.clone().add(new THREE.Vector3(0.1, 21, 0.6));
      const t0 = performance.now(), run = still ? 1 : 1800;
      let arriving = true;
      controls.enabled = false;
      const loop = () => {
        if (arriving) {
          const k = Math.min(1, (performance.now() - t0) / run), s = 1 - (1 - k) ** 3;
          camera.position.lerpVectors(start, end, s);
          camera.lookAt(controls.target);
          if (k === 1) { arriving = false; controls.enabled = true; }
        } else controls.update();
        draw();
        frame = requestAnimationFrame(loop);
      };
      resize();
      loop();
      live.current.onState(h.ok < 1 ? 'flat' : good ? 'photo' : 'relief');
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

  return <div ref={mount} className="terrain" role="img" aria-label={`3D landscape at ${place.title}, with ground movement coloured on top`} />;
}
