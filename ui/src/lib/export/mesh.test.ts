import { describe, expect, it } from 'vitest';
import { BufferAttribute, BufferGeometry, Mesh, MeshBasicMaterial } from 'three';
import { fileSlug, objOf, stlOf } from './mesh';

/** A single triangle in the XY plane, the simplest solid a slicer can be asked about. */
function triangle(): Mesh {
  const geometry = new BufferGeometry();
  geometry.setAttribute(
    'position',
    new BufferAttribute(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]), 3)
  );
  return new Mesh(geometry, new MeshBasicMaterial());
}

describe('stlOf', () => {
  it('writes one turned triangle into a binary STL', () => {
    const bytes = stlOf(triangle());
    // An empty STL header is 80 bytes, then a uint32 count, then 50 bytes per triangle.
    expect(bytes).toHaveLength(80 + 4 + 50);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    expect(view.getUint32(80, true)).toBe(1);
    // The turn puts the model's +Y up along the slicer's +Z: (0, 0, 0), (1, 0, 0), (0, 0, 1).
    const expected = [0, 0, 0, 1, 0, 0, 0, 0, 1];
    for (let i = 0; i < expected.length; i++) {
      expect(view.getFloat32(96 + 4 * i, true)).toBeCloseTo(expected[i]!, 6);
    }
  });

  it('applies the world transform but leaves the scene alone', () => {
    const parent = new Mesh(triangle().geometry, new MeshBasicMaterial());
    parent.position.set(0, 2, 0);
    const child = triangle();
    parent.add(child);
    const before = Array.from(child.geometry.getAttribute('position').array);

    const bytes = stlOf(parent);
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    // The translation is along Y before the turn, so it raises Z afterwards.
    expect(view.getFloat32(96 + 8, true)).toBeCloseTo(2, 6);

    expect(parent.position.y).toBe(2);
    expect(Array.from(child.geometry.getAttribute('position').array)).toEqual(before);
  });

  it('counts every mesh under the root', () => {
    const first = new Mesh(triangle().geometry, new MeshBasicMaterial());
    const second = new Mesh(triangle().geometry, new MeshBasicMaterial());
    first.add(triangle());
    second.add(triangle());
    const view = new DataView(stlOf(first).buffer);
    expect(view.getUint32(80, true)).toBe(2);
  });
});

describe('objOf', () => {
  /** Two meshes, each a triangle with UV coordinates, under one root. */
  function pair(): Mesh {
    const root = new Mesh(triangle().geometry, new MeshBasicMaterial());
    for (const offset of [0, 1]) {
      const geometry = new BufferGeometry();
      geometry.setAttribute(
        'position',
        new BufferAttribute(new Float32Array([0, 0, 0, 1, 0, 0, 0, 1, 0]), 3)
      );
      geometry.setAttribute('uv', new BufferAttribute(new Float32Array([0, 0, 1, 0, 0, 1]), 2));
      geometry.translate(offset, 0, 0);
      root.add(new Mesh(geometry, new MeshBasicMaterial()));
    }
    return root;
  }

  it('names the material file on the first line and labels each mesh after it', () => {
    const { obj } = objOf(pair(), 'n', false);
    const lines = obj.split('\n');
    expect(lines[0]).toBe('mtllib n.mtl');
    const objectLines = lines.flatMap((line, index) => (line.startsWith('o ') ? [index] : []));
    expect(objectLines).toHaveLength(3);
    expect(lines[objectLines[0]! + 1]).toBe('usemtl material_0');
    expect(lines[objectLines[1]! + 1]).toBe('usemtl material_1');
  });

  it('declares a plain white material per mesh, with a texture map only when asked', () => {
    const plain = objOf(pair(), 'n', false).mtl;
    expect(plain.match(/newmtl/g)).toHaveLength(3);
    expect(plain).toContain('Kd 1 1 1');
    expect(plain).not.toContain('map_Kd');

    const textured = objOf(pair(), 'n', true).mtl;
    expect(textured.match(/newmtl/g)).toHaveLength(3);
    expect(textured.match(/map_Kd n\.png/g)).toHaveLength(3);
  });
});

describe('fileSlug', () => {
  it('keeps letters and digits, separated by single dashes', () => {
    expect(fileSlug('A glazed teapot!')).toBe('a-glazed-teapot');
  });

  it('removes accents', () => {
    expect(fileSlug('Théière émaillée')).toBe('theiere-emaillee');
  });

  it('falls back when nothing usable is left', () => {
    expect(fileSlug('???')).toBe('model');
    expect(fileSlug('!!!', 'piece')).toBe('piece');
  });

  it('cuts at forty characters without a trailing dash', () => {
    // The fortieth character would be a dash: it goes too.
    expect(fileSlug('a'.repeat(39) + '-b'.repeat(20))).toBe('a'.repeat(39));
    expect(fileSlug('a'.repeat(60))).toBe('a'.repeat(40));
  });
});
