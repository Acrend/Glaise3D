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

  let { use, compact = false }: { use: CommercialUse; compact?: boolean } = $props();
</script>

<!-- Three looks that differ in border, fill and icon, so the verdict never depends on colour. -->
<span class="badge {use}" class:compact>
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
    color: #2b0a07;
    border: 1px solid var(--danger);
  }
</style>
