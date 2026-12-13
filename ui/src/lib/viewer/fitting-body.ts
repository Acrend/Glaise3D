import {
  Bone,
  Box3,
  BufferGeometry,
  DoubleSide,
  Float32BufferAttribute,
  Group,
  Mesh,
  MeshPhysicalMaterial,
  ShapeUtils,
  SkinnedMesh,
  Vector2,
  Vector3,
  type Object3D
} from 'three';
import type { FittingPiece } from '../stage/fitting';
import { garmentDesign, type Panel } from '../stage/pattern';

const TAU = Math.PI * 2;
const BLUEPRINT_COLOURS = { upper: 0x5ca8ad, lower: 0x769ce0, head: 0x9e89da, back: 0xc07d9c };
const lerp = (a: number, b: number, t: number) => a + (b - a) * t;
const UNIT_HEIGHT = 1.537;

type Ring = (v: number, u: number) => Vector3;
type Section = { x: number; z: number; width: number; depth: number };
type Limb = { start: Vector3; end: Vector3; bend?: Vector3; width: number };

function surface(rows: number, columns: number, point: Ring) {
  const vertices: number[] = [];
  const faces: number[] = [];
  for (let row = 0; row <= rows; row++) {
    for (let col = 0; col <= columns; col++) {
      vertices.push(...point(row / rows, col / columns).toArray());
      if (!row || !col) continue;
      const d = row * (columns + 1) + col;
      const c = d - 1;
      const b = d - columns - 1;
      faces.push(b - 1, b, d, b - 1, d, c);
    }
  }
  return geometry(vertices, faces);
}

function geometry(vertices: number[], faces?: number[]) {
  const result = new BufferGeometry();
  result.setAttribute('position', new Float32BufferAttribute(vertices, 3));
  if (faces) result.setIndex(faces);
  result.computeVertexNormals();
  return result;
}

/** Find joints on rigs whose bones have generic names. The lowest two branches meet at the hips. */
function landmarks(bones: Bone[], centre: Vector3, height: number, floor: number) {
  const x = centre.x;
  const points = new Map(bones.map((bone) => [bone, bone.getWorldPosition(new Vector3())]));
  const position = (bone: Bone) => points.get(bone)!;
  const parent = (bone: Bone) =>
    bone.parent instanceof Bone && points.has(bone.parent) ? bone.parent : undefined;
  const leaves = bones.filter((bone) => !bone.children.some((child) => child instanceof Bone));
  const chain = (bone: Bone) => {
    const path = [bone];
    for (let ancestor = parent(bone); ancestor; ancestor = parent(ancestor)) path.push(ancestor);
    return path;
  };
  const endpoints = [1, -1].map(
    (sign) =>
      leaves
        .filter(
          (bone) => (position(bone).x - x) * sign > 0 && position(bone).y < floor + height * 0.2
        )
        .sort((a, b) => position(a).y - position(b).y)[0]
  );
  const [a, b] = endpoints;
  if (!a || !b) return;
  const paths = [chain(a), chain(b)];
  const pelvis = paths[0]!.find((bone) => paths[1]!.includes(bone));
  if (!pelvis) return;
  const legs = paths.map((path) => path.slice(0, path.indexOf(pelvis)).reverse());
  if (legs.some((leg) => leg.length < 3)) return;

  const crown = [...leaves].sort((a, b) => position(b).y - position(a).y)[0];
  const spine = crown && chain(crown).reverse();
  if (!spine?.includes(pelvis)) return;
  const arms = [1, -1].map((sign) => {
    const hand = leaves
      .filter(
        (bone) =>
          position(bone).y > floor + height * 0.39 && (position(bone).x - x) * sign > height * 0.18
      )
      .sort((a, b) => (position(b).x - position(a).x) * sign)[0];
    if (!hand) return [];
    const path = chain(hand);
    const branch = path.findIndex((bone) => spine.includes(bone));
    if (branch < 3) return [];
    const collar = spine.indexOf(path[branch]!);
    const arm = path.slice(0, branch).reverse();
    if (Math.abs(position(arm[0]!).x - x) < height * 0.12 && arm.length > 3) arm.shift();
    return [arm[0], arm[1], arm[2], spine[collar + 1]];
  });
  const point = (bone?: Bone) => bone && position(bone);
  return {
    pelvis: position(pelvis),
    hip: (position(legs[0]![0]!).y + position(legs[1]![0]!).y) / 2,
    knee: (position(legs[0]![1]!).y + position(legs[1]![1]!).y) / 2,
    neck: point(arms[0]?.[3] ?? arms[1]?.[3]),
    arms: arms.map((arm) => arm.map(point)),
    legs: legs.map((leg) => leg.slice(0, 3).map(point))
  };
}

