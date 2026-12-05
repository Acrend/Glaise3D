<script lang="ts">
  import {
    BATCH_SIZES,
    IMAGE_SIZES,
    IMAGE_TASK,
    PICTURE_ACCEPT,
    imageBatch,
    parseSeed,
    type BatchSize,
    type ImageSize
  } from '../jobs/params';
  import { imageDraft } from '../state/draft.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import type { MessageKey } from '../i18n';
  import { tick } from 'svelte';
  import Icon from './Icon.svelte';

  const SIZE_LABELS = {
    square: 'sizeSquare',
    portrait: 'sizePortrait',
    landscape: 'sizeLandscape'
  } as const satisfies Record<ImageSize, MessageKey>;
  const SIZES = Object.keys(IMAGE_SIZES) as ImageSize[];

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

  const seed = $derived(parseSeed(imageDraft.seedText));
  // The reason why the button is disabled, shown under it instead of leaving the user guessing.
  const blocker = $derived(
    !system.offers(IMAGE_TASK)
      ? t('noWorkerForTask')
      : imageDraft.prompt.trim() === ''
        ? t('promptRequired')
        : null
  );

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (blocker || seed === 'invalid' || sending) return;
    sending = true;
    const batch = imageBatch(imageDraft.prompt, imageDraft.size, seed.seed, count);
    const created = await jobs.createMany(IMAGE_TASK, batch, t('errorCreate'));
    if (created.length === batch.length) finish();
    else if (created.length) onCreated();
    sending = false;
  }

  async function importPicture(file: File) {
    if (importing !== null) return;
    importing = file.name;
    if (await jobs.importImage(file, t('errorImport'))) finish();
    importing = null;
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
        onclick={() => (source = 'text')}
      >
        {t('fromText')}
      </button>
      <button
        type="button"
        class:on={source === 'image'}
        aria-pressed={source === 'image'}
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

        <fieldset class="field sizes">
          <legend class="label">{t('sizeLegend')}</legend>
          <div class="seg">
            {#each SIZES as option (option)}
              <label class:on={imageDraft.size === option}>
                <input type="radio" name="size" value={option} bind:group={imageDraft.size} />
                {t(SIZE_LABELS[option])}
              </label>
            {/each}
          </div>
        </fieldset>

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
          disabled={importing !== null}
          aria-describedby="picture-help"
          onchange={pick}
        />
        <label class="drop" class:over={dragging} for="picture">
          <Icon name="image" />
          <strong>{t('importChoose')}</strong>
          <small id="picture-help">{dragging ? t('importDropHint') : t('importHint')}</small>
        </label>
        <p class="hint" role="status">
          {importing === null ? '' : t('importSending', { name: importing })}
        </p>
      </fieldset>
    {/if}
    {#if jobs.failure && dialogOpen}
      <p class="error-text" role="alert">{jobs.failure}</p>
    {/if}
  </div>

  {#if source === 'text'}
    <div class="panel-foot">
      <div class="foot-row">
        <p id="create-blocker" class="hint">{blocker ?? ''}</p>
        <button
          form="generate-form"
          class="btn primary"
          type="submit"
          disabled={!!blocker || seed === 'invalid' || sending}
          aria-describedby="create-blocker"
        >
          {t('generateImage')}<Icon name="arrow" />
        </button>
      </div>
    </div>
  {/if}
</dialog>
