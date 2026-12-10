<script lang="ts">
  import ChoiceStepper from './ChoiceStepper.svelte';
  import ClipChainFields from './ClipChainFields.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { afterModel, clipSteps, rigStep, shapeStep } from '../jobs/chain';
  import { imageOf, modelOf } from '../jobs/inspect';
  import { chainSummary } from '../labels';
  import { readChainSettings, saveChainSettings } from '../state/chain-settings';
  import {
    MAX_BATCH,
    batchCount,
    IMAGE_TASK,
    PICTURE_ACCEPT,
    RIG_TASK,
    RIG_TRIES,
    SHAPE_TASK,
    imageBatch,
    parseSeed,
    rigParams
  } from '../jobs/params';
  import type { GenerateFocus } from '../stage/generate-focus';
  import { imageDraft } from '../state/draft.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { painterMissing, runnableOptions } from '../state/painter';
  import { system } from '../state/system.svelte';
  import { pictureParams } from '../jobs/framing';
  import { modelFields, modelOptionsParams, validModelOptions } from '../jobs/model-settings';
  import FramingFields from './FramingFields.svelte';
  import ModelOptionsFields from './ModelOptionsFields.svelte';
  import { onMount, tick } from 'svelte';
  import EngineOffer from './EngineOffer.svelte';
  import Icon from './Icon.svelte';
  import ModelSettings from './ModelSettings.svelte';
  import PromptPresets from './PromptPresets.svelte';
  import RigChainFields from './RigChainFields.svelte';

  // The prompt, the size and the seed live in `imageDraft`: a finished image can fill them.
  let { onCreated, dialogOpen = $bindable(false) }: { onCreated: () => void; dialogOpen: boolean } =
    $props();
  let dialog: HTMLDialogElement;
  let source = $state<'text' | 'image'>('text');
  let prompt: HTMLTextAreaElement | undefined = $state();
  let returnTo: HTMLElement | null = null;
  // A creation to continue (its picture or its model), or none for a new creation.
  let focus = $state<GenerateFocus | null>(null);
  const picture = $derived(focus?.kind === 'model' ? imageOf(focus.picture) : undefined);
  const rigSource = $derived(focus?.kind === 'rig' ? modelOf(focus.model) : undefined);

  export async function open(next: GenerateFocus | null = null) {
    if (dialogOpen || dialog.open) return;
    returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialogOpen = true;
    source = 'text';
    focus = next;
    jobs.clearFailure();
    await tick();
    if (!dialog.open) dialog.showModal();
    if (!focus) prompt?.focus();
  }

  function restoreFocus() {
    dialogOpen = false;
    if (returnTo?.getClientRects().length) returnTo.focus();
    else document.getElementById('btn-generate')?.focus();
  }

  function backdrop(event: MouseEvent) {
    if (event.target === dialog) dialog.close();
  }

  let countText = $state('1');
  const count = $derived(batchCount(countText));

  // The two small buttons step the typed number; an invalid one restarts from 1.
  function stepCount(by: number) {
    const from = count === 'invalid' ? 1 - by : count;
    countText = String(Math.min(MAX_BATCH, Math.max(1, from + by)));
  }
  let sending = $state(false);
  // The picture being sent, to name it while it travels, and whether a file is over the panel.
  let importing = $state<string | null>(null);
  let dragging = $state(false);

  let settings = $state(readChainSettings());
  // The 3D model of a picture is always made when the panel opens on that picture.
  const withModel = $derived(focus?.kind === 'model' || (!focus && settings.model));
  const afterRig = $derived(
    settings.rig
      ? rigStep(
          settings.rigTries,
          clipSteps(settings.clipTries, settings.clips, settings.custom ? settings.customClips : [])
        )
      : []
  );
  const fields = $derived(modelFields(system.schema(SHAPE_TASK)));
  const validOptions = $derived(!withModel || validModelOptions(settings.options, fields));
  // The post-process steps follow the model in their order, then the rig on the last of them.
  const modelOptions = $derived(runnableOptions(settings.options));
  const afterImage = $derived(
    withModel
      ? shapeStep(
          settings.resolution,
          settings.preset,
          afterModel(modelOptions, afterRig),
          modelOptionsParams(modelOptions, fields, settings.rig)
        )
      : []
  );
  // On a model, the rig is the first job: the clips follow it.
  const afterNewRig = $derived(
    clipSteps(settings.clipTries, settings.clips, settings.custom ? settings.customClips : [])
  );
  const summary = $derived(
    chainSummary(focus?.kind === 'rig' ? rigStep(settings.rigTries, afterNewRig) : afterImage)
  );
  const busy = $derived(sending || importing !== null);

  let framingLoaded = $state(false);
  onMount(() => {
    imageDraft.restore();
    framingLoaded = true;
  });
  $effect(() => {
    if (framingLoaded) imageDraft.save();
  });
  $effect(() => saveChainSettings(settings));

  const seed = $derived(parseSeed(imageDraft.seedText));
  // The reason why the button is disabled, shown under it instead of leaving the user guessing.
  const imageOverBudget = $derived(system.overBudget(IMAGE_TASK));
  const chainOverBudget = $derived(
    afterImage.some((step) => system.overBudget(step.task, step.then))
  );
  const blockedByBudget = $derived(imageOverBudget || chainOverBudget);
  const blocker = $derived(
    !system.offers(IMAGE_TASK)
      ? t('noWorkerForTask')
      : chainOverBudget
        ? t('chainDoesNotFit')
        : withModel && painterMissing(modelOptions)
          ? t('projection3dMissing')
          : imageDraft.prompt.trim() === ''
            ? t('promptRequired')
            : null
  );

  const rigOverBudget = $derived(system.overBudget(RIG_TASK, afterNewRig));
  // The same reasons, for a panel that continues a creation.
  const focusBlocker = $derived(
    focus?.kind === 'rig'
      ? !system.offers(RIG_TASK) || !rigSource
        ? t('noWorkerForTask')
        : null
      : !system.offers(SHAPE_TASK) || !picture
        ? t('noWorkerForModel')
        : chainOverBudget
          ? t('chainDoesNotFit')
          : painterMissing(modelOptions)
            ? t('projection3dMissing')
            : null
  );
  const focusOverBudget = $derived(focus?.kind === 'rig' ? rigOverBudget : chainOverBudget);

  async function submitFocus(event: SubmitEvent) {
    event.preventDefault();
    if (busy || focusBlocker || focusOverBudget || !validOptions) return;
    sending = true;
    try {
      let created = false;
      if (focus?.kind === 'rig' && rigSource) {
        created = await jobs.create(
          RIG_TASK,
          rigParams(rigSource.path, settings.rigTries),
          t('errorCreate'),
          afterNewRig
        );
      } else if (focus?.kind === 'model' && picture && afterImage[0]) {
        const [shape] = afterImage;
        created = await jobs.create(
          SHAPE_TASK,
          { ...shape.params, image: picture.path },
          t('errorCreate'),
          shape.then
        );
      }
      if (created) finish();
    } finally {
      sending = false;
    }
  }

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (
      busy ||
      blocker ||
      blockedByBudget ||
      !validOptions ||
      seed === 'invalid' ||
      count === 'invalid'
    )
      return;
    sending = true;
    const params = pictureParams(imageDraft.prompt, imageDraft.framing);
    const batch = imageBatch(imageDraft.prompt, undefined, seed.seed, count).map((job) => ({
      ...job,
      ...params
    }));
    const created = await jobs.createMany(IMAGE_TASK, batch, t('errorCreate'), true, afterImage);
    if (created.length === batch.length) finish();
    else if (created.length) onCreated();
    sending = false;
  }

  async function importPicture(file: File) {
    if (busy || chainOverBudget || !validOptions) return;
    if (withModel && painterMissing(modelOptions)) return;
    importing = file.name;
    const [shape] = afterImage;
    try {
      const job = await jobs.importImage(file, t('errorImport'), t('importRefused'));
      if (!job) return;
      const image = imageOf(job);
      if (shape && image) {
        await jobs.create(
          SHAPE_TASK,
          { ...shape.params, image: image.path },
          t('errorCreate'),
          shape.then
        );
      }
      finish();
    } finally {
      importing = null;
    }
  }

  function finish() {
    dialog.close();
    onCreated();
  }

  function pick(event: Event & { currentTarget: HTMLInputElement }) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    // Emptied so that picking the same file again (after a failure, say) still raises an event.
    input.value = '';
    if (file) void importPicture(file);
  }

  const carriesFiles = (event: DragEvent) => !!event.dataTransfer?.types.includes('Files');

  function dragOver(event: DragEvent) {
    if (!carriesFiles(event)) return;
    // Without this the browser would open the file instead of letting the panel take it.
    event.preventDefault();
    dragging = true;
  }

  function drop(event: DragEvent) {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    dragging = false;
    const file = event.dataTransfer?.files[0];
    if (file) void importPicture(file);
  }
