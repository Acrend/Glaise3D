import { Box3, Group, Material, Mesh, SkinnedMesh, Vector3, type Object3D } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { coveredZones, type FittingPiece, type TextileFitting } from '../stage/fitting';
import { garmentDesign } from '../stage/pattern';
import { FittingBody } from './fitting-body';
import { disposeObject } from './resources';
import { savedScreenshot, saveScreenshot } from './textile-screenshots';

const SLOT_LAYER = { lower: 0, upper: 1, back: 2, head: 0 };
const THUMBNAIL_CACHE = 6;

/** Keep just the named garment in a dressed export, baked in the original rig's rest space. */
export function extractGarment(root: Object3D): Group {
  const garments = new Group();
  const materials = new Set<Material>();
  const point = new Vector3();
  root.updateMatrixWorld(true);
  root.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    let node: Object3D | null = object;
    while (node && !/^Garment_(upper|lower|back|head)(?:[_.]\d+)?$/.test(node.name))
      node = node.parent;
    if (!node) return;

    const geometry = object.geometry.clone();
    const positions = geometry.attributes.position!;
    if (object instanceof SkinnedMesh) {
      for (let i = 0; i < positions.count; i++) {
        object.getVertexPosition(i, point).applyMatrix4(object.matrixWorld);
        positions.setXYZ(i, point.x, point.y, point.z);
      }
      geometry.deleteAttribute('skinIndex');
      geometry.deleteAttribute('skinWeight');
      geometry.computeVertexNormals();
    } else {
      geometry.applyMatrix4(object.matrixWorld);
    }
    geometry.computeBoundingBox();
    geometry.computeBoundingSphere();
    for (const material of Array.isArray(object.material) ? object.material : [object.material]) {
      materials.add(material);
    }
    garments.add(new Mesh(geometry, object.material));
  });
  disposeObject(root, true, materials);
  if (!garments.children.length) throw new Error('Dressed GLB has no garment mesh');
  return garments;
}

async function loadGarment(url: string, signal: AbortSignal) {
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error('Garment download failed');
  const gltf = await new GLTFLoader().parseAsync(await response.arrayBuffer(), '');
  if (signal.aborted) {
    disposeObject(gltf.scene, true);
    return;
  }
  return extractGarment(gltf.scene);
}

function layer(piece: FittingPiece) {
  const base = garmentDesign(piece.slot, piece.settings.pattern).base;
  return (
    piece.settings.layer +
    (piece.settings.pattern ? 0 : SLOT_LAYER[piece.slot]) +
    (base === 'coat' || base === 'back' ? 0.02 : 0)
  );
}

export class TextileScene {
  readonly clothes = new Group();
  private readonly garments = new Group();
  private wireframe?: Group;
  private wireframeShown = false;
  private readonly cache = new Map<string, Group>();
  private readonly requests = new Map<string, AbortController>();
  private readonly failed = new Set<string>();
  private readonly completedThumbnails = new Set<string>();
  private readonly checkingThumbnails = new Set<string>();
  private options: TextileFitting = { pieces: [], thumbnails: [] };
  private draft?: Group;
  private body?: FittingBody;
  private readonly height: number;
  private frame = 0;
  private shooting = false;
  private disposed = false;

  constructor(
    private readonly rig: Object3D,
    private readonly render: () => void,
    private readonly makeWireframe: (garments: Group) => Group,
    private readonly capture: (asset: Group, piece: FittingPiece) => string | undefined
  ) {
    this.height = new Box3().setFromObject(rig).getSize(new Vector3()).y;
    this.clothes.add(this.garments);
  }

  setWireframe(shown: boolean) {
    if (this.wireframeShown === shown) return;
    this.wireframeShown = shown;
    this.updateAppearance();
  }

  private updateAppearance() {
    // The display copy shares geometry. Keep the originals available for textured thumbnails
    // and let the garment cache own their resources.
    this.wireframe?.removeFromParent();
    this.wireframe = undefined;
    this.garments.visible = !this.wireframeShown;
    if (this.wireframeShown) {
      this.wireframe = this.makeWireframe(this.garments);
      this.wireframe.visible = true;
      this.clothes.add(this.wireframe);
    }
  }

  private onThumbnail?: (id: string, screenshot: string) => void;
  private onUnavailable?: (ids: string[]) => void;

  show(
    options: TextileFitting,
    onThumbnail: (id: string, screenshot: string) => void,
    onUnavailable: (ids: string[]) => void
  ) {
    this.options = options;
    this.onThumbnail = onThumbnail;
    this.onUnavailable = onUnavailable;
    this.schedule();
  }