/** Measure the rest mesh once. Slider changes only rebuild the lightweight pattern surfaces. */
export class FittingBody {
  readonly height: number;
  private readonly floor: number;
  private readonly hip: number;
  private readonly neck: number;
  private readonly knee: number;
  private readonly waist: number;
  private readonly centre: Vector3;
  private readonly sections: Section[] = [];
  private readonly limbs: Record<string, Limb> = {};

  constructor(root: Object3D) {
    root.updateMatrixWorld(true);
    const bounds = new Box3().setFromObject(root, true);
    this.centre = bounds.getCenter(new Vector3());
    this.floor = bounds.min.y;
    this.height = Math.max(bounds.max.y - bounds.min.y, 0.001);

    const bones: Bone[] = [];
    let skin: SkinnedMesh | undefined;
    root.traverse((object) => {
      if (
        object instanceof SkinnedMesh &&
        (!skin ||
          skin.geometry.attributes.position!.count < object.geometry.attributes.position!.count)
      )
        skin = object;
      if (object instanceof Bone) bones.push(object);
    });
    const bone = (pattern: RegExp) =>
      bones
        .find((bone) =>
          pattern.test(
            bone.name
              .toLowerCase()
              .replace(/^mixamorig\d*/, '')
              .replace(/[^a-z0-9]/g, '')
          )
        )
        ?.getWorldPosition(new Vector3());
    const at = (fraction: number) => this.floor + fraction * this.height;
    const anatomy = landmarks(bones, this.centre, this.height, this.floor);
    const hips = bone(/^(hip|hips|pelvis|bip01pelvis)$/) ?? anatomy?.pelvis;
    if (hips) {
      this.centre.x = hips.x;
      this.centre.z = hips.z;
    }
    this.hip = anatomy?.hip ?? hips?.y ?? at(0.52);
    this.neck = bone(/^(neck|neck0?1)$/)?.y ?? anatomy?.neck?.y ?? at(0.85);
    this.knee =
      bone(/^(leftleg|lleg|calfl|lcalf|leftknee|kneel|leftlowerleg|lowerlegl)$/)?.y ??
      anatomy?.knee ??
      at(0.29);
    for (const [side, sign] of [
      ['left', 1],
      ['right', -1]
    ] as const) {
      const prefix = side[0];
      const arm = anatomy?.arms[sign === 1 ? 0 : 1];
      const leg = anatomy?.legs[sign === 1 ? 0 : 1];
      const joint = (full: string, short: string) =>
        bone(new RegExp('^(' + side + full + '|' + short + prefix + '|' + prefix + short + ')$'));
      const shoulder =
        joint('arm', 'upperarm') ??
        arm?.[0] ??
        joint('shoulder', 'shoulder') ??
        new Vector3(this.centre.x + sign * this.height * 0.13, at(0.81), this.centre.z);
      const hand =
        joint('hand', 'hand') ??
        arm?.[2] ??
        new Vector3(shoulder.x + sign * this.height * 0.17, at(0.6), this.centre.z);
      this.limbs[side + '_arm'] = {
        start: shoulder,
        end: hand,
        bend: joint('forearm', 'forearm') ?? arm?.[1],
        width: this.height * 0.036
      };
      const thigh =
        joint('upleg', 'thigh') ??
        leg?.[0] ??
        new Vector3(this.centre.x + sign * this.height * 0.06, this.hip, this.centre.z);
      const ankle =
        joint('foot', 'foot') ?? leg?.[2] ?? new Vector3(thigh.x, at(0.045), this.centre.z);
      this.limbs[side + '_leg'] = {
        start: thigh,
        end: ankle,
        bend: joint('leg', 'calf') ?? leg?.[1],
        width: this.height * 0.056
      };
    }

    const bands = Array.from({ length: 65 }, () => new Box3());
    const point = new Vector3();
    if (skin) {
      const count = skin.geometry.attributes.position!.count;
      const stride = Math.max(1, Math.floor(count / 50000));
      const shoulder = Math.max(
        ...Object.entries(this.limbs)
          .filter(([key]) => key.endsWith('_arm'))
          .map(([, limb]) => Math.abs(limb.start.x - this.centre.x))
      );
      for (let i = 0; i < count; i += stride) {
        skin.getVertexPosition(i, point).applyMatrix4(skin.matrixWorld);
        const band = Math.max(
          0,
          Math.min(64, Math.round(((point.y - this.floor) / this.height) * 64))
        );
        if (point.y <= this.neck && Math.abs(point.x - this.centre.x) > shoulder * 1.17) continue;
        bands[band]!.expandByPoint(point);
      }
    }
    for (let i = 0; i < bands.length; i++) {
      const box = new Box3();
      for (let j = Math.max(0, i - 1); j <= Math.min(64, i + 1); j++) box.union(bands[j]!);
      if (box.isEmpty()) {
        const nearest = bands
          .map((band, j) => ({ band, distance: Math.abs(j - i) }))
          .filter(({ band }) => !band.isEmpty())
          .sort((a, b) => a.distance - b.distance)[0];
        if (nearest) box.copy(nearest.band);
      }
      const c = box.isEmpty() ? this.centre : box.getCenter(new Vector3());
      const size = box.getSize(new Vector3());
      this.sections.push({
        x: c.x,
        z: c.z,
        width: Math.max(this.height * 0.022, size.x * 0.525),
        depth: Math.max(this.height * 0.022, size.z * 0.54)
      });
    }
    const waist = Array.from(
      { length: 10 },
      (_, i) => this.hip + this.height * lerp(0.045, 0.17, i / 9)
    );
    this.waist = waist.reduce(
      (best, y) => {
        const a = this.section(y);
        const b = this.section(best);
        return a.width + a.depth < b.width + b.depth ? y : best;
      },
      this.hip + this.height * 0.085
    );
  }

