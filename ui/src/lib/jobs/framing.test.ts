import { describe, expect, it } from 'vitest';
import { framingSettingsOf, heldObject, pictureParams, resolveFraming } from './framing';

describe('picture framing', () => {
  it('uses whole bilingual words, takes a character before a creature, and excludes possessives', () => {
    expect(resolveFraming('Deux HÉROÏNES avec un chat', 'auto')).toBe('character');
    expect(resolveFraming('a statue of a knight', 'auto')).toBe('character');
    expect(resolveFraming("un chapeau d'homme", 'auto')).toBe('object');
    expect(resolveFraming('the helmet of knights', 'auto')).toBe('object');
    expect(resolveFraming('kit de femme avec des renards', 'auto')).toBe('creature');
    expect(resolveFraming('a boysenberry', 'auto')).toBe('object');
    expect(resolveFraming('an elf and a fox', 'none')).toBe('none');
  });

  it('warns about the first held word only for characters without an empty-hands instruction', () => {
    expect(heldObject('Une guerrière, ÉPÉE et bouclier', 'auto')).toBe('ÉPÉE');
    expect(heldObject('A man carrying a sword', 'auto')).toBe('carrying');
    expect(heldObject('She has a bow, empty hands', 'character')).toBeUndefined();
    expect(heldObject('sans arme, elle porte un arc', 'character')).toBeUndefined();
    expect(heldObject('an unarmed warrior with a torch', 'auto')).toBeUndefined();
    expect(heldObject('a silhouette with a swordfish', 'character')).toBeUndefined();
    expect(heldObject('elf with an axe', 'object')).toBeUndefined();
  });

  it('leaves automatic standard sizing to the worker and preserves explicit overrides', () => {
    expect(
      pictureParams('an elf', { framing: 'auto', format: 'auto', definition: 'standard' })
    ).toEqual({ framing: 'auto' });
    expect(
      pictureParams('an elf', { framing: 'auto', format: 'auto', definition: 'high' })
    ).toEqual({ framing: 'auto', width: 1024, height: 1536 });
    expect(
      pictureParams('a cat', { framing: 'creature', format: 'portrait', definition: 'standard' })
    ).toEqual({ framing: 'creature', width: 832, height: 1248 });
    expect(
      pictureParams('an elf', { framing: 'character', format: 'square', definition: 'high' })
    ).toEqual({ framing: 'character', width: 1536, height: 1536 });
    expect(framingSettingsOf({ framing: 'character', width: 1024, height: 1536 })).toEqual({
      framing: 'character',
      format: 'portrait',
      definition: 'high'
    });
    expect(framingSettingsOf({ width: 832, height: 1216 }).format).toBe('portrait');
  });
});
