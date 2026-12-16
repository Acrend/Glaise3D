<script lang="ts">
  // The window of a ring, corrected on the drawing it is read from: dragged by its middle to move
  // it, by the ends of its axes to resize it, by the handle above to turn it. The sliders of the
  // rings' card do the same with exact values, and from the keyboard.
  import { fileUrl } from '../api/client';
  import {
    VIEW_SIDE,
    closeUp,
    dragged,
    gripPoint,
    onView,
    type Grip,
    type Point
  } from '../jobs/ring-window';
  import type { Drawing, RingWindow } from '../jobs/topology';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  let {
    rings,
    selected,
    drawings,
    label,
    busy = false,
    onselect,
    onchange,
    onclose
  }: {
    rings: RingWindow[];
    selected: RingWindow;
    drawings: Drawing[];
    label: (name: string) => string;
    busy?: boolean;
    onselect: (name: string) => void;
    onchange: (ring: RingWindow) => void;
    /** Absent when there is no mesh to go back to. */
    onclose?: () => void;
  } = $props();

  const picture = $derived(
    drawings.find(({ role, view }) => role === selected.drawing && view === selected.view)
  );
  // The other drawings of the same view: the mouth reads better on one, the eyes on another.
  const choices = $derived(
    drawings.filter(({ role, view }) => view === selected.view && role !== 'cage')
  );
  const others = $derived(
    rings.filter((ring) => ring.view === selected.view && ring.name !== selected.name)
  );

  let whole = $state(false);
  // The close-up follows the choice of a ring, not the drag: the drawing stays still under it.
  let frame = $state.raw<[number, number, number]>([0, 0, VIEW_SIDE]);
  let framed = '';
  $effect(() => {
    const wanted = `${selected.name} ${whole}`;
    if (framed === wanted) return;
    framed = wanted;
    frame = whole ? [0, 0, VIEW_SIDE] : closeUp(selected);
  });
  const unit = $derived(frame[2] / 100);
  const gap = $derived(6 * unit);

  let svg = $state<SVGSVGElement>();
  let drag: { grip: Grip; from: Point; start: RingWindow } | null = null;

  function pointOf(event: PointerEvent): Point | null {
    const matrix = svg?.getScreenCTM();
    if (!matrix) return null;
    const { x, y } = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    return [x, y];
  }

  function grab(event: PointerEvent, grip: Grip) {
    const from = pointOf(event);
    if (busy || !from || event.button !== 0) return;
    event.preventDefault();
    svg?.setPointerCapture(event.pointerId);
    drag = { grip, from, start: selected };
  }

  function follow(event: PointerEvent) {
    const to = drag && pointOf(event);
    if (drag && to) onchange(dragged(drag.start, drag.grip, drag.from, to));
  }

  const GRIPS: Grip[] = ['width', 'height', 'turn'];
</script>

