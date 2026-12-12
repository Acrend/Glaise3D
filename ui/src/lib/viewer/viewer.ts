// The three.js scene of the model viewer. Plain TypeScript, no framework: a Svelte component
// only gives it a canvas and calls its methods (see ADR 0007).
//
// Models can reach 500,000 triangles and 4096 x 4096 textures, so nothing here costs time per
// triangle after the file is loaded: the geometry is never copied, switching mode only
// reassigns materials mesh by mesh, and the scene is drawn when something changed, not in a loop.
// The one exception is a clip that plays: then, and only then, a frame asks for the next one.
import {
  AnimationMixer,
  Box3,
  Color,
  DoubleSide,
  FrontSide,
  GridHelper,
  Group,
  LoopRepeat,
  Material,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PMREMGenerator,
  PerspectiveCamera,
  Scene,
  SkeletonHelper,
  SkinnedMesh,
  Sphere,
  SRGBColorSpace,
  Vector3,
  WebGLRenderer,
  type AnimationClip,
  type BufferGeometry,
  type Object3D,
  type Side,
  WebGLRenderTarget
} from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import type { FittingPiece, TextileFitting } from '../stage/fitting';
import { disposeObject } from './resources';
import { TextileScene } from './textile-scene';
import {
  DEFAULT_VIEW_MODE,
  ViewerError,
  clampPixelRatio,
  clipPlanes,
  clipSampleTimes,
  followFrame,
  frameDelta,
  frameDistance,
  usableRadius,
  zoomLimits,
  type ViewMode
} from './logic';

const FIELD_OF_VIEW = 40;
/** Where the camera sits relative to the target at the start: slightly above, from the front. */
const VIEW_DIRECTION = new Vector3(0.55, 0.35, 1).normalize();
const CACHE_SIZE = 3;
const CLAY_COLOUR = '#b9b1a6';

/** What a loaded file holds, for the shell to offer the matching buttons. */
export interface ModelContent {
  /** Bones of the skeleton; 0 for a file with none. */
  bones: number;
  /** The clip the file carries, if any (the first one when there are several). */
  clip: { duration: number } | null;
}

interface ParsedModel {
  root: Object3D;
  clips: AnimationClip[];
}

export class ModelViewer {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(FIELD_OF_VIEW, 1, 0.1, 100);
  private readonly controls: OrbitControls;
  private readonly environment: WebGLRenderTarget;
  private readonly grid = new GridHelper(4, 40, 0xffffff, 0xffffff);
  private readonly cache = new Map<string, ParsedModel>();

  /** The materials of the file, kept so that `textured` is exact whatever happened since. */
  private readonly originalMaterials = new Map<Mesh, Material | Material[]>();
  private readonly meshes: Mesh[] = [];
  private readonly colourMaterials = new Map<Material, Material>();
  private clayColour = CLAY_COLOUR;
  private wireColour = CLAY_COLOUR;
  private clayMaterial: MeshStandardMaterial | null = null;
  private readonly wireMaterials = new Map<
    Side,
    { surface: MeshStandardMaterial; lines: MeshBasicMaterial }
  >();
  /** The line layers of the wireframe mode, one child per mesh of the model. */
  private readonly wireOverlays: Mesh[] = [];

  private model: Object3D | null = null;
  private source: { url: string; creation: string; rest: boolean; content: ModelContent } | null =
    null;
  private textile?: TextileScene;
  private visible = false;
  private clipDuration = 0;
  private clipTime = 0;
  private skeletonHelper: SkeletonHelper | null = null;
  private skeletonShown = false;
  private mixer: AnimationMixer | null = null;
  private playing = false;
  /** When the last frame was drawn while playing; null when nothing moved since. */
  private lastFrameMs: number | null = null;
  private frameAspect = 1;
  private frame = { center: new Vector3(), radius: 1 };
  private mode: ViewMode = DEFAULT_VIEW_MODE;
  private animationFrame = 0;
  private abort: AbortController | null = null;
  private disposed = false;

  private cameraPeer: ModelViewer | undefined;
  private syncingCamera = false;
  private readonly onControlsChange = () => {
    this.requestRender();
    if (!this.syncingCamera) this.cameraPeer?.copyCamera(this);
  };
  private readonly onVisibilityChange = () => this.syncRendering();

