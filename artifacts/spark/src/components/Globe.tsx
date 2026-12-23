import { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';

// A light three.js globe: land as dots (Natural Earth, public domain), a faint grid,
// an Ice rim, and illustrative satellite orbits. Colours come only from Night Glass tokens.

const R = 1;

function token(name: string): THREE.Color {
  return new THREE.Color(getComputedStyle(document.documentElement).getPropertyValue(name).trim());
}

function onSphere(latDeg: number, lonDeg: number, r = R): THREE.Vector3 {
  const lat = THREE.MathUtils.degToRad(latDeg);
  const lon = THREE.MathUtils.degToRad(lonDeg);
  return new THREE.Vector3(r * Math.cos(lat) * Math.cos(lon), r * Math.sin(lat), -r * Math.cos(lat) * Math.sin(lon));
}

function ring(radius: number, segments = 256): THREE.BufferGeometry {
  const pts = Array.from({ length: segments + 1 }, (_, i) => {
    const a = (i / segments) * Math.PI * 2;
    return new THREE.Vector3(Math.cos(a) * radius, 0, Math.sin(a) * radius);
  });
  return new THREE.BufferGeometry().setFromPoints(pts);
}

// Orbit shapes are illustrative only: not live positions and not to scale.
const ORBITS = [
  { tilt: 98, node: 20, radius: 1.22, speed: 0.22, color: '--ng-ice' },
  { tilt: 98, node: 200, radius: 1.22, speed: 0.22, color: '--ng-ice' },
  { tilt: 98, node: 110, radius: 1.3, speed: 0.19, color: '--ng-violet' },
];

export type GlobePoint = [lat: number, lon: number, cls: 'see' | 'thin' | 'blind'];
const POINT_COLOR = { see: '--ng-ice', thin: '--ng-violet', blind: '--ng-amber' } as const;

/** points: watched sites, coloured by whether the radar can see them. onPick: a click on the sphere, once the camera has flown in. */
export function Globe({ points, onPick }: { points?: GlobePoint[]; onPick?: (lat: number, lon: number) => { lat: number; lon: number; go: () => void } | null }) {
  const pickRef = useRef(onPick);
  pickRef.current = onPick;
  const mount = useRef<HTMLDivElement>(null);
  const worldRef = useRef<{ world: THREE.Group; redraw: () => void } | null>(null);

  useEffect(() => {
    const el = mount.current;
    if (!el) return;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const white = token('--ng-text');
    const disposables: { dispose(): void }[] = [];
    const keep = <T extends { dispose(): void }>(x: T): T => (disposables.push(x), x);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      el.dataset.fallback = 'true'; // CSS shows a plain note instead
      return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 50);
    camera.position.set(0, 1.1, 5.4);

    const world = new THREE.Group();
    world.rotation.y = THREE.MathUtils.degToRad(15); // start facing the Americas, where the watched sites are
    scene.add(world);

    // Solid body so the far side stays hidden.
    world.add(new THREE.Mesh(keep(new THREE.SphereGeometry(R * 0.995, 64, 64)), keep(new THREE.MeshBasicMaterial({ color: token('--ng-night') }))));

    // Grid.
    const gridMat = keep(new THREE.LineBasicMaterial({ color: white, transparent: true, opacity: 0.07 }));
    for (let lat = -60; lat <= 60; lat += 30) {
      const g = keep(ring(R * Math.cos(THREE.MathUtils.degToRad(lat)) * 1.001));
      const line = new THREE.Line(g, gridMat);
      line.position.y = R * Math.sin(THREE.MathUtils.degToRad(lat));
      world.add(line);
    }
    for (let lon = 0; lon < 180; lon += 30) {
      const line = new THREE.Line(keep(ring(R * 1.001)), gridMat);
      line.rotation.set(Math.PI / 2, THREE.MathUtils.degToRad(lon), 0, 'YXZ');
      world.add(line);
    }

    // Rim glow.
    const rim = new THREE.Mesh(
      keep(new THREE.SphereGeometry(R * 1.09, 64, 64)),
      keep(new THREE.ShaderMaterial({
        uniforms: { glow: { value: token('--ng-ice') } },
        vertexShader: 'varying vec3 n; void main(){ n = normalize(normalMatrix * normal); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }',
        fragmentShader: 'uniform vec3 glow; varying vec3 n; void main(){ float i = pow(0.72 - dot(n, vec3(0.0,0.0,1.0)), 3.0); gl_FragColor = vec4(glow, 1.0) * i; }',
        side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
      })),
    );
    scene.add(rim);

    // Land dots.
    let cancelled = false;
    const dotMat = keep(new THREE.PointsMaterial({ color: white, size: 0.011, transparent: true, opacity: 0.6, sizeAttenuation: true }));
    fetch(`${import.meta.env.BASE_URL}land-dots.json`)
      .then((r) => r.json())
      .then((d: { dots: [number, number][] }) => {
        if (cancelled) return;
        const pos = new Float32Array(d.dots.length * 3);
        d.dots.forEach(([lat, lon], i) => onSphere(lat, lon, R * 1.002).toArray(pos, i * 3));
        const g = keep(new THREE.BufferGeometry());
        g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
        world.add(new THREE.Points(g, dotMat));
      })
      .catch(() => { /* the grid and rim still draw */ });

    // Orbits and satellites.
    const sats = ORBITS.map((o) => {
      const plane = new THREE.Group();
      plane.rotation.set(0, THREE.MathUtils.degToRad(o.node), THREE.MathUtils.degToRad(o.tilt), 'YZX');
      const color = token(o.color);
      plane.add(new THREE.Line(keep(ring(o.radius)), keep(new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.35 }))));
      const sat = new THREE.Mesh(keep(new THREE.SphereGeometry(0.014, 12, 12)), keep(new THREE.MeshBasicMaterial({ color })));
      plane.add(sat);
      scene.add(plane);
      return { sat, ...o, phase: o.node };
    });
    const place = (t: number) => sats.forEach((s) => {
      const a = s.phase + t * s.speed;
      s.sat.position.set(Math.cos(a) * s.radius, 0, Math.sin(a) * s.radius);
    });

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enablePan = false;
    controls.enableZoom = false;
    controls.enableDamping = !still;
    controls.minPolarAngle = Math.PI * 0.2;
    controls.maxPolarAngle = Math.PI * 0.8;

    const start = performance.now();
    const elapsed = () => (still ? 0 : (performance.now() - start) / 1000);
    const size = () => {
      const { clientWidth: w, clientHeight: h } = el;
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.position.setLength(Math.max(5.4, 5.4 * (1.15 * h) / w)); // keep globe and orbits inside the frame
      camera.updateProjectionMatrix();
      draw(elapsed()); // resizing clears the canvas, so always redraw straight away
    };
    const draw = (t: number) => { place(t); controls.update(); renderer.render(scene, camera); };

    worldRef.current = { world, redraw: () => draw(elapsed()) };
    let frame = 0;
    // A click flies in to the place, then opens it. A drag still just turns the globe.
    let down: [number, number] | null = null, fly: { from: THREE.Vector3; to: THREE.Vector3; t0: number; go: () => void } | null = null;
    const ray = new THREE.Raycaster();
    const ball = new THREE.Sphere(new THREE.Vector3(), R);
    const onDown = (e: PointerEvent) => { down = [e.clientX, e.clientY]; };
    const onUp = (e: PointerEvent) => {
      if (!down || fly || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const r = renderer.domElement.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, 1 - ((e.clientY - r.top) / r.height) * 2), camera);
      const hit = ray.ray.intersectSphere(ball, new THREE.Vector3());
      if (!hit) return;
      world.worldToLocal(hit).normalize();
      const got = pickRef.current?.(THREE.MathUtils.radToDeg(Math.asin(hit.y)), THREE.MathUtils.radToDeg(Math.atan2(-hit.z, hit.x)));
      if (!got) return;
      if (still) { got.go(); return; }
      controls.enabled = false;
      fly = { from: camera.position.clone(), to: world.localToWorld(onSphere(got.lat, got.lon, 1.35)), t0: performance.now(), go: got.go };
    };
    renderer.domElement.addEventListener('pointerdown', onDown);
    renderer.domElement.addEventListener('pointerup', onUp);
    const loop = () => {
      if (fly) {
        const k = Math.min(1, (performance.now() - fly.t0) / 1100), s = k * k * (3 - 2 * k);
        const len = THREE.MathUtils.lerp(fly.from.length(), fly.to.length(), s);
        camera.position.lerpVectors(fly.from.clone().normalize(), fly.to.clone().normalize(), s).setLength(len);
        camera.lookAt(0, 0, 0);
        renderer.render(scene, camera);
        if (k === 1) { fly.go(); return; }
        frame = requestAnimationFrame(loop);
        return;
      }
      world.rotation.y += 0.0006;
      draw(elapsed());
      frame = requestAnimationFrame(loop);
    };
    const observer = new ResizeObserver(size);
    observer.observe(el);
    size();
    if (still) controls.addEventListener('change', () => renderer.render(scene, camera));
    else frame = requestAnimationFrame(loop);

    return () => {
      worldRef.current = null;
      cancelled = true;
      cancelAnimationFrame(frame);
      observer.disconnect();
      controls.dispose();
      disposables.forEach((d) => d.dispose());
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  useEffect(() => {
    const w = worldRef.current;
    if (!w || !points?.length) return;
    const made = (Object.keys(POINT_COLOR) as (keyof typeof POINT_COLOR)[]).map((cls) => {
      const here = points.filter((p) => p[2] === cls);
      const g = new THREE.BufferGeometry();
      g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(here.flatMap(([la, lo]) => onSphere(la, lo, R * 1.008).toArray())), 3));
      const m = new THREE.PointsMaterial({ color: token(POINT_COLOR[cls]), size: 0.028, sizeAttenuation: true, transparent: true, opacity: 0.95 });
      const o = new THREE.Points(g, m);
      w.world.add(o);
      return { o, g, m };
    });
    w.redraw();
    return () => made.forEach(({ o, g, m }) => { o.removeFromParent(); g.dispose(); m.dispose(); });
  }, [points]);

  return <div ref={mount} className="globe" role="img" aria-label="A globe showing land as dots, the sites we watch coloured by whether radar can see them, and illustrative satellite orbits" />;
}
