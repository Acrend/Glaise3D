// Binary glTF files (GLB) as bytes: reading, writing, and putting the clips of one character in
// one file. Pure functions: no DOM, no fetch, nothing is decoded that does not have to be.

/** The parts of a glTF document these functions read. Everything else is kept as it is. */
export interface GltfDocument {
  buffers?: { byteLength: number; uri?: string }[];
  bufferViews?: BufferView[];
  accessors?: Accessor[];
  nodes?: { name?: string }[];
  animations?: Animation[];
  materials?: { pbrMetallicRoughness?: { baseColorTexture?: { index?: number } } }[];
  textures?: { source?: number }[];
  images?: { bufferView?: number; mimeType?: string }[];
  [key: string]: unknown;
}

interface BufferView {
  buffer: number;
  byteOffset?: number;
  byteLength: number;
  byteStride?: number;
}

interface Accessor {
  bufferView?: number;
  byteOffset?: number;
  componentType: number;
  count: number;
  type: string;
  sparse?: unknown;
  [key: string]: unknown;
}

interface Animation {
  name?: string;
  samplers: { input: number; output: number; interpolation?: string }[];
  channels: { sampler: number; target: { node?: number; path: string } }[];
}

/** A GLB taken apart: its document and its one binary chunk (empty when it has none). */
export interface Glb {
  json: GltfDocument;
  bin: Uint8Array;
}

/** A clip file and the name its animation takes in the merged file. */
export interface NamedClip {
  bytes: Uint8Array;
  name: string;
}

const MAGIC = 0x46546c67; // "glTF"
const JSON_CHUNK = 0x4e4f534a;
const BIN_CHUNK = 0x004e4942;
const HEADER = 12;
const CHUNK_HEADER = 8;

const COMPONENT_BYTES: Record<number, number> = {
  5120: 1,
  5121: 1,
  5122: 2,
  5123: 2,
  5125: 4,
  5126: 4
};
const TYPE_COMPONENTS: Record<string, number> = {
  SCALAR: 1,
  VEC2: 2,
  VEC3: 3,
  VEC4: 4,
  MAT2: 4,
  MAT3: 9,
  MAT4: 16
};

/** Chunks and accessors start on a multiple of four bytes. */
const aligned = (length: number) => (length + 3) & ~3;

/** Takes a GLB apart. Throws when the bytes are not a GLB 2 with at most one embedded buffer. */
export function readGlb(bytes: Uint8Array): Glb {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (bytes.length < HEADER || view.getUint32(0, true) !== MAGIC) {
    throw new Error('not a binary glTF file');
  }
  const version = view.getUint32(4, true);
  if (version !== 2) throw new Error(`binary glTF version ${version} is not supported`);
  if (view.getUint32(8, true) !== bytes.length) {
    throw new Error('the binary glTF file is cut short or has bytes after its end');
  }

  let json: GltfDocument | undefined;
  let bin: Uint8Array = new Uint8Array(0);
  for (let offset = HEADER; offset + CHUNK_HEADER <= bytes.length;) {
    const length = view.getUint32(offset, true);
    const type = view.getUint32(offset + 4, true);
    const start = offset + CHUNK_HEADER;
    if (start + length > bytes.length) throw new Error('a chunk of the file runs past its end');
    if (type === JSON_CHUNK) {
      json = JSON.parse(new TextDecoder().decode(bytes.subarray(start, start + length)));
    } else if (type === BIN_CHUNK) {
      bin = bytes.subarray(start, start + length);
    }
    offset = start + aligned(length);
  }
  if (!json) throw new Error('the binary glTF file has no document');

  const buffers = json.buffers ?? [];
  if (buffers.length > 1) throw new Error('a glTF file with several buffers is not supported');
  if (buffers[0]?.uri !== undefined) {
    throw new Error('a glTF file whose buffer is outside the file is not supported');
  }
  return { json, bin };
}

/** Puts a document and its binary chunk back together. The document is not modified. */
export function writeGlb(json: GltfDocument, bin: Uint8Array): Uint8Array {
  const binLength = aligned(bin.length);
  const document: GltfDocument = { ...json };
  if (binLength > 0) document.buffers = [{ ...json.buffers?.[0], byteLength: binLength }];
  else delete document.buffers;

  const text = new TextEncoder().encode(JSON.stringify(document));
  const textLength = aligned(text.length);
  const binChunk = binLength > 0 ? CHUNK_HEADER + binLength : 0;
  const bytes = new Uint8Array(HEADER + CHUNK_HEADER + textLength + binChunk);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, MAGIC, true);
  view.setUint32(4, 2, true);
  view.setUint32(8, bytes.length, true);

  // The padding is part of each chunk: spaces after the document, zeros after the data.
  view.setUint32(HEADER, textLength, true);
  view.setUint32(HEADER + 4, JSON_CHUNK, true);
  bytes.fill(0x20, HEADER + CHUNK_HEADER, HEADER + CHUNK_HEADER + textLength);
  bytes.set(text, HEADER + CHUNK_HEADER);
  if (binLength > 0) {
    const start = HEADER + CHUNK_HEADER + textLength;
    view.setUint32(start, binLength, true);
    view.setUint32(start + 4, BIN_CHUNK, true);
    bytes.set(bin, start + CHUNK_HEADER);
  }
  return bytes;
}

/**
 * One GLB with the animations of every clip. The first clip is kept whole, byte for byte: its
 * model, its skeleton, its textures. Each other clip only gives its animations, whose key
 * frames are copied to the end of the binary chunk and aimed at the bones of the same name.
 * Nothing is decoded or encoded again, so the result is as faithful as the clips.
 */
