import { describe, expect, it } from 'vitest';
import { dutiesOf, termsOf } from './licence-terms';

describe('licence terms', () => {
  it('gathers the duties of a line once each, in the order of its models', () => {
    expect(dutiesOf(['trellis-2-4b', 'pixal3d', 'flux-2-klein-4b'])).toEqual([
      'termsDinoUses',
      'termsPixalEu'
    ]);
  });

  it('says what FLUX 3 Klein asks above the revenue threshold, and how to lift it', () => {
    const terms = termsOf('flux-3-klein');
    expect(terms?.duties[0]).toBe('termsFluxAbove');
    expect(terms?.lift).toBe('termsFluxLift');
  });

  it('knows nothing of a model whose licence was not read', () => {
    expect(termsOf('a-model-from-elsewhere')).toBeUndefined();
    expect(dutiesOf(['a-model-from-elsewhere'])).toEqual([]);
  });
});
