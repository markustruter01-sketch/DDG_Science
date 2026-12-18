import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { demoPoints, demoSources, type DemoPoint } from '../data/demo-data';

type Props = {
  paused: boolean;
  selectedPoint: string | null;
  onSelect: (point: DemoPoint | null) => void;
};

export function NetworkScene({ paused, selectedPoint, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const pointObjectsRef = useRef<Map<string, THREE.Mesh>>(new Map());
  const [fallback, setFallback] = useState(false);
  const pausedRef = useRef(paused);
  const onSelectRef = useRef(onSelect);
  pausedRef.current = paused;
  onSelectRef.current = onSelect;

  useEffect(() => {
    const host = containerRef.current;
    if (!host) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'low-power' });
    } catch {
      setFallback(true);
      return;
    }
    setFallback(false);
    const scene = new THREE.Scene();
    scene.background = new THREE.Color('#1d252d');
    scene.fog = new THREE.Fog('#1d252d', 8, 18);
    const camera = new THREE.PerspectiveCamera(42, 1, .1, 100);
    camera.position.set(0, .2, 7.8);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.setClearColor('#1d252d', 1);
    host.appendChild(renderer.domElement);

    scene.add(new THREE.AmbientLight(0xc6d0ce, 1.7));
    const keyLight = new THREE.PointLight(0xff8a5b, 40, 12);
    keyLight.position.set(-3, 3, 4);
    scene.add(keyLight);
    const coolLight = new THREE.PointLight(0x65b99c, 28, 10);
    coolLight.position.set(3, -2, 1);
    scene.add(coolLight);

    const root = new THREE.Group();
    scene.add(root);
    const centerGeometry = new THREE.IcosahedronGeometry(.34, 2);
    const centerMaterial = new THREE.MeshStandardMaterial({ color: '#f17b50', emissive: '#c9492c', emissiveIntensity: .35, roughness: .32, metalness: .15 });
    const center = new THREE.Mesh(centerGeometry, centerMaterial);
    root.add(center);
    const centerRing = new THREE.Mesh(new THREE.TorusGeometry(.56, .008, 6, 90), new THREE.MeshBasicMaterial({ color: '#ef8762', transparent: true, opacity: .68 }));
    centerRing.rotation.x = .8;
    root.add(centerRing);

    const orbitMaterial = new THREE.MeshBasicMaterial({ color: '#d0d7d0', transparent: true, opacity: .11 });
    const orbit1 = new THREE.Mesh(new THREE.TorusGeometry(2.45, .006, 4, 130), orbitMaterial);
    orbit1.rotation.set(.64, .18, .38);
    const orbit2 = new THREE.Mesh(new THREE.TorusGeometry(2.1, .005, 4, 120), orbitMaterial.clone());
    orbit2.rotation.set(1.25, -.48, -.3);
    const orbit3 = new THREE.Mesh(new THREE.TorusGeometry(2.85, .004, 4, 130), orbitMaterial.clone());
    orbit3.rotation.set(.1, .55, .85);
    root.add(orbit1, orbit2, orbit3);

    const positions = new Map<string, THREE.Vector3>();
    const pointObjects = new Map<string, THREE.Mesh>();
    const sourceColor = new Map<string, string>(demoSources.map((source) => [source.id, source.color] as const));
    const sourcePoints = demoPoints.filter((point) => point.kind === 'source');
    const eventPoints = demoPoints.filter((point) => point.kind === 'event');
    const materialFor = (point: DemoPoint, selected: boolean) => new THREE.MeshStandardMaterial({
      color: sourceColor.get(point.sourceId) ?? '#e97950',
      emissive: sourceColor.get(point.sourceId) ?? '#e97950',
      emissiveIntensity: selected ? .85 : point.kind === 'source' ? .45 : .2,
      roughness: .38,
      metalness: .05,
    });
    demoPoints.forEach((point) => {
      const position = new THREE.Vector3(...point.position);
      positions.set(point.id, position);
      const size = point.kind === 'source' ? .12 : .063;
      const mesh = new THREE.Mesh(new THREE.SphereGeometry(size, 20, 16), materialFor(point, point.id === selectedPoint));
      mesh.position.copy(position);
      mesh.userData.pointId = point.id;
      root.add(mesh);
      pointObjects.set(point.id, mesh);
    });
    pointObjectsRef.current = pointObjects;

    const linkPositions: number[] = [];
    demoPoints.filter((point) => point.kind === 'event').forEach((event) => {
      const parent = sourcePoints.find((source) => source.sourceId === event.sourceId);
      if (!parent) return;
      const from = positions.get(parent.id)!;
      const to = positions.get(event.id)!;
      linkPositions.push(from.x, from.y, from.z, to.x, to.y, to.z);
      const centerPos = new THREE.Vector3();
      centerPos.copy(from).lerp(to, .5);
      linkPositions.push(centerPos.x, centerPos.y, centerPos.z, 0, 0, 0);
    });
    const linksGeometry = new THREE.BufferGeometry();
    linksGeometry.setAttribute('position', new THREE.Float32BufferAttribute(linkPositions, 3));
    root.add(new THREE.LineSegments(linksGeometry, new THREE.LineBasicMaterial({ color: '#a8b8b0', transparent: true, opacity: .19 })));

    const dustGeometry = new THREE.BufferGeometry();
    const dustPositions = new Float32Array(420 * 3);
    let seed = 1928;
    for (let i = 0; i < dustPositions.length; i += 1) {
      seed = (seed * 16807) % 2147483647;
      dustPositions[i] = ((seed / 2147483647) * 2 - 1) * 8;
    }
    dustGeometry.setAttribute('position', new THREE.BufferAttribute(dustPositions, 3));
    scene.add(new THREE.Points(dustGeometry, new THREE.PointsMaterial({ color: '#c6ccc2', size: .012, transparent: true, opacity: .38 })));

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = .06;
    controls.enablePan = false;
    controls.minDistance = 5.7;
    controls.maxDistance = 10;
    controls.rotateSpeed = .55;
    controls.autoRotate = false;
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    const onPointerDown = (event: PointerEvent) => {
      const rect = renderer.domElement.getBoundingClientRect();
      pointer.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;
      raycaster.setFromCamera(pointer, camera);
      const hit = raycaster.intersectObjects(Array.from(pointObjects.values()), false)[0];
      const id = hit?.object.userData.pointId as string | undefined;
      onSelectRef.current(id ? demoPoints.find((point) => point.id === id) ?? null : null);
    };
    renderer.domElement.addEventListener('pointerup', onPointerDown);

    const resizeObserver = new ResizeObserver(() => {
      const width = host.clientWidth;
      const height = host.clientHeight;
      if (!width || !height) return;
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    });
    resizeObserver.observe(host);
    const width = host.clientWidth;
    const height = host.clientHeight;
    if (width && height) {
      camera.aspect = width / height;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height, false);
    }
    let frame = 0;
    let elapsed = 0;
    const animate = () => {
      frame = requestAnimationFrame(animate);
      if (!pausedRef.current) elapsed += .003;
      root.rotation.y = Math.sin(elapsed) * .06;
      root.rotation.x = Math.sin(elapsed * .7) * .025;
      center.rotation.y += paused ? 0 : .004;
      controls.update();
      renderer.render(scene, camera);
    };
    animate();
    const onContextLost = (event: Event) => { event.preventDefault(); setFallback(true); };
    renderer.domElement.addEventListener('webglcontextlost', onContextLost);

    return () => {
      cancelAnimationFrame(frame);
      resizeObserver.disconnect();
      renderer.domElement.removeEventListener('pointerup', onPointerDown);
      renderer.domElement.removeEventListener('webglcontextlost', onContextLost);
      controls.dispose();
      pointObjectsRef.current.clear();
      scene.traverse((object) => {
        if (object instanceof THREE.Mesh || object instanceof THREE.Points || object instanceof THREE.LineSegments) {
          object.geometry.dispose();
          const material = object.material;
          if (Array.isArray(material)) material.forEach((item) => item.dispose());
          else material.dispose();
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, []);

  useEffect(() => {
    pointObjectsRef.current.forEach((mesh, id) => {
      const selected = id === selectedPoint;
      mesh.scale.setScalar(selected ? 1.55 : 1);
      (mesh.material as THREE.MeshStandardMaterial).emissiveIntensity = selected ? 1.1 : (demoPoints.find((point) => point.id === id)?.kind === 'source' ? .45 : .2);
    });
  }, [selectedPoint]);

  return (
    <div ref={containerRef} className="scene-wrap" role="group" aria-label="Interactive 3D sample visualization">
      {fallback && (
        <div className="scene-fallback" role="status">
          <svg viewBox="0 0 700 300" aria-hidden="true">
            <g stroke="#9aaba5" strokeOpacity=".35" strokeWidth="1">
              <path d="M350 150 180 95M350 150 510 80M350 150 545 210M350 150 260 240M180 95 235 130M510 80 440 120M545 210 465 185M260 240 300 190" />
              <ellipse cx="350" cy="150" rx="215" ry="94" transform="rotate(-19 350 150)" fill="none" />
              <ellipse cx="350" cy="150" rx="190" ry="70" transform="rotate(28 350 150)" fill="none" />
            </g>
            <circle cx="350" cy="150" r="22" fill="#ef7950" />
            {demoPoints.filter((point) => point.kind === 'source').map((point, index) => {
              const coords = [[180, 95], [510, 80], [545, 210], [260, 240]][index];
              return <circle key={point.id} cx={coords[0]} cy={coords[1]} r="10" fill={demoSources[index].color} />;
            })}
            <g fill="#aabeb4">
              <circle cx="235" cy="130" r="4" /><circle cx="440" cy="120" r="4" /><circle cx="465" cy="185" r="4" /><circle cx="300" cy="190" r="4" />
            </g>
          </svg>
          <span>WebGL unavailable · simplified sample map</span>
        </div>
      )}
      <div className="scene-overlay">{fallback ? 'STATIC SAMPLE MAP' : 'DRAG TO ORBIT · SCROLL TO ZOOM'}</div>
      <div className="scene-accessibility" aria-label="Select a sample network point">
        {demoPoints.map((point) => <button type="button" key={point.id} onClick={() => onSelect(point)} data-testid={`button-select-${point.id}`}>Select {point.label}, sample point from {demoSources.find((source) => source.id === point.sourceId)?.name}</button>)}
        <button type="button" onClick={() => onSelect(null)} data-testid="button-clear-network-point">Clear selected network point</button>
      </div>
    </div>
  );
}