  private section(y: number) {
    const index = Math.max(0, Math.min(64, ((y - this.floor) / this.height) * 64));
    const a = this.sections[Math.floor(index)]!;
    const b = this.sections[Math.ceil(index)]!;
    const t = index % 1;
    return {
      x: lerp(a.x, b.x, t),
      z: lerp(a.z, b.z, t),
      width: lerp(a.width, b.width, t),
      depth: lerp(a.depth, b.depth, t)
    };
  }

  create(piece: FittingPiece, layerGap: number) {
    const result = new Group();
    const settings = piece.settings;
    const design = garmentDesign(piece.slot, settings.pattern);
    const unit = this.height / UNIT_HEIGHT;
    const length = settings.length / 100;
    const fullness = settings.fullness / 100;
    const ease = (0.012 + settings.easeMm / 1000 + settings.layer * 0.006) * unit + layerGap;
    const fittedEase = fullness * 0.018 * unit;
    const material = new MeshPhysicalMaterial({
      color: BLUEPRINT_COLOURS[piece.slot],
      side: DoubleSide,
      roughness: Math.max(0.1, settings.roughness / 100),
      sheen: settings.sheen / 100,
      sheenColor: 0xdfe9fe
    });
    const add = (mesh: BufferGeometry) => result.add(new Mesh(mesh, material));
    const ring = (section: Section, y: number, theta: number, extra: number) =>
      new Vector3(
        section.x + Math.sin(theta) * (section.width + extra),
        y,
        section.z + Math.cos(theta) * (section.depth + extra)
      );
    const span = (low: number, high: number, open: boolean, extra = 0) => {
      add(
        surface(10, 48, (v, u) => {
          const theta = lerp(open ? 0.11 : 0, TAU - (open ? 0.11 : 0), u);
          const y = lerp(high, low, v);
          return ring(this.section(y), y, theta, ease + extra);
        })
      );
    };
    const skirt = (long: boolean, open: boolean) => {
      const hem =
        long || design.skirtShape === 'maxi'
          ? this.hip - (0.12 + 0.82 * length) * (this.hip - this.floor)
          : this.hip - (0.15 + 0.75 * length) * (this.hip - this.knee);
      const waist = this.section(this.waist);
      const hips = this.section(this.hip);
      add(
        surface(16, Math.max(48, 6 * settings.pleats), (v, u) => {
          const y = lerp(this.waist, hem, v);
          const slice = this.section(Math.max(y, this.hip));
          const theta = lerp(open ? 0.12 : 0, TAU - (open ? 0.12 : 0), u);
          const pleat = settings.pleats
            ? 0.022 * (1 + Math.tanh(3.5 * Math.sin(settings.pleats * theta))) * Math.min(1, v * 3)
            : 0;
          let spread = v ** 1.25;
          if (design.skirtShape === 'circle') spread = 1.65 * v;
          if (design.skirtShape === 'aline') spread = v;
          if (design.skirtShape === 'trumpet')
            spread = 1.5 * Math.max(0, (this.knee - y) / Math.max(this.knee - hem, 0.01)) ** 1.5;
          const flare = (0.12 * fullness * spread + pleat) * unit;
          const width = Math.max(slice.width, lerp(waist.width, hips.width, Math.min(1, v * 3)));
          const depth = Math.max(slice.depth, lerp(waist.depth, hips.depth, Math.min(1, v * 3)));
          return ring({ ...waist, width, depth }, y, theta, ease + flare);
        })
      );
    };
    const hood = (hat: boolean) => {
      const crown = this.floor + this.height;
      const head = crown - this.neck;
      const brim = this.section(crown - 0.34 * head);
      const bottom = crown - (hat ? 0.25 + 0.17 * length : 0.35 + 0.65 * length) * head;
      add(
        surface(hat ? 7 : 12, 44, (v, u) => {
          const y = lerp(crown + (hat ? (0.02 + 0.035 * length) * unit : 0), bottom, v);
          const open = hat ? 0 : 1.12 * Math.min(1, Math.max(0, (crown - y) / head - 0.3) * 8);
          const theta = lerp(open, TAU - open, u);
          const section = this.section(Math.min(y, crown));
          const top = Math.min(1, Math.max(0, v * 7));
          const tapered = {
            ...brim,
            width: Math.max(section.width, brim.width * v) * top,
            depth: Math.max(section.depth, brim.depth * v) * top
          };
          return ring(
            tapered,
            y + ease * (1 - v),
            theta,
            top * (ease + (hat ? 0.022 : fullness * 0.025) * unit)
          );
        })
      );
      if (hat) {
        const band = this.section(bottom);
        add(
          surface(2, 44, (v, u) =>
            ring(
              band,
              bottom - v * unit * 0.01,
              u * TAU,
              ease + v * (0.01 + fullness * 0.065) * unit
            )
          )
        );
      }
    };

    const limb = (part: Limb, reach: number, leg = false) => {
      if (reach <= 0) return;
      const pivot = part.bend;
      const bendAt =
        pivot &&
        part.start.distanceTo(pivot) /
          Math.max(0.001, part.start.distanceTo(pivot) + part.end.distanceTo(pivot));
      add(
        surface(12, 20, (v, u) => {
          const t = v * reach;
          let start = part.start;
          let end = part.end;
          let along = t;
          if (pivot && bendAt && bendAt < 1) {
            if (t <= bendAt) {
              end = pivot;
              along = t / bendAt;
            } else {
              start = pivot;
              along = (t - bendAt) / (1 - bendAt);
            }
          }
          const axis = end.clone().sub(start).normalize();
          const right = new Vector3(0, 0, 1).cross(axis).normalize();
          const front = axis.clone().cross(right).normalize();
          const theta = u * TAU;
          let room = 0;
          if (leg && design.legShape) {
            const start = ['wide', 'straight'].includes(design.legShape) ? 0 : (bendAt ?? 0.5);
            room =
              ({ wide: 0.033, straight: 0.014, bootcut: 0.021, flare: 0.044 }[design.legShape] *
                Math.max(0, t - start)) /
              Math.max(0.01, reach - start);
          } else if (!leg) {
            if (design.sleeveShape === 'bell') room = 0.036 * v ** 2;
            if (design.sleeveShape === 'bishop') room = 0.014 * Math.sin(Math.PI * v) ** 2;
          }
          const radius =
            room * this.height +
            part.width * (1 - t * 0.42) +
            ease +
            fittedEase +
            (design.cuffs && v > 0.89 ? unit * 0.008 : 0);
          return start
            .clone()
            .lerp(end, along)
            .addScaledVector(right, Math.sin(theta) * radius)
            .addScaledVector(front, Math.cos(theta) * radius);
        })
      );
    };
    const trousers = () => {
      const reach = 0.18 + 0.82 * length;
      span(this.hip - 0.05 * this.height, this.waist, false, fittedEase);
      for (const side of ['left', 'right']) limb(this.limbs[side + '_leg']!, reach, true);
    };

    switch (design.base) {
      case 'lower':
        skirt(false, false);
        break;
      case 'upper': {
        const chest = this.neck - this.height * 0.1;
        span(lerp(chest - this.height * 0.09, this.hip + this.height * 0.02, length), chest, false);
        if (settings.straps) {
          const section = this.section(chest);
          for (const side of [-1, 1]) {
            add(
              surface(
                12,
                2,
                (v, u) =>
                  new Vector3(
                    section.x + side * section.width * 0.67 + (u - 0.5) * unit * 0.022,
                    chest + Math.sin(v * Math.PI) * this.height * 0.095,
                    section.z + Math.cos(v * Math.PI) * (section.depth + ease)
                  )
              )
            );
          }
        }
        break;
      }
      case 'back': {
        const top = this.neck + 0.02 * unit;
        const shoulder = top - 0.11 * unit;
        const reach = top - 0.25 * unit;
        const hem = reach - length * Math.max(0, reach - this.knee - 0.03 * unit);
        const neck = this.section(top);
        const shoulders = this.section(shoulder);
        const body = this.section(this.hip);
        const outside = {
          ...shoulders,
          width: Math.max(shoulders.width, body.width),
          depth: Math.max(shoulders.depth, body.depth)
        };
        add(
          surface(20, 36, (v, u) => {
            const shoulderPart = v < 0.22;
            const t = shoulderPart ? v / 0.22 : (v - 0.22) / 0.78;
            const spread = shoulderPart
              ? lerp(2.93, 2.11, t)
              : lerp(2.11, 1.31 + fullness * 0.21, Math.min(1, t * 3));
            const y = shoulderPart ? lerp(top, shoulder, t) : lerp(shoulder, hem, t);
            const section = shoulderPart
              ? {
                  ...outside,
                  width: lerp(neck.width, outside.width, t),
                  depth: lerp(neck.depth, outside.depth, t)
                }
              : outside;
            return ring(
              section,
              y,
              Math.PI + lerp(-spread, spread, u),
              ease + (shoulderPart ? 0 : 0.05 * fullness * t * unit)
            );
          })
        );
        break;
      }
      case 'head':
      case 'hat':
        hood(design.base === 'hat');
        break;
      case 'pants':
        trousers();
        break;
      case 'shirt':
      case 'coat':
      case 'dress':
      case 'suit': {
        const long = design.base === 'coat' || design.base === 'dress';
        const high = this.neck + this.height * 0.008;
        const low =
          long || design.base === 'suit'
            ? this.waist - ease
            : this.waist -
              this.height * (0.02 + 0.11 * length - (design.hem === 'crop' ? 0.052 : 0));
        const style = design.neckline;
        const width = style === 'boat' ? 0.072 : style === 'crew' ? 0.041 : 0.048;
        const depth = style ? { boat: 0.024, crew: 0.032, v: 0.093, slit: 0.042 }[style] : 0.042;
        add(
          surface(20, 64, (v, u) => {
            const gap = design.open ? 0.14 : 0;
            const theta = lerp(gap, TAU - gap, u);
            const side = Math.abs(Math.sin(theta));
            const front = Math.max(0, Math.cos(theta));
            let drop = (depth + 0.008) * (style === 'v' ? Math.max(0, front - side) : front ** 2);
            if (style === 'slit' && front > 0 && side < 0.15) drop = 0.103;
            const hem = low + (design.hem === 'curved' ? this.height * 0.028 * side ** 2 : 0);
            const y = lerp(high - drop * this.height, hem, v);
            const slice = this.section(y);
            const shoulder = Math.min(1, v * 6);
            return ring(
              {
                ...slice,
                width: lerp(width * this.height, slice.width, shoulder),
                depth: lerp(0.04 * this.height, slice.depth, shoulder)
              },
              y,
              theta,
              ease + fittedEase
            );
          })
        );
        for (const side of ['left', 'right']) limb(this.limbs[side + '_arm']!, design.sleeve);
        if (design.collar) span(high, high + unit * 0.028, design.open, unit * 0.01);
        if (long) skirt(true, design.open);
        if (design.base === 'suit') trousers();
        break;
      }
    }
    if (design.belt && ['pants', 'dress', 'coat', 'shirt', 'suit'].includes(design.base))
      span(this.waist - unit * 0.018, this.waist + unit * 0.018, design.open, unit * 0.02);
    if (design.hood) hood(false);
    for (const panel of design.panels) add(this.panel(panel, ease, ring));
    if (!result.children.length) material.dispose();
    return result;
  }

