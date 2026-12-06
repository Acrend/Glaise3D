import { describe, expect, it } from 'vitest';
import { validToken } from './hugging-face.svelte';

describe('validToken', () => {
  it('accepts a token and refuses an empty one or one with whitespace', () => {
    expect(validToken('hf_abcdef')).toBe(true);
    expect(validToken('')).toBe(false);
    expect(validToken('hf abc')).toBe(false);
    expect(validToken('hf_abc\n')).toBe(false);
  });
});
