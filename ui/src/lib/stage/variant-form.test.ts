import { describe, expect, it, vi } from 'vitest';
import { focusVariantForm, VARIANT_FORM_ID } from './variant-form';

// The test runs without a browser: a document that knows a few elements by id is enough.
function page(ids: string[]) {
  const control = { focus: vi.fn() };
  const form = {
    scrollIntoView: vi.fn(),
    querySelector: vi.fn(() => control)
  };
  const root = {
    getElementById: (id: string) => (ids.includes(id) ? form : null)
  } as unknown as Pick<Document, 'getElementById'>;
  return { root, form, control };
}

describe('focusVariantForm', () => {
  it('brings the form that makes a 3D model into view and focuses its first control', () => {
    const { root, form, control } = page([VARIANT_FORM_ID]);
    expect(focusVariantForm(root)).toBe(true);
    expect(form.scrollIntoView).toHaveBeenCalledWith({ block: 'start' });
    expect(control.focus).toHaveBeenCalledWith({ preventScroll: true });
  });

  it('targets the form of MakeModel, not an id the markup no longer has', () => {
    expect(VARIANT_FORM_ID).toBe('make-3d');
    expect(focusVariantForm(page(['resolution']).root)).toBe(false);
  });
});
