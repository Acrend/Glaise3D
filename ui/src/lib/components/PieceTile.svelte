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

  let { piece }: { piece: Piece } = $props();
  let sending = $state(false);
  const label = $derived(t(PIECE_LABELS[piece.role]));
  const picture = $derived(imageOf(piece.picture));
  const steps = $derived(piece.picture.then ?? []);
  const waitingForModel = $derived(
    steps.some((step) => step.task === SHAPE_TASK) && piece.picture.state === 'succeeded'
  );
  const overBudget = $derived(system.overBudget(IMAGE_PIECE_TASK, steps));

  async function redo() {
    if (sending || overBudget || !system.offers(IMAGE_PIECE_TASK)) return;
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

<article class="piece-tile" class:ready={!!piece.model} aria-label={label} data-testid="piece-tile">
  <button
    type="button"
    class="piece-open"
    onclick={() => jobs.select(piece.shape?.id ?? piece.picture.id)}
  >
    {#if picture}<img src={fileUrl(picture.path)} alt="" loading="lazy" />{/if}
    <b>{label}</b>
    {#if piece.designation}<span>{piece.designation}</span>{/if}
    <span>{t('piecePictureState', { state: stateLabel(piece.picture.state) })}</span>
    <span data-testid="piece-model">
      {piece.shape
        ? t('pieceModelState', { state: stateLabel(piece.shape.state) })
        : waitingForModel
          ? t('pieceModelState', { state: stateLabel('queued') })
          : t('pieceModelNone')}
    </span>
  </button>
  <div class="piece-actions">
    <button
      class="btn ghost tiny"
      type="button"
      aria-label={t('pieceRedoLabel', { role: label })}
      disabled={sending || overBudget || !hasEnded(piece.picture.state)}
      onclick={redo}
    >
      {t(overBudget ? 'modelDoesNotFit' : 'pieceRedo')}
    </button>
    <DeleteJob job={piece.picture} />
  </div>
</article>

<style>
  .piece-tile {
    display: grid;
    align-content: start;
    gap: var(--space-2);
    min-width: 0;
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface);
    padding: var(--space-2);
  }
  .piece-tile.ready {
    border-color: color-mix(in srgb, var(--accent) 45%, var(--line));
  }

  .piece-open {
    display: grid;
    gap: var(--space-1);
    text-align: start;
    overflow-wrap: anywhere;
  }
  img {
    width: 100%;
    aspect-ratio: 1;
    object-fit: cover;
    border-radius: var(--r-control);
  }
  span {
    font-size: 0.75rem;
    color: var(--muted);
  }
  .piece-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: start;
    gap: var(--space-1);
  }
</style>
