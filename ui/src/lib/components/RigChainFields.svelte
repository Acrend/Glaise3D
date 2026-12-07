<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { RIG_TASK, RIG_TRIES } from '../jobs/params';
  import { t } from '../state/language.svelte';
  import ClipChainFields from './ClipChainFields.svelte';

  let {
    rig = $bindable(false),
    rigTries = $bindable(1),
    clips = $bindable(false),
    clipTries = $bindable(1)
  }: { rig: boolean; rigTries: number; clips: boolean; clipTries: number } = $props();
</script>

<div class="field chain-fields">
  <label class="chain-toggle">
    <input type="checkbox" role="switch" bind:checked={rig} />
    {t('taskRigGenerate')}
  </label>
  {#if rig}
    <TaskModelSelect task={RIG_TASK} />
    <label class="field">
      <span class="label">{t('rigTriesLabel')}</span>
      <select bind:value={rigTries}>
        {#each RIG_TRIES as option (option)}
          <option value={option}>{option}</option>
        {/each}
      </select>
    </label>
    <ClipChainFields bind:enabled={clips} bind:tries={clipTries} />
  {/if}
</div>
