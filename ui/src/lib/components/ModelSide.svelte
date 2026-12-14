<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { imageOf, modelOf, viewsOf } from '../jobs/inspect';
  import { RIG_TASK } from '../jobs/params';
  import { studiesOf, studyEntry } from '../jobs/topology';
  import { jobSummary, variantLabel } from '../labels';
  import type { stageLine } from '../stage/line';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import CreationLine from './CreationLine.svelte';
  import PictureLineage from './PictureLineage.svelte';
  import FactsCard from './FactsCard.svelte';
  import IdentityCard from './IdentityCard.svelte';
  import ResultDownloads from './ResultDownloads.svelte';
  import StateBadge from './StateBadge.svelte';

  let {
    model,
    line,
    edit,
    rig,
    comparison,
    toggleComparison,
    compareWith
  }: {
    model: Job;
    line: ReturnType<typeof stageLine>;
    edit: () => void;
    rig: () => void;
    comparison?: Job;
    toggleComparison: () => void;
    compareWith: (id: string) => void;
  } = $props();
  const views = $derived(viewsOf(model));
  // The head topology studies of this model: results of their own, the model stays as it is.
  const studies = $derived(
    studiesOf(model, jobs.list).map((prepare) => studyEntry(prepare, jobs.list))
  );
  const cover = $derived(line.picture && imageOf(line.picture));
  // A model with no rig yet (so no clip either) is one click from the rig and its clips. A rig
  // that is waiting, running or done hides the button; one that failed or stopped does not.
  const LIVE_STATES = ['queued', 'running', 'succeeded'];
  const unrigged = $derived(
    !line.rigs.some((rig) => LIVE_STATES.includes(rig.state)) &&
      !!modelOf(model) &&
      system.offers(RIG_TASK)
  );
</script>

<aside class="stage-side model-side">
  <div class="side-title"><b>{jobSummary(model, jobs.list)}</b></div>
  {#if unrigged}
    <button class="btn primary make-rig" type="button" aria-haspopup="dialog" onclick={rig}>
      {t('makeRig')}<Icon name="arrow" />
    </button>
  {/if}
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
      {#if line.models.length > 1}
        <button
          type="button"
          class="btn tiny ghost"
          aria-pressed={!!comparison}
          title={t('compareHint')}
          onclick={toggleComparison}
        >
          {t(comparison ? 'compareExit' : 'compare')}
        </button>
      {/if}
    </div>
    {#if comparison}
      <label class="field">
        <span class="label">{t('compareRight')}</span>
        <select value={comparison.id} onchange={(event) => compareWith(event.currentTarget.value)}>
          {#each line.models as candidate, index (candidate.id)}
            {#if candidate.id !== model.id}
              <option value={candidate.id}>
                {index + 1} · {variantLabel(candidate) ?? jobSummary(candidate, jobs.list)}
              </option>
            {/if}
          {/each}
        </select>
      </label>
    {/if}
    <div class="rig-list" id="export-bar">
      {#each line.versions as version, index (version.id)}
        <button
          type="button"
          class="export-pill rig-row"
          class:on={version.id === model.id}
          class:comparison-target={version.id === comparison?.id}
          aria-pressed={comparison ? version.id === comparison.id : undefined}
          aria-current={version.id === model.id ? 'true' : undefined}
          onclick={() =>
            comparison && version.id !== model.id && version.state === 'succeeded'
              ? compareWith(version.id)
              : jobs.select(version.id)}
        >
          <b>
            <span class="pill-n num">{index + 1}</span><span>
              {variantLabel(version) ?? jobSummary(version, jobs.list)}
            </span>
          </b>
          {#if version.state !== 'succeeded'}<StateBadge job={version} />{/if}
        </button>
      {/each}
    </div>
    <ResultDownloads job={model} picture={line.picture} />
  </section>

  {#if studies.length}
    <section class="rig-card" aria-labelledby="topology-studies-title">
      <div class="rig-head">
        <h3 id="topology-studies-title">{t('topologyStudies')}</h3>
        <span class="num">{studies.length}</span>
      </div>
      <div class="rig-list">
        {#each studies as study, index (study.id)}
          {@const quads = study.result?.metadata.quads}
          <button type="button" class="rig-row" onclick={() => jobs.select(study.id)}>
            <b><span>{t('topologyStudyNumber', { number: studies.length - index })}</span></b>
            {#if study.state === 'succeeded' && typeof quads === 'number'}
              <span class="num">{t('topologyQuadsCount', { count: quads })}</span>
            {:else}<StateBadge job={study} />{/if}
          </button>
        {/each}
      </div>
    </section>
  {/if}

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
  {#if line.picture}<PictureLineage job={line.picture} showDerived={false} />{/if}
  <FactsCard job={model} />
</aside>

<style>
  .make-rig {
    width: 100%;
    justify-content: center;
  }
  .comparison-target {
    border-color: var(--accent);
  }
</style>
