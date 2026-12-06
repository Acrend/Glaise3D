<script lang="ts">
  import { tick } from 'svelte';
  import type { Job } from '../api/types';
  import { hasEnded } from '../jobs/reducer';
  import { descendantCount, lineOf } from '../library/creations';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';
  import StudioDialog from './StudioDialog.svelte';

  let {
    job,
    confirmImmediately = false,
    compact = false,
    onClose
  }: {
    job: Job;
    confirmImmediately?: boolean;
    compact?: boolean;
    onClose?: () => void;
  } = $props();

  // svelte-ignore state_referenced_locally
  let asking = $state(confirmImmediately);
  const questionId = $props.id();
  let deleting = $state(false);
  let trigger = $state<HTMLButtonElement>();

  /** How many other results go with this one. */
  const also = $derived(descendantCount(jobs.list, job.id));
  // The server refuses while this job, or one made from it, is at work. Checking the whole
  // creation is a little stricter than the server and much simpler to explain.
  const atWork = $derived(
    lineOf(jobs.list, job.creation).some((entry) => !hasEnded(entry.job.state))
  );

  async function remove() {
    deleting = true;
    await jobs.remove(job.id, t('errorDelete'), t('errorDeleteAtWork'));
    deleting = false;
    close();
  }

  async function close() {
    asking = false;
    onClose?.();
    await tick();
    trigger?.focus();
  }

  /** The question appears where the button was: move the keyboard there, on the safe answer. */
  function focus(element: HTMLElement) {
    element.focus();
  }
</script>

{#if compact || confirmImmediately}
  {#if compact}
    <button
      type="button"
      class="icon-btn small compact-delete"
      aria-label={t('deleteAction')}
      aria-haspopup="dialog"
      title={t(atWork ? 'deleteAtWork' : 'deleteAction')}
      disabled={atWork}
      bind:this={trigger}
      onclick={() => (asking = true)}
    >
      <Icon name="delete" />
    </button>
  {/if}
  {#if asking}
    <StudioDialog title={t('deleteQuestion')} {close} returnFocus={trigger}>
      {#if also > 0}<p>{t('deleteAlso', { count: also })}</p>{/if}
      {#snippet footer()}
        <div class="row">
          <!-- svelte-ignore a11y_autofocus (focus the safe answer when the modal opens) -->
          <button type="button" class="btn ghost" autofocus onclick={close}>
            {t('deleteKeep')}
          </button>
          <button type="button" class="btn ghost danger" disabled={deleting} onclick={remove}>
            {t('deleteConfirm')}
          </button>
        </div>
      {/snippet}
    </StudioDialog>
  {/if}
{:else if !asking}
  <div class="row">
    <button
      type="button"
      class="btn ghost"
      disabled={atWork}
      bind:this={trigger}
      onclick={() => (asking = true)}
    >
      {t('deleteAction')}
    </button>
    {#if atWork}
      <p class="hint">{t('deleteAtWork')}</p>
    {/if}
  </div>
{:else}
  <div class="question" role="group" aria-labelledby={questionId}>
    <p id={questionId}>
      <strong>{t('deleteQuestion')}</strong>
      {#if also > 0}
        {t('deleteAlso', { count: also })}
      {/if}
    </p>
    <div class="row">
      <button type="button" class="btn ghost" use:focus onclick={close}>
        {t('deleteKeep')}
      </button>
      <button type="button" class="btn ghost danger" disabled={deleting} onclick={remove}>
        {t('deleteConfirm')}
      </button>
    </div>
  </div>
{/if}

<style>
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-3);
  }

  .question {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
    padding: var(--space-3);
    border: 1px solid var(--danger);
    border-radius: var(--r-control);
  }

  .danger {
    border-color: var(--danger);
    color: var(--danger);
  }
  .compact-delete {
    width: 100%;
    height: 32px;
  }
  .compact-delete:hover {
    color: var(--danger);
  }
</style>
