<script lang="ts">
  import { tick } from 'svelte';
  import type { Job } from '../api/types';
  import { ASSEMBLY_LIMIT, hasPieceModel, piecesOf, readyPieces } from '../assembly/pieces';
  import { derivedCreations } from '../jobs/derived-pictures';
  import { IMAGE_PIECE_TASK, SHAPE_TASK } from '../jobs/params';
  import { PIECE_LABELS, jobSummary } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import AssemblyLaunch from './AssemblyLaunch.svelte';
  import PieceTile from './PieceTile.svelte';
  import PiecesDialog from './PiecesDialog.svelte';

  let { master, image }: { master: Job; image: string } = $props();
  const creations = $derived(derivedCreations(jobs.list, master.id));
  const pieces = $derived(piecesOf(creations));
  // A chained 3D job can arrive later. Keep the cards in picture order as their badges update.
  const tiles = $derived(
    [...pieces].sort(
      (a, b) =>
        b.picture.created_at - a.picture.created_at || b.picture.id.localeCompare(a.picture.id)
    )
  );
  const finished = $derived(pieces.filter(hasPieceModel));
  const distinct = $derived(readyPieces(finished));
  const defaults = $derived((distinct.length >= 2 ? distinct : finished).slice(0, ASSEMBLY_LIMIT));
  let chosen = $state<string[]>();
  const ready = $derived(
    chosen ? finished.filter((piece) => chosen?.includes(piece.picture.id)) : defaults
  );

  function choose(id: string, checked: boolean) {
    const ids = ready.map((piece) => piece.picture.id);
    chosen = checked ? [...ids, id] : ids.filter((value) => value !== id);
  }
  const blocked = $derived(system.overBudget(IMAGE_PIECE_TASK));
  let open = $state(false);
  let card = $state<HTMLElement>();
  let splitButton = $state<HTMLButtonElement>();

  async function restoreTileFocus(id: string) {
    await tick();
    if (pieces.some((piece) => piece.picture.id === id)) return;
    (card?.querySelector<HTMLButtonElement>('.piece-open') ?? splitButton)?.focus();
  }
  // A 3D model of the whole character, made or on its way.
  const needsBlock = $derived(
    !jobs.list.some(
      (job) =>
        job.creation === master.creation &&
        job.task === SHAPE_TASK &&
        ['queued', 'running', 'succeeded'].includes(job.state)
    )
  );
</script>

{#if system.offers(IMAGE_PIECE_TASK) || pieces.length}
  <section class="rig-card" aria-label={t('pieces')} bind:this={card}>
    <h3>{t('pieces')}</h3>
    {#if pieces.length}
      <div class="piece-tiles">
        {#each tiles as piece (piece.picture.id)}
          <PieceTile {piece} onDeleteClose={() => void restoreTileFocus(piece.picture.id)} />
        {/each}
      </div>
      <p class="hint">
        {t('assemblyReadyCount', {
          ready: finished.length,
          total: pieces.length
        })}
      </p>
      {#if finished.length > 2}
        <details>
          <summary class="hint">{t('assemblyChooseParts')}</summary>
          {#each finished as piece (piece.picture.id)}
            <label class="choice">
              <input
                type="checkbox"
                checked={ready.some((item) => item.picture.id === piece.picture.id)}
                onchange={(event) => choose(piece.picture.id, event.currentTarget.checked)}
              />
              {piece.designation || t(PIECE_LABELS[piece.role])}
            </label>
          {/each}
        </details>
      {/if}
      <AssemblyLaunch {master} {image} {ready} />
    {:else}
      <p class="hint">{t('splitHint')}</p>
    {/if}
    {#if system.offers(IMAGE_PIECE_TASK)}
      <button
        type="button"
        class="btn ghost"
        aria-haspopup="dialog"
        bind:this={splitButton}
        disabled={blocked}
        onclick={() => {
          jobs.clearFailure();
          open = true;
        }}
      >
        {t(blocked ? 'modelDoesNotFit' : 'splitPieces')}
      </button>
    {/if}
  </section>
{/if}

{#if open}<PiecesDialog
    {image}
    {needsBlock}
    title={jobSummary(master, jobs.list)}
    close={() => (open = false)}
  />{/if}

<style>
  .choice {
    display: block;
    margin-top: var(--space-1);
  }

  .piece-tiles {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(min(100%, max(5rem, 30%)), 1fr));
    gap: var(--space-2);
  }
</style>
