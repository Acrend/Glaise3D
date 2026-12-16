<script lang="ts">
  // A head topology study (experimental), shown in place of the model it studies: the progress
  // of its three jobs, then the quad mesh with its real polygon edges and its verified loops, the
  // facts of its report, the drawings with the ring windows, and the rings. Each ring can be
  // switched off or on, and its window corrected on its drawing, before the mesh is built again
  // from the same drawings (no GPU step); the head can also be drawn again with another seed. A
  // build that was refused shows why, and its windows to correct, in place of the mesh.
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { formatPercent } from '../format';
  import type { MessageKey } from '../i18n';
  import { topologySteps } from '../jobs/chain';
  import { TOPOLOGY_BUILD_TASK, TOPOLOGY_IMAGE_TASK } from '../jobs/params';
  import { AXIS_RANGE, VIEW_SIDE, settled } from '../jobs/ring-window';
  import {
    bundleOf,
    loopSegments,
    meshOf,
    parseDrawings,
    parseObj,
    parseReport,
    rebuildParams,
    redrawParams,
    reportOf,
    sameWindow,
    sameWindows,
    studyOf,
    windowsOf,
    windowsToEdit,
    windowsView,
    type Drawing,
    type PolygonMesh,
    type RingWindow,
    type TopologyChecks,
    type TopologyReport
  } from '../jobs/topology';
  import { jobSummary, taskLabel } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import { theme } from '../state/theme.svelte';
  import type { TopologyScene } from '../viewer/topology-scene';
  import Icon from './Icon.svelte';
  import RingEditor from './RingEditor.svelte';
  import SliderField from './SliderField.svelte';
  import StageFailure from './StageFailure.svelte';
  import StageProgress from './StageProgress.svelte';
  import StateBadge from './StateBadge.svelte';

  let { job }: { job: Job } = $props();

  const RING_LABELS: Record<string, MessageKey> = {
    'left eye': 'ringLeftEye',
    'right eye': 'ringRightEye',
    'left nostril': 'ringLeftNostril',
    'right nostril': 'ringRightNostril',
    mouth: 'ringMouth',
    'left ear': 'ringLeftEar',
    'right ear': 'ringRightEar'
  };
  const ringLabel = (name: string) => (RING_LABELS[name] ? t(RING_LABELS[name]) : name);

  const study = $derived(studyOf(job, jobs.list));
  const shown = $derived(study?.shown);
  const steps = $derived(
    study ? [study.prepare, study.drawing, shown].filter((step): step is Job => !!step) : [job]
  );
  // The step to report on while the mesh is not there: the first that has not succeeded.
  const current = $derived(steps.find((step) => step.state !== 'succeeded') ?? steps.at(-1));
  const ready = $derived(shown?.state === 'succeeded');
  const digits = $derived(new Intl.NumberFormat(language.current));
  const decimals = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 3 }));

  // What the build wrote, read once per build.
  // A refused build wrote no mesh.
  type Loaded = { id: string; mesh: PolygonMesh | null; report: TopologyReport };
  let loaded = $state.raw<Loaded | null>(null);
  let failed = $state(false);
  $effect(() => {
    const build = ready ? shown : undefined;
    const obj = build && meshOf(build);
    const json = build && reportOf(build);
    if (!build || !json || loaded?.id === build.id) return;
    let current = true;
    failed = false;
    Promise.all([
      obj
        ? fetch(fileUrl(obj.path)).then((response) => {
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return response.text();
          })
        : null,
      fetch(fileUrl(json.path)).then((response) => {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        return response.json() as Promise<unknown>;
      })
    ])
      .then(([text, value]) => {
        if (!current) return;
        const report = parseReport(value);
        if (!report || (text === null && !report.refusal)) throw new Error('not a topology report');
        loaded = { id: build.id, mesh: text === null ? null : parseObj(text), report };
      })
      .catch(() => {
        if (current) failed = true;
      });
    return () => {
      current = false;
    };
  });
  const result = $derived(loaded && loaded.id === shown?.id ? loaded : null);
  const report = $derived(result?.report);

  // The correction: the windows of the report, as the person changes them.
  let windows = $state.raw<RingWindow[]>([]);
  let editing = $state<string | null>(null);
  let windowsFrom = '';
  $effect(() => {
    if (result && windowsFrom !== result.id) {
      windowsFrom = result.id;
      windows = windowsToEdit(result.report.rings);
      // Nothing else to show of a refused build: it opens on the ring its reason names, or the
      // first that was used.
      const used = windows.filter((ring) => !ring.disabled);
      const blamed = used.find((ring) => result.report.refusal?.includes(ring.name)) ?? used[0];
      editing = result.mesh ? null : (blamed?.name ?? null);
    }
  });
  const proposed = $derived(report ? windowsToEdit(report.rings) : []);
  const changed = $derived(!!report && !sameWindows(windows, proposed));
  const edited = $derived(windows.find((ring) => ring.name === editing));
  const bundle = $derived(shown && bundleOf(shown));
  const offered = $derived(system.offers(TOPOLOGY_BUILD_TASK));
  let sending = $state(false);

  // The drawings the windows are corrected on, named by the bundle the build was given.
  let drawings = $state.raw<Drawing[]>([]);
  $effect(() => {
    const path = editing && bundle;
    if (!path) return;
    let current = true;
    drawings = [];
    fetch(fileUrl(path))
      .then((response) => (response.ok ? (response.json() as Promise<unknown>) : null))
      .then((value) => {
        if (current) drawings = parseDrawings(value);
      })
      .catch(() => {
        // The editor says that the drawing is not there.
      });
    return () => {
      current = false;
    };
  });

  function change(ring: RingWindow) {
    windows = windows.map((other) => (other.name === ring.name ? ring : other));
  }

  async function rebuild() {
    if (!report || !bundle || !changed || !offered || sending) return;
    sending = true;
    await jobs.create(TOPOLOGY_BUILD_TASK, rebuildParams(bundle, windows), t('errorCreate'));
    sending = false;
  }

  // Other drawings from the same preparation: the model is not cut nor rendered again.
  const canRedraw = $derived(
    !!study?.drawing &&
      study.drawing.state !== 'queued' &&
      study.drawing.state !== 'running' &&
      system.offers(TOPOLOGY_IMAGE_TASK) &&
      offered
  );
  async function redraw() {
    const params =
      study?.drawing && redrawParams(study.drawing, Math.floor(Math.random() * 2 ** 31));
    if (!params || !canRedraw || sending) return;
    sending = true;
    await jobs.create(TOPOLOGY_IMAGE_TASK, params, t('errorCreate'), topologySteps()[0]?.then);
    sending = false;
  }

  // What the sliders of a window set, each with its bounds and its unit.
  const SLIDERS: {
    key: string;
    label: MessageKey;
    min: number;
    max: number;
    unit: string;
    get: (ring: RingWindow) => number;
    set: (ring: RingWindow, value: number) => RingWindow;
  }[] = [
    {
      key: 'x',
      label: 'ringAcross',
      min: 0,
      max: VIEW_SIDE,
      unit: 'px',
      get: (ring) => ring.centre[0],
      set: (ring, value) => ({ ...ring, centre: [value, ring.centre[1]] })
    },
    {
      key: 'y',
      label: 'ringDown',
      min: 0,
      max: VIEW_SIDE,
      unit: 'px',
      get: (ring) => ring.centre[1],
      set: (ring, value) => ({ ...ring, centre: [ring.centre[0], value] })
    },
    {
      key: 'width',
      label: 'ringWidth',
      min: AXIS_RANGE[0],
      max: 200,
      unit: 'px',
      get: (ring) => ring.axes[0],
      set: (ring, value) => ({ ...ring, axes: [value, ring.axes[1]] })
    },
    {
      key: 'height',
      label: 'ringHeight',
      min: AXIS_RANGE[0],
      max: 200,
      unit: 'px',
      get: (ring) => ring.axes[1],
      set: (ring, value) => ({ ...ring, axes: [ring.axes[0], value] })
    },
    {
      key: 'tilt',
      label: 'ringTilt',
      min: -90,
      max: 90,
      unit: '°',
      get: (ring) => ring.tilt,
      set: (ring, value) => ({ ...ring, tilt: value })
    }
  ];

  // The viewer: made when there is a mesh to show, kept while the study is shown.
  let host = $state<HTMLDivElement>();
  let canvas = $state<HTMLCanvasElement>();
  let scene: TopologyScene | null = $state.raw(null);
  let webgl = $state(true);
  let loops = $state(true);
  $effect(() => {
    const element = canvas;
    if (!element) return;
    let disposed = false;
    let made: TopologyScene | undefined;
    let observer: ResizeObserver | undefined;
    void import('../viewer/topology-scene')
      .then(({ TopologyScene }) => {
        if (disposed) return;
        made = new TopologyScene(element);
        const size = () => {
          if (!host) return;
          const side = host.closest('.model-viewer')?.querySelector('.stage-side');
          const bounds = host.getBoundingClientRect();
          const edge = side?.getBoundingClientRect();
          const inset = edge && edge.left > bounds.left ? Math.max(0, bounds.right - edge.left) : 0;
          made?.resize(host.clientWidth, host.clientHeight, inset);
        };
        observer = new ResizeObserver(size);
        if (host) observer.observe(host);
        size();
        scene = made;
      })
      .catch(() => {
        if (!disposed) webgl = false;
      });
    return () => {
      disposed = true;
      observer?.disconnect();
      made?.dispose();
      scene = null;
    };
  });
  $effect(() => {
    if (scene && result?.mesh)
      scene.show(result.mesh, loopSegments(result.report.loops, result.mesh.positions.length / 3));
  });
  $effect(() => scene?.setLoopsVisible(loops));
  $effect(() => {
    const palette = theme.current;
    if (scene && palette) {
      const styles = getComputedStyle(document.documentElement);
      scene.setPalette(
        styles.getPropertyValue('--clay').trim(),
        styles.getPropertyValue('--wire').trim()
      );
    }
  });

  const CHECKS: [keyof TopologyChecks, MessageKey][] = [
    ['all_quads', 'topologyCheckAllQuads'],
    ['one_rim', 'topologyCheckOneRim'],
    ['connected', 'topologyCheckConnected'],
    ['manifold', 'topologyCheckManifold'],
    ['crossings', 'topologyCheckCrossings'],
    ['folded', 'topologyCheckFolded']
  ];
  const passes = (value: boolean | number) => value === true || value === 0;

  function stepLabel(step: Job): string {
    if (step.task !== TOPOLOGY_BUILD_TASK || !study) return taskLabel(step.task);
    const number = study.builds.findIndex((build) => build.id === step.id) + 1;
    return t('topologyBuildNumber', { number });
  }
