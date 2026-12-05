<script lang="ts">
  import { onMount } from 'svelte';
  import {
    CHARACTER_VIEWS,
    viewSteps,
    type CharacterView,
    type Pose
  } from '../jobs/derived-pictures';
  import { IMAGE_CHARACTER_TASK, IMAGE_VIEW_TASK } from '../jobs/params';
  import { VIEW_LABELS } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import StudioDialog from './StudioDialog.svelte';

  let { image, close }: { image: string; close: () => void } = $props();
  const id = $props.id();
  let subject = $state('');
  let precision = $state('');
  let pose = $state<Pose>('a');
  let keepHeld = $state(false);
  let selected = $state<CharacterView[]>([...CHARACTER_VIEWS]);
  let sending = $state(false);
  let poseLoaded = $state(false);
  const poseKey = 'glaise3d.characterPose';

  onMount(() => {
    try {
      const saved = localStorage.getItem(poseKey);
      if (saved === 'a' || saved === 't' || saved === 'original') pose = saved;
    } catch {
      // The form starts with the default pose when storage is disabled.
    }
    poseLoaded = true;
  });

  $effect(() => {
    if (!poseLoaded) return;
    try {
      localStorage.setItem(poseKey, pose);
    } catch {
      // The choice remains available while the dialog is open.
    }
  });
  const ideas = [
    'characterWoman',
    'characterMan',
    'characterForeground',
    'characterChild'
  ] as const;
  const steps = $derived(viewSteps(selected, pose));
  const overBudget = $derived(system.overBudget(IMAGE_CHARACTER_TASK, steps));
  const available = $derived(
    system.offers(IMAGE_CHARACTER_TASK) && (!selected.length || system.offers(IMAGE_VIEW_TASK))
  );

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    if (sending || overBudget || !available) return;
    sending = true;
    const created = await jobs.create(
      IMAGE_CHARACTER_TASK,
      {
        image,
        pose,
        keep_held: keepHeld,
        ...(subject.trim() && { subject: subject.trim() }),
        ...(precision.trim() && { precision: precision.trim() })
      },
      t('errorCreate'),
      steps
    );
    sending = false;
    if (created) close();
  }
</script>

<StudioDialog title={t('characterAction')} subtitle={t('characterHint')} {close}>
  <form class="block k-image" {id} onsubmit={submit}>
    <div class="field">
      <label class="label" for={`${id}-subject`}>{t('characterSubject')}</label>
      <input id={`${id}-subject`} type="text" bind:value={subject} />
      <p class="hint">{t('characterSubjectHint')}</p>
      <div class="chips">
        {#each ideas as idea (idea)}
          <button type="button" class="btn tiny ghost" onclick={() => (subject = t(idea))}>
            {t(idea)}
          </button>
        {/each}
      </div>
    </div>
    <label class="field">
      <span class="label">{t('characterPrecision')}</span>
      <input type="text" bind:value={precision} />
    </label>
    <fieldset class="field">
      <legend class="label">{t('characterViews')}</legend>
      <p class="hint">{t('characterViewsHint')}</p>
      <div class="chips">
        <label><input type="checkbox" checked disabled /> {t('viewFront')}</label>
        {#each CHARACTER_VIEWS as view (view)}
          <label>
            <input type="checkbox" value={view} bind:group={selected} />
            {t(VIEW_LABELS[view])}
          </label>
        {/each}
      </div>
    </fieldset>
    <label class="field">
      <span class="label">{t('poseLabel')}</span>
      <select bind:value={pose}>
        <option value="a">{t('poseA')}</option>
        <option value="t">{t('poseT')}</option>
        <option value="original">{t('poseOriginal')}</option>
      </select>
    </label>
    <label><input type="checkbox" bind:checked={keepHeld} /> {t('keepHeld')}</label>
    <p class="hint">{t('keepHeldHint')}</p>
  </form>
  {#if jobs.failure}<p class="error-text" role="alert">{jobs.failure}</p>{/if}
  {#snippet footer()}
    <div class="foot-row">
      <p class="hint">{!available ? t('noWorkerForTask') : ''}</p>
      <button
        form={id}
        type="submit"
        class="btn primary"
        disabled={sending || overBudget || !available}
      >
        {t(overBudget ? 'modelDoesNotFit' : 'buildCharacter')}
      </button>
    </div>
  {/snippet}
</StudioDialog>

<style>
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2) var(--space-3);
  }
</style>
