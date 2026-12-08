<script lang="ts">
  import type { Job } from '../api/types';
  import { usualClip } from '../jobs/chain';
  import { answeredRefusals } from '../jobs/consent';
  import { rigOf } from '../jobs/inspect';
  import { animationDraftOf } from '../jobs/params';
  import { jobSummary, variantLabel } from '../labels';
  import type { stageLine } from '../stage/line';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import ClipDownload from './ClipDownload.svelte';
  import CreationLine from './CreationLine.svelte';
  import FactsCard from './FactsCard.svelte';
  import IdentityCard from './IdentityCard.svelte';
  import MoreClipsForm from './MoreClipsForm.svelte';
  import ResultDownloads from './ResultDownloads.svelte';
  import StateBadge from './StateBadge.svelte';

  let { job, line, play }: { job: Job; line: ReturnType<typeof stageLine>; play: () => void } =
    $props();

  const answered = $derived(answeredRefusals(jobs.list));
  const clips = $derived(line.clips.filter((clip) => !answered.has(clip.id)));
  const rig = $derived(line.rig && rigOf(line.rig));
</script>

{#snippet entries(list: Job[], current: string | undefined, empty: string, clips = false)}
  {#if list.length}
    <div class="rig-list">
      {#each list as entry, index (entry.id)}
        {@const usual = clips ? usualClip(animationDraftOf(entry.params).prompt) : undefined}
        {@const title = usual ? t(`clip_${usual.key}`) : jobSummary(entry, jobs.list)}
        <button
          class="rig-row"
          class:on={entry.id === current}
          type="button"
          data-state={entry.state}
          aria-current={entry.id === current ? 'true' : undefined}
          onclick={() => {
            if (clips && entry.id === job.id) play();
            else jobs.select(entry.id);
          }}
        >
          <b><span>{index + 1} · {title}</span></b>
          {#if variantLabel(entry)}<span class="num">{variantLabel(entry)}</span>{/if}
          {#if entry.state !== 'succeeded'}<StateBadge job={entry} />{/if}
        </button>
      {/each}
    </div>
  {:else}
    <p class="rig-hint">{empty}</p>
  {/if}
{/snippet}

<aside class="stage-side rig-side">
  <div class="side-title"><b>{jobSummary(job, jobs.list)}</b></div>
  <section class="rig-card">
    <div class="rig-head">
      <span class="step" aria-hidden="true">1</span>
      <h3>{t('skeletons')}</h3>
      <span class="num">{line.rigs.length}</span>
    </div>
    {@render entries(line.rigs, line.rig?.id, t('rigsEmpty'))}
  </section>
  <section class="rig-card" aria-labelledby="rig-animations-title">
    <div class="rig-head">
      <span class="step" aria-hidden="true">2</span>
      <h3 id="rig-animations-title">{t('animations')}</h3>
      <span class="num">{clips.length}</span>
    </div>
    {@render entries(clips, job.id, t('clipsEmpty'), true)}
    {#if rig}{#key rig.path}<MoreClipsForm rig={rig.path} />{/key}{/if}
    {#key line.rig?.id}<ClipDownload clips={line.clips} picture={line.picture} />{/key}
    <ResultDownloads {job} />
  </section>
  <IdentityCard {job} />
  <CreationLine />
  <FactsCard {job} />
</aside>
