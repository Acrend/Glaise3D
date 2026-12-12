<script lang="ts">
  // The facts a worker recorded with a result, with words for the ones it is known to report.
  import type { Job } from '../api/types';
  import type { MessageKey } from '../i18n';
  import {
    FACT_LABELS,
    eyesSmoothed,
    factText,
    reprojectionAccepted,
    shownFacts
  } from '../jobs/facts';
  import { FRAMING_LABELS, PIECE_LABELS, PRESET_LABELS, VIEW_LABELS } from '../labels';
  import { language, t } from '../state/language.svelte';

  let { job }: { job: Job } = $props();

  const facts = $derived(shownFacts(job.result?.metadata, job.task));

  function factLabel(key: string): string {
    const label = FACT_LABELS[key];
    return label ? t(label) : key;
  }

  function factValue(key: string, given: unknown): string {
    const value =
      key === 'reprojection'
        ? (reprojectionAccepted(given) ?? given)
        : key === 'eyes'
          ? (eyesSmoothed(given) ?? given)
          : given;
    // A preset is a keyword of the protocol: show the words the forms use for it.
    if (key === 'preset' && (value === 'all_round' || value === 'game')) {
      return t(PRESET_LABELS[value]);
    }
    if (key === 'imported_from' && value === 'prototype') return t('prototypeOrigin');
    if (typeof value === 'string') {
      const labels =
        key === 'framing'
          ? FRAMING_LABELS
          : key === 'view'
            ? VIEW_LABELS
            : key === 'role'
              ? PIECE_LABELS
              : undefined;
      const label = (labels as Record<string, MessageKey> | undefined)?.[value];
      if (label) return t(label);
      if (key === 'pose') {
        if (value === 'a') return t('poseA');
        if (value === 't') return t('poseT');
        if (value === 'original') return t('poseOriginal');
      }
    }
    if (typeof value === 'boolean') return value ? t('yes') : t('no');
    return factText(key, value, language.current);
  }
</script>

{#if facts.length > 0}
  <div class="rig-card">
    <h3>{t('factsTitle')}</h3>
    <dl class="facts">
      {#each facts as [key, value] (key)}
        <dt>{factLabel(key)}</dt>
        <dd>{factValue(key, value)}</dd>
      {/each}
    </dl>
  </div>
{/if}

<style>
  .facts {
    display: grid;
    /* A bounded label column that wraps, as in the identity card: a long label must not push the
       values out of a narrow sidebar. */
    grid-template-columns: fit-content(44%) minmax(0, 1fr);
    gap: var(--space-1) var(--space-4);
  }

  dt {
    color: var(--muted);
  }

  dd {
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere;
    font-variant-numeric: tabular-nums;
  }
</style>
