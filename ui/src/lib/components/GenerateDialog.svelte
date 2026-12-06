<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { rigStep, shapeStep } from '../jobs/chain';
  import { imageOf } from '../jobs/inspect';
  import { chainSummary } from '../labels';
  import { readChainSettings, saveChainSettings } from '../state/chain-settings';
  import {
    BATCH_SIZES,
    IMAGE_TASK,
    PICTURE_ACCEPT,
    SHAPE_TASK,
    imageBatch,
    parseSeed,
    type BatchSize
  } from '../jobs/params';
  import { imageDraft } from '../state/draft.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import { pictureParams } from '../jobs/framing';
  import { modelFields, modelOptionsParams, validModelOptions } from '../jobs/model-settings';
  import FramingFields from './FramingFields.svelte';
  import ModelOptionsFields from './ModelOptionsFields.svelte';
  import { onMount, tick } from 'svelte';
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

  export async function open() {
    if (dialogOpen || dialog.open) return;
    returnTo = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialogOpen = true;
    source = 'text';
    jobs.clearFailure();
    await tick();
    if (!dialog.open) dialog.showModal();
    prompt?.focus();
  }

  function restoreFocus() {
    dialogOpen = false;
    if (returnTo?.getClientRects().length) returnTo.focus();
    else document.getElementById('btn-generate')?.focus();
  }

  function backdrop(event: MouseEvent) {
    if (event.target === dialog) dialog.close();
  }

  let count = $state<BatchSize>(1);
  let sending = $state(false);
  // The picture being sent, to name it while it travels, and whether a file is over the panel.
  let importing = $state<string | null>(null);
  let dragging = $state(false);

  let settings = $state(readChainSettings());
  const afterShape = $derived(
    settings.rig ? rigStep(settings.rigTries, settings.clips, settings.clipTries) : []
  );
  const fields = $derived(modelFields(system.schema(SHAPE_TASK)));
  const validOptions = $derived(!settings.model || validModelOptions(settings.options, fields));
  const afterImage = $derived(
    settings.model
      ? shapeStep(
          settings.resolution,
          settings.preset,
          afterShape,
          modelOptionsParams(settings.options, fields)
        )
      : []
  );
  const summary = $derived(chainSummary(afterImage));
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
        : imageDraft.prompt.trim() === ''
          ? t('promptRequired')
          : null
  );

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (busy || blocker || blockedByBudget || !validOptions || seed === 'invalid') return;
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
    importing = file.name;
    const [shape] = afterImage;
    try {
      const job = await jobs.importImage(file, t('errorImport'));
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
  aria-label={t('generateTitle')}
  onclick={backdrop}
  onclose={restoreFocus}
>
  <div class="gen-head">
    <div>
      <h2>{t('generate')}</h2>
      <small>{t('generateSubtitle')}</small>
    </div>
    <button class="icon-btn" type="button" aria-label={t('close')} onclick={() => dialog.close()}>
      <Icon name="close" />
    </button>
  </div>

  <div class="gen-body">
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

        <TaskModelSelect task={IMAGE_TASK} disabled={busy} />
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
            <select id="count" bind:value={count} aria-describedby="count-help">
              {#each BATCH_SIZES as option (option)}<option value={option}>{option}</option>{/each}
            </select>
            <p id="count-help" class="hint">{t('countHint')}</p>
          </div>
        </div>
      </form>
    {:else}
      <fieldset
        class="block k-image import"
        ondragover={dragOver}
        ondragleave={() => (dragging = false)}
        ondrop={drop}
      >
        <legend class="label">{t('importLegend')}</legend>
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
    <fieldset class="block k-3d" disabled={busy} aria-labelledby="chain-title">
      <div class="block-head">
        <span class="kind-ico"><Icon name="model" /></span>
        <h2 id="chain-title">{t('chainTitle')}</h2>
      </div>
      <label class="chain-toggle">
        <input type="checkbox" bind:checked={settings.model} />
        {t('taskShapeGenerate')}
      </label>
      {#if settings.model}
        <ModelSettings
          bind:resolution={settings.resolution}
          bind:preset={settings.preset}
          forRig={settings.rig}
          prefix="chain-"
        />
        <ModelOptionsFields
          task={SHAPE_TASK}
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
        />
      {/if}
    </fieldset>
    {#if jobs.failure && dialogOpen}
      <p class="error-text" role="alert">{jobs.failure}</p>
    {/if}
  </div>

  {#if source === 'text' || summary}
    <div class="panel-foot">
      {#if summary}<p class="hint chain-summary" aria-live="polite">{summary}</p>{/if}
      {#if source === 'text'}
        <div class="foot-row">
          <p id="create-blocker" class="hint">{blocker ?? ''}</p>
          <button
            form="generate-form"
            class="btn primary"
            type="submit"
            disabled={blockedByBudget || !!blocker || !validOptions || seed === 'invalid' || busy}
            aria-describedby="create-blocker"
          >
            {t(blockedByBudget ? 'modelDoesNotFit' : 'generateImage')}<Icon name="arrow" />
          </button>
        </div>
      {/if}
    </div>
  {/if}
</dialog>
