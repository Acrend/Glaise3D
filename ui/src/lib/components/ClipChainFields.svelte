<script lang="ts">
  import ChoiceStepper from './ChoiceStepper.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { USUAL_CLIPS } from '../jobs/chain';
  import { ANIMATION_TASK, ANIMATION_TRIES } from '../jobs/params';
  import { language, t } from '../state/language.svelte';

  let {
    enabled = $bindable(false),
    tries = $bindable(1),
    immediate = false
  }: { enabled: boolean; tries: number; immediate?: boolean } = $props();
  const id = $props.id();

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
    <div class="field">
      <label class="label" for={`${id}-clip-tries`}>{t('clipTriesLabel')}</label>
      <ChoiceStepper id={`${id}-clip-tries`} options={ANIMATION_TRIES} bind:value={tries} />
    </div>
    <p class="hint">{t('chainAnimationLicence')}</p>
  {/if}
</div>
