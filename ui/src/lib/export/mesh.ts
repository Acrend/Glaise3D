import { Group } from 'three';
import type { Object3D } from 'three';
import { STLExporter } from 'three/addons/exporters/STLExporter.js';
import { OBJExporter } from 'three/addons/exporters/OBJExporter.js';

/** A binary STL of every mesh under `root`, world transforms applied, turned so that up is +Z. */
export function stlOf(root: Object3D): Uint8Array {
  // glTF models are +Y up; slicers expect +Z up. The copy is turned by +90 degrees around X,
  // so a point (x, y, z) becomes (x, -z, y). The original and its geometry are never touched.
  const group = new Group();
  group.rotation.x = Math.PI / 2;
  group.add(root.clone());
  group.updateMatrixWorld(true);
  const view = new STLExporter().parse(group, { binary: true }) as DataView;
  return new Uint8Array(view.buffer, view.byteOffset, view.byteLength);
}

/** A Wavefront OBJ of every mesh under `root` and the material file that goes with it. */
export function objOf(
  root: Object3D,
  name: string,
  textured: boolean
): { obj: string; mtl: string } {
  root.updateMatrixWorld(true);
  const text = new OBJExporter().parse(root);
  let k = -1;
  const obj =
    `mtllib ${name}.mtl\n` +
    text.replace(/^o .*$/gm, (line) => {
      k++;
      return `${line}\nusemtl material_${k}`;
    });
  const lines: string[] = [];
  for (let i = 0; i <= k; i++) {
    lines.push(`newmtl material_${i}`, 'Kd 1 1 1');
    if (textured) lines.push(`map_Kd ${name}.png`);
  }
  const mtl = `${lines.join('\n')}\n`;
  return { obj, mtl };
}

/** A file name made of plain characters: `A glazed teapot!` gives `a-glazed-teapot`. */
export function fileSlug(text: string, fallback = 'model'): string {
  const ascii = text
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40)
    .replace(/-$/, '');
  return ascii || fallback;
}
