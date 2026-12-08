import { describe, expect, it } from 'vitest';
import type { ModelDescriptor } from '../api/types';
import { consentBeforeDownload } from './presentation';

function model(id: string, role: string): ModelDescriptor {
  return {
    id,
    title: id,
    role,
    licence: { name: 'NC', commercial_use: 'forbidden' },
    memory: { vram_mb: 1, ram_mb: 1 },
    parked_ram_mb: 0
  };
}

describe('consentBeforeDownload', () => {
  it('always asks for the repaint model: no job can ask to fetch it', () => {
    expect(consentBeforeDownload(model('ultratex', 'repaint'), undefined)).toBe(true);
    expect(consentBeforeDownload(model('ultratex', 'repaint'), new Set(['ultratex']))).toBe(true);
  });

  it('always asks for a rasteriser: it is fetched from the Models window only', () => {
    expect(consentBeforeDownload(model('nvdiffrast', 'rasteriser'), undefined)).toBe(true);
    expect(consentBeforeDownload(model('nvdiffrast', 'rasteriser'), new Set(['glaise']))).toBe(
      true
    );
  });

  it('asks for a model that is one choice among several of its role', () => {
    const choices = new Set(['a', 'b']);
    expect(consentBeforeDownload(model('a', 'cutout'), choices)).toBe(true);
    expect(consentBeforeDownload(model('c', 'cutout'), choices)).toBe(false);
  });

  it('does not ask for a fixed model, whose job asks for its own consent', () => {
    expect(consentBeforeDownload(model('unimate', 'animation'), new Set(['unimate']))).toBe(false);
    expect(consentBeforeDownload(model('unimate', 'animation'), undefined)).toBe(false);
  });
});