export function mergeClips(clips: readonly NamedClip[]): Uint8Array {
  const first = clips[0];
  if (!first) throw new Error('no clip to merge');
  const base = readGlb(first.bytes);
  const bufferViews = [...(base.json.bufferViews ?? [])];
  const accessors = [...(base.json.accessors ?? [])];
  const animations: Animation[] = [];
  const added: Uint8Array[] = [];
  let end = aligned(base.bin.length);

  const names = new Set<string>();
  const named = (animation: Animation, wanted: string): Animation => {
    let name = wanted;
    for (let count = 2; names.has(name); count++) name = `${wanted} ${count}`;
    names.add(name);
    return { ...animation, name };
  };

  for (const animation of base.json.animations ?? []) {
    animations.push(named(animation, first.name));
  }

  for (const clip of clips.slice(1)) {
    const other = readGlb(clip.bytes);
    const nodeOf = nodeMapping(other.json, base.json, clip.name);
    const copied = new Map<number, number>();

    /** Copies the key frames an accessor of the clip reads, once, and returns the new accessor. */
    const copy = (index: number): number => {
      const known = copied.get(index);
      if (known !== undefined) return known;
      const accessor = other.json.accessors?.[index];
      const view =
        accessor?.bufferView === undefined
          ? undefined
          : other.json.bufferViews?.[accessor.bufferView];
      const size =
        (COMPONENT_BYTES[accessor?.componentType ?? 0] ?? 0) *
        (TYPE_COMPONENTS[accessor?.type ?? ''] ?? 0);
      if (!accessor || !view || accessor.sparse || view.byteStride || !size) {
        throw new Error(
          `the clip "${clip.name}" stores its key frames in a way that is not supported`
        );
      }
      const start = (view.byteOffset ?? 0) + (accessor.byteOffset ?? 0);
      const data = other.bin.subarray(start, start + accessor.count * size);
      // Every copy starts on a multiple of four: `end` only ever grows by aligned lengths.
      const padded = new Uint8Array(aligned(data.length));
      padded.set(data);
      added.push(padded);
      bufferViews.push({ buffer: 0, byteOffset: end, byteLength: data.length });
      end += padded.length;

      const { byteOffset: _dropped, ...kept } = accessor;
      accessors.push({ ...kept, bufferView: bufferViews.length - 1 });
      copied.set(index, accessors.length - 1);
      return accessors.length - 1;
    };

    for (const animation of other.json.animations ?? []) {
      const merged: Animation = {
        samplers: animation.samplers.map((sampler) => ({
          ...sampler,
          input: copy(sampler.input),
          output: copy(sampler.output)
        })),
        channels: animation.channels.map((channel) => ({
          ...channel,
          target:
            channel.target.node === undefined
              ? channel.target
              : { ...channel.target, node: nodeOf(channel.target.node) }
        }))
      };
      animations.push(named(merged, clip.name));
    }
  }

  const bin = new Uint8Array(end);
  bin.set(base.bin);
  let offset = aligned(base.bin.length);
  for (const part of added) {
    bin.set(part, offset);
    offset += part.length;
  }
  // A document may not hold an empty list of animations.
  const merged = { ...base.json, bufferViews, accessors };
  return writeGlb(animations.length > 0 ? { ...merged, animations } : merged, bin);
}

/**
 * Which node of the base a node of a clip stands for: the one of the same name. Files whose
 * nodes are not all named, or not uniquely, are matched by position instead, which is only
 * safe when both have as many nodes.
 */
function nodeMapping(
  clip: GltfDocument,
  base: GltfDocument,
  clipName: string
): (node: number) => number {
  const otherSkeleton = new Error(`the clip "${clipName}" was made for another skeleton`);
  const clipNodes = clip.nodes ?? [];
  const baseNodes = base.nodes ?? [];
  const byName = uniqueNames(baseNodes);
  if (byName && uniqueNames(clipNodes)) {
    return (node) => {
      const found = byName.get(clipNodes[node]?.name ?? '');
      if (found === undefined) throw otherSkeleton;
      return found;
    };
  }
  if (clipNodes.length !== baseNodes.length) throw otherSkeleton;
  return (node) => node;
}

/** The index of each node by its name, or nothing when a name is missing or used twice. */
function uniqueNames(nodes: readonly { name?: string }[]): Map<string, number> | undefined {
  const byName = new Map<string, number>();
  for (const [index, node] of nodes.entries()) {
    if (node.name === undefined || byName.has(node.name)) return undefined;
    byName.set(node.name, index);
  }
  return byName;
}

/**
 * The base colour picture of the first material, when it is a PNG stored in the file: the bytes
 * as they are, for an OBJ export that must not lose anything to a second encoding.
 */
export function baseColourPng(bytes: Uint8Array): Uint8Array | null {
  const { json, bin } = readGlb(bytes);
  const texture = json.materials?.[0]?.pbrMetallicRoughness?.baseColorTexture?.index;
  const source = texture === undefined ? undefined : json.textures?.[texture]?.source;
  const image = source === undefined ? undefined : json.images?.[source];
  const view = image?.bufferView === undefined ? undefined : json.bufferViews?.[image.bufferView];
  if (!view || image?.mimeType !== 'image/png') return null;
  const start = view.byteOffset ?? 0;
  return bin.slice(start, start + view.byteLength);
}
