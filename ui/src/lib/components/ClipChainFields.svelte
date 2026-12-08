<script lang="ts">
  import ChoiceStepper from './ChoiceStepper.svelte';
  import CustomClipFields from './CustomClipFields.svelte';
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { EMPTY_CUSTOM_CLIP, USUAL_CLIPS, type CustomClip } from '../jobs/chain';
  import { ANIMATION_TASK, ANIMATION_TRIES } from '../jobs/params';
  import { language, t } from '../state/language.svelte';

  // `enabled` asks for the usual clips, `custom` for the movements written in `customClips`: both
  // follow the rig, with the same model and the same number of tries.
  let {
    enabled = $bindable(false),
    tries = $bindable(1),
    custom = $bindable(false),
    customClips = $bindable([]),
    immediate = false
  }: {
    enabled: boolean;
    tries: number;
    custom: boolean;
    customClips: CustomClip[];
    immediate?: boolean;
  } = $props();
  const id = $props.id();

  const labels = $derived(
    new Intl.ListFormat(language.current, { type: 'unit' }).format(
      USUAL_CLIPS.map(({ key }) => t(`clip_${key}`))
    )
  );

  // Turned on with an empty list, the switch opens on one field to write in.
  $effect(() => {
    if (custom && customClips.length === 0) customClips = [{ ...EMPTY_CUSTOM_CLIP }];
  });
</script>

<div class="field chain-fields">
  <label class="chain-toggle">
    <input type="checkbox" role="switch" bind:checked={enabled} />
    {t(immediate ? 'chainClipsAfterRig' : 'usualClips')}
  </label>
  {#if enabled}
    <p class="hint">{labels}</p>
  {/if}
  <label class="chain-toggle">
    <input type="checkbox" role="switch" bind:checked={custom} />
    {t('customClips')}
  </label>
  {#if custom}
    <p class="hint">{t('customClipsHint')}</p>
    <CustomClipFields bind:clips={customClips} />
  {/if}
  {#if enabled || custom}
    <TaskModelSelect task={ANIMATION_TASK} />
    <div class="field">
      <label class="label" for={`${id}-clip-tries`}>{t('clipTriesLabel')}</label>
      <ChoiceStepper id={`${id}-clip-tries`} options={ANIMATION_TRIES} bind:value={tries} />
    </div>
    <p class="hint">{t('chainAnimationLicence')}</p>
  {/if}
</div>
