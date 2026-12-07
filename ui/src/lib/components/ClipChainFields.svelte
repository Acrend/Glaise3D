<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { USUAL_CLIPS } from '../jobs/chain';
  import { ANIMATION_TASK, ANIMATION_TRIES } from '../jobs/params';
  import { language, t } from '../state/language.svelte';

  let {
    enabled = $bindable(false),
    tries = $bindable(1),
    immediate = false
  }: { enabled: boolean; tries: number; immediate?: boolean } = $props();

  const labels = $derived(
    new Intl.ListFormat(language.current, { type: 'unit' }).format(
      USUAL_CLIPS.map(({ key }) => t(`clip_${key}`))
    )
  );
</script>

<div class="field chain-fields">
  <label class="chain-toggle">
    <input type="checkbox" role="switch" bind:checked={enabled} />
    {t(immediate ? 'chainClipsAfterRig' : 'usualClips')}
  </label>
  {#if enabled}
    <TaskModelSelect task={ANIMATION_TASK} />
    <p class="hint">{labels}</p>
    <label class="field">
      <span class="label">{t('clipTriesLabel')}</span>
      <select bind:value={tries}>
        {#each ANIMATION_TRIES as option (option)}
          <option value={option}>{option}</option>
        {/each}
      </select>
    </label>
    <p class="hint">{t('chainAnimationLicence')}</p>
  {/if}
</div>