  /** Throws a `webgl` ViewerError when the browser gives no WebGL context. */
  constructor(
    canvas: HTMLCanvasElement,
    private readonly onTime: (seconds: number) => void
  ) {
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
    const room = new RoomEnvironment();
    this.environment = generator.fromScene(room, 0.04);
    room.dispose();
    generator.dispose();
    this.scene.environment = this.environment.texture;
    this.grid.material.transparent = true;
    this.grid.material.opacity = 0.22;
    this.grid.material.depthWrite = false;
    this.grid.visible = true;
    this.scene.add(this.grid);
    document.addEventListener('visibilitychange', this.onVisibilityChange);

    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.listenToKeyEvents(canvas);
    this.controls.addEventListener('change', this.onControlsChange);
  }

  /** Leaves the current model in place until the latest requested file is ready to draw. */
  async show(
    url: string,
    { creation, rest = false }: { creation: string; rest?: boolean }
  ): Promise<ModelContent | null> {
    this.abort?.abort();
    const request = new AbortController();
    this.abort = request;
    if (this.source?.url === url && this.source.rest === rest) return this.source.content;

    let parsed = this.cache.get(url);
    if (!parsed) {
      try {
        const response = await fetch(url, { signal: request.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const buffer = await response.arrayBuffer();
        const gltf = await new GLTFLoader().parseAsync(buffer, '');
        if (request.signal.aborted) {
          disposeObject(gltf.scene, true);
          return null;
        }
        parsed = { root: gltf.scene, clips: gltf.animations };
      } catch (error) {
        if (request.signal.aborted) return null;
        throw new ViewerError('load', error);
      }
    }

    const reframe = this.source?.creation !== creation;
    this.detachModel();
    // Insertion order gives the cache its eviction order. Keep parsed data and free the
    // detached model's GPU resources, which Three.js uploads again if the model returns.
    this.cache.delete(url);
    this.cache.set(url, parsed);
    if (this.cache.size > CACHE_SIZE) {
      const oldest = this.cache.keys().next().value;
      if (oldest !== undefined) {
        const evicted = this.cache.get(oldest);
        if (evicted) disposeObject(evicted.root, true);
        this.cache.delete(oldest);
      }
    }
    const content = this.attachModel(parsed, reframe, rest);
    this.source = { url, creation, rest, content };
    return content;
  }

  private attachModel(
    { root: gltfScene, clips }: ParsedModel,
    reframe: boolean,
    restOnly: boolean
  ): ModelContent {
    this.model = gltfScene;
    const bones = new Set<Object3D>();
    gltfScene.traverse((object) => {
      if (!(object instanceof Mesh)) return;
      this.meshes.push(object);
      this.originalMaterials.set(object, object.material);
      if (object instanceof SkinnedMesh) {
        for (const bone of object.skeleton.bones) bones.add(bone);
        // Culling uses the bounds of the bind pose: a moving limb would vanish at the edges.
        object.frustumCulled = false;
      }
    });
    this.scene.add(gltfScene);

    // Measured before a clip poses the model: its size, and where its skeleton is in it.
    const rest = new Box3().setFromObject(gltfScene);
    const skeletonAtRest = boundsOfBones(gltfScene, bones);

    const clip = restOnly ? null : (clips[0] ?? null);
    if (clip) {
      this.mixer = new AnimationMixer(gltfScene);
      this.mixer.clipAction(clip).setLoop(LoopRepeat, Infinity).play();
      // Pose the model at the start of the clip before it is measured and drawn.
      this.mixer.update(0);
    }
    if (bones.size > 0) {
      this.skeletonHelper = this.makeSkeletonHelper(gltfScene);
      this.scene.add(this.skeletonHelper);
    }

    const room = clip ? this.roomOfClip(gltfScene, bones, clip, rest, skeletonAtRest) : rest;
    const sphere = room.getBoundingSphere(new Sphere());
    this.clipDuration = clip?.duration ?? 0;
    this.grid.position.set(
      sphere.center.x,
      Number.isFinite(rest.min.y) ? rest.min.y : 0,
      sphere.center.z
    );
    const gridScale = usableRadius(sphere.radius) * 1.4;
    this.grid.scale.setScalar(gridScale);
    const previous = this.frame;
    this.frame = { center: sphere.center, radius: usableRadius(sphere.radius) };
    this.applyMode();
    if (reframe) this.resetView();
    else this.followView(previous);
    return { bones: bones.size, clip: clip ? { duration: clip.duration } : null };
  }

  /**
   * The room a clip takes. The bounds of a skinned mesh are those of its bind pose, so a
   * character that runs away would leave the picture: the bones are followed through the clip
   * instead, with around them as much of the model as there is around the skeleton at rest.
   */
  private roomOfClip(
    root: Object3D,
    bones: Set<Object3D>,
    clip: AnimationClip,
    rest: Box3,
    skeletonAtRest: Box3
  ): Box3 {
    if (!this.mixer || bones.size === 0) return rest;
    const flesh = Math.max(
      0,
      ...rest.max.clone().sub(skeletonAtRest.max).toArray(),
      ...skeletonAtRest.min.clone().sub(rest.min).toArray()
    );
    const room = new Box3();
    for (const time of clipSampleTimes(clip.duration)) {
      this.mixer.setTime(time);
      room.union(boundsOfBones(root, bones));
    }
    this.mixer.setTime(0);
    root.updateMatrixWorld(true);
    return room.expandByScalar(flesh);
  }

  showTextile(
    url: string | undefined,
    fitting: TextileFitting | undefined,
    onThumbnail: (id: string, screenshot: string) => void,
    onUnavailable: (ids: string[]) => void
  ): void {
    if (!fitting || !this.model || !this.source?.rest || this.source.url !== url) {
      this.textile?.dispose();
      this.textile = undefined;
      this.requestRender();
      return;
    }
    const textile = (this.textile ??= new TextileScene(
      this.model,
      () => this.requestRender(),
      (garments) => this.makeGarmentWireframe(garments),
      (asset, piece) => this.captureGarment(asset, piece)
    ));
    textile.setWireframe(this.mode === 'wireframe');
    this.scene.add(textile.clothes);
    textile.show(fitting, onThumbnail, onUnavailable);
  }

  private captureGarment(asset: Group, piece: FittingPiece): string | undefined {
    const size = 240;
    const target = new WebGLRenderTarget(size, size, { samples: 4, colorSpace: SRGBColorSpace });
    const camera = new PerspectiveCamera(FIELD_OF_VIEW, 1, 0.001, 100);
    const parent = asset.parent;
    const position = asset.position.clone();
    const scale = asset.scale.clone();
    const previousTarget = this.renderer.getRenderTarget();
    const background = this.scene.background;
    const grid = this.grid.visible;
    const clothes = this.textile?.clothes;
    const helper = this.skeletonHelper;
    const skeleton = helper?.visible ?? false;
    try {
      asset.position.set(0, 0, 0);
      asset.scale.setScalar(1);
      this.scene.add(asset);
      if (clothes) clothes.visible = false;
      this.grid.visible = false;
      if (helper) helper.visible = false;
      this.scene.background = new Color(0x282e37);
      for (const [mesh, material] of this.originalMaterials) mesh.material = material;
      for (const wire of this.wireOverlays) wire.visible = false;
      const frame = new Box3().setFromObject(asset).getBoundingSphere(new Sphere());
      const radius = Math.max(0.001, frame.radius);
      const distance = frameDistance(radius, FIELD_OF_VIEW, 1);
      const direction =
        piece.slot === 'back' ? new Vector3(0.63, 0.16, -1) : new Vector3(0.29, 0.11, 1);
      camera.position.copy(direction.normalize().multiplyScalar(distance).add(frame.center));
      camera.near = Math.max(0.00001, distance - radius * 2.5);
      camera.far = distance + radius * 6;
      camera.lookAt(frame.center);
      camera.updateProjectionMatrix();
      this.renderer.setRenderTarget(target);
      this.renderer.render(this.scene, camera);
      const pixels = new Uint8Array(size * size * 4);
      this.renderer.readRenderTargetPixels(target, 0, 0, size, size, pixels);
      const canvas = document.createElement('canvas');
      canvas.width = canvas.height = size;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      const image = ctx.createImageData(size, size);
      for (let y = 0; y < size; y++) {
        const stride = size * 4;
        image.data.set(pixels.subarray((size - y - 1) * stride, (size - y) * stride), y * stride);
      }
      ctx.putImageData(image, 0, 0);
      return canvas.toDataURL('image/webp', 0.88);
    } finally {
      this.renderer.setRenderTarget(previousTarget);
      target.dispose();
      asset.removeFromParent();
      parent?.add(asset);
      asset.position.copy(position);
      asset.scale.copy(scale);
      this.scene.background = background;
      this.grid.visible = grid;
      if (helper) helper.visible = skeleton;
      if (clothes) clothes.visible = true;
      for (const [mesh, original] of this.originalMaterials)
        mesh.material = this.materialFor(mesh, original);
      for (const wire of this.wireOverlays) wire.visible = true;
    }
  }

  cancelPending(): void {
    this.abort?.abort();
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.syncRendering();
  }

  private syncRendering(): void {
    if (this.visible && !document.hidden) {
      this.requestRender();
    } else {
      cancelAnimationFrame(this.animationFrame);
      this.animationFrame = 0;
      this.lastFrameMs = null;
    }
  }

  setGridVisible(visible: boolean): void {
    this.grid.visible = visible;
    this.requestRender();
  }

  setPalette(grid: string, clay: string, wire: string): void {
    if (grid) this.grid.material.color.set(grid);
    if (clay) this.clayColour = clay;
    if (wire) this.wireColour = wire;
    this.clayMaterial?.color.set(this.clayColour);
    for (const { surface, lines } of this.wireMaterials.values()) {
      surface.color.set(this.clayColour);
      lines.color.set(this.wireColour);
    }
    this.requestRender();
  }

  seek(seconds: number): void {
    if (!this.mixer) return;
    this.clipTime = Math.min(Math.max(0, seconds), Math.max(0, this.clipDuration - 0.000001));
    this.mixer.setTime(this.clipTime);
    this.lastFrameMs = null;
    this.requestRender();
  }

  /** Shows or hides the skeleton, drawn through the mesh so that every bone can be seen. */
  setSkeletonVisible(visible: boolean): void {
    this.skeletonShown = visible;
    if (this.skeletonHelper) this.skeletonHelper.visible = visible;
    this.requestRender();
  }

  /** Plays the clip in a loop, or holds it where it is. Without a clip it changes nothing. */
  setPlaying(playing: boolean): void {
    if (!this.mixer || playing === this.playing) return;
    this.playing = playing;
    this.lastFrameMs = null;
    this.requestRender();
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
    const distance = frameDistance(radius, FIELD_OF_VIEW, this.frameAspect);
    this.placeCamera(VIEW_DIRECTION.clone().multiplyScalar(distance).add(center), center);
  }

  /** Keeps the angle and the zoom the user chose when another file of the creation comes. */
  private followView(previous: { center: Vector3; radius: number }): void {
    const view = followFrame(
      { center: previous.center.toArray(), radius: previous.radius },
      { center: this.frame.center.toArray(), radius: this.frame.radius },
      this.camera.position.toArray(),
      this.controls.target.toArray()
    );
    this.placeCamera(new Vector3(...view.position), new Vector3(...view.target));
  }

  private placeCamera(position: Vector3, target: Vector3): void {
    const { radius } = this.frame;
    const distance = frameDistance(radius, FIELD_OF_VIEW, this.frameAspect);
    const limits = zoomLimits(radius, distance);
    const planes = clipPlanes(radius, limits.farthest);
    this.camera.near = planes.near;
    this.camera.far = planes.far;
    this.camera.position.copy(position);
    this.camera.updateProjectionMatrix();
    this.controls.target.copy(target);
    this.controls.minDistance = limits.closest;
    this.controls.maxDistance = limits.farthest;
    this.controls.update();
    this.requestRender();
  }

  /** Follows the other model's angle and relative zoom, even if its bounds differ. */
  private copyCamera(other: ModelViewer): void {
    if (this.disposed) return;
    const frame = (viewer: ModelViewer) => ({
      center: viewer.frame.center.toArray(),
      radius: viewer.frame.radius
    });
    const view = followFrame(
      frame(other),
      frame(this),
      other.camera.position.toArray(),
      other.controls.target.toArray()
    );
    this.syncingCamera = true;
    this.placeCamera(new Vector3(...view.position), new Vector3(...view.target));
    this.syncingCamera = false;
  }

  linkCamera(peer: ModelViewer): () => void {
    this.cameraPeer = peer;
    peer.cameraPeer = this;
    this.controls.enableDamping = false;
    peer.controls.enableDamping = false;
    peer.copyCamera(this);
    return () => {
      this.cameraPeer = undefined;
      peer.cameraPeer = undefined;
      this.controls.enableDamping = true;
      peer.controls.enableDamping = true;
    };
  }

  /** Follows the size of the element around the canvas. */
  resize(width: number, height: number, sideInset: number, adaptZoom = false): void {
    if (width < 1 || height < 1) return;
    this.renderer.setSize(width, height, false);
    const inset = Math.min(sideInset, width - 1);
    const previousAspect = this.frameAspect;
    this.frameAspect = (width - inset) / height;
    this.camera.setViewOffset(width, height, inset / 2, 0, width, height);
    if (adaptZoom && this.source && previousAspect > 0) {
      const before = frameDistance(this.frame.radius, FIELD_OF_VIEW, previousAspect);
      const after = frameDistance(this.frame.radius, FIELD_OF_VIEW, this.frameAspect);
      const target = this.controls.target.clone();
      const position = this.camera.position
        .clone()
        .sub(target)
        .multiplyScalar(after / before)
        .add(target);
      this.placeCamera(position, target);
    }
    this.requestRender();
  }

  /** Frees the GPU memory, the listeners and the pending frame. Safe to call twice. */
  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.abort?.abort();
    cancelAnimationFrame(this.animationFrame);
    document.removeEventListener('visibilitychange', this.onVisibilityChange);
    this.controls.removeEventListener('change', this.onControlsChange);
    this.controls.dispose();
    this.detachModel();
    for (const parsed of this.cache.values()) disposeObject(parsed.root, true);
    this.cache.clear();
    this.clayMaterial?.dispose();
    for (const { surface, lines } of this.wireMaterials.values()) {
      surface.dispose();
      lines.dispose();
    }
    this.wireMaterials.clear();
    this.grid.dispose();
    this.environment.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }

  private detachModel(): void {
    this.textile?.dispose();
    this.textile = undefined;
    if (this.skeletonHelper) {
      this.scene.remove(this.skeletonHelper);
      this.skeletonHelper.dispose();
      this.skeletonHelper = null;
    }
    if (!this.model) return;
    this.mixer?.stopAllAction();
    this.mixer?.uncacheRoot(this.model);
    this.mixer = null;
    this.playing = false;
    this.clipTime = 0;
    this.lastFrameMs = null;

    this.removeWireOverlays();
    for (const [mesh, material] of this.originalMaterials) mesh.material = material;
    this.originalMaterials.clear();
    this.meshes.length = 0;
    for (const material of this.colourMaterials.values()) material.dispose();
    this.colourMaterials.clear();
    this.scene.remove(this.model);
    disposeObject(this.model, false);
    this.model = null;
  }

  private applyMode(): void {
    this.removeWireOverlays();
    for (const mesh of this.meshes) {
      const original = this.originalMaterials.get(mesh);
      if (!original) continue;
      mesh.material = this.materialFor(mesh, original);
      if (this.mode === 'wireframe') this.wireOverlays.push(this.addWireOverlay(mesh));
    }
    this.textile?.setWireframe(this.mode === 'wireframe');
  }

  private makeGarmentWireframe(garments: Group): Group {
    const copy = garments.clone();
    const meshes: Mesh[] = [];
    copy.traverse((object) => {
      if (object instanceof Mesh) meshes.push(object);
    });
    const { surface, lines } = this.wireMaterialsFor(DoubleSide);
    for (const mesh of meshes) {
      mesh.material = surface;
      this.addWireOverlay(mesh, lines);
    }
    return copy;
  }

  /**
   * The wireframe is drawn as in the prototype: its lines over the bare clay surface. Alone, the
   * dark lines of most palettes could hardly be seen on the dark stage. A rigged mesh gets a
   * rigged layer bound to the same skeleton, so that the lines follow the clip.
   */
  private addWireOverlay(mesh: Mesh, material = this.wireMaterialsFor(FrontSide).lines): Mesh {
    let overlay: Mesh;
    if (mesh instanceof SkinnedMesh) {
      const rigged = new SkinnedMesh(mesh.geometry, material);
      rigged.bind(mesh.skeleton, mesh.bindMatrix);
      rigged.frustumCulled = false;
      overlay = rigged;
    } else {
      overlay = new Mesh(mesh.geometry, material);
    }
    mesh.add(overlay);
    return overlay;
  }

  /** The layers share the geometry and the material of the viewer: only taken off, not disposed. */
  private removeWireOverlays(): void {
    for (const overlay of this.wireOverlays) overlay.removeFromParent();
    this.wireOverlays.length = 0;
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
        return (this.clayMaterial ??= new MeshStandardMaterial({
          color: this.clayColour,
          roughness: 0.85,
          metalness: 0
        }));
      case 'wireframe':
        return this.wireMaterialsFor(FrontSide).surface;
    }
  }

