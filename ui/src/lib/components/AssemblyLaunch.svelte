<script lang="ts">
  import type { Job } from '../api/types';
  import { ASSEMBLY_LIMIT, placementParams, type ReadyPiece } from '../assembly/pieces';
  import { ASSEMBLY_MERGE_TASK, ASSEMBLY_PLACE_TASK } from '../jobs/params';
  import { hasEnded } from '../jobs/reducer';
  import { stateLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { placements } from '../state/placements.svelte';
  import { system } from '../state/system.svelte';
  import AssemblyEditor from './AssemblyEditor.svelte';

  let { master, image, ready }: { master: Job; image: string; ready: ReadyPiece[] } = $props();
  // The placement lives in a store: this card may be gone while the worker runs.
  const placement = $derived(placements.of(master.id));
  const placed = $derived(placement?.placed);
  const failure = $derived(placement?.failure);
  const working = $derived(placements.busy(master.id));
  let open = $state(false);
  let placeButton = $state<HTMLButtonElement>();
  let resumeButton = $state<HTMLButtonElement>();
  let opener = $state<HTMLElement>();
  const response = $derived(jobs.list.find((job) => job.id === placement?.pending));
  const offered = $derived(
    system.offers(ASSEMBLY_PLACE_TASK) && system.offers(ASSEMBLY_MERGE_TASK)
  );

  $effect(() => {
    const job = response;
    if (job && hasEnded(job.state)) void placements.finish(master.id, job);
  });

  // On a phone, the Edit panel that holds this card may be hidden behind another panel: a modal
  // editor opened there would be invisible and would block the whole page. The card is on screen
  // when its button takes room; the observer sees it change when the user switches panels.
  let shown = $state(false);
  $effect(() => {
    const button = placeButton;
    if (!button) return;
    const observer = new ResizeObserver(() => (shown = button.getClientRects().length > 0));
    observer.observe(button);
    return () => observer.disconnect();
  });

  // New parts open the editor, here or in the card shown when the user comes back to this
  // character, but not while the user looks at something else.
  $effect(() => {
    if (!placement?.unseen || !shown || jobs.selected?.creation !== master.creation) return;
    placements.seen(master.id);
    opener = placeButton;
    open = true;
  });

  async function place() {
    if (!offered || ready.length < 2 || ready.length > ASSEMBLY_LIMIT) return;
    // The card may be gone when the request answers, and its props then follow whatever the user
    // opened since: the character is read now, once.
    const masterId = master.id;
    const inputs = ready;
    if (!placements.send(masterId, inputs)) return;
    opener = placeButton;
    const [created] = await jobs.createMany(
      ASSEMBLY_PLACE_TASK,
      [placementParams(image, master, jobs.list, inputs)],
      t('errorCreate'),
      false
    );
    placements.sent(masterId, created?.id);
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
