<script lang="ts">
  import { t } from '../state/language.svelte';
  import type { GarmentSlot } from '../stage/cloth';
  import {
    compatiblePattern,
    panelRegions,
    readDesign,
    type Design,
    type Point
  } from '../stage/pattern';
  let { design = $bindable(), slot }: { design: Design; slot: GarmentSlot } = $props();
  const regions = $derived(panelRegions(slot, design));
  let points = $state<Point[]>([]);
  let rigid = $state(false);
  let edgeA = $state(''),
    edgeB = $state('');
  let error = $state(false);
  const edges = $derived(
    design.panels.flatMap((panel, p) =>
      panel.points.map((_, i) => ({ value: p + ',' + i, label: p + 1 + ' / ' + (i + 1) }))
    )
  );
  function draw(event: MouseEvent) {
    const rect = (event.currentTarget as HTMLButtonElement).getBoundingClientRect();
    const point: Point = [
      +Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)).toFixed(3),
      +Math.min(1, Math.max(0, 1 - (event.clientY - rect.top) / rect.height)).toFixed(3)
    ];
    if (points.length < 32 && !points.some(([x, y]) => x === point[0] && y === point[1]))
      points.push(point);
  }
  async function load(file?: File) {
    if (!file) return;
    try {
      if (file.size > 32768) throw Error();
      const imported = readDesign(await file.text());
      if (!compatiblePattern(slot, imported)) throw Error();
      points = [];
      edgeA = edgeB = '';
      design = imported;
      error = false;
    } catch {
      error = true;
    }
  }
  function sew() {
    const a = edgeA.split(',').map(Number),
      b = edgeB.split(',').map(Number);
    if (
      !edgeA ||
      !edgeB ||
      a[0] === b[0] ||
      design.seams.some((s) =>
        [s.slice(0, 2).join(','), s.slice(2).join(',')].some((e) => e === edgeA || e === edgeB)
      )
    ) {
      error = true;
      return;
    }
    design.seams.push([...a, ...b]);
    error = false;
  }
</script>

<fieldset>
  <legend>{t('cutPanels')}</legend>
  <p>{t('cutCanvasHint')}</p>
  <button type="button" class="canvas" aria-label={t('cutDraw')} onclick={draw}>
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      {#if slot === 'lower'}<rect width="100" height="30" fill="currentColor" opacity=".13" />{/if}
      {#each [...design.panels, { points }] as panel}
        <polygon points={panel.points.map(([u, v]) => u * 100 + ',' + (1 - v) * 100).join(' ')} />
        {#each panel.points as [u, v], i}<circle
            cx={u * 100}
            cy={(1 - v) * 100}
            r="1.1"
            fill="currentColor"
          /><text dx="1.5" dy="-1" x={u * 100} y={(1 - v) * 100}>{i + 1}</text>{/each}
      {/each}
    </svg>
  </button>
  {#if slot === 'lower'}<small>{t('clothLowerLimit')}</small>{/if}
  <label><input type="checkbox" bind:checked={rigid} />{t('cutRigid')}</label>
  <button
    type="button"
    disabled={points.length < 3 || design.panels.length >= 24}
    onclick={() => {
      design.panels.push({ region: regions[0], points: [...points], pins: [0, 1], rigid });
      points = [];
    }}
  >
    {t('cutAdd')}
  </button>
  <button type="button" disabled={!points.length} onclick={() => points.pop()}>
    {t('cutUndo')}
  </button>
  {#each design.panels as panel, p}
    <details>
      <summary>{t('cutPanel')} {p + 1}</summary>
      <label>
        {t('cutRegion')}<select
          value={panel.region ?? 'body'}
          onchange={(e) => (panel.region = regions[e.currentTarget.selectedIndex])}
        >
          {#each regions as region (region)}<option value={region}>
              {t(`cutRegion_${region}`)}
            </option>{/each}
        </select>
      </label>
      <label><input type="checkbox" bind:checked={panel.rigid} />{t('cutRigid')}</label>
      <button
        type="button"
        onclick={() => {
          design.panels.splice(p, 1);
          design.seams = design.seams
            .filter((s) => s[0] !== p && s[2] !== p)
            .map((s) => s.map((v, i) => (i % 2 === 0 && v > p ? v - 1 : v)));
          edgeA = '';
          edgeB = '';
        }}
      >
        {t('cutRemove')}
      </button>
      {#each panel.points as point, i}
        <div>
          {i + 1}
          {#each [0, 1] as axis}<input
              type="number"
              aria-label={(axis === 0 ? 'U' : 'V') + ' ' + (i + 1)}
              min="0"
              max="1"
              step="any"
              bind:value={point[axis]}
            />{/each}
          <label>
            <input
              type="checkbox"
              checked={panel.pins.includes(i)}
              onchange={() =>
                (panel.pins = panel.pins.includes(i)
                  ? panel.pins.filter((n) => n !== i)
                  : [...panel.pins, i])}
            />{t('cutPin')}
          </label>
        </div>
      {/each}
    </details>
  {/each}
  {#if edges.length}
    <label>
      {t('cutEdge')} A<select bind:value={edgeA}>
        <option value="">—</option>{#each edges as e}<option value={e.value}>
            {e.label}
          </option>{/each}
      </select>
    </label>
    <label>
      {t('cutEdge')} B<select bind:value={edgeB}>
        <option value="">—</option>{#each edges as e}<option value={e.value}>
            {e.label}
          </option>{/each}
      </select>
    </label>
    <button type="button" onclick={sew}>{t('cutSew')}</button>
    {#each design.seams as seam, i}<button type="button" onclick={() => design.seams.splice(i, 1)}>
        {seam.map((n) => n + 1).join(' / ')} ×
      </button>{/each}
  {/if}
  <label>
    {t('cutImport')}<input
      type="file"
      accept=".json"
      onchange={(e) => load(e.currentTarget.files?.[0])}
    />
  </label>
  <a
    download="pattern.json"
    href={'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(design))}
  >
    {t('cutExport')}
  </a>
  {#if error}<p role="alert">{t('cutInvalid')}</p>{/if}
</fieldset>

<style>
  fieldset {
    border: 1px solid var(--line);
    border-radius: 10px;
    font-size: 0.82rem;
    margin: 0;
    padding: 8px;
  }
  button:not(.canvas),
  input[type='number'],
  select {
    background: var(--surface);
    color: inherit;
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 6px;
  }
  button:disabled {
    opacity: 0.55;
  }
  fieldset > * {
    min-width: 0;
  }
  input[type='file'],
  select {
    width: 100%;
    max-width: 100%;
    min-width: 0;
  }
  summary {
    cursor: pointer;
  }

  fieldset {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 0.45rem;
    min-width: 0;
  }
  .canvas {
    width: 100%;
    height: 13rem;
    cursor: crosshair;
    padding: 0;
    background:
      linear-gradient(to right, var(--line) 1px, transparent 1px),
      linear-gradient(to bottom, var(--line) 1px, transparent 1px), var(--surface-2);
    background-size: 10% 10%;
    border: 1px solid var(--line);
  }
  svg {
    width: 100%;
    height: 100%;
  }
  polygon {
    fill: #649abd66;
    stroke: #4885bb;
    stroke-width: 0.7;
  }
  text {
    font-size: 4px;
    fill: currentColor;
  }
  input[type='number'] {
    width: min(4.5rem, 25%);
  }
</style>
