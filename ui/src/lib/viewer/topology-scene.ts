// The three.js scene of a head topology study: the quad mesh in clay, outlined by the edges of
// its polygons, with the verified loops over it. Plain TypeScript, like the model viewer: the
// Svelte component gives it a canvas and calls its methods (ADR 0007).
//
// The surface is drawn as triangles, but only the edges of the polygons of the OBJ are outlined:
// a quad never shows the diagonal its display triangles split it by. Drawn on demand, not in a
// loop.
import {
  BufferAttribute,
  BufferGeometry,
  Color,
  DirectionalLight,
  DoubleSide,
  Group,
  HemisphereLight,
  LineBasicMaterial,
  LineSegments,
  Mesh,
  MeshStandardMaterial,
  PerspectiveCamera,
  Scene,
  Vector3,
  WebGLRenderer
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { PolygonMesh } from '../jobs/topology';
import {
  ViewerError,
  clampPixelRatio,
  clipPlanes,
  frameDistance,
  usableRadius,
  zoomLimits
} from './logic';

const FIELD_OF_VIEW = 40;
/** The head is looked at from the front, a little from the side and above. */
const VIEW_DIRECTION = new Vector3(0.35, 0.15, 1).normalize();
/** The loops in the orange the drawings show the ring windows in. */
const LOOP_COLOUR = 0xff5a00;

export class TopologyScene {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(FIELD_OF_VIEW, 1, 0.01, 100);
  private readonly controls: OrbitControls;
  private readonly surface = new MeshStandardMaterial({
    color: '#c9c3b8',
    roughness: 0.85,
    flatShading: true,
    side: DoubleSide,
    // Pushed back a little, so that the edges drawn on it are never hidden by it.
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 1
  });
  private readonly edgeMaterial = new LineBasicMaterial({ color: '#2d2a26' });
  private readonly loopMaterial = new LineBasicMaterial({ color: LOOP_COLOUR, depthTest: true });
  private group: Group | null = null;
  private loops: LineSegments | null = null;
  private loopsShown = true;
  private center = new Vector3();
  private radius = 1;
  private aspect = 1;
  private frame = 0;
  private disposed = false;
  private readonly onChange = () => this.requestRender();

  /** Throws a `webgl` ViewerError when the browser gives no WebGL context. */
  constructor(canvas: HTMLCanvasElement) {
    try {
      this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
    } catch (error) {
      throw new ViewerError('webgl', error);
    }
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setPixelRatio(clampPixelRatio(window.devicePixelRatio));
    this.scene.add(new HemisphereLight(0xffffff, 0x404848, 1.6));
    const sun = new DirectionalLight(0xffffff, 1.4);
    sun.position.set(1, 2, 3);
    this.camera.add(sun);
    this.scene.add(this.camera);
    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.listenToKeyEvents(canvas);
    this.controls.addEventListener('change', this.onChange);
  }

  /** Shows `mesh`, with `loops` as segments (two indices each) over it. */
  show(mesh: PolygonMesh, loops: Uint32Array): void {
    this.clear();
    const positions = new BufferAttribute(mesh.positions, 3);
    const surface = new BufferGeometry();
    surface.setAttribute('position', positions);
    surface.setIndex(new BufferAttribute(mesh.triangles, 1));
    surface.computeVertexNormals();
    const edges = new BufferGeometry();
    edges.setAttribute('position', positions);
    edges.setIndex(new BufferAttribute(mesh.edges, 1));
    const group = new Group();
    group.add(new Mesh(surface, this.surface));
    group.add(new LineSegments(edges, this.edgeMaterial));
    if (loops.length) {
      const path = new BufferGeometry();
      path.setAttribute('position', positions);
      path.setIndex(new BufferAttribute(loops, 1));
      this.loops = new LineSegments(path, this.loopMaterial);
      this.loops.renderOrder = 2;
      this.loops.visible = this.loopsShown;
      group.add(this.loops);
    }
    this.scene.add(group);
    this.group = group;

    surface.computeBoundingSphere();
    const sphere = surface.boundingSphere;
    this.center = sphere ? sphere.center.clone() : new Vector3();
    this.radius = usableRadius(sphere?.radius ?? 1);
    this.resetView();
  }

  setLoopsVisible(visible: boolean): void {
    this.loopsShown = visible;
    if (this.loops) this.loops.visible = visible;
    this.requestRender();
  }

  /** The colours of the theme: the clay of the surface and the ink of the edges. */
  setPalette(clay: string, wire: string): void {
    if (clay) this.surface.color = new Color(clay);
    if (wire) this.edgeMaterial.color = new Color(wire);
    this.requestRender();
  }

  resetView(): void {
    const distance = frameDistance(this.radius, FIELD_OF_VIEW, this.aspect);
    const limits = zoomLimits(this.radius, distance);
    const planes = clipPlanes(this.radius, limits.farthest);
    this.camera.near = planes.near;
    this.camera.far = planes.far;
    this.camera.position.copy(VIEW_DIRECTION).multiplyScalar(distance).add(this.center);
    this.camera.updateProjectionMatrix();
    this.controls.target.copy(this.center);
    this.controls.minDistance = limits.closest;
    this.controls.maxDistance = limits.farthest;
    this.controls.update();
    this.requestRender();
  }

  /** Follows the size of the element around the canvas; `inset` is hidden by the side cards. */
  resize(width: number, height: number, inset: number): void {
    if (width < 1 || height < 1) return;
    this.renderer.setSize(width, height, false);
    const hidden = Math.min(inset, width - 1);
    this.aspect = (width - hidden) / height;
    this.camera.aspect = width / height;
    this.camera.setViewOffset(width, height, hidden / 2, 0, width, height);
    this.camera.updateProjectionMatrix();
    this.requestRender();
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    this.controls.removeEventListener('change', this.onChange);
    this.controls.dispose();
    this.clear();
    this.surface.dispose();
    this.edgeMaterial.dispose();
    this.loopMaterial.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  private clear(): void {
    if (!this.group) return;
    this.scene.remove(this.group);
    // The three geometries share one position attribute: each frees its own buffers.
    this.group.traverse((object) => {
      if (object instanceof Mesh || object instanceof LineSegments) object.geometry.dispose();
    });
    this.group = null;
    this.loops = null;
  }

  private requestRender(): void {
    if (this.disposed || this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      // Damping keeps moving the camera after the pointer is released: update() says so.
      const moving = this.controls.update();
      this.renderer.render(this.scene, this.camera);
      if (moving) this.requestRender();
    });
  }
}
