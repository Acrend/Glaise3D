<script lang="ts">
  import { onMount } from 'svelte';
  import { fileUrl } from '../api/client';
  import type { Job } from '../api/types';
  import { modelOf } from '../jobs/inspect';
  import { variantLabel, jobSummary } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { theme } from '../state/theme.svelte';
  import type { ViewMode } from '../viewer/logic';
  import type { ModelViewer } from '../viewer/viewer';

  let {
    job,
    main,
    mode,
    grid,
    active
  }: {
    job: Job;
    main: ModelViewer | null;
    mode: ViewMode;
    grid: boolean;
    active: boolean;
  } = $props();

  let canvas: HTMLCanvasElement;
  let peer = $state.raw<ModelViewer>();
  let status = $state<'loading' | 'ready' | 'webgl' | 'failed'>('loading');
  const model = $derived(modelOf(job));

  onMount(() => {
    let current = true;
    let instance: ModelViewer | undefined;
    let observer: ResizeObserver | undefined;
    void import('../viewer/viewer')
      .then(({ ModelViewer }) => {
        if (!current) return;
        const created = new ModelViewer(canvas, () => undefined);
        instance = created;
        const resize = () => created.resize(canvas.clientWidth, canvas.clientHeight, 0);
        observer = new ResizeObserver(resize);
        observer.observe(canvas);
        resize();
        peer = created;
      })
      .catch(() => {
        if (current) status = 'webgl';
      });
    return () => {
      current = false;
      observer?.disconnect();
      instance?.dispose();
    };
  });

  $effect(() => {
    const instance = peer;
    const path = model?.path;
    if (!instance || !path) return;
    let current = true;
    status = 'loading';
    void instance
      .show(fileUrl(path), { creation: job.creation })
      .then((result) => {
        if (current && result) status = 'ready';
      })
      .catch(() => {
        if (current) status = 'failed';
      });
    return () => {
      current = false;
    };
  });

  $effect(() => {
    if (!peer || !main || status !== 'ready') return;
    return main.linkCamera(peer);
  });

  $effect(() => peer?.setVisible(active));
  $effect(() => peer?.setMode(mode));
  $effect(() => peer?.setGridVisible(grid));
  $effect(() => {
    if (peer && theme.current) {
      const styles = getComputedStyle(document.documentElement);
      peer.setPalette(
        styles.getPropertyValue('--grid').trim(),
        styles.getPropertyValue('--clay').trim(),
        styles.getPropertyValue('--wire').trim()
      );
    }
  });
</script>

<div class="comparison-pane">
  <p class="comparison-caption">
    <span>{t('compareRight')}</span>
    <b>{variantLabel(job) ?? jobSummary(job, jobs.list)}</b>
  </p>
  <!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role (matches the keyboard orbit controls of the main canvas) -->
  <canvas bind:this={canvas} tabindex="0" role="img" aria-label={t('compareRight')}></canvas>
  {#if status === 'loading'}
    <p class="viewer-message" role="status">{t('viewerLoading')}</p>
  {:else if status !== 'ready'}
    <p class="viewer-message error-text" role="alert">
      {t(status === 'webgl' ? 'viewerNoWebgl' : 'viewerLoadFailed')}
    </p>
  {/if}
</div>
