<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { formatDuration } from '../format';
  import type { MessageKey } from '../i18n';
  import { faceCountOf, modelUsedBy, vertexCountOf } from '../jobs/inspect';
  import { variantLabel, jobSummary } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { RIG_TASK } from '../jobs/params';
  import type { TextileFitting } from '../stage/fitting';
  import { previewOf, type StageTab } from '../stage/line';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import { theme } from '../state/theme.svelte';
  import { DEFAULT_VIEW_MODE, VIEW_MODES, startsPlaying, type ViewMode } from '../viewer/logic';
  import type { ModelContent, ModelViewer } from '../viewer/viewer';
  import ComparisonPane from './ComparisonPane.svelte';
  import Icon from './Icon.svelte';

  const MODE_LABELS: Record<ViewMode, MessageKey> = {
    textured: 'viewModeTextured',
    colour: 'viewModeColour',
    clay: 'viewModeClay',
    wireframe: 'viewModeWireframe'
  };

  let {
    job,
    tab,
    active,
    comparison,
    fitting,
    onThumbnail = () => {},
    onUnavailable = () => {},
    children
  }: {
    job?: Job;
    tab: StageTab;
    active: boolean;
    comparison?: Job;
    fitting?: TextileFitting;
    onThumbnail?: (id: string, screenshot: string) => void;
    onUnavailable?: (ids: string[]) => void;
    children: Snippet<[() => void]>;
  } = $props();

  let host: HTMLDivElement;
  let wasComparing = false;
  let resize = $state.raw<(() => void) | undefined>();
  let canvas: HTMLCanvasElement | undefined = $state();
  let needed = $state(false);
  let viewer: ModelViewer | null = $state.raw(null);

  type Status = 'loading' | 'ready' | 'webgl-unavailable' | 'load-failed';
  let status = $state<Status>('loading');
  let content = $state<ModelContent | null>(null);
  let drawnUrl: string | undefined;
  let drawnRest = false;
  let swap = $state(0);
  let mode = $state(DEFAULT_VIEW_MODE);
  let skeleton = $state<boolean>();
  let grid = $state(true);
  let playing = $state(false);
  let seconds = $state(0);

  const artefact = $derived(job && previewOf(job));
  const url = $derived(artefact ? fileUrl(artefact.path) : undefined);
  const creation = $derived(job?.creation);
  const model = $derived(job && modelUsedBy(job, system.workers));
  const metadata = $derived(job?.result?.metadata);
  const faces = $derived(faceCountOf(metadata));
  const vertices = $derived(vertexCountOf(metadata));
  const duration = $derived(job?.result?.measure?.duration_ms);
  const rest = $derived(tab === 'cloth' && job?.task === RIG_TASK);
  const preferSkeleton = $derived(job?.task === RIG_TASK && !rest);
  const showSkeleton = $derived(skeleton ?? false);
  const digits = $derived(new Intl.NumberFormat(language.current));

  $effect(() => {
    if (url) needed = true;
  });

  // Keeping the element and this effect alive also preserves the WebGL context and controls.
  $effect(() => {
    const element = canvas;
    if (!element) return;
    let disposed = false;
    let created: ModelViewer | undefined;
    let observer: ResizeObserver | undefined;
    void import('../viewer/viewer')
      .then(({ ModelViewer }) => {
        if (disposed) return;
        created = new ModelViewer(element, (value) => (seconds = value));
        const size = () => {
          // The canvas covers the stage. Shift the projection away from the floating cards.
          const side = host
            .closest('.model-viewer')
            ?.querySelector('.stage-side')
            ?.getBoundingClientRect();
          const bounds = host.getBoundingClientRect();
          const comparing = !!comparison;
          const inset =
            !comparing && side && side.left > bounds.left
              ? Math.max(0, bounds.right - side.left)
              : 0;
          created?.resize(host.clientWidth, host.clientHeight, inset, comparing || wasComparing);
          wasComparing = comparing;
        };
        observer = new ResizeObserver(size);
        observer.observe(host);
        resize = size;
        viewer = created;
      })
      .catch(() => {
        if (!disposed) status = 'webgl-unavailable';
      });
    return () => {
      disposed = true;
      observer?.disconnect();
      resize = undefined;
      created?.dispose();
    };
  });

  $effect(() => {
    // Switching stage tabs can change the width of the cards while the canvas stays the same.
    if (tab) resize?.();
  });

  $effect(() => {
    const instance = viewer;
    const requested = url;
    if (!instance) return;
    if (!requested || !creation) {
      instance.cancelPending();
      return;
    }
    let current = true;
    const restOnly = rest;
    const changed = drawnUrl !== requested || drawnRest !== restOnly;
    const initialSkeleton = preferSkeleton;
    if (changed) status = 'loading';
    void instance
      .show(requested, { creation, rest: restOnly })
      .then((loaded) => {
        if (!current || !loaded) return;
        content = loaded;
        if (loaded.bones > 0 && !restOnly && skeleton === undefined) skeleton = initialSkeleton;
        if (changed) {
          drawnUrl = requested;
          drawnRest = restOnly;
          swap += 1;
          seconds = 0;
          playing =
            !!loaded.clip && startsPlaying(matchMedia('(prefers-reduced-motion: reduce)').matches);
          instance.setPlaying(playing);
        }
        status = 'ready';
      })
      .catch(() => {
        if (current) status = 'load-failed';
      });
    return () => {
      current = false;
    };
  });

  $effect(() => {
    if (!viewer) return;
    viewer.setVisible(active && !!url);
  });
  $effect(() => {
    viewer?.showTextile(
      url,
      active && rest && status === 'ready' ? fitting : undefined,
      onThumbnail,
      onUnavailable
    );
  });
  $effect(() => viewer?.setMode(mode));
  $effect(() => viewer?.setSkeletonVisible(showSkeleton && !rest));
  $effect(() => viewer?.setGridVisible(grid));
  $effect(() => viewer?.setPlaying(playing));

  $effect(() => {
    // Read the CSS tokens after the root palette changes.
    const palette = theme.current;
    if (viewer && palette) {
      const styles = getComputedStyle(document.documentElement);
      viewer.setPalette(
        styles.getPropertyValue('--grid').trim(),
        styles.getPropertyValue('--clay').trim(),
        styles.getPropertyValue('--wire').trim()
      );
    }
  });

  function seek(event: Event & { currentTarget: HTMLInputElement }) {
    seconds = event.currentTarget.valueAsNumber;
    viewer?.seek(seconds);
  }

  function play() {
    if (status === 'ready' && content?.clip) playing = true;
  }

  function reset() {
    viewer?.resetView();
  }

  function animateSwap(node: HTMLDivElement) {
    $effect(() => {
      const change = swap;
      if (change && !untrack(() => matchMedia('(prefers-reduced-motion: reduce)').matches)) {
        const fade = node.animate([{ opacity: 0.78 }, { opacity: 1 }], {
          duration: 180,
          easing: 'ease-out'
        });
        return () => fade.cancel();
      }
    });
  }
