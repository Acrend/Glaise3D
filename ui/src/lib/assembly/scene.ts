import {
  Box3,
  GridHelper,
  Group,
  MathUtils,
  PerspectiveCamera,
  PMREMGenerator,
  Scene,
  Vector3,
  WebGLRenderer
} from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { TransformControls } from 'three/addons/controls/TransformControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { fileUrl } from '../api/client';
import { clampPixelRatio } from '../viewer/logic';
import { disposeObject } from '../viewer/resources';
import type { AssemblyPart } from './pieces';
import { eulerOf, roundTransform, scaledAxes, type Transform } from './transforms';

export const ASSEMBLY_MODES = ['translate', 'rotate', 'scale'] as const;
export type AssemblyMode = (typeof ASSEMBLY_MODES)[number];

const DIRECTIONS = {
  front: [0, 0, 1],
  profile: [1, 0, 0],
  back: [0, 0, -1],
  top: [0, 1, 0.001]
} as const;
export type AssemblyView = keyof typeof DIRECTIONS;

export class AssemblyScene {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(40, 1, 0.01, 1000);
  private readonly orbit: OrbitControls;
  private readonly gizmo: TransformControls;
  private readonly environment;
  private readonly grid = new GridHelper(10, 40);
  private readonly loader = new GLTFLoader();
  private readonly holders = new Map<string, Group>();
  private selected: string | undefined;
  private disposed = false;
  private frame = 0;

  constructor(
    canvas: HTMLCanvasElement,
    private readonly onChange: (id: string, value: Transform) => void
  ) {
    this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
    this.renderer.setPixelRatio(clampPixelRatio(window.devicePixelRatio));
    const generator = new PMREMGenerator(this.renderer);
    const room = new RoomEnvironment();
    this.environment = generator.fromScene(room, 0.04);
    generator.dispose();
    room.dispose();
    this.scene.environment = this.environment.texture;
    this.grid.material.transparent = true;
    this.grid.material.opacity = 0.35;
    this.grid.material.depthWrite = false;
    this.scene.add(this.grid);
    this.camera.position.set(1, 1, 3);
    this.orbit = new OrbitControls(this.camera, canvas);
    this.orbit.addEventListener('change', this.render);
    this.gizmo = new TransformControls(this.camera, canvas);
    this.gizmo.setSize(0.75);
    this.gizmo.addEventListener(
      'dragging-changed',
      () => (this.orbit.enabled = !this.gizmo.dragging)
    );
    this.gizmo.addEventListener('objectChange', this.objectChange);
    this.gizmo.addEventListener('change', this.render);
    this.scene.add(this.gizmo.getHelper());
  }

  resize(width: number, height: number) {
    if (width < 1 || height < 1) return;
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.render();
  }

  async load(part: AssemblyPart) {
    const holder = new Group();
    this.holders.set(part.id, holder);
    this.scene.add(holder);
    this.apply(part.id, part.transform);
    const loaded = await this.loader.loadAsync(fileUrl(part.model));
    if (this.holders.get(part.id) !== holder) {
      disposeObject(loaded.scene, true);
      return;
    }
    holder.add(loaded.scene);
    this.render();
  }

  remove(id: string) {
    if (this.selected === id) this.select(undefined);
    const holder = this.holders.get(id);
    if (!holder) return;
    holder.removeFromParent();
    disposeObject(holder, true);
    this.holders.delete(id);
    this.render();
  }

  select(id: string | undefined) {
    this.selected = id;
    const holder = id && this.holders.get(id);
    if (holder) this.gizmo.attach(holder);
    else this.gizmo.detach();
    this.render();
  }

  setMode(mode: AssemblyMode) {
    this.gizmo.setMode(mode);
    this.render();
  }

  apply(id: string, transform: Transform) {
    const holder = this.holders.get(id);
    if (!holder) return;
    holder.position.set(...transform.position);
    holder.rotation.copy(eulerOf(transform.rotation));
    holder.scale.set(...scaledAxes(transform.scale, transform.mirror));
    this.render();
  }

  ground(id: string, transform: Transform): Transform {
    const holder = this.holders.get(id);
    if (!holder) return transform;
    const box = new Box3().setFromObject(holder);
    if (box.isEmpty()) return transform;
    const [x, y, z] = transform.position;
    return roundTransform({ ...transform, position: [x, y - box.min.y, z] });
  }

  frameAll() {
    this.frameObjects(this.holders.values(), new Vector3(0, 0.15, 1));
  }

  view(view: AssemblyView) {
    const selected = this.selected && this.holders.get(this.selected);
    this.frameObjects(
      selected ? [selected] : this.holders.values(),
      new Vector3(...DIRECTIONS[view])
    );
  }

  private frameObjects(holders: Iterable<Group>, direction: Vector3) {
    const box = new Box3();
    for (const holder of holders) box.expandByObject(holder);
    if (box.isEmpty()) return;
    const size = box.getSize(new Vector3()).length();
    const distance = Math.max(0.4, (size * 1.5) / Math.min(this.camera.aspect, 1));
    const center = box.getCenter(new Vector3());
    this.orbit.target.copy(center);
    this.camera.position.copy(center).addScaledVector(direction, distance);
    this.orbit.update();
    this.render();
  }

  private readonly objectChange = () => {
    const id = this.selected;
    const holder = this.gizmo.object;
    if (!id || !holder) return;
    const { x, y, z } = holder.rotation;
    const axis = this.gizmo.axis?.toLowerCase();
    const scale =
      axis === 'x' || axis === 'y' || axis === 'z' ? holder.scale[axis] : holder.scale.y;
    const value = roundTransform({
      position: holder.position.toArray(),
      rotation: [x, y, z].map(MathUtils.radToDeg) as Transform['rotation'],
      scale: Math.abs(scale),
      mirror: holder.scale.x < 0
    });
    this.onChange(id, value);
  };

  private readonly render = () => {
    if (this.disposed || this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.renderer.render(this.scene, this.camera);
    });
  };

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    for (const id of this.holders.keys()) this.remove(id);
    this.orbit.dispose();
    this.gizmo.dispose();
    this.grid.dispose();
    this.environment.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
  }
}