  private wireMaterialsFor(side: Side) {
    const cached = this.wireMaterials.get(side);
    if (cached) return cached;
    // Push the surface back in depth so the lines stay visible.
    const materials = {
      surface: new MeshStandardMaterial({
        color: this.clayColour,
        side,
        roughness: 0.85,
        metalness: 0,
        polygonOffset: true,
        polygonOffsetFactor: 2,
        polygonOffsetUnits: 8
      }),
      lines: new MeshBasicMaterial({
        color: this.wireColour,
        side,
        wireframe: true,
        transparent: true,
        opacity: 0.55,
        forceSinglePass: true
      })
    };
    this.wireMaterials.set(side, materials);
    return materials;
  }

  /** Unlit twin of a material: its base colour and map only, made once per original. */
  private colourMaterial(original: Material, geometry: BufferGeometry): Material {
    const cached = this.colourMaterials.get(original);
    if (cached) return cached;
    const source = original as Partial<MeshStandardMaterial>;
    const material = new MeshBasicMaterial({
      color: source.color ?? new Color(0xffffff),
      map: source.map ?? null,
      vertexColors: geometry.hasAttribute('color'),
      side: original.side === DoubleSide ? DoubleSide : undefined,
      transparent: original.transparent,
      opacity: original.opacity,
      alphaTest: original.alphaTest
    });
    this.colourMaterials.set(original, material);
    return material;
  }

