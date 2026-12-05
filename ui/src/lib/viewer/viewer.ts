// The three.js scene of the model viewer. Plain TypeScript, no framework: a Svelte component
// only gives it a canvas and calls its methods (see ADR 0007).
//
// Models can reach 500,000 triangles and 4096 x 4096 textures, so nothing here costs time per
// triangle after the file is loaded: the geometry is never copied, switching mode only
// reassigns materials mesh by mesh, and the scene is drawn when something changed, not in a loop.
import {
  Box3,
  Color,
  DoubleSide,
  Material,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PMREMGenerator,
  PerspectiveCamera,
  Scene,
  Sphere,
  Texture,
  Vector3,
  WebGLRenderer,
  type BufferGeometry,
  type Object3D,
  type WebGLRenderTarget
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import {
  DEFAULT_VIEW_MODE,
  ViewerError,
  clampPixelRatio,
  clipPlanes,
  frameDistance,
  usableRadius,
  zoomLimits,
  type ViewMode
} from './logic';

const FIELD_OF_VIEW = 40;
/** Where the camera sits relative to the target at the start: slightly above, from the front. */
const VIEW_DIRECTION = new Vector3(0.55, 0.35, 1).normalize();
const CLAY_COLOUR = '#b9b1a6';

export class ModelViewer {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(FIELD_OF_VIEW, 1, 0.1, 100);
  private readonly controls: OrbitControls;
  private readonly environment: WebGLRenderTarget;
  private readonly resources = new Set<{ dispose(): void }>();

  /** The materials of the file, kept so that `textured` is exact whatever happened since. */
  private readonly originalMaterials = new Map<Mesh, Material | Material[]>();
  private readonly meshes: Mesh[] = [];
  private readonly colourMaterials = new Map<Material, Material>();
  private clayMaterial: Material | null = null;
  private wireframeMaterial: Material | null = null;

  private model: Object3D | null = null;
  private frame = { center: new Vector3(), radius: 1 };
  private mode: ViewMode = DEFAULT_VIEW_MODE;
  private animationFrame = 0;
  private abort: AbortController | null = null;
  private disposed = false;

  private readonly onControlsChange = () => this.requestRender();

  /** Throws a `webgl` ViewerError when the browser gives no WebGL context. */
  constructor(private readonly canvas: HTMLCanvasElement) {
    try {
      this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
    } catch (error) {
      throw new ViewerError('webgl', error);
    }
    // Transparent: the page background (a theme token) shows through.
    this.renderer.setClearColor(0x000000, 0);
    this.renderer.setPixelRatio(clampPixelRatio(window.devicePixelRatio));

    // A neutral room as the only light, so that PBR materials look right with no asset to fetch.
    const generator = new PMREMGenerator(this.renderer);
    this.environment = generator.fromScene(new RoomEnvironment(), 0.04);
    generator.dispose();
    this.scene.environment = this.environment.texture;

    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.listenToKeyEvents(canvas);
    this.controls.addEventListener('change', this.onControlsChange);
  }

  /** Loads a GLB and frames it. Rejects with a `load` ViewerError. */
  async load(url: string): Promise<void> {
    this.abort = new AbortController();
    let gltfScene: Object3D;
    try {
      const response = await fetch(url, { signal: this.abort.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const buffer = await response.arrayBuffer();
      const gltf = await new GLTFLoader().parseAsync(buffer, '');
      gltfScene = gltf.scene;
    } catch (error) {
      throw new ViewerError('load', error);
    }
    if (this.disposed) {
      disposeObject(gltfScene);
      return;
    }

    this.model = gltfScene;
    gltfScene.traverse((object) => {
      if (!(object instanceof Mesh)) return;
      this.meshes.push(object);
      this.originalMaterials.set(object, object.material);
    });
    this.scene.add(gltfScene);

    const sphere = new Box3().setFromObject(gltfScene).getBoundingSphere(new Sphere());
    this.frame = { center: sphere.center, radius: usableRadius(sphere.radius) };
    this.applyMode();
    this.resetView();
  }

  /** Switches the way the loaded model is drawn. Cheap: it only reassigns materials. */
  setMode(mode: ViewMode): void {
    if (mode === this.mode) return;
    this.mode = mode;
    this.applyMode();
    this.requestRender();
  }

  /** Puts the camera back where it started, framing the whole model. */
  resetView(): void {
    const { center, radius } = this.frame;
    const distance = frameDistance(radius, FIELD_OF_VIEW, this.camera.aspect);
    const limits = zoomLimits(radius, distance);
    const planes = clipPlanes(radius, limits.farthest);
    this.camera.near = planes.near;
    this.camera.far = planes.far;
    this.camera.position.copy(VIEW_DIRECTION).multiplyScalar(distance).add(center);
    this.camera.updateProjectionMatrix();
    this.controls.target.copy(center);
    this.controls.minDistance = limits.closest;
    this.controls.maxDistance = limits.farthest;
    this.controls.update();
    this.requestRender();
  }

  /** Follows the size of the element around the canvas. */
  resize(width: number, height: number): void {
    if (width < 1 || height < 1) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.requestRender();
  }

  /** Frees the GPU memory, the listeners and the pending frame. Safe to call twice. */
  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.abort?.abort();
    cancelAnimationFrame(this.animationFrame);
    this.controls.removeEventListener('change', this.onControlsChange);
    this.controls.dispose();
    if (this.model) {
      // Free the file's own materials, not the display-mode ones currently on the meshes.
      this.mode = DEFAULT_VIEW_MODE;
      this.applyMode();
      this.scene.remove(this.model);
      disposeObject(this.model);
    }
    // Materials made for the display modes. The textures they share belong to the file's own
    // materials, freed above.
    for (const resource of this.resources) resource.dispose();
    this.resources.clear();
    this.environment.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  private applyMode(): void {
    for (const mesh of this.meshes) {
      const original = this.originalMaterials.get(mesh);
      if (!original) continue;
      mesh.material = this.materialFor(mesh, original);
    }
  }

  private materialFor(mesh: Mesh, original: Material | Material[]): Material | Material[] {
    switch (this.mode) {
      case 'textured':
        return original;
      case 'colour':
        return Array.isArray(original)
          ? original.map((material) => this.colourMaterial(material, mesh.geometry))
          : this.colourMaterial(original, mesh.geometry);
      case 'clay':
        return (this.clayMaterial ??= this.track(
          new MeshStandardMaterial({ color: new Color(CLAY_COLOUR), roughness: 0.85, metalness: 0 })
        ));
      case 'wireframe':
        return (this.wireframeMaterial ??= this.track(
          new MeshBasicMaterial({ color: new Color(CLAY_COLOUR), wireframe: true })
        ));
    }
  }

  /** Unlit twin of a material: its base colour and map only, made once per original. */
  private colourMaterial(original: Material, geometry: BufferGeometry): Material {
    const cached = this.colourMaterials.get(original);
    if (cached) return cached;
    const source = original as Partial<MeshStandardMaterial>;
    const material = this.track(
      new MeshBasicMaterial({
        color: source.color ?? new Color(0xffffff),
        map: source.map ?? null,
        vertexColors: geometry.hasAttribute('color'),
        side: original.side === DoubleSide ? DoubleSide : undefined,
        transparent: original.transparent,
        opacity: original.opacity,
        alphaTest: original.alphaTest
      })
    );
    this.colourMaterials.set(original, material);
    return material;
  }

  private track<T extends { dispose(): void }>(resource: T): T {
    this.resources.add(resource);
    return resource;
  }

  /** Asks for one draw at the next frame; asking twice before it happens draws once. */
  private requestRender(): void {
    if (this.disposed || this.animationFrame) return;
    this.animationFrame = requestAnimationFrame(() => {
      this.animationFrame = 0;
      // Damping keeps moving the camera after the pointer is released: update() says so.
      const moving = this.controls.update();
      this.renderer.render(this.scene, this.camera);
      if (moving) this.requestRender();
    });
  }
}

/** Frees the geometries, materials and textures of an object tree. */
function disposeObject(root: Object3D): void {
  root.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    object.geometry.dispose();
    const materials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of materials) {
      for (const value of Object.values(material)) {
        if (value instanceof Texture) value.dispose();
      }
      material.dispose();
    }
  });
}
