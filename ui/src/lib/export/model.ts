import { Float32BufferAttribute, Mesh, MeshStandardMaterial, type Object3D } from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import type { Job } from '../api/types';
import { disposeObject } from '../viewer/resources';
import { downloadFile, exportName, fetchModel } from './downloads';
import { baseColourPng } from './glb';
import { objOf, stlOf } from './mesh';
import { zipStore } from './zip';

export type ModelFormat = 'obj' | 'stl';

export async function downloadModel(format: ModelFormat, model: Job, picture?: Job): Promise<void> {
  const file = await fetchModel(model);
  const name = exportName(model, picture);
  const { scene } = await new GLTFLoader().parseAsync(file, '');

  try {
    if (format === 'stl') {
      downloadFile(stlOf(scene), `${name}.stl`, 'model/stl');
      return;
    }
    const texture = baseColourPng(new Uint8Array(file)) ?? (await flatColourPng(scene));
    const { obj, mtl } = objOf(scene, name, true);
    const encoder = new TextEncoder();
    const zip = zipStore([
      { name: `${name}.obj`, data: encoder.encode(obj) },
      { name: `${name}.mtl`, data: encoder.encode(mtl) },
      { name: `${name}.png`, data: texture }
    ]);
    downloadFile(zip, `${name}.zip`, 'application/zip');
  } finally {
    disposeObject(scene, true);
  }
}

/** An untextured model still has a base colour. Use a single texel and keep the OBJ package intact. */
async function flatColourPng(scene: Object3D): Promise<Uint8Array> {
  let color: string | undefined;
  scene.traverse((object) => {
    if (!(object instanceof Mesh)) return;
    const material = Array.isArray(object.material) ? object.material[0] : object.material;
    if (material instanceof MeshStandardMaterial) {
      if (material.map) throw new Error('The base colour texture is not an embedded PNG');
      color ??= material.color.getStyle();
    }
    const { geometry } = object;
    if (!geometry.hasAttribute('uv')) {
      const count = geometry.getAttribute('position').count;
      geometry.setAttribute(
        'uv',
        new Float32BufferAttribute(new Float32Array(count * 2).fill(0.5), 2)
      );
    }
  });
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 1;
  const context = canvas.getContext('2d');
  if (!context) throw new Error('Cannot create a texture');
  context.fillStyle = color ?? '#fff';
  context.fillRect(0, 0, 1, 1);
  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'));
  if (!blob) throw new Error('Cannot encode the texture');
  return new Uint8Array(await blob.arrayBuffer());
}
