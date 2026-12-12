import { fileUrl } from '../api/client';
import { modelOf } from '../jobs/inspect';
import { settingsFrom, type Garment, type GarmentSettings, type GarmentSlot } from './cloth';
import { garmentDesign, patternZones } from './pattern';

export interface FittingPiece {
  id: string;
  slot: GarmentSlot;
  settings: GarmentSettings;
  url?: string;
}

export interface TextileFitting {
  pieces: FittingPiece[];
  thumbnails: FittingPiece[];
  draft?: FittingPiece;
}

export function fittedPiece(garment: Garment): FittingPiece | undefined {
  const cut = garment.current;
  const model = cut?.state === 'succeeded' && modelOf(cut);
  if (!cut || !model) return;
  return {
    id: cut.id,
    slot: garment.slot,
    settings: settingsFrom(cut.params),
    url: fileUrl(model.path)
  };
}

export function coveredZones(piece: FittingPiece) {
  return patternZones(piece.slot, garmentDesign(piece.slot, piece.settings.pattern));
}

export interface Outfit {
  id: string;
  name: string;
  garments: string[];
}

interface Wardrobe {
  worn: string[];
  outfits: Outfit[];
}

const key = (rig: string) => 'glaise3d.textile.v1.' + rig;

function ids(value: unknown): string[] {
  return Array.isArray(value) ? [...new Set(value.filter((id) => typeof id === 'string'))] : [];
}

export function readWardrobe(rig: string): Wardrobe {
  try {
    const value = JSON.parse(localStorage.getItem(key(rig)) ?? 'null');
    if (value) {
      const outfits: unknown[] = Array.isArray(value.outfits) ? value.outfits : [];
      return {
        worn: ids(value.worn),
        outfits: outfits.flatMap((item) => {
          if (
            !item ||
            typeof item !== 'object' ||
            !('id' in item) ||
            !('name' in item) ||
            typeof item.id !== 'string' ||
            typeof item.name !== 'string'
          )
            return [];
          return [
            {
              id: item.id,
              name: item.name,
              garments: ids('garments' in item ? item.garments : undefined)
            }
          ];
        })
      };
    }
  } catch {
    // The live selection still works with unavailable browser storage.
  }
  return { worn: [], outfits: [] };
}

export function writeWardrobe(rig: string, value: Wardrobe) {
  try {
    localStorage.setItem(key(rig), JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}
