<script lang="ts">
  // The side of the Textile animation tab: the garments of a rig, by part of the body, and the
  // clips they were draped on. A garment is drawn from the user's words, then cut to the body and
  // coloured by the studio; a simulation drapes the chosen garments on each chosen clip.
  import { untrack } from 'svelte';
  import type { Job } from '../api/types';
  import { usualClip } from '../jobs/chain';
  import { animationOf, rigOf } from '../jobs/inspect';
  import {
    CLOTH_GARMENT_TASK,
    CLOTH_SIMULATE_TASK,
    CLOTH_NEDO_TASK,
    isClothSimulation,
    IMAGE_TASK,
    SHAPE_TASK,
    animationDraftOf
  } from '../jobs/params';
  import { jobSummary } from '../labels';
  import {
    GARMENT_IMAGE_MODEL,
    GARMENT_SHAPE_MODEL,
    GARMENT_SLOTS,
    MAX_GARMENTS,
    settingsFrom,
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
  import {
    fittedPiece,
    readWardrobe,
    writeWardrobe,
    type FittingPiece,
    type Outfit,
    type TextileFitting
  } from '../stage/fitting';
  import { compatiblePattern, garmentDesign } from '../stage/pattern';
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

  let {
    job,
    line,
    play,
    fitting,
    tryOn,
    screenshots,
    unavailable
  }: {
    job: Job;
    line: ReturnType<typeof stageLine>;
    play: () => void;
    fitting: (value: TextileFitting) => void;
    tryOn: () => void;
    screenshots: Readonly<Record<string, string>>;
    unavailable: readonly string[];
  } = $props();

  const rigJob = $derived(line.rig);
  const rig = $derived(rigJob && rigOf(rigJob));
  const garments = $derived(rigJob ? garmentsOf(rigJob, line.all) : []);
  const clips = $derived(line.clips.filter((clip) => !!animationOf(clip)));
  const ready = $derived(
    garments
      .filter((garment) => !!garmentFileOf(garment.current))
      .sort((a, b) => layer(a) - layer(b))
  );
  const fitted = $derived(
    garments.flatMap((garment) => {
      const piece = fittedPiece(garment);
      return piece ? [{ root: garment.root.id, piece }] : [];
    })
  );

  const ZONE_ICONS = {
    upper: 'cloth',
    lower: 'bodyLower',
    head: 'bodyHead',
    back: 'bodyBack'
  } as const;
  let zone = $state<GarmentSlot>('upper');
  const visibleGarments = $derived(garments.filter((garment) => garment.slot === zone));
  let adding = $state<{ slot: GarmentSlot; words?: string; settings?: GarmentSettings }>();
  let editing = $state<string>();
  const editedGarment = $derived(garments.find(({ root }) => root.id === editing));
  let draft = $state<FittingPiece>();
  const stored = untrack(() => readWardrobe(line.rig?.id ?? ''));
  let worn = $state(stored.worn);
  let outfits = $state<Outfit[]>(stored.outfits);
  let outfitName = $state('');
  let storageError = $state(false);
  const wornPieces = $derived(fitted.filter(({ root }) => worn.includes(root) && root !== editing));
  const fittingValue = $derived({
    pieces: wornPieces.map(({ piece }) => piece),
    thumbnails: fitted.map(({ piece }) => piece),
    draft
  });
  $effect(() => {
    const value = fittingValue;
    untrack(() => fitting(value));
  });

  function saveWardrobe() {
    if (rigJob) storageError = !writeWardrobe(rigJob.id, { worn, outfits });
  }

  function toggleWorn(id: string) {
    worn = worn.includes(id) ? worn.filter((item) => item !== id) : [...worn, id];
    saveWardrobe();
    tryOn();
  }

  function closeForm() {
    adding = undefined;
    editing = undefined;
    draft = undefined;
  }

  function newGarment(slot: GarmentSlot, words?: string, settings?: GarmentSettings) {
    closeForm();
    zone = slot;
    adding = { slot, words, settings };
    tryOn();
  }

  function editGarment(id: string) {
    const opening = editing !== id;
    closeForm();
    if (opening) {
      editing = id;
      tryOn();
    }
  }

  function preview(slot: GarmentSlot, settings?: GarmentSettings) {
    if (!settings) {
      draft = undefined;
      return;
    }
    const design = garmentDesign(slot, settings.pattern);
    draft =
      compatiblePattern(slot, design) && (design.base !== 'custom' || design.panels.length)
        ? { id: 'draft', slot, settings }
        : undefined;
  }

  function saveOutfit(event: SubmitEvent) {
    event.preventDefault();
    const name = outfitName.trim();
    const garments = wornPieces.map(({ root }) => root);
    if (!name || !garments.length) return;
    outfits = [...outfits, { id: crypto.randomUUID(), name, garments }];
    outfitName = '';
    saveWardrobe();
  }

  function openOutfit(outfit: Outfit) {
    worn = outfit.garments.filter((id) => fitted.some(({ root }) => root === id));
    saveWardrobe();
    tryOn();
  }

  function removeOutfit(id: string) {
    outfits = outfits.filter((outfit) => outfit.id !== id);
    saveWardrobe();
  }

  function layer(garment: Garment) {
    return settingsFrom(garment.current?.params ?? {}).layer;
  }
  let selection = $state<Set<string>>();
  let skippedClips = $state<Set<string>>(new Set());
  let simulating = $state(false);
  let settle = $state(16);
  const wornReady = $derived(ready.filter(({ root }) => worn.includes(root.id)));
  const chosen = $derived(
    selection ? ready.filter(({ root }) => selection?.has(root.id)) : wornReady
  );
  const chosenClips = $derived(clips.filter((clip) => !skippedClips.has(clip.id)));
  const results = $derived(line.simulations.filter((item) => !item.params.rest_preview));
  const breezes = $derived(line.simulations.filter((item) => item.params.rest_preview));

  async function breeze() {
    if (
      !rig ||
      !rigJob ||
      !canSimulate ||
      simulating ||
      !wornReady.length ||
      wornReady.length > MAX_GARMENTS
    )
      return;
    simulating = true;
    try {
      const files = wornReady.map((g) => garmentFileOf(g.current)!);
      const made = await jobs.attach(
        simulationTask,
        { ...simulateParams(rig.path, files), rest_preview: true },
        rigJob.id,
        t('errorCreate')
      );
      if (made) jobs.select(made.id);
    } finally {
      simulating = false;
    }
  }

  const drawingBlocked = $derived(
    system.overBudget(IMAGE_TASK, [], { model: GARMENT_IMAGE_MODEL }) ||
      system.overBudget(SHAPE_TASK, [], { model: GARMENT_SHAPE_MODEL })
  );
  const canCut = $derived(system.offers(CLOTH_GARMENT_TASK));
  const canDraw = $derived(canCut && system.offers(IMAGE_TASK) && system.offers(SHAPE_TASK));
  let simulationTask = $state<string>(CLOTH_SIMULATE_TASK);
  const canSimulate = $derived(system.offers(simulationTask));

  function toggle(set: Set<string>, id: string): Set<string> {
    const next = new Set(set);
    if (!next.delete(id)) next.add(id);
    return next;
  }

  async function add(slot: GarmentSlot, words: string, settings: GarmentSettings) {
    if (!rigJob || !rig) return false;
    const form = adding;
    const request = garmentRequest(words, rig.path, slot, settings);
    const made = await jobs.attach(
      request.task,
      request.params,
      rigJob.id,
      t('errorCreate'),
      request.then
    );
    if (made) {
      worn = [...worn, made.id];
      saveWardrobe();
      if (form === adding) closeForm();
    }
    return !!made;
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
    if (made && editing === garment.root.id) closeForm();
    return !!made;
  }

  async function simulate() {
    const files = chosen.map((garment) => garmentFileOf(garment.current)).filter((f) => !!f);
    if (
      !canSimulate ||
      !files.length ||
      files.length > MAX_GARMENTS ||
      !chosenClips.length ||
      simulating
    )
      return;
    simulating = true;
    try {
      const each = chosenClips.flatMap((clip) => {
        const path = animationOf(clip)?.path;
        return path ? [{ ...simulateParams(path, files as string[]), settle }] : [];
      });
      await jobs.createMany(simulationTask, each, t('errorCreate'), false);
    } finally {
      simulating = false;
    }
  }

  function clipTitle(clip: Job) {
    const usual = usualClip(animationDraftOf(clip.params).prompt);
    return usual ? t(`clip_${usual.key}`) : jobSummary(clip, jobs.list);
  }

  const cutNames = $derived(
    new Map(
      garments.flatMap((garment) =>
        garment.cuts.flatMap((cut) => {
          const file = garmentFileOf(cut);
          return file ? [[file, garment.words] as const] : [];
        })
      )
    )
  );
  function simulationGarments(simulation: Job) {
    const paths = simulation.params.garments;
    return Array.isArray(paths)
      ? paths
          .map((path) => cutNames.get(path))
          .filter(Boolean)
          .join(' · ')
      : '';
  }

  function simulationTitle(simulation: Job) {
    const clip = line.clips.find((candidate) => candidate.id === simulation.parent);
    const count = Array.isArray(simulation.params.garments) ? simulation.params.garments.length : 0;
    const engine = t(simulation.task === CLOTH_NEDO_TASK ? 'clothNedo' : 'clothBlender');
    return (
      engine +
      ' · ' +
      t('simulationTitle', {
        clip: simulation.params.rest_preview ? t('clothBreeze') : clip ? clipTitle(clip) : '—',
        count
      })
    );
  }

  function show(entry: Job) {
    if (entry.id === job.id && animationOf(entry)) play();
    else jobs.select(entry.id);
  }
</script>

{#snippet methodPicker()}
  {#if system.offers(CLOTH_NEDO_TASK)}
    <label class="picks">
      <span class="label">{t('clothMethod')}</span>
      <select class="input" bind:value={simulationTask}>
        <option value={CLOTH_SIMULATE_TASK}>{t('clothBlender')}</option>
        <option value={CLOTH_NEDO_TASK}>{t('clothNedo')}</option>
      </select>
    </label>
  {/if}
{/snippet}

{#snippet garmentPicks()}
  <fieldset class="picks">
    <legend class="label">{t('garmentsApplyWhich')}</legend>
    {#each ready as garment (garment.root.id)}
      <label class="chain-toggle">
        <input
          type="checkbox"
          checked={chosen.includes(garment)}
          onchange={() =>
            (selection = toggle(new Set(chosen.map((g) => g.root.id)), garment.root.id))}
        />
        <span>{garment.words}</span>
        <small class="num">
          {t(`garmentSlot_${garment.slot}`)} ·
          <span>{t('garmentLayer')}&nbsp;{layer(garment)}</span>
        </small>
      </label>
    {/each}
  </fieldset>
{/snippet}

{#snippet historyList(entries: Job[])}
  {#if entries.length}
    <details
      class="history"
      open={entries.some(
        (entry) => entry.id === job.id || entry.state === 'running' || entry.state === 'queued'
      )}
    >
      <summary class="rig-head">
        <b>{t('clothHistory')}</b><span class="num">{entries.length}</span><Icon name="chevron" />
      </summary>
      <div class="rig-list">
        {#each entries as simulation (simulation.id)}
          <button
            class="rig-row"
            class:on={simulation.id === job.id}
            type="button"
            data-state={simulation.state}
            aria-current={simulation.id === job.id ? 'true' : undefined}
            onclick={() => show(simulation)}
          >
            <b>
              <span>{simulationTitle(simulation)}</span>
              <small title={simulationGarments(simulation)}>{simulationGarments(simulation)}</small>
            </b>
            {#if simulation.state !== 'succeeded'}<StateBadge job={simulation} />{/if}
          </button>
        {/each}
      </div>
    </details>
  {/if}
{/snippet}
<aside class="stage-side rig-side cloth-side">
  <div class="side-title"><b>{rigJob ? jobSummary(rigJob, jobs.list) : ''}</b></div>
  <details open class="rig-card" aria-labelledby="cloth-garments-title">
    <summary class="rig-head">
      <h3 id="cloth-garments-title">{t('garments')}</h3>
      <span class="num">{garments.length}</span>
      <Icon name="chevron" />
    </summary>
    <p class="rig-hint">{t('garmentsLead')}</p>
    <div class="zone-tabs" role="group" aria-label={t('garmentZones')}>
      {#each GARMENT_SLOTS as slot (slot)}
        <button
          type="button"
          class="zone-tab"
          aria-pressed={zone === slot}
          aria-controls="textile-mosaic"
          onclick={() => (zone = slot)}
        >
          <Icon name={ZONE_ICONS[slot]} />
          <span>{t(`garmentSlot_${slot}`)}</span>
          <small aria-hidden="true">{garments.filter((g) => g.slot === slot).length}</small>
        </button>
      {/each}
    </div>
    <div id="textile-mosaic" data-slot={zone} class="slot">
      <div class="slot-head">
        <button
          class="btn ghost small"
          type="button"
          aria-label={t('garmentAddTo', { slot: t(`garmentSlot_${zone}`) })}
          disabled={adding?.slot === zone}
          onclick={() => newGarment(zone)}
        >
          <Icon name="plus" />{t('garmentAdd')}
        </button>
      </div>
      {#if visibleGarments.length}
        <div class="garment-grid">
          {#each visibleGarments as garment (garment.root.id)}
            {@const piece = fittedPiece(garment)}
            {@const screenshot = piece && screenshots[piece.id]}
            {@const wearing = worn.includes(garment.root.id)}
            <article class="garment-tile">
              <button
                class="garment-wear"
                type="button"
                disabled={!piece}
                aria-label={t(wearing ? 'garmentTakeOff' : 'garmentWear', {
                  name: garment.words
                })}
                aria-pressed={wearing}
                onclick={() => toggleWorn(garment.root.id)}
              >
                <span class="garment-photo">
                  {#if screenshot}
                    <img src={screenshot} alt="" />
                  {:else}<Icon name="cloth" />{/if}
                  {#if wearing && piece}<span class="worn-label">{t('garmentWorn')}</span>{/if}
                </span>
                <span class="garment-name" title={garment.words}>{garment.words}</span>
              </button>
              <div class="garment-actions">
                {#if garment.latest.state !== 'succeeded'}
                  <span class="num" title={t(`garmentStep_${stepOf(garment.latest)}`)}>
                    <StateBadge job={garment.latest} />
                  </span>
                {/if}
                {#if garment.look}
                  <button
                    class="icon-btn small"
                    type="button"
                    aria-label={t('garmentSettingsOf', { name: garment.words })}
                    aria-expanded={editing === garment.root.id}
                    onclick={() => editGarment(garment.root.id)}
                  >
                    <Icon name="edit" />
                  </button>
                {/if}
                <DeleteJob job={garment.root} compact />
              </div>
            </article>
          {/each}
        </div>
      {:else}
        <p class="rig-hint">{t('garmentZoneEmpty')}</p>
      {/if}
    </div>
    {#if adding || editedGarment}
      <strong class="form-name">
        {adding
          ? t('garmentAddTo', { slot: t(`garmentSlot_${adding.slot}`) })
          : t('garmentSettingsOf', { name: editedGarment?.words ?? '' })}
      </strong>
    {/if}
    {#if adding}
      {@const slot = adding.slot}
      {#key slot}
        <GarmentForm
          {slot}
          asksWords
          initialWords={adding.words}
          initial={adding.settings}
          preview={(settings) => preview(slot, settings)}
          changeSlot={newGarment}
          blocked={!canDraw
            ? t('garmentWorkersUnavailable')
            : drawingBlocked
              ? t('modelDoesNotFit')
              : undefined}
          submit={(words, settings) => add(slot, words, settings)}
          cancel={closeForm}
        />
      {/key}
    {:else if editedGarment}
      {@const garment = editedGarment}
      {#key garment.root.id}
        <GarmentForm
          slot={garment.slot}
          initial={garment.settings}
          preview={(settings) => preview(garment.slot, settings)}
          asksWords={false}
          blocked={canCut ? undefined : t('garmentWorkersUnavailable')}
          submit={(_, settings) => recut(garment, settings)}
          cancel={closeForm}
        />
      {/key}
    {/if}
  </details>

  <details open class="rig-card" aria-labelledby="cloth-preview-title">
    <summary class="rig-head">
      <h3 id="cloth-preview-title">{t('garmentsPreview')}</h3>
      <span class="num">{wornPieces.length}</span>
      <Icon name="chevron" />
    </summary>
    {#if unavailable.some((id) => wornPieces.some(({ piece }) => piece.id === id))}
      <p class="rig-hint" role="status">{t('garmentPreviewUnavailable')}</p>
    {/if}
    {#if wornPieces.length}
      <ul class="outfit-pieces">
        {#each garments.filter( ({ root }) => wornPieces.some((part) => part.root === root.id) ) as garment (garment.root.id)}
          <li>
            <button
              type="button"
              class="btn ghost small"
              aria-label={t('garmentTakeOff', { name: garment.words })}
              onclick={() => toggleWorn(garment.root.id)}
            >
              {garment.words}
              <Icon name="close" />
            </button>
          </li>
        {/each}
      </ul>
      <form class="outfit-row" onsubmit={saveOutfit}>
        <input
          bind:value={outfitName}
          aria-label={t('garmentOutfitName')}
          placeholder={t('garmentOutfitName')}
          maxlength="80"
        />
        <button class="btn ghost small" type="submit" disabled={!outfitName.trim()}>
          {t('garmentOutfitSave')}
        </button>
      </form>
    {:else}
      <p class="rig-hint">{t('garmentOutfitEmpty')}</p>
    {/if}
    {#each outfits as outfit (outfit.id)}
      <div class="outfit-row">
        <button
          type="button"
          class="btn ghost small outfit-name"
          onclick={() => openOutfit(outfit)}
        >
          {outfit.name}
        </button>
        <button
          type="button"
          class="icon-btn small"
          aria-label={t('garmentOutfitRemove', { name: outfit.name })}
          onclick={() => removeOutfit(outfit.id)}
        >
          <Icon name="close" />
        </button>
      </div>
    {/each}
    {#if wornReady.length}
      {@render methodPicker()}
      <p class="rig-hint">{t(canSimulate ? 'garmentsPreviewLead' : 'clothOffline')}</p>
      {#if wornReady.length > MAX_GARMENTS}<p role="status">{t('clothLimit')}</p>{/if}
      <button
        class="btn ghost small"
        type="button"
        disabled={!canSimulate || simulating || wornReady.length > MAX_GARMENTS}
        onclick={breeze}
      >
        {t('clothBreeze')}
      </button>
    {/if}
    {#if isClothSimulation(job.task)}
      <button class="btn ghost small" type="button" onclick={tryOn}>{t('clothReturn')}</button>
    {/if}
    {@render historyList(breezes)}
    {#if isClothSimulation(job.task) && job.params.rest_preview}<ResultDownloads {job} />{/if}
    {#if storageError}<p class="rig-hint" role="status">{t('garmentOutfitSaveFailed')}</p>{/if}
  </details>

  <details open class="rig-card" aria-labelledby="cloth-apply-title">
    <summary class="rig-head">
      <h3 id="cloth-apply-title">{t('garmentsApply')}</h3>
      <span class="num">{chosenClips.length} / {clips.length}</span>
      <Icon name="chevron" />
    </summary>
    {#if !ready.length}
      <p class="rig-hint">{t('garmentsApplyNoGarment')}</p>
    {:else if !clips.length}
      <p class="rig-hint">{t('garmentsApplyNoClip')}</p>
    {:else}
      <button
        type="button"
        class="btn ghost small"
        aria-pressed={!selection}
        onclick={() => (selection = undefined)}
      >
        {t('garmentUseOutfit')} · {wornReady.length}
      </button>
      {@render garmentPicks()}
      <fieldset class="picks">
        <legend class="label">{t('garmentsApplyOn')}</legend>
        <button
          type="button"
          class="btn ghost small"
          onclick={() =>
            (skippedClips =
              chosenClips.length === clips.length ? new Set(clips.map((c) => c.id)) : new Set())}
        >
          {t(chosenClips.length === clips.length ? 'clothNone' : 'clothAll')}
        </button>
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
      {@render methodPicker()}
      <label class="settle">
        {t('clothSettle')} <output class="num">{settle}</output>
        <input type="range" min="4" max="60" bind:value={settle} aria-label={t('clothSettle')} />
      </label>
      <p class="rig-hint">{t('clothSettleHint')}</p>
      <p class="summary" role="status">
        {!canSimulate
          ? t('clothOffline')
          : chosen.length > MAX_GARMENTS
            ? t('clothLimit')
            : !chosen.length || !chosenClips.length
              ? t('clothMissing')
              : t('clothBatch', { pieces: chosen.length, clips: chosenClips.length })}
      </p>
      <button
        class="btn primary"
        type="button"
        disabled={!canSimulate ||
          !chosen.length ||
          chosen.length > MAX_GARMENTS ||
          !chosenClips.length ||
          simulating}
        onclick={simulate}
      >
        {t('garmentsSimulate', { count: chosenClips.length })}
      </button>
    {/if}
    {@render historyList(results)}
    {#if isClothSimulation(job.task) && !job.params.rest_preview}<ResultDownloads {job} />{/if}
  </details>
  {#if isClothSimulation(job.task)}<FactsCard {job} />{/if}
</aside>

<style>
  .history {
    padding-top: 8px;
    border-top: 1px solid var(--line);
    font-size: 0.82rem;
  }
  .history small {
    display: block;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    font-weight: 400;
    color: var(--muted);
  }
  .history b {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 3px;
    min-width: 0;
  }

  .settle {
    display: grid;
    grid-template-columns: 1fr auto;
    gap: 6px;
    font-size: 0.82rem;
  }
  .settle input {
    grid-column: 1/-1;
    width: 100%;
    accent-color: var(--c-cloth);
  }
  .summary,
  .form-name {
    display: block;
    font-size: 0.82rem;
    overflow-wrap: anywhere;
    padding: 8px;
    border-inline-start: 3px solid var(--c-cloth);
    background: var(--surface-2);
  }
  .btn[aria-pressed='true'] {
    border-color: var(--c-cloth);
  }
  .outfit-name,
  .outfit-pieces li,
  .outfit-pieces button,
  .picks span,
  .outfit-row input {
    min-width: 0;
    max-width: 100%;
    white-space: normal;
    overflow-wrap: anywhere;
  }
  .zone-tab small {
    font-variant-numeric: tabular-nums;
    color: var(--muted);
  }
  .garment-wear {
    grid-template-columns: minmax(0, 1fr);
  }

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
  @media (min-width: 981px) {
    .cloth-side {
      width: min(440px, 42%);
    }
  }

  .zone-tabs {
    position: sticky;
    top: 0;
    z-index: 1;
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 4px;
    padding: 4px;
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
  }

  .zone-tab {
    display: grid;
    place-items: center;
    align-content: center;
    gap: 4px;
    min-width: 0;
    min-height: 48px;
    padding: 4px 2px;
    border: 1px solid transparent;
    border-radius: calc(8px * var(--r));
    color: var(--muted);
    background: transparent;
    cursor: pointer;
    font-size: 0.7rem;
    text-align: center;
    line-height: 1.15;
  }

  .zone-tab:hover,
  .zone-tab[aria-pressed='true'] {
    color: var(--text);
    background: var(--surface);
  }

  .zone-tab[aria-pressed='true'] {
    border-color: var(--c-cloth);
  }

  .zone-tab :global(svg) {
    width: 20px;
    height: 20px;
    color: var(--c-cloth);
  }

  .slot {
    display: grid;
    min-width: 0;
    gap: var(--space-2);
  }

  .slot-head {
    display: flex;
    justify-content: flex-end;
  }

  .slot-head .btn {
    width: auto;
    min-height: 32px;
    padding: 4px 10px;
    font-size: 12px;
  }

  .garment-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, 74px), 1fr));
    gap: 5px;
  }

  .garment-tile {
    min-width: 0;
    overflow: hidden;
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
  }

  .garment-wear {
    width: 100%;
    padding: 0;
    border: 0;
    background: transparent;
    color: inherit;
    display: grid;
    text-align: start;
  }

  .garment-wear[aria-pressed='true'] .garment-photo {
    outline: 2px solid var(--c-cloth);
    outline-offset: -2px;
  }

  .garment-photo {
    display: grid;
    place-items: center;
    position: relative;
    aspect-ratio: 1;
    color: var(--muted);
    background: var(--surface);
  }

  .garment-photo img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  .garment-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    padding: 4px 5px;
    font-size: 0.72rem;
  }

  .worn-label {
    position: absolute;
    inset: auto auto 5px 5px;
    padding: 2px 6px;
    border-radius: 6px;
    color: var(--text);
    background: var(--surface-2);
    font-size: 0.7rem;
  }

  .garment-actions,
  .outfit-row {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 4px;
    padding-inline: 5px;
  }

  form.outfit-row {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: var(--space-2);
    padding: 0;
  }

  .outfit-row input {
    padding: var(--space-2);
    border-radius: calc(8px * var(--r));
    border: 1px solid var(--line);
    background: var(--surface-2);
    color: inherit;
  }

  .garment-actions {
    justify-content: space-between;
    padding-inline: 3px;
  }

  .garment-actions :global(.icon-btn),
  .garment-actions :global(.compact-delete) {
    flex: none;
    width: 26px;
    min-height: 26px;
  }

  .outfit-name {
    margin-inline-end: auto;
  }

  .outfit-pieces {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    padding: 0;
    list-style: none;
  }

  .picks {
    display: grid;
    gap: 6px;
    min-width: 0;
    margin: 14px 0;
    padding: 0;
    border: 0;
  }

  .picks legend {
    margin-bottom: 6px;
    font-weight: 700;
  }
  .picks label {
    padding: 4px 0;
  }
  .picks input {
    accent-color: var(--c-cloth);
  }
  .picks small {
    margin-inline-start: auto;
    color: var(--muted);
    white-space: normal;
    text-align: end;
    max-width: 48%;
  }
</style>
