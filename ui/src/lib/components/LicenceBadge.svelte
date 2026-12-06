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
    subtle = false
  }: { use: CommercialUse; compact?: boolean; subtle?: boolean } = $props();
</script>

<!-- Three levels that differ in icon and words as well as colour, so the verdict never depends on colour alone. -->
<span class="badge {use}" class:compact class:subtle>
  <Icon name={ICON[use]} />
  {t(TEXT[use])}
</span>

<style>
  /* One quiet solid chip for every level: a tinted fill, the icon and the words. The tint comes
     from the level, the text is mixed with the theme text so it reads on dark and light themes. */
  .badge {
    --use-color: var(--ok);
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 10px 3px 8px;
    border-radius: var(--r-pill);
    background: color-mix(in srgb, var(--use-color) 16%, var(--surface-2));
    color: color-mix(in srgb, var(--use-color) 70%, var(--text));
    font-size: 0.8125rem;
    font-weight: 600;
    line-height: 1.25;
    white-space: nowrap;
  }
  .badge :global(svg) {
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
    max-width: 100%;
    padding-block: 2px;
    font-size: 0.75rem;
    white-space: normal;
    overflow-wrap: normal;
  }

  .subtle {
    gap: 4px;
    max-width: 100%;
    padding: 1px 6px 1px 5px;
    font: 500 0.6875rem var(--font-num);
  }
  .subtle :global(svg) {
    width: 12px;
    height: 12px;
  }
</style>