<div class="ring-editor">
  <div class="editor-bar">
    <b>{label(selected.name)}</b>
    {#if choices.length > 1}
      <div class="seg tiny" role="group" aria-label={t('ringDrawing')}>
        {#each choices as choice (choice.role)}
          <button
            type="button"
            class:on={choice.role === selected.drawing}
            aria-pressed={choice.role === selected.drawing}
            disabled={busy}
            onclick={() => onchange({ ...selected, drawing: choice.role })}
          >
            {t(choice.role === 'front' ? 'ringDrawingFront' : 'ringDrawingContour')}
          </button>
        {/each}
      </div>
    {/if}
    <button
      type="button"
      class="btn tiny ghost"
      aria-pressed={whole}
      onclick={() => (whole = !whole)}
    >
      <Icon name="frame" />{t('ringWholeView')}
    </button>
    {#if onclose}
      <button type="button" class="btn tiny ghost" onclick={onclose}>
        <Icon name="model" />{t('ringShowMesh')}
      </button>
    {/if}
  </div>
  {#if picture}
    <svg
      bind:this={svg}
      viewBox="{frame[0]} {frame[1]} {frame[2]} {frame[2]}"
      role="img"
      aria-label={t('ringEditorLabel', { name: label(selected.name) })}
      onpointermove={follow}
      onpointerup={() => (drag = null)}
      onpointercancel={() => (drag = null)}
    >
      <image href={fileUrl(picture.picture)} width={VIEW_SIDE} height={VIEW_SIDE} />
      {#each others as ring (ring.name)}
        <ellipse
          role="presentation"
          class="other"
          class:disabled={ring.disabled}
          cx={ring.centre[0]}
          cy={ring.centre[1]}
          rx={ring.axes[0] * Math.max(...ring.scales)}
          ry={ring.axes[1] * Math.max(...ring.scales)}
          transform="rotate({ring.tilt} {ring.centre[0]} {ring.centre[1]})"
          onpointerdown={() => onselect(ring.name)}
        />
      {/each}
      <g class="window" class:disabled={selected.disabled}>
        {#each selected.scales as scale (scale)}
          <ellipse
            class="band"
            class:contour={scale === 1}
            cx={selected.centre[0]}
            cy={selected.centre[1]}
            rx={selected.axes[0] * scale}
            ry={selected.axes[1] * scale}
            transform="rotate({selected.tilt} {selected.centre[0]} {selected.centre[1]})"
          />
        {/each}
        <ellipse
          role="presentation"
          class="body"
          data-grip="move"
          cx={selected.centre[0]}
          cy={selected.centre[1]}
          rx={selected.axes[0]}
          ry={selected.axes[1]}
          transform="rotate({selected.tilt} {selected.centre[0]} {selected.centre[1]})"
          onpointerdown={(event) => grab(event, 'move')}
        />
        <polyline
          class="stem"
          points="{onView(selected, [0, -selected.axes[1]])} {gripPoint(selected, 'turn', gap)}"
        />
        {#each GRIPS as grip (grip)}
          {@const [x, y] = gripPoint(selected, grip, gap)}
          <circle
            role="presentation"
            class="grip"
            class:turn={grip === 'turn'}
            data-grip={grip}
            cx={x}
            cy={y}
            r={1.5 * unit}
            onpointerdown={(event) => grab(event, grip)}
          />
        {/each}
      </g>
    </svg>
  {:else}
    <p class="viewer-message" role="status">{t('ringNoDrawing')}</p>
  {/if}
</div>

<style>
  .ring-editor {
    position: absolute;
    inset: 0;
    inset-inline-end: var(--viewer-inset);
    display: flex;
    flex-direction: column;
    gap: 10px;
    /* Under the tabs of the stage, which float over its top. */
    padding: 4.25rem 16px 16px;
    background: var(--stage-backdrop);
  }

  .editor-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }

  svg {
    flex: 1;
    min-height: 0;
    width: 100%;
    touch-action: none;
    user-select: none;
  }

  ellipse,
  polyline,
  circle {
    vector-effect: non-scaling-stroke;
  }

  .band,
  .stem {
    fill: none;
    stroke: #ff5a00;
    stroke-width: 1;
    opacity: 0.6;
    pointer-events: none;
  }

  .band.contour {
    stroke-width: 2.5;
    opacity: 1;
  }

  .disabled .band,
  .disabled .stem {
    stroke: #7d7d7d;
  }

  .body {
    fill: #ff5a00;
    /* Not the stroke every drawing of the interface inherits. */
    stroke: none;
    fill-opacity: 0.08;
    cursor: move;
  }

  .grip {
    fill: #fff;
    stroke: #ff5a00;
    stroke-width: 2;
    cursor: pointer;
  }

  .grip.turn {
    cursor: grab;
  }

  .other {
    fill: transparent;
    stroke: #2f6fdb;
    stroke-width: 1.5;
    cursor: pointer;
  }

  .other.disabled {
    stroke: #7d7d7d;
    stroke-dasharray: 4 4;
  }

  @media (max-width: 980px) {
    .ring-editor {
      inset-inline-end: 0;
      padding-top: 16px;
    }
  }
</style>
