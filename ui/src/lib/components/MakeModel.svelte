<script lang="ts">
  import {
    DEFAULT_MODEL_OPTIONS,
    modelFields,
    modelOptionsParams,
    validModelOptions
  } from '../jobs/model-settings';
  import ModelOptionsFields from './ModelOptionsFields.svelte';
  import type { Job } from '../api/types';
  import { imageOf } from '../jobs/inspect';
  import { afterModel, clipSteps, headSteps, rigStep, type CustomClip } from '../jobs/chain';
  import {
    HEAD_TASKS,
    SHAPE_TASK,
    shapeParams,
    type Preset,
    type Resolution
  } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { painterMissing, repaintable } from '../state/painter';
  import { system } from '../state/system.svelte';
  import ModelSettings from './ModelSettings.svelte';
  import RigChainFields from './RigChainFields.svelte';

  let {
    job,
    inModel = false,
    budgetBlocked = $bindable(false)
  }: { job: Job; inModel?: boolean; budgetBlocked?: boolean } = $props();
  let resolution = $state<Resolution>(1024);
  let preset = $state<Preset>('all_round');
  let options = $state({ ...DEFAULT_MODEL_OPTIONS });
  const fields = $derived(modelFields(system.schema(SHAPE_TASK)));
  const validOptions = $derived(validModelOptions(options, fields));
  let sending = $state(false);
  let rig = $state(false);
  let rigTries = $state(1);
  let clips = $state(false);
  let clipTries = $state(1);
  let custom = $state(false);
  let customClips = $state<CustomClip[]>([]);
  const image = $derived(imageOf(job));
  const offered = $derived(system.offers(SHAPE_TASK));

  const modelOptions = $derived(repaintable(options));
  const waiting = $derived(painterMissing(modelOptions));
  const afterRig = $derived(
    rig ? rigStep(rigTries, clipSteps(clipTries, clips, custom ? customClips : [])) : []
  );
  const onHead = $derived(
    modelOptions.headProject && HEAD_TASKS.every((name) => system.offers(name))
  );
  const steps = $derived(
    afterModel(modelOptions, onHead ? headSteps(afterRig, options.headStrength) : afterRig)
  );
  const overBudget = $derived(system.overBudget(SHAPE_TASK, steps));

  $effect(() => {
    budgetBlocked = overBudget;
  });

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (!image || !offered || overBudget || !validOptions || waiting || sending) return;
    sending = true;
    try {
      await jobs.create(
        SHAPE_TASK,
        {
          ...shapeParams(image.path, resolution, rig ? 'game' : preset),
          ...modelOptionsParams(modelOptions, fields, rig)
        },
        t('errorCreate'),
        steps
      );
    } finally {
      sending = false;
    }
  }
</script>

<form class="rig-card" id="make-3d" onsubmit={submit}>
  <h3>{t(inModel ? 'newVariant' : 'makeModel')}</h3>
  <ModelSettings bind:resolution bind:preset forRig={rig} />
  <ModelOptionsFields
    task={SHAPE_TASK}
    forRig={rig}
    head
    preset={rig ? 'game' : preset}
    {resolution}
    bind:options
    onPreset={(next) => (preset = next)}
    onResolution={(next) => (resolution = next)}
  />
  <RigChainFields bind:rig bind:rigTries bind:clips bind:clipTries bind:custom bind:customClips />
  <button
    class="btn primary"
    type="submit"
    disabled={!offered || overBudget || !validOptions || waiting || sending}
    aria-describedby="make-blocker"
  >
    {t(overBudget ? 'modelDoesNotFit' : 'makeModel')}
  </button>
  <p id="make-blocker" class="hint">
    {offered ? (waiting ? t('projection3dMissing') : '') : t('noWorkerForModel')}
  </p>
</form>
