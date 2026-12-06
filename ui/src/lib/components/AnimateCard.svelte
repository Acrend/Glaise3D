<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  // Offered under a rig and under a clip: describes a movement and asks for a clip for that rig.
  // After a clip it starts filled with that clip's settings, to try another movement.
  import { USUAL_CLIPS } from '../jobs/chain';
  import {
    ANIMATION_TASK,
    ANIMATION_TRIES,
    MAX_MOVEMENT_LENGTH,
    animationParams,
    type AnimationDraft
  } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  /** `rig` is the `path` of the rig artefact the clip is made for. */
  let { rig, draft }: { rig: string; draft: AnimationDraft } = $props();

  // svelte-ignore state_referenced_locally
  let prompt = $state(draft.prompt);
  // svelte-ignore state_referenced_locally
  let tries = $state(draft.tries);
  // svelte-ignore state_referenced_locally
  let loop = $state(draft.loop);
  let sending = $state(false);

  // The licence is read from the manifest, so that a model that changes licence is told as it is.
  const model = $derived(system.taskModel(ANIMATION_TASK));
  const overBudget = $derived(system.overBudget(ANIMATION_TASK));
  const nonCommercial = $derived(model?.licence.commercial_use === 'forbidden');

  async function animate(event: SubmitEvent) {
    event.preventDefault();
    if (prompt.trim() === '' || overBudget || sending) return;
    sending = true;
    // Never `download` from here: the consent card of a failed job is the only way to send it.
    await jobs.create(ANIMATION_TASK, animationParams(rig, prompt, tries, loop), t('errorCreate'));
    sending = false;
  }

  async function animateUsual() {
    if (overBudget || sending) return;
    sending = true;
    try {
      const each = USUAL_CLIPS.map((clip) => animationParams(rig, clip.prompt, tries, clip.loop));
      await jobs.createMany(ANIMATION_TASK, each, t('errorCreate'));
    } finally {
      sending = false;
    }
  }
</script>

{#if system.offers(ANIMATION_TASK)}
  <form class="rig-card" onsubmit={animate} aria-labelledby="animate-title">
    <h3 class="rig-head" id="animate-title">
      <span class="step" aria-hidden="true">2</span>{t('animateTitle')}
    </h3>
    <p class="hint">{t('animateExplain')}</p>
    <TaskModelSelect task={ANIMATION_TASK} disabled={sending} />
    <div class="field">
      <label class="label" for="animate-prompt">{t('animatePromptLabel')}</label>
      <textarea
        id="animate-prompt"
        bind:value={prompt}
        placeholder={t('animatePromptPlaceholder')}
        maxlength={MAX_MOVEMENT_LENGTH}
        rows="3"></textarea>
    </div>
    <div class="row">
      <div>
        <label class="label" for="animate-tries">{t('triesLabel')}</label>
        <select id="animate-tries" bind:value={tries}>
          {#each ANIMATION_TRIES as option (option)}
            <option value={option}>{option}</option>
          {/each}
        </select>
      </div>
      <label class="check">
        <input type="checkbox" bind:checked={loop} />
        {t('animateLoop')}
      </label>
      <button
        class="btn primary"
        type="submit"
        disabled={prompt.trim() === '' || overBudget || sending}
      >
        {t(overBudget ? 'modelDoesNotFit' : 'animateAsk')}
      </button>
    </div>
    <button
      class="btn ghost"
      type="button"
      disabled={overBudget || sending}
      onclick={animateUsual}
      aria-label={t(overBudget ? 'modelDoesNotFit' : 'usualClips')}
    >
      {t('usualClips')} <small>{t('usualClipCount', { count: USUAL_CLIPS.length })}</small>
    </button>
    <p class="hint">{t('triesHint')}</p>
    {#if nonCommercial && model}
      <p class="warning">
        {t('animateNonCommercial', { model: model.title, licence: model.licence.name })}
      </p>
    {/if}
  </form>
{/if}

<style>
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-3) var(--space-4);
  }

  select {
    width: auto;
    min-width: 5rem;
  }

  .check {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    margin: 0;
    padding: var(--space-2) 0;
  }

  .check input {
    width: auto;
    accent-color: var(--accent);
  }

  .warning {
    padding: var(--space-2) var(--space-3);
    border-left: 3px solid var(--warn);
    font-size: 0.875rem;
  }
</style>
