import { describe, expect, it } from 'vitest';
import { crc32, zipStore, type ZipEntry } from './zip';

const encoder = new TextEncoder();

describe('crc32', () => {
  it('gives the known check value for "123456789"', () => {
    expect(crc32(encoder.encode('123456789'))).toBe(0xcbf43926);
  });

  it('returns 0 for no bytes', () => {
    expect(crc32(new Uint8Array(0))).toBe(0);
  });
});

describe('zipStore', () => {
  /** Reads back an archive produced by zipStore. */
  function readArchive(archive: Uint8Array) {
    const view = new DataView(archive.buffer, archive.byteOffset, archive.byteLength);

    // Find the end of central directory record by scanning from the end.
    let eocdOffset = -1;
    for (let i = archive.length - 22; i >= 0; i--) {
      if (view.getUint32(i, true) === 0x06054b50) {
        eocdOffset = i;
        break;
      }
    }
    if (eocdOffset < 0) throw new Error('no end record found');

    const entryCount = view.getUint16(eocdOffset + 10, true);
    const centralDirSize = view.getUint32(eocdOffset + 12, true);
    const centralDirOffset = view.getUint32(eocdOffset + 16, true);

    // Walk the central directory.
    const entries: Array<{
      name: string;
      crc: number;
      compressedSize: number;
      uncompressedSize: number;
      localHeaderOffset: number;
    }> = [];

    let pos = centralDirOffset;
    for (let i = 0; i < entryCount; i++) {
      const sig = view.getUint32(pos, true);
      if (sig !== 0x02014b50) throw new Error(`bad central dir signature at ${pos}`);

      const crc = view.getUint32(pos + 16, true);
      const compressedSize = view.getUint32(pos + 20, true);
      const uncompressedSize = view.getUint32(pos + 24, true);
      const nameLen = view.getUint16(pos + 28, true);
      const extraLen = view.getUint16(pos + 30, true);
      const commentLen = view.getUint16(pos + 32, true);
      const localHeaderOffset = view.getUint32(pos + 42, true);
      const name = new TextDecoder().decode(archive.slice(pos + 46, pos + 46 + nameLen));

      entries.push({ name, crc, compressedSize, uncompressedSize, localHeaderOffset });
      pos += 46 + nameLen + extraLen + commentLen;
    }

    // Verify that the data sits where the local header says.
    for (const entry of entries) {
      const lSig = view.getUint32(entry.localHeaderOffset, true);
      if (lSig !== 0x04034b50) throw new Error(`bad local header signature for ${entry.name}`);

      const lNameLen = view.getUint16(entry.localHeaderOffset + 26, true);
      const lExtraLen = view.getUint16(entry.localHeaderOffset + 28, true);
      const dataStart = entry.localHeaderOffset + 30 + lNameLen + lExtraLen;
      const dataEnd = dataStart + entry.compressedSize;

      // The data between dataStart and dataEnd should match what was stored.
      // We just verify the sizes are consistent here.
      if (dataEnd > archive.length) throw new Error(`data out of bounds for ${entry.name}`);
    }

    return { entries, eocdOffset };
  }

  it('produces a 22-byte archive for an empty list', () => {
    const archive = zipStore([]);
    expect(archive.length).toBe(22);
  });

  it('writes two files that can be read back correctly', () => {
    const hello = encoder.encode('hello');
    const world = encoder.encode('world');
    const files: ZipEntry[] = [
      { name: 'café.txt', data: hello },
      { name: 'world.txt', data: world }
    ];

    const archive = zipStore(files);
    const { entries } = readArchive(archive);

    expect(entries).toHaveLength(2);

    expect(entries[0]!.name).toBe('café.txt');
    expect(entries[0]!.uncompressedSize).toBe(hello.length);
    expect(entries[0]!.compressedSize).toBe(hello.length);
    expect(entries[0]!.crc).toBe(crc32(hello));

    expect(entries[1]!.name).toBe('world.txt');
    expect(entries[1]!.uncompressedSize).toBe(world.length);
    expect(entries[1]!.compressedSize).toBe(world.length);
    expect(entries[1]!.crc).toBe(crc32(world));
  });

  it('refuses an empty name', () => {
    expect(() => zipStore([{ name: '', data: new Uint8Array(0) }])).toThrow('empty name');
  });

  it('refuses a duplicate name', () => {
    const data = new Uint8Array([1, 2, 3]);
    expect(() =>
      zipStore([
        { name: 'same.txt', data },
        { name: 'same.txt', data }
      ])
    ).toThrow('duplicate name');
  });

  it('refuses more than 65535 files', () => {
    const many: ZipEntry[] = Array.from({ length: 65536 }, (_, i) => ({
      name: `file${i}.txt`,
      data: new Uint8Array(0)
    }));
    expect(() => zipStore(many)).toThrow('too many files');
  });
});