</script>

<section
  class="view view-{tab} model-viewer"
  class:comparing={!!comparison}
  aria-label={t('viewerTitle')}
  hidden={!url}
>
  <div class="canvas-wrap">
    <div class="viewer-primary" bind:this={host} use:animateSwap>
      {#if comparison && job}
        <p class="comparison-caption">
          <span>{t('compareLeft')}</span>
          <b>{variantLabel(job) ?? jobSummary(job, jobs.list)}</b>
        </p>
      {/if}
      {#if needed}
        <!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role (matches the viewer canvas contract, with keyboard orbit controls) -->
        <canvas
          bind:this={canvas}
          tabindex="0"
          role="img"
          aria-label={t(comparison ? 'compareLeft' : 'viewerLabel')}
        ></canvas>
      {/if}
      {#if status === 'loading'}
        <p class="viewer-message" role="status">{t('viewerLoading')}</p>
      {:else if status !== 'ready'}
        <p class="viewer-message error-text" role="alert">
          {status === 'webgl-unavailable' ? t('viewerNoWebgl') : t('viewerLoadFailed')}
        </p>
      {/if}
    </div>

    {#if comparison}
      <ComparisonPane job={comparison} main={viewer} {mode} {grid} {active} />
    {/if}
  </div>

  <div class="viewer-controls">
    <div class="hud">
      {#if model}<b class="num hud-engine" title={model.title}>{model.title}</b>{/if}
      {#if faces !== undefined}
        <span class="num">{t('hudFaces', { count: digits.format(faces) })}</span>
      {/if}
      {#if vertices !== undefined}
        <span class="num">{t('hudVertices', { count: digits.format(vertices) })}</span>
      {/if}
      {#if duration !== undefined}
        <span class="num">
          {t('hudDuration', { duration: formatDuration(duration, language.current) })}
        </span>
      {/if}
    </div>

    <div class="toolbar" id={tab === 'rig' ? 'toolbar-rig' : undefined}>
      {#if status === 'ready' && content?.clip}
        <div class="playback">
          <button
            type="button"
            class="tool"
            aria-label={t(playing ? 'viewPause' : 'viewPlay')}
            title={t(playing ? 'viewPause' : 'viewPlay')}
            onclick={() => (playing = !playing)}
          >
            <Icon name={playing ? 'pause' : 'play'} />
          </button>
          <input
            type="range"
            id="rig-scrub"
            min="0"
            max={content.clip.duration}
            step="any"
            value={seconds}
            oninput={seek}
            aria-label={t('viewScrub')}
          />
          <span class="num" id="rig-time">{formatDuration(seconds * 1000, language.current)}</span>
        </div>
      {/if}
      <div class="view-tools">
        <div class="seg tiny" role="group" aria-label={t('viewModeGroup')}>
          {#each VIEW_MODES as option (option)}
            <button
              type="button"
              class:on={mode === option}
              aria-pressed={mode === option}
              disabled={status !== 'ready'}
              onclick={() => (mode = option)}
            >
              {t(MODE_LABELS[option])}
            </button>
          {/each}
        </div>
        <span class="sep" aria-hidden="true"></span>
        {#if status === 'ready' && content && content.bones > 0 && !rest}
          <button
            type="button"
            class="tool"
            class:on={showSkeleton}
            aria-pressed={showSkeleton}
            aria-label={t('viewSkeleton')}
            title={t('viewSkeleton')}
            onclick={() => (skeleton = !showSkeleton)}
          >
            <Icon name="rig" />
          </button>
        {/if}
        <button
          type="button"
          class="tool"
          class:on={grid}
          aria-pressed={grid}
          aria-label={t('viewGrid')}
          title={t('viewGrid')}
          disabled={status !== 'ready'}
          onclick={() => (grid = !grid)}
        >
          <Icon name="grid" />
        </button>
        <button
          type="button"
          class="tool"
          disabled={status !== 'ready'}
          aria-label={t('viewResetView')}
          title={t('viewResetView')}
          onclick={reset}
        >
          <Icon name="frame" />
        </button>
      </div>
    </div>
  </div>

  {@render children(play)}
</section>