</script>

<dialog
  bind:this={dialog}
  class="gen-modal"
  class:focused={focus}
  aria-label={focus ? t(focus.kind === 'rig' ? 'makeRig' : 'makeModel') : t('generateTitle')}
  onclick={backdrop}
  onclose={restoreFocus}
>
  <div class="gen-head">
    <div>
      {#if focus}
        <h2>{t(focus.kind === 'rig' ? 'makeRig' : 'makeModel')}</h2>
        <small>{t(focus.kind === 'rig' ? 'makeRigSubtitle' : 'makeModelSubtitle')}</small>
      {:else}
        <h2>{t('generate')}</h2>
        <small>{t('generateSubtitle')}</small>
      {/if}
    </div>
    <button class="icon-btn" type="button" aria-label={t('close')} onclick={() => dialog.close()}>
      <Icon name="close" />
    </button>
  </div>

  <div class="gen-body" class:no-3d={!withModel} class:focused={focus}>
    {#if focus}
      <form id="focus-form" onsubmit={submitFocus}></form>
    {/if}
    {#if focus?.kind === 'rig'}
      <fieldset class="block k-rig" disabled={busy} aria-labelledby="rig-chain-title">
        <div class="block-head">
          <span class="kind-ico"><Icon name="rig" /></span>
          <h2 id="rig-chain-title">{t('taskRigGenerate')}</h2>
        </div>
        <p class="hint">{t('rigExplain')}</p>
        <TaskModelSelect task={RIG_TASK} disabled={busy} />
        <div class="field">
          <label class="label" for="focus-rig-tries">{t('rigTriesLabel')}</label>
          <ChoiceStepper id="focus-rig-tries" options={RIG_TRIES} bind:value={settings.rigTries} />
        </div>
        <ClipChainFields
          bind:enabled={settings.clips}
          bind:tries={settings.clipTries}
          bind:custom={settings.custom}
          bind:customClips={settings.customClips}
          immediate
        />
      </fieldset>
    {/if}
    {#if !focus}
      <div class="seg" id="source-seg" role="group" aria-label={t('sourceLabel')}>
        <button
          type="button"
          class:on={source === 'text'}
          aria-pressed={source === 'text'}
          disabled={busy}
          onclick={() => (source = 'text')}
        >
          {t('fromText')}
        </button>
        <button
          type="button"
          class:on={source === 'image'}
          aria-pressed={source === 'image'}
          disabled={busy}
          onclick={() => (source = 'image')}
        >
          <Icon name="image" />{t('fromImage')}
        </button>
      </div>

      {#if source === 'text'}
        <form class="block k-image" id="generate-form" onsubmit={submit}>
          <div class="block-head">
            <span class="kind-ico"><Icon name="image" /></span>
            <h2>{t('taskImageGenerate')}</h2>
          </div>
          <div class="field">
            <label class="label" for="prompt">{t('promptLabel')}</label>
            <textarea
              id="prompt"
              bind:this={prompt}
              bind:value={imageDraft.prompt}
              placeholder={t('promptPlaceholder')}
              rows="4"></textarea>
          </div>
          <PromptPresets bind:prompt={imageDraft.prompt} />

          <TaskModelSelect task={IMAGE_TASK} cards disabled={busy} />
          <FramingFields bind:settings={imageDraft.framing} prompt={imageDraft.prompt} />

          <div class="grid2">
            <div class="field">
              <label class="label" for="seed">{t('seedLabel')}</label>
              <input
                id="seed"
                type="text"
                inputmode="numeric"
                bind:value={imageDraft.seedText}
                aria-invalid={seed === 'invalid'}
                aria-describedby="seed-help"
              />
              <p id="seed-help" class={seed === 'invalid' ? 'error-text' : 'hint'}>
                {seed === 'invalid' ? t('seedInvalid') : t('seedHint')}
              </p>
            </div>
            <div class="field">
              <label class="label" for="count">{t('countLabel')}</label>
              <div class="image-count">
                <button
                  type="button"
                  class="count-step"
                  aria-label={t('countFewer')}
                  disabled={count !== 'invalid' && count <= 1}
                  onclick={() => stepCount(-1)}
                >
                  −
                </button>
                <input
                  id="count"
                  type="text"
                  inputmode="numeric"
                  autocomplete="off"
                  bind:value={countText}
                  aria-invalid={count === 'invalid'}
                  aria-describedby="count-help"
                />
                <button
                  type="button"
                  class="count-step"
                  aria-label={t('countMore')}
                  disabled={count !== 'invalid' && count >= MAX_BATCH}
                  onclick={() => stepCount(1)}
                >
                  +
                </button>
              </div>
              <p id="count-help" class={count === 'invalid' ? 'error-text' : 'hint'}>
                {count === 'invalid' ? t('countInvalid', { max: MAX_BATCH }) : t('countHint')}
              </p>
            </div>
          </div>
        </form>
      {:else}
        <fieldset
          class="block k-image import"
          aria-labelledby="import-title"
          ondragover={dragOver}
          ondragleave={() => (dragging = false)}
          ondrop={drop}
        >
          <div class="block-head">
            <span class="kind-ico"><Icon name="image" /></span>
            <h2 id="import-title">{t('importTitle')}</h2>
          </div>
          <input
            id="picture"
            aria-label={t('importChoose')}
            class="visually-hidden"
            type="file"
            accept={PICTURE_ACCEPT}
            disabled={busy || chainOverBudget || !validOptions}
            aria-describedby="picture-help"
            onchange={pick}
          />
          <label class="drop" class:over={dragging} for="picture">
            <Icon name="image" />
            <strong>{t(chainOverBudget ? 'modelDoesNotFit' : 'importChoose')}</strong>
            <small id="picture-help">{dragging ? t('importDropHint') : t('importHint')}</small>
          </label>
          <p class="hint" role="status">
            {importing === null ? '' : t('importSending', { name: importing })}
          </p>
        </fieldset>
      {/if}
    {/if}
    {#if focus?.kind !== 'rig'}
      <fieldset class="block k-3d" disabled={busy} aria-labelledby="chain-title">
        <div class="block-head">
          <span class="kind-ico"><Icon name="model" /></span>
          <h2 id="chain-title">{t(focus ? 'taskShapeGenerate' : 'chainTitle')}</h2>
        </div>
        {#if !focus}
          <label class="chain-toggle">
            <input type="checkbox" role="switch" bind:checked={settings.model} />
            {t('taskShapeGenerate')}
          </label>
        {/if}
        {#if withModel}
          <ModelSettings
            bind:resolution={settings.resolution}
            bind:preset={settings.preset}
            forRig={settings.rig}
            prefix="chain-"
          />
          <ModelOptionsFields
            task={SHAPE_TASK}
            forRig={settings.rig}
            preset={settings.rig ? 'game' : settings.preset}
            resolution={settings.resolution}
            bind:options={settings.options}
            onPreset={(next) => (settings.preset = next)}
            onResolution={(next) => (settings.resolution = next)}
          />
          <RigChainFields
            bind:rig={settings.rig}
            bind:rigTries={settings.rigTries}
            bind:clips={settings.clips}
            bind:clipTries={settings.clipTries}
            bind:custom={settings.custom}
            bind:customClips={settings.customClips}
          />
        {/if}
      </fieldset>
    {/if}
    {#if jobs.failure && dialogOpen}
      <p class="error-text" role="alert">{jobs.failure}</p>
    {/if}
  </div>

  {#if focus || source === 'text' || summary}
    <div class="panel-foot">
      {#if summary}<p class="hint chain-summary" aria-live="polite">{summary}</p>{/if}
      {#if focus}
        {#if !system.offers(focus.kind === 'rig' ? RIG_TASK : SHAPE_TASK)}
          <EngineOffer worker={focus.kind === 'rig' ? 'rig' : 'shape'} />
        {/if}
        <div class="foot-row">
          <p id="focus-blocker" class="hint">{focusBlocker ?? ''}</p>
          <button
            form="focus-form"
            class="btn primary"
            type="submit"
            disabled={focusOverBudget || !!focusBlocker || !validOptions || busy}
            aria-describedby="focus-blocker"
          >
            {t(
              focusOverBudget ? 'modelDoesNotFit' : focus.kind === 'rig' ? 'makeRig' : 'makeModel'
            )}<Icon name="arrow" />
          </button>
        </div>
      {:else if source === 'text'}
        {#if !system.offers(IMAGE_TASK)}<EngineOffer worker="image" />{/if}
        <div class="foot-row">
          <p id="create-blocker" class="hint">{blocker ?? ''}</p>
          <button
            form="generate-form"
            class="btn primary"
            type="submit"
            disabled={blockedByBudget ||
              !!blocker ||
              !validOptions ||
              seed === 'invalid' ||
              count === 'invalid' ||
              busy}
            aria-describedby="create-blocker"
          >
            {t(blockedByBudget ? 'modelDoesNotFit' : 'generateImage')}<Icon name="arrow" />
          </button>
        </div>
      {/if}
    </div>
  {/if}
</dialog>

<style>
  /* The number of images: an exact value between two small step buttons, no native spinner. */
  .image-count {
    display: flex;
    align-items: stretch;
    gap: 4px;
    max-width: 148px;
  }
  .image-count > input {
    flex: 1;
    min-width: 0;
    text-align: center;
    font-variant-numeric: tabular-nums;
    background: var(--surface-2);
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    padding: 9px 6px;
  }
  .image-count > input[aria-invalid='true'] {
    border-color: var(--danger);
  }
  .count-step {
    flex: none;
    width: 34px;
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
    color: var(--muted);
    font-size: 16px;
    line-height: 1;
    transition:
      border-color 0.15s,
      color 0.15s;
  }
  .count-step:hover:not(:disabled) {
    border-color: var(--line-strong);
    color: var(--text);
  }
  .count-step:disabled {
    opacity: 0.4;
    cursor: default;
  }
</style>
