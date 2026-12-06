// "New 3D variant" opens the edit panel on the form that makes a 3D model from the picture. On a
// 3D model that form comes after the export and review cards, below the visible part of the
// panel: bring it into view and put the focus on its first control, so a keyboard or screen
// reader user lands where the choice is made.

/** The `id` of the form in `MakeModel.svelte`. */
export const VARIANT_FORM_ID = 'make-3d';

const CONTROLS = 'button:not(:disabled), select:not(:disabled), input:not(:disabled)';

/** Scrolls the variant form into view and focuses its first control. Returns whether it did. */
export function focusVariantForm(root: Pick<Document, 'getElementById'>): boolean {
  const form = root.getElementById(VARIANT_FORM_ID);
  const first = form?.querySelector<HTMLElement>(CONTROLS);
  if (!form || !first) return false;
  form.scrollIntoView({ block: 'start' });
  first.focus({ preventScroll: true });
  return true;
}
