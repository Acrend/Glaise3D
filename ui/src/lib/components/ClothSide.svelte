<script lang="ts">
  // The side of the Textile animation tab: the garments of a rig, by part of the body, and the
  // clips they were draped on. A garment is drawn from the user's words, then cut to the body and
  // coloured by the studio; a simulation drapes the chosen garments on each chosen clip.
  import type { Job } from '../api/types';
  import { usualClip } from '../jobs/chain';
  import { animationOf, rigOf } from '../jobs/inspect';
  import {
    CLOTH_GARMENT_TASK,
    CLOTH_SIMULATE_TASK,
    IMAGE_TASK,
    SHAPE_TASK,
    animationDraftOf
  } from '../jobs/params';
  import { jobSummary } from '../labels';
  import {
    GARMENT_IMAGE_MODEL,
    GARMENT_SHAPE_MODEL,
    GARMENT_SLOTS,
    garmentFileOf,
    garmentParams,
    garmentRequest,
    garmentsOf,
    lookOf,
    simulateParams,
    stepOf,
    type Garment,
    type GarmentSettings,
    type GarmentSlot
  } from '../stage/cloth';
  import type { stageLine } from '../stage/line';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import DeleteJob from './DeleteJob.svelte';
  import FactsCard from './FactsCard.svelte';
  import GarmentForm from './GarmentForm.svelte';
  import Icon from './Icon.svelte';
  import ResultDownloads from './ResultDownloads.svelte';
  import StateBadge from './StateBadge.svelte';

  let { job, line, play }: { job: Job; line: ReturnType<typeof stageLine>; play: () => void } =
    $props();

  const rigJob = $derived(line.rig);
  const rig = $derived(rigJob && rigOf(rigJob));
  const garments = $derived(rigJob ? garmentsOf(rigJob, line.all) : []);
  const clips = $derived(line.clips.filter((clip) => !!animationOf(clip)));
  const ready = $derived(garments.filter((garment) => !!garmentFileOf(garment.current)));

  /** The slot whose add form is open, or the garment whose settings are open. */
  let adding = $state<GarmentSlot>();
  let editing = $state<string>();

  // What the simulation will use. Garments and clips are ticked by default once they exist.
  let skipped = $state<Set<string>>(new Set());
  const previewFiles = $derived(
    job.params.rest_preview === true && Array.isArray(job.params.garments)
      ? job.params.garments
      : undefined
  );
  let previewChoice = $state<{ jobId: string; omitted: Set<string> }>();
  const previewOmitted = $derived(
    previewChoice?.jobId === job.id
      ? previewChoice.omitted
      : new Set(
          ready
            .filter((g) => previewFiles && !previewFiles.includes(garmentFileOf(g.current)))
            .map((g) => g.root.id)
        )
  );
  function togglePreview(id: string) {
    previewChoice = { jobId: job.id, omitted: toggle(previewOmitted, id) };
  }
  const outfit = $derived(
    ready.flatMap((g) => {
      const file = garmentFileOf(g.current);
      return file && !previewOmitted.has(g.root.id) ? [file] : [];
    })
  );
  let requestingPreview = $state(false);

  async function previewOutfit() {
    if (!rigJob || !rig || !outfit.length || requestingPreview) return;
    const previous = line.all.find(
      (entry) =>
        entry.parent === rigJob?.id &&
        entry.task === CLOTH_SIMULATE_TASK &&
        entry.params.rest_preview === true &&
        ['succeeded', 'queued', 'running'].includes(entry.state) &&
        JSON.stringify(entry.params.garments) === JSON.stringify(outfit)
    );
    if (previous) return show(previous);
    const selectedId = job.id;
    requestingPreview = true;
    try {
      const result = await jobs.attach(
        CLOTH_SIMULATE_TASK,
        { ...simulateParams(rig.path, outfit), rest_preview: true },
        rigJob.id,
        t('errorCreate')
      );
      if (result && jobs.selected?.id === selectedId) show(result);
    } finally {
      requestingPreview = false;
    }
  }

  let skippedClips = $state<Set<string>>(new Set());
  let simulating = $state(false);
  const chosen = $derived(ready.filter((garment) => !skipped.has(garment.root.id)));
  const chosenClips = $derived(clips.filter((clip) => !skippedClips.has(clip.id)));

  const drawingBlocked = $derived(
    system.overBudget(IMAGE_TASK, [], { model: GARMENT_IMAGE_MODEL }) ||
      system.overBudget(SHAPE_TASK, [], { model: GARMENT_SHAPE_MODEL })
  );
  const canDraw = $derived(system.offers(IMAGE_TASK) && system.offers(SHAPE_TASK));

  function toggle(set: Set<string>, id: string): Set<string> {
    const next = new Set(set);
    if (!next.delete(id)) next.add(id);
    return next;
  }

  async function add(slot: GarmentSlot, words: string, settings: GarmentSettings) {
    if (!rigJob || !rig) return false;
    const request = garmentRequest(words, rig.path, slot, settings);
    const made = await jobs.attach(
      request.task,
      request.params,
      rigJob.id,
      t('errorCreate'),
      request.then
    );
    if (made) adding = undefined;
    return !!made;
  }

  async function previewCut(slot: GarmentSlot, settings: GarmentSettings) {
    if (!rigJob || !rig) return;
    const made = await jobs.attach(
      CLOTH_GARMENT_TASK,
      { look: '', rig: rig.path, ...garmentParams(slot, settings) },
      rigJob.id,
      t('errorCreate')
    );
    if (made) show(made);
  }

  async function recut(garment: Garment, settings: GarmentSettings) {
    const look = lookOf(garment);
    if (!rig || !look) return false;
    const made = await jobs.attach(
      CLOTH_GARMENT_TASK,
      { look, rig: rig.path, ...garmentParams(garment.slot, settings) },
      garment.root.id,
      t('errorCreate')
    );
    if (made) editing = undefined;
    return !!made;
  }

  async function simulate() {
    const files = chosen.map((garment) => garmentFileOf(garment.current)).filter((f) => !!f);
    if (!files.length || !chosenClips.length || simulating) return;
    simulating = true;
    try {
      const each = chosenClips.flatMap((clip) => {
        const path = animationOf(clip)?.path;
        return path ? [simulateParams(path, files as string[])] : [];
      });
      await jobs.createMany(CLOTH_SIMULATE_TASK, each, t('errorCreate'), false);
    } finally {
      simulating = false;
    }
  }

  function clipTitle(clip: Job) {
    const usual = usualClip(animationDraftOf(clip.params).prompt);
    return usual ? t(`clip_${usual.key}`) : jobSummary(clip, jobs.list);
  }

  function simulationTitle(simulation: Job) {
    const clip = line.clips.find((candidate) => candidate.id === simulation.parent);
    const count = Array.isArray(simulation.params.garments) ? simulation.params.garments.length : 0;
    return t('simulationTitle', { clip: clip ? clipTitle(clip) : '—', count });
  }

  function show(entry: Job) {
    if (entry.id === job.id && animationOf(entry)) play();
    else jobs.select(entry.id);
  }
