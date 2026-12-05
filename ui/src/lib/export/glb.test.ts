import { describe, it, expect } from 'vitest';
import { readGlb, writeGlb, mergeClips, baseColourPng } from './glb';
import type { GltfDocument } from './glb';

function buildGlb(json: GltfDocument, parts: Uint8Array[]): Uint8Array {
  const offsets: number[] = [];
  let binLen = 0;
  for (const part of parts) {
    offsets.push(binLen);
    binLen += (part.length + 3) & ~3;
  }
  const bin = new Uint8Array(binLen);
  for (let i = 0; i < parts.length; i++) bin.set(parts[i]!, offsets[i]);
  const bvs = parts.map((p, i) => ({ buffer: 0, byteOffset: offsets[i], byteLength: p.length }));
  // Set bufferView on each accessor so it survives structuredClone in writeGlb.
  const accs = (json.accessors ?? []).map((a, i) => ({ ...a, bufferView: i }));
  return writeGlb({ ...json, bufferViews: bvs, ...(accs.length > 0 && { accessors: accs }) }, bin);
}

function buildClip(
  names: string[],
  animatedName: string,
  times: number[],
  values: number[][]
): Uint8Array {
  const timeBytes = new Uint8Array(new Float32Array(times).buffer);
  const valBytes = new Uint8Array(new Float32Array(values.flat()).buffer);
  const nodes = names.map((n) => ({ name: n }));
  const ai = names.indexOf(animatedName);
  if (ai < 0) throw new Error(`node "${animatedName}" not found`);
  return buildGlb(
    {
      nodes,
      accessors: [
        { componentType: 5126, count: times.length, type: 'SCALAR' },
        { componentType: 5126, count: values.length, type: 'VEC3' }
      ],
      animations: [
        {
          samplers: [{ input: 0, output: 1 }],
          channels: [{ sampler: 0, target: { path: 'translation', node: ai } }]
        }
      ]
    },
    [timeBytes, valBytes]
  );
}

/** A GLB written by hand, to give `readGlb` documents that `writeGlb` would never produce. */
function rawGlb(json: unknown): Uint8Array {
  const text = new TextEncoder().encode(JSON.stringify(json));
  const length = (text.length + 3) & ~3;
  const bytes = new Uint8Array(20 + length).fill(0x20);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, 0x46546c67, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, bytes.length, true);
  view.setUint32(12, length, true);
  view.setUint32(16, 0x4e4f534a, true);
  bytes.set(text, 20);
  return bytes;
}

describe('readGlb / writeGlb', () => {
  it('round-trips a BIN of odd length with padding', () => {
    const json: GltfDocument = { buffers: [{ byteLength: 0 }] };
    const bin = new Uint8Array([1, 2, 3, 4, 5]); // 5 bytes → padded to 8
    const glb = writeGlb(json, bin);
    const result = readGlb(glb);
    // The padding belongs to the chunk, and the buffer says the padded length.
    expect(Array.from(result.bin)).toEqual([1, 2, 3, 4, 5, 0, 0, 0]);
    expect(result.json.buffers![0]!.byteLength).toBe(8);
    expect(glb.length % 4).toBe(0);
    expect(new DataView(glb.buffer).getUint32(12, true) % 4).toBe(0);
    // The document given is left as it was.
    expect(json.buffers![0]!.byteLength).toBe(0);
  });

  it('rejects wrong magic', () => {
    const bad = writeGlb({}, new Uint8Array([0]));
    bad[0] = 0x00;
    expect(() => readGlb(bad)).toThrow(/not a binary glTF/);
  });

  it('rejects version 1', () => {
    const bad = writeGlb({}, new Uint8Array([0]));
    new DataView(bad.buffer).setUint32(4, 1, true);
    expect(() => readGlb(bad)).toThrow(/version/i);
  });

  it('rejects total length that does not match the file', () => {
    const bad = writeGlb({}, new Uint8Array([0]));
    new DataView(bad.buffer).setUint32(8, bad.length + 100, true);
    expect(() => readGlb(bad)).toThrow();
  });

  it('rejects two buffers', () => {
    const glb = rawGlb({ buffers: [{ byteLength: 4 }, { byteLength: 4 }] });
    expect(() => readGlb(glb)).toThrow(/several buffers/);
  });

  it('rejects a buffer with a uri', () => {
    const glb = rawGlb({ buffers: [{ byteLength: 4, uri: 'data:,' }] });
    expect(() => readGlb(glb)).toThrow(/outside the file/);
  });
});