</script>

{#snippet side()}
  <aside class="stage-side topology-side">
    <div class="rig-card">
      <div class="rig-head">
        <h3>{t('topologyStudyTitle')}</h3>
        <span class="tag experimental">{t('experimental')}</span>
      </div>
      <p class="hint">{t('topologyStudyLead')}</p>
      <ol class="study-steps">
        {#each steps as step (step.id)}
          <li class="study-step" class:on={step.id === job.id}>
            <span>{stepLabel(step)}</span>
            <StateBadge job={step} />
          </li>
        {/each}
      </ol>
      {#if study?.source}
        {@const source = study.source}
        <button class="btn ghost" type="button" onclick={() => jobs.select(source.id)}>
          <Icon name="model" />{t('topologyOpenModel')}
        </button>
        <p class="hint">{t('topologyModelUntouched', { model: jobSummary(source, jobs.list) })}</p>
      {/if}
      {#if canRedraw}
        <button class="btn ghost" type="button" disabled={sending} onclick={redraw}>
          <Icon name="image" />{t('topologyRedraw')}
        </button>
        <p class="hint">{t('topologyRedrawHint')}</p>
      {/if}
    </div>

    {#if study && study.builds.length > 1}
      <section class="rig-card">
        <div class="rig-head">
          <h3>{t('topologyBuilds')}</h3>
          <span class="num">{study.builds.length}</span>
        </div>
        <div class="rig-list">
          {#each study.builds as build, index (build.id)}
            <button
              type="button"
              class="rig-row"
              class:on={build.id === shown?.id}
              aria-current={build.id === shown?.id ? 'true' : undefined}
              onclick={() => jobs.select(build.id)}
            >
              <b><span>{t('topologyBuildNumber', { number: index + 1 })}</span></b>
              {#if build.state !== 'succeeded'}
                <StateBadge job={build} />
              {:else if !meshOf(build)}
                <span class="refused">{t('topologyRefused')}</span>
              {/if}
            </button>
          {/each}
        </div>
      </section>
    {/if}

    {#if report && result}
      <section class="rig-card" aria-labelledby="topology-facts-title">
        <div class="rig-head">
          <h3 id="topology-facts-title">{t('factsTitle')}</h3>
          <span class="tag" class:valid={report.valid}>
            {t(report.valid ? 'topologyValid' : 'topologyInvalid')}
          </span>
        </div>
        {#if report.refusal}
          <p class="refusal" role="alert"><Icon name="warning" /><span>{report.refusal}</span></p>
          <p class="hint">{t('topologyRefusedHint')}</p>
        {/if}
        <dl class="facts">
          {#if report.quads}
            <dt>{t('topologyQuads')}</dt>
            <dd>{digits.format(report.quads)}</dd>
            <dt>{t('topologyVertices')}</dt>
            <dd>{digits.format(report.vertices)}</dd>
          {/if}
          {#if report.irregularVertices !== null}
            <dt>{t('topologyIrregular')}</dt>
            <dd>{digits.format(report.irregularVertices)}</dd>
          {/if}
          {#if report.distanceP95 !== null}
            <dt>{t('topologyDistance')}</dt>
            <dd>{t('topologyPerMille', { value: decimals.format(report.distanceP95) })}</dd>
          {/if}
          {#if result.mesh}
            <dt>{t('topologyLoops')}</dt>
            <dd>{digits.format(report.loops.length)}</dd>
          {/if}
        </dl>
        {#if report.checks}
          {@const checks = report.checks}
          <ul class="checks" aria-label={t('topologyChecks')}>
            {#each CHECKS as [key, label] (key)}
              {@const value = checks[key]}
              <li class:failed={!passes(value)}>
                <Icon name={passes(value) ? 'check' : 'warning'} />
                <span>{t(label)}</span>
                {#if typeof value === 'number' && value > 0}<b class="num">{value}</b>{/if}
              </li>
            {/each}
          </ul>
        {/if}
        <div class="study-downloads">
          {#if shown && meshOf(shown)}
            {@const obj = meshOf(shown)!}
            <a class="btn primary" href={fileUrl(obj.path)} download="head_quads.obj">
              <Icon name="download" />{t('topologyDownloadObj')}
            </a>
          {/if}
          {#if shown && reportOf(shown)}
            {@const json = reportOf(shown)!}
            <a class="btn ghost" href={fileUrl(json.path)} download="topology_report.json">
              {t('topologyDownloadReport')}
            </a>
          {/if}
        </div>
      </section>

      <section class="rig-card" aria-labelledby="topology-rings-title">
        <div class="rig-head">
          <h3 id="topology-rings-title">{t('topologyRings')}</h3>
          <span class="num">{report.rings.length}</span>
        </div>
        <p class="hint">{t('topologyRingsHint')}</p>
        <ul class="rings">
          {#each report.rings as ring (ring.name)}
            {@const ringWindow = windows.find((other) => other.name === ring.name)}
            {@const on = !(ringWindow ?? ring).disabled}
            {@const open = editing === ring.name}
            <li class="ring-row" class:off={!on} class:open>
              <label class="chain-toggle">
                <input
                  type="checkbox"
                  role="switch"
                  checked={on}
                  disabled={sending || !ringWindow}
                  onchange={(event) =>
                    ringWindow && change({ ...ringWindow, disabled: !event.currentTarget.checked })}
                />
                {ringLabel(ring.name)}
              </label>
              <span class="ring-facts num">
                {#if ring.confidence !== null}
                  <span title={t('topologyConfidence')}>
                    {t('topologyConfidenceValue', {
                      value: formatPercent(ring.confidence, language.current)
                    })}
                  </span>
                {/if}
                <span>
                  {ring.disabled
                    ? t('topologyRingDisabled')
                    : t('topologyRingLoops', { count: ring.loops })}
                </span>
              </span>
              <button
                type="button"
                class="btn tiny ghost"
                aria-expanded={open}
                aria-label={t('ringAdjustNamed', { name: ringLabel(ring.name) })}
                onclick={() => (editing = open && result.mesh ? null : ring.name)}
              >
                <Icon name="edit" />{t('ringAdjust')}
              </button>
              {#if open && ringWindow}
                <div class="ring-sliders">
                  {#each SLIDERS as slider (slider.key)}
                    {@const name = t(slider.label)}
                    {@const set = (value: number) => change(settled(slider.set(ringWindow, value)))}
                    <span class="slider-name" aria-hidden="true">{name}</span>
                    <SliderField
                      id={`ring-${slider.key}`}
                      value={slider.get(ringWindow)}
                      min={slider.min}
                      max={slider.max}
                      exact
                      unit={slider.unit}
                      sliderLabel={name}
                      fieldLabel={t('ringExact', { name })}
                      increaseLabel={t('ringMore', { name })}
                      decreaseLabel={t('ringLess', { name })}
                      busy={sending}
                      oninput={set}
                      oncommit={set}
                    />
                  {/each}
                  {#if !sameWindow(ringWindow, proposed.find((other) => other.name === ring.name) ?? ringWindow)}
                    <button
                      type="button"
                      class="btn tiny ghost"
                      onclick={() => {
                        const before = proposed.find((other) => other.name === ring.name);
                        if (before) change(before);
                      }}
                    >
                      <Icon name="redo" />{t('ringReset')}
                    </button>
                  {/if}
                </div>
              {/if}
            </li>
          {/each}
        </ul>
        {#if report.warnings.length}
          <ul class="warnings" aria-label={t('topologyWarnings')}>
            {#each report.warnings as warning (warning)}
              <li><Icon name="warning" /><span>{warning}</span></li>
            {/each}
          </ul>
        {/if}
        <button
          class="btn primary"
          type="button"
          disabled={!changed || !offered || !bundle || sending}
          onclick={rebuild}
        >
          <Icon name="redo" />{t('topologyRebuild')}
        </button>
        <p class="hint">
          {offered
            ? t(changed ? 'topologyRebuildHint' : 'topologyRebuildSame')
            : t('noWorkerForTopology')}
        </p>
      </section>

      {#if shown && windowsOf(shown).length}
        <section class="rig-card" aria-labelledby="topology-drawings-title">
          <h3 id="topology-drawings-title">{t('topologyDrawings')}</h3>
          <p class="hint">{t('topologyDrawingsHint')}</p>
          <div class="drawings">
            {#each windowsOf(shown) as picture (picture.path)}
              {@const view = windowsView(picture.path)}
              <a class="sheet-link" href={fileUrl(picture.path)} target="_blank" rel="noreferrer">
                <img
                  src={fileUrl(picture.path)}
                  alt={view === null ? t('topologyDrawings') : t('topologyDrawingOfView', { view })}
                  loading="lazy"
                  decoding="async"
                />
                {#if view !== null}<span class="num">{t('topologyView', { view })}</span>{/if}
              </a>
            {/each}
          </div>
        </section>
      {/if}
    {/if}
  </aside>
{/snippet}

{#if ready}
  <section class="view view-model model-viewer topology-study" aria-label={t('topologyStudyTitle')}>
    <div class="canvas-wrap">
      <div class="viewer-primary" bind:this={host}>
        <!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role (as the model viewer: a canvas with keyboard orbit controls) -->
        <canvas bind:this={canvas} tabindex="0" role="img" aria-label={t('topologyViewerLabel')}
        ></canvas>
        {#if !webgl}
          <p class="viewer-message error-text" role="alert">{t('viewerNoWebgl')}</p>
        {:else if failed}
          <p class="viewer-message error-text" role="alert">{t('topologyLoadFailed')}</p>
        {:else if !result}
          <p class="viewer-message" role="status">{t('viewerLoading')}</p>
        {:else if !result.mesh && !edited}
          <p class="viewer-message" role="status">{t('topologyNoMesh')}</p>
        {/if}
      </div>
      {#if result && edited}
        <RingEditor
          rings={windows}
          selected={edited}
          {drawings}
          label={ringLabel}
          busy={sending}
          onselect={(name) => (editing = name)}
          onchange={change}
          onclose={result.mesh ? () => (editing = null) : undefined}
        />
      {/if}
    </div>
    <div class="viewer-controls" hidden={!!edited || !result?.mesh}>
      {#if report}
        <div class="hud">
          <b class="num hud-engine">{t('topologyHud')}</b>
          <span class="num">{t('topologyQuadsCount', { count: digits.format(report.quads) })}</span>
          <span class="num">{t('hudVertices', { count: digits.format(report.vertices) })}</span>
        </div>
      {/if}
      <div class="toolbar">
        <div class="view-tools">
          <button
            type="button"
            class="btn tiny ghost loops-switch"
            class:on={loops}
            aria-pressed={loops}
            disabled={!report?.loops.length}
            onclick={() => (loops = !loops)}
          >
            <span class="loop-swatch" aria-hidden="true"></span>{t('topologyShowLoops')}
          </button>
          <span class="sep" aria-hidden="true"></span>
          <button
            type="button"
            class="tool"
            disabled={!result}
            aria-label={t('viewResetView')}
            title={t('viewResetView')}
            onclick={() => scene?.resetView()}
          >
            <Icon name="frame" />
          </button>
        </div>
      </div>
    </div>
    {@render side()}
  </section>
{:else}
  <section class="view status-view" aria-label={t('topologyStudyTitle')}>
    {#if current && (current.state === 'queued' || current.state === 'running')}
      {#key current.id}<StageProgress job={current} />{/key}
    {:else if current && current.state !== 'succeeded'}
      <div class="pending stage-failure">
        {#key current.id}<StageFailure job={current} />{/key}
      </div>
    {:else}
      <div class="pending">
        <span class="pending-ring" aria-hidden="true"></span>
        <b>{t('topologyStudyTitle')}</b>
        <div class="bar" role="progressbar" aria-label={t('progressLabel')}></div>
      </div>
    {/if}
    {@render side()}
  </section>
{/if}

<style>
  .experimental {
    margin-inline-start: auto;
    color: var(--accent);
    background: var(--accent-soft);
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }

  .valid {
    margin-inline-start: auto;
    color: var(--ok);
  }

  .rig-head .tag:not(.valid):not(.experimental) {
    margin-inline-start: auto;
    color: var(--danger);
  }

  .study-steps {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 5px;
  }

  .study-step {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 6px 10px;
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
    font-size: 13px;
    font-weight: 600;
  }

  .study-step.on {
    border-color: var(--accent);
    background: var(--accent-soft);
  }

  .facts {
    display: grid;
    grid-template-columns: fit-content(60%) minmax(0, 1fr);
    gap: var(--space-1) var(--space-4);
  }

  dt {
    color: var(--muted);
  }

  dd {
    margin: 0;
    font-variant-numeric: tabular-nums;
  }

  .checks,
  .rings,
  .warnings {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  .checks li,
  .warnings li {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
  }

  .checks li :global(svg) {
    color: var(--ok);
    flex: none;
  }

  .checks li.failed :global(svg),
  .warnings li :global(svg) {
    color: var(--danger);
    flex: none;
  }

  .warnings li {
    align-items: flex-start;
    color: var(--muted);
  }

  .ring-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 4px 8px;
    padding: 6px 8px;
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    background: var(--surface-2);
  }

  .ring-row.off:not(.open) {
    opacity: 0.7;
  }

  .ring-row.open {
    border-color: var(--accent);
  }

  .ring-sliders {
    flex-basis: 100%;
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding-top: 4px;
  }

  .slider-name {
    font-size: 11.5px;
    color: var(--muted);
  }

  .refusal {
    display: flex;
    gap: 6px;
    margin: 0;
    font-size: 12.5px;
  }

  .refusal :global(svg) {
    flex: none;
    color: var(--danger);
  }

  .refused {
    font-size: 11.5px;
    color: var(--danger);
  }

  .viewer-controls[hidden] {
    display: none;
  }

  .ring-facts {
    display: flex;
    gap: 8px;
    font-size: 11.5px;
    color: var(--muted);
  }

  .study-downloads {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }

  .drawings {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 6px;
  }

  .drawings a {
    position: relative;
  }

  .drawings span {
    position: absolute;
    inset-inline-start: 4px;
    bottom: 3px;
    font-size: 10.5px;
    color: #3d3a36;
  }

  .loops-switch {
    gap: 6px;
  }

  .loops-switch.on {
    color: var(--accent);
    background: var(--accent-soft);
  }

  .loop-swatch {
    width: 14px;
    height: 3px;
    border-radius: 2px;
    background: #ff5a00;
  }
</style>
