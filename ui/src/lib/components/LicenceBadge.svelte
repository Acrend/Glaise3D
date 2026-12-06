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

<!-- Three looks that differ in border, fill and icon, so the verdict never depends on colour. -->
<span class="badge {use}" class:compact class:subtle>
  <Icon name={ICON[use]} />
  {t(TEXT[use])}
</span>

<style>
  .badge {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
    padding: 0.15rem var(--space-2);
    border-radius: var(--r-control);
    font-size: 0.8125rem;
    font-weight: 600;
  }

  .compact {
    max-width: 100%;
    gap: 5px;
    font-size: 0.75rem;
    line-height: 1.25;
    overflow-wrap: normal;
  }
  .compact :global(svg) {
    width: 14px;
    height: 14px;
  }

  .allowed {
    color: var(--ok);
    border: 1px solid var(--ok);
  }

  .conditional {
    color: var(--warn);
    border: 2px dashed var(--warn);
  }

  .forbidden {
    background: var(--danger);
    color: var(--bg);
    border: 1px solid var(--danger);
  }

  .subtle {
    --use-color: var(--ok);
    gap: 4px;
    max-width: 100%;
    padding: 1px 5px;
    border: 0;
    border-radius: calc(5px * var(--r));
    background: color-mix(in srgb, var(--use-color) 15%, var(--surface-2));
    color: var(--use-color);
    font: 500 0.6875rem var(--font-num);
  }
  .subtle.conditional {
    --use-color: var(--warn);
    color: color-mix(in srgb, var(--warn) 58%, var(--text));
  }
  .subtle.forbidden {
    --use-color: var(--danger);
  }
  .subtle :global(svg) {
    flex: none;
    width: 12px;
    height: 12px;
  }
</style>
