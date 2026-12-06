<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import {
    ASSEMBLY_LIMIT,
    placedParts,
    placementParams,
    type AssemblyPart,
    type ReadyPiece
  } from '../assembly/pieces';
  import { artByRole } from '../jobs/inspect';
  import { ASSEMBLY_MERGE_TASK, ASSEMBLY_PLACE_TASK } from '../jobs/params';
  import { hasEnded } from '../jobs/reducer';
  import { stateLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import AssemblyEditor from './AssemblyEditor.svelte';

  let { master, image, ready }: { master: Job; image: string; ready: ReadyPiece[] } = $props();
  let pending = $state<string>();
  let inputs = $state<ReadyPiece[]>([]);
  let placed = $state<AssemblyPart[]>();
  let open = $state(false);
  let working = $state(false);
  let failure = $state<string>();
  let placeButton = $state<HTMLButtonElement>();
  let resumeButton = $state<HTMLButtonElement>();
  let opener = $state<HTMLElement>();
  const response = $derived(jobs.list.find((job) => job.id === pending));
  const offered = $derived(
    system.offers(ASSEMBLY_PLACE_TASK) && system.offers(ASSEMBLY_MERGE_TASK)
  );

  $effect(() => {
    const job = response;
    if (job && hasEnded(job.state)) void receive(job);
  });

  async function receive(job: Job) {
    pending = undefined;
    try {
      if (job.state !== 'succeeded') {
        failure = job.error?.message ?? stateLabel(job.state);
        return;
      }
      const result = artByRole(job, 'placement');
      if (!result) throw new Error(t('assemblyLoadFailed'));
      const response = await fetch(fileUrl(result.path));
      if (!response.ok) throw new Error(t('assemblyLoadFailed'));
      const parts = placedParts(await response.json(), inputs);
      if (parts.length < 2) throw new Error(t('assemblyLoadFailed'));
      placed = parts;
      if (jobs.selected?.creation === master.creation) open = true;
    } catch {
      failure = t('assemblyLoadFailed');
    } finally {
      working = false;
    }
  }

  async function place() {
    if (!offered || working || ready.length < 2 || ready.length > ASSEMBLY_LIMIT) return;
    opener = placeButton;
    working = true;
    failure = undefined;
    inputs = ready;
    const [created] = await jobs.createMany(
      ASSEMBLY_PLACE_TASK,
      [placementParams(image, master, jobs.list, inputs)],
      t('errorCreate'),
      false
    );
    if (created) pending = created.id;
    else working = false;
  }
</script>

{#if ready.length >= 2 && offered}
  <div class="assembly-launch">
    <button
      type="button"
      class="btn primary"
      aria-haspopup="dialog"
      aria-disabled={working || ready.length > ASSEMBLY_LIMIT}
      bind:this={placeButton}
      onclick={place}
    >
      {t('assemble')}
    </button>
    {#if placed}<button
        type="button"
        class="btn ghost"
        aria-haspopup="dialog"
        bind:this={resumeButton}
        onclick={() => {
          opener = resumeButton;
          open = true;
        }}
      >
        {t('assemblyResume')}
      </button>{/if}
    {#if working}<p class="hint" role="status">
        {t('taskAssemblyPlace')}{response ? ' · ' + stateLabel(response.state) : ''}
      </p>{/if}
  </div>
{/if}
{#if ready.length > ASSEMBLY_LIMIT}
  <p class="hint">{t('assemblyLimit', { count: ASSEMBLY_LIMIT })}</p>
{/if}
{#if failure}<p class="error-text" role="alert">{failure}</p>{/if}
{#if open && placed}<AssemblyEditor
    masterId={master.id}
    master={image}
    parts={placed}
    returnFocus={opener}
    close={() => (open = false)}
  />{/if}

<style>
  .assembly-launch {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2);
  }
  [aria-disabled='true'] {
    opacity: 0.45;
    cursor: not-allowed;
  }
  [role='status'] {
    flex-basis: 100%;
  }
</style>