  private panel(
    panel: Panel,
    ease: number,
    ring: (section: Section, y: number, theta: number, extra: number) => Vector3
  ) {
    const points = panel.points.filter(([u, v]) => Number.isFinite(u) && Number.isFinite(v));
    const triangles = ShapeUtils.triangulateShape(
      points.map(([u, v]) => new Vector2(u, v)),
      []
    );
    const vertices: number[] = [];
    const limb = panel.region && this.limbs[panel.region];
    const axis = limb && limb.start.clone().sub(limb.end).normalize();
    const right = axis && new Vector3(0, 0, 1).cross(axis).normalize();
    const front = right && axis?.clone().cross(right);
    const point = (u: number, v: number) => {
      const theta = (u - 0.5) * TAU;
      const clearance = ease + this.height * (panel.rigid ? 0.014 : 0.009);
      if (limb && right && front) {
        return limb.end
          .clone()
          .lerp(limb.start, v)
          .addScaledVector(right, Math.sin(theta) * (limb.width + clearance))
          .addScaledVector(front, Math.cos(theta) * (limb.width + clearance));
      }
      const y =
        panel.region === 'head'
          ? lerp(this.neck, this.floor + this.height, v)
          : this.floor + this.height * v;
      return ring(this.section(y), y, theta, clearance);
    };
    // Subdivision follows the body as the flat outline wraps around it.
    const n = 7;
    for (const [a, b, c] of triangles) {
      const p = points[a!]!,
        q = points[b!]!,
        r = points[c!]!;
      const emit = (i: number, j: number) =>
        vertices.push(
          ...point(
            p[0] + ((q[0] - p[0]) * i) / n + ((r[0] - p[0]) * j) / n,
            p[1] + ((q[1] - p[1]) * i) / n + ((r[1] - p[1]) * j) / n
          ).toArray()
        );
      for (let i = 0; i < n; i++) {
        for (let j = 0; j < n - i; j++) {
          emit(i, j);
          emit(i + 1, j);
          emit(i, j + 1);
          if (i + j < n - 1) {
            emit(i + 1, j);
            emit(i + 1, j + 1);
            emit(i, j + 1);
          }
        }
      }
    }
    return geometry(vertices);
  }
}