  private makeSkeletonHelper(root: Object3D): SkeletonHelper {
    const helper = new SkeletonHelper(root);
    const material = helper.material as Material;
    // No depth test and drawn last: the bones lie inside the mesh and must show through it.
    material.depthTest = false;
    material.depthWrite = false;
    material.transparent = true;
    helper.renderOrder = 1;
    helper.visible = this.skeletonShown;
    return helper;
  }

  /** Asks for one draw at the next frame; asking twice before it happens draws once. */
  private requestRender(): void {
    if (this.disposed || !this.visible || document.hidden || this.animationFrame) return;
    this.animationFrame = requestAnimationFrame((nowMs) => {
      this.animationFrame = 0;
      if (this.playing) {
        const delta = frameDelta(this.lastFrameMs, nowMs);
        this.mixer?.update(delta);
        this.clipTime = this.clipDuration > 0 ? (this.clipTime + delta) % this.clipDuration : 0;
        this.onTime(this.clipTime);
        this.lastFrameMs = nowMs;
      }
      // Damping keeps moving the camera after the pointer is released: update() says so.
      const moving = this.controls.update();
      this.renderer.render(this.scene, this.camera);
      if (moving || this.playing) this.requestRender();
    });
  }
}

/** The box around the bones as they are posed now. */
function boundsOfBones(root: Object3D, bones: Set<Object3D>): Box3 {
  root.updateMatrixWorld(true);
  const box = new Box3();
  const point = new Vector3();
  for (const bone of bones) box.expandByPoint(bone.getWorldPosition(point));
  return box;
}
