<script lang="ts">
  // A list of movements written by the user, one clip each: a field per movement, its loop switch
  // and a button to remove it, then a button to add another, up to MAX_CUSTOM_CLIPS.
  import { EMPTY_CUSTOM_CLIP, MAX_CUSTOM_CLIPS, type CustomClip } from '../jobs/chain';
  import { MAX_MOVEMENT_LENGTH } from '../jobs/params';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let { clips = $bindable([]), disabled = false }: { clips: CustomClip[]; disabled?: boolean } =
    $props();
  const id = $props.id();

  function add() {
    if (clips.length < MAX_CUSTOM_CLIPS) clips = [...clips, { ...EMPTY_CUSTOM_CLIP }];
  }

  function remove(index: number) {
    clips = clips.filter((_, at) => at !== index);
  }
</script>

<ol class="custom-clips" aria-label={t('customClips')}>
  {#each clips as clip, index (index)}
    <li class="custom-clip">
      <label class="visually-hidden" for={`${id}-clip-${index}`}>
        {t('customClipLabel', { number: index + 1 })}
      </label>
      <input
        id={`${id}-clip-${index}`}
        type="text"
        bind:value={clip.prompt}
        placeholder={t('animatePromptPlaceholder')}
        maxlength={MAX_MOVEMENT_LENGTH}
        {disabled}
      />
      <label class="loop" title={t('animateLoop')}>
        <input type="checkbox" bind:checked={clip.loop} {disabled} />
        {t('customClipLoop')}
      </label>
      <button
        class="icon-btn small"
        type="button"
        aria-label={t('customClipRemove', { number: index + 1 })}
        {disabled}
        onclick={() => remove(index)}
      >
        <Icon name="close" />
      </button>
    </li>
  {/each}
</ol>
<button
  class="btn ghost add-clip"
  type="button"
  disabled={disabled || clips.length >= MAX_CUSTOM_CLIPS}
  onclick={add}
>
  <Icon name="plus" />{t('customClipAdd')}
</button>

<style>
  .custom-clips {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }

  .custom-clip {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }

  .custom-clip input[type='text'] {
    flex: 1;
    min-width: 0;
  }

  .loop {
    display: flex;
    align-items: center;
    gap: 4px;
    margin: 0;
    font-size: 0.8125rem;
    white-space: nowrap;
  }

  .add-clip {
    justify-self: start;
    gap: var(--space-2);
  }
</style>
