<script lang="ts">
  import type { CommercialUse } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  const TEXT = {
    allowed: 'commercialAllowed',
    conditional: 'commercialConditional',
    forbidden: 'commercialForbidden'
  } as const satisfies Record<CommercialUse, MessageKey>;

  const ICON = { allowed: 'check', conditional: 'warning', forbidden: 'forbidden' } as const;

  let {
    use,
    compact = false,
    label
  }: { use: CommercialUse; compact?: boolean; label?: string } = $props();
</script>

<!-- Three levels that differ in icon and words as well as colour, so the verdict never depends on colour alone. -->
<span class="licence-badge {use}" class:compact>
  <Icon name={ICON[use]} />
  <span class="licence-text">{label ?? t(TEXT[use])}</span>
</span>

<style>
  /* Plain information, never a button: icon and words in the colour of the level, no fill and no
     border. The same grammar is used on the stage, in the model lists, in the workflow cards and
     in the identity card; only the size changes (normal or compact). The text mixes the level
     colour with the theme text so it reads on dark and on light palettes. */
  .licence-badge {
    --use-color: var(--ok);
    display: inline-flex;
    align-items: center;
    gap: 5px;
    color: color-mix(in srgb, var(--use-color) 65%, var(--text));
    font-family: var(--font-ui);
    font-size: 0.8125rem;
    font-weight: 600;
    line-height: 1.3;
  }
  .licence-badge :global(svg) {
    flex: none;
    width: 14px;
    height: 14px;
    stroke-width: 2.2;
    color: var(--use-color);
  }
  .conditional {
    --use-color: var(--warn);
  }
  .forbidden {
    --use-color: var(--danger);
  }
  .compact {
    font-size: 0.75rem;
  }
  .compact :global(svg) {
    width: 12px;
    height: 12px;
  }
</style>
