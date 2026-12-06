// A ZIP archive without compression, written byte by byte.
const CRC_TABLE = new Uint32Array(256);
for (let index = 0; index < CRC_TABLE.length; index += 1) {
  let crc = index;
  for (let bit = 0; bit < 8; bit += 1) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  CRC_TABLE[index] = crc;
}

/** CRC-32 (IEEE 802.3, the one of ZIP and PNG) of some bytes. */
export function crc32(data: Uint8Array): number {
  let crc = 0xffffffff;
  for (const byte of data) crc = (crc >>> 8) ^ CRC_TABLE[(crc ^ byte) & 0xff]!;
  return (crc ^ 0xffffffff) >>> 0;
}

/** One file to put in the archive. */
export interface ZipEntry {
  name: string;
  data: Uint8Array;
}

const encoder = new TextEncoder();
const LOCAL_HEADER_SIZE = 30;
const CENTRAL_HEADER_SIZE = 46;
const END_SIZE = 22;

/** A ZIP archive holding the files as they are (method 0, "stored"). */
export function zipStore(files: readonly ZipEntry[]): Uint8Array {
  if (files.length > 65535) throw new Error('too many files');

  const seen = new Set<string>();
  let localSize = 0;
  let centralSize = 0;
  const entries = files.map(({ name, data }) => {
    if (name.length === 0) throw new Error('empty name');
    if (seen.has(name)) throw new Error(`duplicate name: ${name}`);
    seen.add(name);
    const encoded = encoder.encode(name);
    const entry = { encoded, data, crc: crc32(data), offset: localSize };
    localSize += LOCAL_HEADER_SIZE + encoded.length + data.length;
    centralSize += CENTRAL_HEADER_SIZE + encoded.length;
    return entry;
  });

  const bytes = new Uint8Array(localSize + centralSize + END_SIZE);
  const view = new DataView(bytes.buffer);
  const u16 = (offset: number, value: number) => view.setUint16(offset, value, true);
  const u32 = (offset: number, value: number) => view.setUint32(offset, value, true);

  function writeFileFields(offset: number, entry: (typeof entries)[number]) {
    u16(offset, 20); // Version needed to extract.
    u16(offset + 2, 0x0800); // UTF-8 filenames.
    // Compression method (stored) and modification time are both zero.
    u16(offset + 8, 0x0021); // DOS date, 1980-01-01.
    u32(offset + 10, entry.crc);
    u32(offset + 14, entry.data.length); // Compressed size.
    u32(offset + 18, entry.data.length); // Uncompressed size.
    u16(offset + 22, entry.encoded.length);
    // Extra field length is zero.
  }

  let centralOffset = localSize;
  for (const entry of entries) {
    u32(entry.offset, 0x04034b50);
    writeFileFields(entry.offset + 4, entry);
    bytes.set(entry.encoded, entry.offset + LOCAL_HEADER_SIZE);
    bytes.set(entry.data, entry.offset + LOCAL_HEADER_SIZE + entry.encoded.length);

    u32(centralOffset, 0x02014b50);
    u16(centralOffset + 4, 20); // Version made by.
    writeFileFields(centralOffset + 6, entry);
    // Comment length, disk number and attributes are zero.
    u32(centralOffset + 42, entry.offset);
    bytes.set(entry.encoded, centralOffset + CENTRAL_HEADER_SIZE);
    centralOffset += CENTRAL_HEADER_SIZE + entry.encoded.length;
  }

  u32(centralOffset, 0x06054b50);
  // The disk fields and the archive comment length are zero.
  u16(centralOffset + 8, entries.length);
  u16(centralOffset + 10, entries.length);
  u32(centralOffset + 12, centralSize);
  u32(centralOffset + 16, localSize);
  return bytes;
}
