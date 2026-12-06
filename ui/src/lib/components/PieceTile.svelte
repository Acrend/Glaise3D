<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Piece } from '../assembly/pieces';
  import { renewedSeed } from '../jobs/derived-pictures';
  import { imageOf } from '../jobs/inspect';
  import { IMAGE_PIECE_TASK, SHAPE_TASK } from '../jobs/params';
  import { hasEnded } from '../jobs/reducer';
  import { PIECE_LABELS, stateLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import DeleteJob from './DeleteJob.svelte';
  import Icon from './Icon.svelte';

  let { piece, onDeleteClose }: { piece: Piece; onDeleteClose: () => void } = $props();
  let sending = $state(false);
  const label = $derived(t(PIECE_LABELS[piece.role]));
  const picture = $derived(imageOf(piece.picture));
  const steps = $derived(piece.picture.then ?? []);
  const waitingForModel = $derived(
    steps.some((step) => step.task === SHAPE_TASK) && piece.picture.state === 'succeeded'
  );
  const active = $derived(piece.shape ?? piece.picture);
  const pieceState = $derived(waitingForModel && !piece.shape ? 'queued' : active.state);
  const failed = $derived(
    pieceState === 'failed' || pieceState === 'interrupted' || pieceState === 'cancelled'
  );
  const working = $derived(!hasEnded(pieceState));
  const status = $derived(
    piece.model
      ? t('pieceModelState', { state: stateLabel('succeeded') })
      : piece.shape || waitingForModel
        ? t('pieceModelState', { state: stateLabel(pieceState) })
        : t('piecePictureState', { state: stateLabel(pieceState) })
  );
  const overBudget = $derived(
    system.overBudget(IMAGE_PIECE_TASK, steps, {
      ...system.choiceParams(IMAGE_PIECE_TASK),
      ...piece.picture.params
    })
  );

  async function redo() {
    if (sending || overBudget || !hasEnded(piece.picture.state) || !system.offers(IMAGE_PIECE_TASK))
      return;
    sending = true;
    try {
      const previous = piece.picture.result?.metadata.seed ?? piece.picture.params.seed;
      const [random = 0] = crypto.getRandomValues(new Uint32Array(1));
      await jobs.createMany(
        IMAGE_PIECE_TASK,
        [{ ...piece.picture.params, seed: renewedSeed(previous, random) }],
        t('errorCreate'),
        false,
        steps
      );
    } finally {
      sending = false;
    }
  }
</script>

<article
  class="piece-tile"
  class:ready={!!piece.model}
  class:failed
  aria-label={label}
  data-testid="piece-tile"
>
  <button
    type="button"
    class="piece-open"
    title={active.error?.code === 'worker_unavailable'
      ? t('workerUnavailableText')
      : (active.error?.message ?? [label, piece.designation, status].filter(Boolean).join(' · '))}
    onclick={() => jobs.select(piece.shape?.id ?? piece.picture.id)}
  >
    <span class="piece-thumb">
      {#if picture}
        <img src={fileUrl(picture.path)} alt="" loading="lazy" decoding="async" />
      {:else}
        <Icon name="image" />
      {/if}
      <span class="piece-badge" aria-hidden="true">
        {#if failed}<Icon name="warning" />
        {:else if working}<span class="pending-ring"></span>
        {:else if piece.model}{t('libraryKind3d')}
        {:else}<Icon name="image" />{/if}
      </span>
    </span>
    <b>{label}</b>
    <span class="designation" class:failed-label={failed}>
      {failed ? stateLabel(pieceState) : piece.designation}
    </span>
    <span class="visually-hidden">{status}</span>
    <span class="visually-hidden" aria-hidden="true" data-testid="piece-model">
      {piece.shape || waitingForModel
        ? t('pieceModelState', { state: stateLabel(pieceState) })
        : t('pieceModelNone')}
    </span>
  </button>
  <div class="progress-slot">
    {#if working}
      <progress
        class="inline-progress"
        max={1}
        value={pieceState === 'running' ? active.progress?.fraction : undefined}
        aria-label={status}
      ></progress>
    {/if}
  </div>
  <div class="piece-actions">
    <button
      class="icon-btn small redo"
      type="button"
      aria-label={t('pieceRedoLabel', { role: label })}
      aria-disabled={sending || overBudget || !hasEnded(piece.picture.state)}
      title={t(overBudget ? 'modelDoesNotFit' : 'pieceRedo')}
      onclick={redo}
    >
      <Icon name="redo" />
    </button>
    <DeleteJob job={piece.picture} compact onClose={onDeleteClose} />
  </div>
</article>

<style>
  .piece-tile {
    display: flex;
    flex-direction: column;
    min-width: 0;
    padding: var(--space-1);
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface-2);
  }
  .piece-open {
    display: grid;
    gap: var(--space-1);
    min-width: 0;
    width: 100%;
    padding: 0;
    color: var(--text);
    text-align: start;
    border: 0;
    border-radius: var(--r-control);
    background: transparent;
  }
  .piece-thumb {
    position: relative;
    display: grid;
    place-items: center;
    aspect-ratio: 1;
    color: var(--muted);
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface);
    transition: border-color 0.15s;
  }
  .piece-open:hover .piece-thumb,
  .ready .piece-thumb {
    border-color: var(--accent);
  }
  .failed .piece-thumb {
    border-color: var(--danger);
  }
  img {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    border-radius: inherit;
  }
  .piece-badge {
    position: absolute;
    inset: 3px 3px auto auto;
    display: grid;
    place-items: center;
    min-width: 22px;
    min-height: 22px;
    padding-inline: 4px;
    border: 1px solid var(--line);
    border-radius: calc(6px * var(--r));
    background: var(--surface);
    color: var(--c-image);
    font: 700 11px var(--font-num);
  }
  .ready .piece-badge {
    background: var(--accent);
    color: var(--accent-ink);
  }
  .failed .piece-badge {
    color: var(--danger);
  }
  .piece-badge :global(svg) {
    width: 13px;
    height: 13px;
  }
  .piece-badge .pending-ring {
    width: 12px;
    height: 12px;
    margin: 0;
  }
  b,
  .designation {
    min-width: 0;
    padding-inline: 2px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 0.75rem;
  }
  .designation {
    color: var(--muted);
    min-height: 1lh;
  }
  .designation.failed-label {
    color: var(--danger);
  }
  .progress-slot {
    display: grid;
    align-items: center;
    flex: 1;
    min-height: 10px;
  }
  .inline-progress {
    height: 4px;
  }
  .piece-actions {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-1);
  }
  .redo {
    width: 100%;
    height: 32px;
  }
  .failed .redo:not([aria-disabled='true']) {
    border-color: var(--danger);
    color: var(--danger);
  }
  .redo[aria-disabled='true'] {
    opacity: 0.45;
    cursor: not-allowed;
  }
</style>
