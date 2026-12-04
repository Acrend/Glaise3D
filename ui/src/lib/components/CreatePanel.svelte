<script lang="ts">
  import { IMAGE_SIZES, IMAGE_TASK, imageParams, parseSeed, type ImageSize } from '../jobs/params';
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

  let prompt = $state('');
  let size = $state<ImageSize>('square');
  let seedText = $state('');
  let sending = $state(false);

  const seed = $derived(parseSeed(seedText));
  // The reason why the button is disabled, shown under it instead of leaving the user guessing.
  const blocker = $derived(
    !system.offers(IMAGE_TASK)
      ? t('noWorkerForTask')
      : prompt.trim() === ''
        ? t('promptRequired')
        : null
  );

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (blocker || seed === 'invalid' || sending) return;
    sending = true;
    await jobs.create(IMAGE_TASK, imageParams(prompt, size, seed.seed), t('errorCreate'));
    sending = false;
  }
</script>

<form class="panel" onsubmit={submit} aria-labelledby="create-title">
  <h2 id="create-title">{t('createTitle')}</h2>

  <div>
    <label for="prompt">{t('promptLabel')}</label>
    <textarea id="prompt" bind:value={prompt} placeholder={t('promptPlaceholder')} rows="4"
    ></textarea>
  </div>

  <fieldset class="sizes">
    <legend>{t('sizeLegend')}</legend>
    {#each SIZES as option (option)}
      <label class="choice">
        <input type="radio" name="size" value={option} bind:group={size} />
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
      bind:value={seedText}
      aria-invalid={seed === 'invalid'}
      aria-describedby="seed-help"
    />
    <p id="seed-help" class={seed === 'invalid' ? 'error-text' : 'hint'}>
      {seed === 'invalid' ? t('seedInvalid') : t('seedHint')}
    </p>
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

<style>
  .sizes {
    border: 0;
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