describe('mergeClips', () => {
  it('throws on empty list', () => {
    expect(() => mergeClips([])).toThrow();
  });

  it('returns a single clip with its animation renamed', () => {
    const bytes = buildClip(['a'], 'a', [0], [[1, 2, 3]]);
    const merged = readGlb(mergeClips([{ bytes, name: 'run' }]));
    expect(merged.json.animations!.length).toBe(1);
    expect(merged.json.animations![0]!.name).toBe('run');
  });

  it('maps nodes by name when order differs; preserves base BIN prefix', () => {
    const baseBytes = buildClip(
      ['hip', 'arm'],
      'hip',
      [0, 1],
      [
        [0, 0, 0],
        [1, 1, 1]
      ]
    );
    const otherBytes = buildClip(
      ['arm', 'hip'],
      'hip',
      [0, 2],
      [
        [5, 6, 7],
        [8, 9, 10]
      ]
    );
    const baseBin = readGlb(baseBytes).bin;
    const merged = readGlb(
      mergeClips([
        { bytes: baseBytes, name: 'idle' },
        { bytes: otherBytes, name: 'walk' }
      ])
    );
    const anims = merged.json.animations!;
    expect(anims.length).toBe(2);
    expect(anims[0]!.name).toBe('idle');
    expect(anims[1]!.name).toBe('walk');
    // Walk targets hip (index 0 in base)
    expect(anims[1]!.channels![0]!.target.node).toBe(0);
    // Read times and values through the new accessors
    const accs = merged.json.accessors!;
    const walkTimeBv = merged.json.bufferViews![accs[anims[1]!.samplers[0]!.input]!.bufferView!]!;
    const walkTimes = merged.bin.slice(
      walkTimeBv.byteOffset!,
      walkTimeBv.byteOffset! + accs[anims[1]!.samplers[0]!.input]!.count * 4
    );
    const walkTimesCopy = new Uint8Array(walkTimes); // ensure alignment
    expect(Array.from(new Float32Array(walkTimesCopy.buffer))).toEqual([0, 2]);
    const walkValBv = merged.json.bufferViews![accs[anims[1]!.samplers[0]!.output]!.bufferView!]!;
    const walkVals = merged.bin.slice(
      walkValBv.byteOffset!,
      walkValBv.byteOffset! + accs[anims[1]!.samplers[0]!.output]!.count * 12
    );
    const walkValsCopy = new Uint8Array(walkVals);
    expect(Array.from(new Float32Array(walkValsCopy.buffer))).toEqual([5, 6, 7, 8, 9, 10]);
    // Base BIN prefix unchanged
    expect(Array.from(merged.bin.subarray(0, baseBin.length))).toEqual(Array.from(baseBin));
    expect(merged.json.buffers![0]!.byteLength).toBe(merged.bin.length);
  });

  it('maps unnamed nodes by index when counts match', () => {
    const mkUnnamed = (vals: number[][]) => {
      const tB = new Uint8Array(new Float32Array([0, 1]).buffer);
      const vB = new Uint8Array(new Float32Array(vals.flat()).buffer);
      return buildGlb(
        {
          nodes: [{}, {}],
          accessors: [
            { componentType: 5126, count: 2, type: 'SCALAR' },
            { componentType: 5126, count: vals.length, type: 'VEC3' }
          ],
          animations: [
            {
              samplers: [{ input: 0, output: 1 }],
              channels: [{ sampler: 0, target: { path: 'translation', node: 0 } }]
            }
          ]
        },
        [tB, vB]
      );
    };
    const merged = readGlb(
      mergeClips([
        {
          bytes: mkUnnamed([
            [0, 0, 0],
            [0, 0, 0]
          ]),
          name: 'a'
        },
        {
          bytes: mkUnnamed([
            [1, 0, 0],
            [0, 0, 0]
          ]),
          name: 'b'
        }
      ])
    );
    expect(merged.json.animations!.length).toBe(2);
    expect(merged.json.animations![1]!.channels![0]!.target.node).toBe(0);
  });

  it('throws mentioning skeleton when unnamed nodes have different counts', () => {
    // Base has 2 named nodes; the second clip has 1 unnamed node → different counts.
    const base = buildClip(['a', 'b'], 'a', [0], [[0, 0, 0]]);
    const tB = new Uint8Array(new Float32Array([0]).buffer);
    const vB = new Uint8Array(new Float32Array([0, 0, 0]).buffer);
    const unnamed = buildGlb(
      {
        nodes: [{}],
        accessors: [
          { componentType: 5126, count: 1, type: 'SCALAR' },
          { componentType: 5126, count: 1, type: 'VEC3' }
        ],
        animations: [
          {
            samplers: [{ input: 0, output: 1 }],
            channels: [{ sampler: 0, target: { path: 'translation', node: 0 } }]
          }
        ]
      },
      [tB, vB]
    );
    expect(() =>
      mergeClips([
        { bytes: base, name: 'a' },
        { bytes: unnamed, name: 'b' }
      ])
    ).toThrow(/skeleton/i);
  });

  it('names two clips called walk as walk and walk 2', () => {
    const c1 = buildClip(['a'], 'a', [0], [[0, 0, 0]]);
    const c2 = buildClip(['a'], 'a', [1], [[1, 1, 1]]);
    const merged = readGlb(
      mergeClips([
        { bytes: c1, name: 'walk' },
        { bytes: c2, name: 'walk' }
      ])
    );
    const names = merged.json.animations!.map((a) => a.name);
    expect(names).toContain('walk');
    expect(names).toContain('walk 2');
  });

  it('copies an accessor shared by two samplers only once', () => {
    const tB = new Uint8Array(new Float32Array([0, 1]).buffer);
    const vB = new Uint8Array(new Float32Array([0, 0, 0, 1, 1, 1]).buffer);
    const src = buildGlb(
      {
        nodes: [{ name: 'n' }],
        accessors: [
          { componentType: 5126, count: 2, type: 'SCALAR' },
          { componentType: 5126, count: 2, type: 'VEC3' }
        ],
        animations: [
          {
            samplers: [
              { input: 0, output: 0 },
              { input: 0, output: 1 }
            ],
            channels: [
              { sampler: 0, target: { path: 'translation', node: 0 } },
              { sampler: 1, target: { path: 'rotation', node: 0 } }
            ]
          }
        ]
      },
      [tB, vB]
    );
    const base = buildClip(['n'], 'n', [0], [[0, 0, 0]]);
    const merged = readGlb(
      mergeClips([
        { bytes: base, name: 'base' },
        { bytes: src, name: 'src' }
      ])
    );
    const addedCount = merged.json.accessors!.length - readGlb(base).json.accessors!.length;
    expect(addedCount).toBe(2); // input copied once despite two samplers referencing it
  });
});

describe('baseColourPng', () => {
  it('returns PNG bytes when material has a texture', () => {
    const png = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    const glb = buildGlb(
      {
        materials: [{ pbrMetallicRoughness: { baseColorTexture: { index: 0 } } }],
        textures: [{ source: 0 }],
        images: [{ bufferView: 0, mimeType: 'image/png' }]
      },
      [png]
    );
    expect(baseColourPng(glb)).toEqual(png);
  });

  it('returns null when material has no texture', () => {
    const glb = writeGlb({ materials: [{}] }, new Uint8Array([0]));
    expect(baseColourPng(glb)).toBeNull();
  });
});