  private schedule() {
    if (!this.frame && !this.disposed) {
      this.frame = requestAnimationFrame(() => {
        this.frame = 0;
        this.update();
      });
    }
  }

  private update() {
    const { pieces, draft, thumbnails } = this.options;
    const visible = draft ? [...pieces, draft] : [...pieces];
    const wanted = new Set([...pieces, ...thumbnails].map(({ id }) => id));
    this.garments.clear();
    if (this.draft) disposeObject(this.draft, true);
    this.draft = undefined;
    const ordered = visible.sort(
      (a, b) => layer(a) - layer(b) || SLOT_LAYER[a.slot] - SLOT_LAYER[b.slot]
    );
    const height = this.height;
    const coverage = ordered.map(coveredZones);
    for (const [index, piece] of ordered.entries()) {
      const overlaps = coverage
        .slice(0, index)
        .filter((zones) => zones.some((zone) => coverage[index]!.includes(zone))).length;
      const gap = Math.min(overlaps, 5) * 0.003 * height;
      if (piece.url) {
        const asset = this.cache.get(piece.id);
        if (!asset) {
          this.load(piece);
          continue;
        }
        // Each stored cut already includes its own ease. Add a little clearance only where
        // another worn part covers the same area, without changing its length.
        const center = new Box3().setFromObject(asset).getCenter(new Vector3());
        const factor = 1 + gap / Math.max(height * 0.15, 0.001);
        asset.scale.set(factor, 1, factor);
        asset.position.set(center.x * (1 - factor), 0, center.z * (1 - factor));
        this.garments.add(asset);
      } else {
        this.body ??= new FittingBody(this.rig);
        this.draft = this.body.create(piece, gap);
        this.garments.add(this.draft);
      }
    }
    this.updateAppearance();
    for (const [id, request] of this.requests) {
      if (!wanted.has(id)) {
        request.abort();
        this.requests.delete(id);
      }
    }
    const worn = new Set(pieces.map(({ id }) => id));
    const transient = [...this.cache.keys()].filter((id) => !worn.has(id));
    while (transient.length > THUMBNAIL_CACHE) this.evict(transient.shift()!);
    this.onUnavailable?.(pieces.filter(({ id }) => this.failed.has(id)).map(({ id }) => id));
    this.render();
    if (!this.shooting) void this.nextThumbnail();
  }

  private load(piece: FittingPiece) {
    if (!piece.url || this.requests.has(piece.id) || this.failed.has(piece.id)) return;
    const request = new AbortController();
    this.requests.set(piece.id, request);
    void loadGarment(piece.url, request.signal)
      .then((asset) => {
        if (asset) this.cache.set(piece.id, asset);
      })
      .catch(() => {
        if (!request.signal.aborted) this.failed.add(piece.id);
      })
      .finally(() => {
        if (this.requests.get(piece.id) === request) this.requests.delete(piece.id);
        this.schedule();
      });
  }

  private async nextThumbnail() {
    const piece = this.options.thumbnails.find(
      ({ id }) => !this.completedThumbnails.has(id) && !this.failed.has(id)
    );
    if (!piece) return;
    const { id } = piece;
    this.shooting = true;
    try {
      const snapshot = this.checkingThumbnails.has(id) ? undefined : await savedScreenshot(id);
      this.checkingThumbnails.add(id);
      if (this.disposed) return;
      if (snapshot) {
        this.completedThumbnails.add(id);
        this.onThumbnail?.(id, snapshot);
        this.schedule();
      } else {
        const asset = this.cache.get(id);
        if (!asset) {
          this.load(piece);
          return;
        }
        const image = this.capture(asset, piece);
        this.completedThumbnails.add(id);
        if (image) {
          this.onThumbnail?.(id, image);
          void saveScreenshot(id, image);
        }
        this.schedule();
      }
    } catch {
      this.completedThumbnails.add(id);
      this.schedule();
    } finally {
      this.shooting = false;
    }
  }

  private evict(id: string) {
    const asset = this.cache.get(id);
    if (!asset) return;
    asset.removeFromParent();
    disposeObject(asset, true);
    this.cache.delete(id);
  }

  dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.frame);
    for (const request of this.requests.values()) request.abort();
    for (const id of this.cache.keys()) this.evict(id);
    if (this.draft) disposeObject(this.draft, true);
    this.garments.clear();
    this.clothes.clear();
    this.wireframe = undefined;
    this.clothes.removeFromParent();
  }
}
