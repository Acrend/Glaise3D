<script lang="ts">
  // A thin shell around the three.js viewer (src/lib/viewer): it gives it a canvas, follows the
  // size of its container and shows what the viewer cannot, namely the loading and error states
  // and the buttons. three.js is imported on demand so the studio opens without it.
  import type { MessageKey } from '../i18n';
  import { t } from '../state/language.svelte';
  import { DEFAULT_VIEW_MODE, VIEW_MODES, startsPlaying, type ViewMode } from '../viewer/logic';
  import type { ModelContent, ModelViewer } from '../viewer/viewer';

  const MODE_LABELS: Record<ViewMode, MessageKey> = {
    textured: 'viewModeTextured',
    colour: 'viewModeColour',
    clay: 'viewModeClay',
    wireframe: 'viewModeWireframe'
  };

  // `showSkeleton` only says whether the skeleton starts shown: the toggle is the person's.
  let { url, showSkeleton = false }: { url: string; showSkeleton?: boolean } = $props();

  let container: HTMLDivElement | undefined = $state();
  let viewer: ModelViewer | null = $state.raw(null);
  type Status = 'loading' | 'ready' | 'webgl-unavailable' | 'load-failed';
  let status = $state<Status>('loading');
  let mode: ViewMode = $state(DEFAULT_VIEW_MODE);
  // What the file holds, known once it is loaded: it decides which buttons exist.
  let content = $state<ModelContent | null>(null);
  // svelte-ignore state_referenced_locally
  let skeleton = $state(showSkeleton);
  let playing = $state(false);

  // One viewer per file, on a canvas of its own: a canvas whose WebGL context was released
  // cannot get a new one.
  $effect(() => {
    if (!container) return;
    const host = container;
    const fileUrl = url;
    const canvas = document.createElement('canvas');
    canvas.tabIndex = 0;
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', t('viewerLabel'));
    host.append(canvas);

    let created: ModelViewer | null = null;
    let observer: ResizeObserver | null = null;
    let cancelled = false;
    status = 'loading';
    content = null;
    playing = false;

    (async () => {
      try {
        const { ModelViewer } = await import('../viewer/viewer');
        if (cancelled) return;
        created = new ModelViewer(canvas);
        created.resize(host.clientWidth, host.clientHeight);
        observer = new ResizeObserver(() => created?.resize(host.clientWidth, host.clientHeight));
        observer.observe(host);
        viewer = created;
        const loaded = await created.load(fileUrl);
        if (cancelled) return;
        content = loaded;
        // A clip plays from the start, unless the person asked their system for less motion.
        playing =
          !!loaded.clip &&
          startsPlaying(window.matchMedia('(prefers-reduced-motion: reduce)').matches);
        status = 'ready';
      } catch (error) {
        if (cancelled) return;
        status =
          (error as { kind?: string }).kind === 'webgl' ? 'webgl-unavailable' : 'load-failed';
      }
    })();

    return () => {
      cancelled = true;
      observer?.disconnect();
      created?.dispose();
      viewer = null;
      canvas.remove();
    };
  });

  // Applies the chosen mode as soon as there is a viewer, and again whenever it changes.
  $effect(() => {
    viewer?.setMode(mode);
  });

  $effect(() => {
    viewer?.setSkeletonVisible(skeleton);
  });

  $effect(() => {
    viewer?.setPlaying(playing);
  });

  const failed = $derived(status === 'webgl-unavailable' || status === 'load-failed');
</script>

<section class="viewer" aria-label={t('viewerTitle')}>
  <div class="stage" bind:this={container}>
    {#if status === 'loading'}
      <p class="overlay" role="status">{t('viewerLoading')}</p>
    {:else if failed}
      <p class="overlay error-text" role="alert">
        {status === 'webgl-unavailable' ? t('viewerNoWebgl') : t('viewerLoadFailed')}
      </p>
    {/if}
  </div>

  <div class="bar">
    <div class="modes" role="group" aria-label={t('viewModeGroup')}>
      {#each VIEW_MODES as option (option)}
        <button
          type="button"
          class="button"
          aria-pressed={mode === option}
          disabled={status !== 'ready'}
          onclick={() => (mode = option)}
        >
          {t(MODE_LABELS[option])}
        </button>
      {/each}
    </div>
    <div class="tools">
      <button
        type="button"
        class="button"
        disabled={status !== 'ready'}
        onclick={() => viewer?.resetView()}
      >
        {t('viewResetView')}
      </button>
      {#if content && content.bones > 0}
        <button
          type="button"
          class="button"
          aria-pressed={skeleton}
          onclick={() => (skeleton = !skeleton)}
        >
          {t('viewSkeleton')}
        </button>
      {/if}
      {#if content?.clip}
        <button type="button" class="button" onclick={() => (playing = !playing)}>
          {playing ? t('viewPause') : t('viewPlay')}
        </button>
      {/if}
    </div>
  </div>
  {#if status === 'ready'}
    <p class="hint">{t('viewerHelp')}</p>
  {/if}
</section>

<style>
  .viewer {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    padding: var(--space-4);
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: var(--radius);
  }

  /* Tall enough to judge a model on a phone, never taller than most of a screen. */
  .stage {
    position: relative;
    height: clamp(18rem, 55vh, 32rem);
    overflow: hidden;
    background: var(--surface-input);
    border: 1px solid var(--border);
    border-radius: var(--radius-small);
  }

  .stage :global(canvas) {
    display: block;
    width: 100%;
    height: 100%;
    touch-action: none;
  }

  .overlay {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--space-4);
    text-align: center;
    color: var(--text-muted);
    pointer-events: none;
  }

  .overlay.error-text {
    color: var(--danger);
  }

  .bar {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: var(--space-2);
  }

  .modes,
  .tools {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }

  .button[aria-pressed='true'] {
    background: var(--accent);
    border-color: var(--accent);
    color: var(--on-accent);
  }
</style>
