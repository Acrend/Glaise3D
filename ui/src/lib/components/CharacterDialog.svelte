<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { onMount } from 'svelte';
  import { fileUrl } from '../api/client';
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
  import Icon from './Icon.svelte';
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

<StudioDialog title={t('characterAction')} subtitle={t('characterHint')} {close} wide flush>
  <div class="character-layout">
    <div class="source-preview">
      <img src={fileUrl(image)} alt={t('characterSource')} />
    </div>
    <form class="character-form k-image" {id} onsubmit={submit}>
      <TaskModelSelect task={IMAGE_CHARACTER_TASK} disabled={sending} />
      <div class="field">
        <label class="label" for={`${id}-subject`}>{t('characterSubject')}</label>
        <input id={`${id}-subject`} type="text" bind:value={subject} />
        <p class="hint">{t('characterSubjectHint')}</p>
        <div class="chips">
          {#each ideas as idea (idea)}
            <button
              type="button"
              class="suggestion-chip"
              class:on={subject === t(idea)}
              onclick={() => (subject = t(idea))}
            >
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
        {#if selected.length}
          <TaskModelSelect
            task={IMAGE_VIEW_TASK}
            secondaryTo={IMAGE_CHARACTER_TASK}
            disabled={sending}
          />
        {/if}
        <div class="view-choices">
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
      <div class="held-choice">
        <label class="chain-toggle">
          <input
            type="checkbox"
            role="switch"
            bind:checked={keepHeld}
            aria-describedby={`${id}-held-hint`}
          />
          {t('keepHeld')}
        </label>
        <p class="hint" id={`${id}-held-hint`}>{t('keepHeldHint')}</p>
      </div>
      {#if jobs.failure}<p class="error-text" role="alert">{jobs.failure}</p>{/if}
    </form>
  </div>
  {#snippet footer()}
    <div class="foot-row">
      <p class="hint">{!available ? t('noWorkerForTask') : ''}</p>
      <button
        form={id}
        type="submit"
        class="btn primary"
        disabled={sending || overBudget || !available}
      >
        {t(overBudget ? 'modelDoesNotFit' : 'buildCharacter')}<Icon name="arrow" />
      </button>
    </div>
  {/snippet}
</StudioDialog>

<style>
  .character-layout {
    display: grid;
    grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
  }
  .source-preview {
    display: grid;
    place-items: center;
    align-content: start;
    padding: var(--space-4);
    border-inline-end: 1px solid var(--line);
    background: var(--surface-2);
  }
  .source-preview img {
    width: 100%;
    aspect-ratio: 1;
    max-height: 52dvh;
    object-fit: contain;
    border: 1px solid var(--line);
    border-radius: var(--r-card);
    background: var(--surface);
  }
  .character-form {
    display: grid;
    gap: var(--space-4);
    padding: var(--space-4);
  }
  .character-form legend {
    margin-bottom: var(--space-1);
  }
  .chips,
  .view-choices {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }
  .view-choices label {
    display: flex;
    align-items: center;
    gap: var(--space-1);
    min-height: 34px;
    padding: var(--space-1) var(--space-2);
    border: 1px solid var(--line);
    border-radius: var(--r-pill);
    color: var(--muted);
    cursor: pointer;
  }
  .view-choices label:has(:checked) {
    border-color: color-mix(in srgb, var(--k) 50%, var(--line));
    background: color-mix(in srgb, var(--k) 12%, var(--surface));
    color: var(--text);
  }
  .view-choices label:has(:disabled) {
    cursor: default;
  }
  .view-choices label:has(:focus-visible) {
    outline: 2px solid var(--k);
    outline-offset: 2px;
  }
  .view-choices input {
    margin: 0;
  }
  .held-choice {
    display: grid;
    gap: var(--space-1);
    padding: var(--space-3);
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface-2);
  }
  @media (max-width: 700px) {
    .character-layout {
      grid-template-columns: minmax(0, 1fr);
    }
    .source-preview {
      padding: var(--space-2) var(--space-3);
      border-inline-end: 0;
      border-bottom: 1px solid var(--line);
    }
    .source-preview img {
      width: min(100%, 7.5rem);
    }
    .character-form {
      padding: var(--space-3);
    }
  }
  @media (max-width: 380px) {
    .foot-row .btn {
      white-space: normal;
    }
  }
</style>
