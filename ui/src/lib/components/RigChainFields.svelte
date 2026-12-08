<script lang="ts">
  import ChoiceStepper from './ChoiceStepper.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';
  import type { CustomClip } from '../jobs/chain';
  import { RIG_TASK, RIG_TRIES } from '../jobs/params';
  import { t } from '../state/language.svelte';
  import ClipChainFields from './ClipChainFields.svelte';

  let {
    rig = $bindable(false),
    rigTries = $bindable(1),
    clips = $bindable(false),
    clipTries = $bindable(1),
    custom = $bindable(false),
    customClips = $bindable([])
  }: {
    rig: boolean;
    rigTries: number;
    clips: boolean;
    clipTries: number;
    custom: boolean;
    customClips: CustomClip[];
  } = $props();
  const id = $props.id();
</script>

<div class="field chain-fields">
  <label class="chain-toggle">
    <input type="checkbox" role="switch" bind:checked={rig} />
    {t('taskRigGenerate')}
  </label>
  {#if rig}
    <TaskModelSelect task={RIG_TASK} />
    <div class="field">
      <label class="label" for={`${id}-rig-tries`}>{t('rigTriesLabel')}</label>
      <ChoiceStepper id={`${id}-rig-tries`} options={RIG_TRIES} bind:value={rigTries} />
    </div>
    <ClipChainFields bind:enabled={clips} bind:tries={clipTries} bind:custom bind:customClips />
  {/if}
</div>
