<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { imageOf, viewsOf } from '../jobs/inspect';
  import { jobSummary, variantLabel } from '../labels';
  import type { stageLine } from '../stage/line';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import CreationLine from './CreationLine.svelte';
  import FactsCard from './FactsCard.svelte';
  import IdentityCard from './IdentityCard.svelte';
  import ResultDownloads from './ResultDownloads.svelte';
  import StateBadge from './StateBadge.svelte';

  let { model, line, edit }: { model: Job; line: ReturnType<typeof stageLine>; edit: () => void } =
    $props();
  const views = $derived(viewsOf(model));
  const cover = $derived(line.picture && imageOf(line.picture));
</script>

<aside class="stage-side model-side">
  <div class="side-title"><b>{jobSummary(model, jobs.list)}</b></div>
  {#if line.variants.length}
    <section class="rig-card" id="variants">
      <div class="rig-head">
        <h3>{t('variants')}</h3>
        <span class="num">{line.variants.length}</span>
        <button class="btn tiny ghost" type="button" onclick={edit}>{t('newVariant')}</button>
      </div>
      <div class="variants-list">
        {#each line.variants as variant, index (variant.id)}
          {@const sheet = viewsOf(variant)}
          {@const thumb = sheet ?? cover}
          <button
            type="button"
            class="variant"
            class:on={variant.id === line.variant?.id}
            aria-current={variant.id === line.variant?.id ? 'true' : undefined}
            title={variantLabel(variant) ?? undefined}
            onclick={() => jobs.select(variant.id)}
          >
            <span class="variant-thumb" class:sheet>
              {#if thumb}<img
                  src={fileUrl(thumb.path)}
                  alt=""
                  loading="lazy"
                  decoding="async"
                />{/if}
            </span>
            <span class="variant-meta"><b>{t('variantIndex', { number: index + 1 })}</b></span>
          </button>
        {/each}
      </div>
    </section>
  {/if}

  <section class="rig-card">
    <div class="rig-head">
      <h3>{t('versions')}</h3>
      <span class="num">{line.versions.length}</span>
    </div>
    <div class="rig-list" id="export-bar">
      {#each line.versions as version, index (version.id)}
        <button
          type="button"
          class="export-pill rig-row"
          class:on={version.id === model.id}
          aria-current={version.id === model.id ? 'true' : undefined}
          onclick={() => jobs.select(version.id)}
        >
          <b>
            <span class="pill-n num">{index + 1}</span><span>
              {variantLabel(version) ?? jobSummary(version, jobs.list)}
            </span>
          </b>
          {#if version.state !== 'succeeded'}<StateBadge state={version.state} />{/if}
        </button>
      {/each}
    </div>
    <ResultDownloads job={model} picture={line.picture} />
  </section>

  <IdentityCard job={jobs.selected ?? model} />
  <CreationLine />
  {#if views}
    <section class="rig-card">
      <h3>{t('viewsTitle')}</h3>
      <a class="sheet-link" href={fileUrl(views.path)} target="_blank" rel="noreferrer">
        <img src={fileUrl(views.path)} alt={t('viewsAlt')} loading="lazy" />
      </a>
    </section>
  {/if}
  <FactsCard job={model} />
</aside>
