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

  const SIZE_LABELS = {
    square: 'sizeSquare',
    portrait: 'sizePortrait',
    landscape: 'sizeLandscape'
  } as const satisfies Record<ImageSize, MessageKey>;
  const SIZES = Object.keys(IMAGE_SIZES) as ImageSize[];

  // The prompt, the size and the seed live in `imageDraft`: a finished image can fill them.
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
    await jobs.createMany(IMAGE_TASK, batch, t('errorCreate'));
    sending = false;
  }

  async function importPicture(file: File) {
    if (importing !== null) return;
    importing = file.name;
    await jobs.importImage(file, t('errorImport'));
    importing = null;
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

<!-- Dropping a file is a shortcut for the picker below, which stays the way that works for everyone. -->
<section
  class="panel"
  class:dragging
  aria-labelledby="create-title"
  ondragover={dragOver}
  ondragleave={() => (dragging = false)}
  ondrop={drop}
>
  <h2 id="create-title">{t('createTitle')}</h2>

  <form class="form" onsubmit={submit}>
    <div>
      <label for="prompt">{t('promptLabel')}</label>
      <textarea
        id="prompt"
        bind:value={imageDraft.prompt}
        placeholder={t('promptPlaceholder')}
        rows="4"></textarea>
    </div>

    <fieldset class="sizes">
      <legend>{t('sizeLegend')}</legend>
      {#each SIZES as option (option)}
        <label class="choice">
          <input type="radio" name="size" value={option} bind:group={imageDraft.size} />
          {t(SIZE_LABELS[option])}
        </label>
      {/each}
    </fieldset>

    <div>
      <label for="seed">{t('seedLabel')}</label>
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

    <div>
      <label for="count">{t('countLabel')}</label>
      <select id="count" class="count" bind:value={count} aria-describedby="count-help">
        {#each BATCH_SIZES as option (option)}
          <option value={option}>{option}</option>
        {/each}
      </select>
      <p id="count-help" class="hint">{t('countHint')}</p>
    </div>

    <div>
      <button
        class="button primary generate"
        type="submit"
        disabled={!!blocker || seed === 'invalid' || sending}
        aria-describedby="create-blocker"
      >
        {t('generateImage')}
      </button>
      <p id="create-blocker" class="hint">{blocker ?? ''}</p>
    </div>
  </form>

  <fieldset class="import">
    <legend>{t('importLegend')}</legend>
    <input
      id="picture"
      class="visually-hidden"
      type="file"
      accept={PICTURE_ACCEPT}
      disabled={importing !== null}
      aria-describedby="picture-help"
      onchange={pick}
    />
    <label class="button" class:busy={importing !== null} for="picture">
      {t('importChoose')}
    </label>
    <p id="picture-help" class="hint">{dragging ? t('importDropHint') : t('importHint')}</p>
    <p class="hint" role="status">
      {importing === null ? '' : t('importSending', { name: importing })}
    </p>
  </fieldset>
</section>

<style>
  .form {
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
  }

  .dragging {
    border-color: var(--accent);
    border-style: dashed;
  }

  .import {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-2);
    padding: var(--space-3) 0 0;
    border: 0;
    border-top: 1px solid var(--border);
  }

  .import legend {
    padding: 0 var(--space-2) 0 0;
  }

  /* The real input is hidden, so its focus ring is drawn on the label that stands for it. */
  input:focus-visible + .button {
    outline: var(--focus-ring);
    outline-offset: 2px;
  }

  .button.busy {
    opacity: 0.55;
    cursor: not-allowed;
  }

  .sizes {
    border: 0;
  }

  .count {
    width: auto;
    min-width: 5rem;
  }

  .choice {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    font-weight: 400;
  }

  .generate {
    width: 100%;
  }

  #create-blocker {
    margin-top: var(--space-2);
  }
</style>