</script>

{#snippet garmentPicks(omitted: Set<string>, change: (id: string) => void)}
  <fieldset class="picks">
    <legend class="label">{t('garmentsApplyWhich')}</legend>
    {#each ready as garment (garment.root.id)}
      <label class="chain-toggle">
        <input
          type="checkbox"
          checked={!omitted.has(garment.root.id)}
          onchange={() => change(garment.root.id)}
        />
        <span>{garment.words}</span>
        <small class="num">{t(`garmentSlot_${garment.slot}`)}</small>
      </label>
    {/each}
  </fieldset>
{/snippet}

<aside class="stage-side rig-side cloth-side">
  <div class="side-title"><b>{rigJob ? jobSummary(rigJob, jobs.list) : ''}</b></div>
  <details open class="rig-card" aria-labelledby="cloth-garments-title">
    <summary class="rig-head">
      <span class="step" aria-hidden="true">1</span>
      <h3 id="cloth-garments-title">{t('garments')}</h3>
      <span class="num">{garments.length}</span>
      <Icon name="chevron" />
    </summary>
    <p class="rig-hint">{t('garmentsLead')}</p>
    {#each GARMENT_SLOTS as slot (slot)}
      {@const mine = garments.filter((garment) => garment.slot === slot)}
      <div class="slot" data-slot={slot}>
        <div class="slot-head">
          <h4>{t(`garmentSlot_${slot}`)}</h4>
          <span class="num">{mine.length}</span>
          {#if canDraw && adding !== slot}
            <button
              class="btn ghost small"
              type="button"
              aria-label={t('garmentAddTo', { slot: t(`garmentSlot_${slot}`) })}
              onclick={() => {
                adding = slot;
                editing = undefined;
              }}
            >
              <Icon name="plus" />{t('garmentAdd')}
            </button>
          {/if}
        </div>
        {#if mine.length}
          <div class="rig-list">
            {#each mine as garment (garment.root.id)}
              {@const shown = garment.current?.state === 'succeeded' ? garment.current : undefined}
              <div class="garment-row">
                <button
                  class="rig-row"
                  class:on={!!shown && shown.id === job.id}
                  type="button"
                  data-state={garment.latest.state}
                  aria-current={shown && shown.id === job.id ? 'true' : undefined}
                  disabled={!shown}
                  onclick={() => shown && jobs.select(shown.id)}
                >
                  <b><span>{garment.words}</span></b>
                  {#if garment.latest.state !== 'succeeded'}
                    <span class="num">{t(`garmentStep_${stepOf(garment.latest)}`)}</span>
                    <StateBadge job={garment.latest} />
                  {/if}
                </button>
                {#if garment.look}
                  <button
                    class="icon-btn small"
                    type="button"
                    aria-label={t('garmentSettingsOf', { name: garment.words })}
                    aria-expanded={editing === garment.root.id}
                    onclick={() => {
                      editing = editing === garment.root.id ? undefined : garment.root.id;
                      adding = undefined;
                    }}
                  >
                    <Icon name="edit" />
                  </button>
                {/if}
                <DeleteJob job={garment.root} compact />
              </div>
              {#if editing === garment.root.id}
                <GarmentForm
                  slot={garment.slot}
                  initial={garment.settings}
                  preview={(settings) => previewCut(garment.slot, settings)}
                  asksWords={false}
                  submit={(_, settings) => recut(garment, settings)}
                  cancel={() => (editing = undefined)}
                />
              {/if}
            {/each}
          </div>
        {/if}
        {#if adding === slot}
          <GarmentForm
            {slot}
            asksWords
            preview={(settings) => previewCut(slot, settings)}
            blocked={drawingBlocked ? t('modelDoesNotFit') : undefined}
            submit={(words, settings) => add(slot, words, settings)}
            cancel={() => (adding = undefined)}
          />
        {/if}
      </div>
    {/each}
  </details>

  <details open class="rig-card" aria-labelledby="cloth-preview-title">
    <summary class="rig-head">
      <span class="step" aria-hidden="true">2</span>
      <h3 id="cloth-preview-title">{t('garmentsPreview')}</h3>
      <span class="num">{outfit.length}</span>
      <Icon name="chevron" />
    </summary>
    {#if ready.length}
      <p class="rig-hint">{t('garmentsPreviewLead')}</p>
      {@render garmentPicks(previewOmitted, togglePreview)}
      <button
        class="btn primary"
        type="button"
        disabled={!outfit.length || outfit.length > 12 || requestingPreview}
        onclick={previewOutfit}
      >
        {t('garmentsPreviewShow')}
      </button>
    {:else}
      <p class="rig-hint">{t('garmentsApplyNoGarment')}</p>
    {/if}
    {#if job.params.rest_preview === true}<ResultDownloads {job} />{/if}
  </details>

  <details open class="rig-card" aria-labelledby="cloth-apply-title">
    <summary class="rig-head">
      <span class="step" aria-hidden="true">3</span>
      <h3 id="cloth-apply-title">{t('garmentsApply')}</h3>
      <span class="num">{line.simulations.length}</span>
      <Icon name="chevron" />
    </summary>
    {#if !ready.length}
      <p class="rig-hint">{t('garmentsApplyNoGarment')}</p>
    {:else if !clips.length}
      <p class="rig-hint">{t('garmentsApplyNoClip')}</p>
    {:else}
      {@render garmentPicks(skipped, (id) => (skipped = toggle(skipped, id)))}
      <fieldset class="picks">
        <legend class="label">{t('garmentsApplyOn')}</legend>
        {#each clips as clip (clip.id)}
          <label class="chain-toggle">
            <input
              type="checkbox"
              checked={!skippedClips.has(clip.id)}
              onchange={() => (skippedClips = toggle(skippedClips, clip.id))}
            />
            <span>{clipTitle(clip)}</span>
          </label>
        {/each}
      </fieldset>
      <button
        class="btn primary"
        type="button"
        disabled={!chosen.length || !chosenClips.length || simulating}
        onclick={simulate}
      >
        {t('garmentsSimulate', { count: chosenClips.length })}
      </button>
    {/if}
    {#if line.simulations.length}
      <div class="rig-list">
        {#each line.simulations as simulation (simulation.id)}
          <button
            class="rig-row"
            class:on={simulation.id === job.id}
            type="button"
            data-state={simulation.state}
            aria-current={simulation.id === job.id ? 'true' : undefined}
            onclick={() => show(simulation)}
          >
            <b><span>{simulationTitle(simulation)}</span></b>
            {#if simulation.state !== 'succeeded'}<StateBadge job={simulation} />{/if}
          </button>
        {/each}
      </div>
    {/if}
    {#if job.task === CLOTH_SIMULATE_TASK && !job.params.rest_preview}<ResultDownloads {job} />{/if}
  </details>
  {#if job.task === CLOTH_SIMULATE_TASK}<FactsCard {job} />{/if}
</aside>

<style>
  summary {
    cursor: pointer;
    list-style: none;
  }
  summary::-webkit-details-marker {
    display: none;
  }
  details:not([open]) > summary :global(svg) {
    transform: rotate(-90deg);
  }
  details[open] > summary {
    margin-bottom: var(--space-2);
  }
  details > :global(* + *) {
    margin-block-start: var(--space-2);
  }
  .slot {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    min-width: 0;
    gap: var(--space-2);
    padding-top: var(--space-2);
    border-top: 1px solid var(--line);
  }

  .slot-head {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }

  .slot-head h4 {
    margin: 0;
    font-size: 0.875rem;
  }

  .slot-head .btn {
    flex: none;
    width: auto;
    margin-inline-start: auto;
    padding: 4px 10px;
    min-height: 0;
    font-size: 12px;
  }

  .garment-row {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 4px;
  }

  .garment-row :global(.compact-delete) {
    flex: none;
    width: 28px;
    height: 28px;
  }

  .garment-row .rig-row {
    flex: 1 1 auto;
    min-width: 0;
  }

  .picks {
    display: grid;
    gap: 6px;
    margin: 0 0 var(--space-2);
    padding: 0;
    border: 0;
  }

  .picks small {
    margin-inline-start: auto;
    color: var(--muted);
    white-space: nowrap;
  }
</style>
