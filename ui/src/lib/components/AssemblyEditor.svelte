<script lang="ts">
  import { onMount, tick, untrack } from 'svelte';
  import { fileUrl } from '../api/client';
  import { readDraft, saveDraft } from '../assembly/draft';
  import { ASSEMBLY_LIMIT, ATLAS_SIZES, mergeParams, type AssemblyPart } from '../assembly/pieces';
  import type { AssemblyMode, AssemblyScene } from '../assembly/scene';
  import type { Transform } from '../assembly/transforms';
  import { ASSEMBLY_MERGE_TASK } from '../jobs/params';
  import { PIECE_LABELS } from '../labels';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import AssemblyControls from './AssemblyControls.svelte';
  import Icon from './Icon.svelte';
  import StudioDialog from './StudioDialog.svelte';

  let {
    masterId,
    master,
    parts,
    returnFocus,
    close
  }: {
    masterId: string;
    master: string;
    parts: AssemblyPart[];
    returnFocus?: HTMLElement;
    close: () => void;
  } = $props();

  const draft = $state(untrack(() => readDraft(masterId, parts)));
  let selected = $state<string | undefined>(untrack(() => draft.parts[0]?.id));
  let mode = $state<AssemblyMode>('translate');
  let canvas: HTMLCanvasElement;
  let partList: HTMLUListElement;
  let restoreButton = $state<HTMLButtonElement>();
  let scene = $state.raw<AssemblyScene | undefined>();
  let errors = $state<string[]>([]);
  let noWebgl = $state(false);
  let loading = $state(true);
  let mounted = false;
  let sending = $state(false);
  const part = $derived(draft.parts.find((part) => part.id === selected));
  const tooFew = $derived(draft.parts.length < 2);
  const tooMany = $derived(draft.parts.length > ASSEMBLY_LIMIT);
  const canMerge = $derived(
    !tooFew &&
      !tooMany &&
      !loading &&
      !noWebgl &&
      !errors.length &&
      !sending &&
      system.offers(ASSEMBLY_MERGE_TASK)
  );
  const digits = $derived(new Intl.NumberFormat(language.current, { maximumFractionDigits: 3 }));

  onMount(() => {
    let current = true;
    mounted = true;
    let observer: ResizeObserver | undefined;
    let instance: AssemblyScene | undefined;
    void import('../assembly/scene')
      .then(async ({ AssemblyScene }) => {
        if (!current) return;
        instance = new AssemblyScene(canvas, (id, value) => {
          const part = draft.parts.find((part) => part.id === id);
          if (part) change(id, { ...value, mirror: part.transform.mirror });
        });
        scene = instance;
        const resize = () => instance?.resize(canvas.clientWidth, canvas.clientHeight);
        observer = new ResizeObserver(resize);
        observer.observe(canvas);
        resize();
        await loadParts(instance, [...draft.parts]);
        if (!current) return;
        instance.frameAll();
        instance.select(selected);
      })
      .catch(() => {
        if (current) {
          noWebgl = true;
          loading = false;
        }
      });
    return () => {
      current = false;
      mounted = false;
      observer?.disconnect();
      instance?.dispose();
    };
  });

  $effect(() => {
    saveDraft(masterId, parts, draft);
  });
  $effect(() => scene?.select(selected));
  $effect(() => scene?.setMode(mode));

  function change(id: string, transform: Transform) {
    const entry = draft.parts.find((part) => part.id === id);
    if (!entry || sending) return;
    entry.transform = transform;
    scene?.apply(id, transform);
  }

  async function remove(id: string) {
    const index = draft.parts.findIndex((part) => part.id === id);
    draft.parts = draft.parts.filter((part) => part.id !== id);
    errors = errors.filter((failed) => failed !== id);
    if (selected === id) selected = draft.parts[0]?.id;
    scene?.remove(id);
    await tick();
    const buttons = partList.querySelectorAll<HTMLButtonElement>('.part');
    (buttons[Math.min(index, buttons.length - 1)] ?? restoreButton)?.focus();
  }

  async function loadParts(instance: AssemblyScene, entries: AssemblyPart[]) {
    loading = true;
    const results = await Promise.allSettled(entries.map((entry) => instance.load(entry)));
    if (!mounted) return;
    const failed = entries.filter(
      (entry, index) =>
        results[index]?.status === 'rejected' &&
        draft.parts.some((current) => current.id === entry.id)
    );
    errors = [...errors, ...failed.map((entry) => entry.id)];
    loading = false;
  }

  async function restoreParts() {
    if (!scene || loading || sending) return;
    const existing = new Map(draft.parts.map((part) => [part.id, part]));
    const missing = parts.filter((part) => !existing.has(part.id));
    const instance = scene;
    const wasFocused = document.activeElement === restoreButton;
    draft.parts = parts.map((part) => existing.get(part.id) ?? part);
    selected ??= draft.parts[0]?.id;
    const loadingParts = loadParts(instance, missing);
    await tick();
    if (mounted && wasFocused && document.activeElement === document.body) {
      partList.querySelector<HTMLButtonElement>('.part[aria-pressed="true"]')?.focus();
    }
    await loadingParts;
    if (mounted) instance.frameAll();
  }

  async function merge() {
    if (!canMerge) return;
    sending = true;
    const created = await jobs.create(
      ASSEMBLY_MERGE_TASK,
      mergeParams(master, draft.parts, draft.atlas),
      t('errorCreate')
    );
    sending = false;
    if (created) close();
  }

  function title(part: AssemblyPart) {
    const title = part.designation || t(PIECE_LABELS[part.role]);
    return part.transform.mirror ? t('assemblyMirroredName', { part: title }) : title;
  }
</script>

<StudioDialog title={t('assemble')} subtitle={t('assemblyHint')} {close} {returnFocus} wide flush>
  <div class="assembly-layout">
    <div class="assembly-viewport">
      <!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role (canvas displays the assembly scene) -->
      <canvas bind:this={canvas} role="img" aria-label={t('viewerLabel')}></canvas>
      {#if loading}<p class="viewer-message" role="status">{t('viewerLoading')}</p>
      {:else if noWebgl}<p class="viewer-message error-text" role="alert">
          {t('viewerNoWebgl')}
        </p>
      {:else if part}
        <p class="selection-chip" title={title(part)}>
          <Icon name="model" />
          <span>{title(part)}</span>
        </p>
      {/if}
    </div>
    <div class="assembly-side">
      <p class="hint">{t('assemblySelectHint')}</p>
      <ul class="assembly-list" bind:this={partList}>
        {#each draft.parts as item (item.id)}
          <li class:on={selected === item.id}>
            <button
              type="button"
              class="part"
              aria-label={title(item)}
              aria-pressed={selected === item.id}
              title={title(item)}
              onclick={() => (selected = item.id)}
            >
              <span class="part-thumb">
                {#if item.thumbnail}<img src={fileUrl(item.thumbnail)} alt="" />
                {:else}<Icon name="model" />{/if}
              </span>
              <span>
                <b>{title(item)}</b>
                {#if errors.includes(item.id)}<small class="error-text">
                    {t('viewerLoadFailed')}
                  </small>{/if}
              </span>
              {#if selected === item.id}<Icon name="check" />{/if}
            </button>
            <button
              type="button"
              class="icon-btn small"
              aria-label={t('assemblyRemove')}
              disabled={sending}
              onclick={() => remove(item.id)}
            >
              <Icon name="close" />
            </button>
          </li>
        {/each}
      </ul>
      {#if draft.parts.length < parts.length}
        <button
          type="button"
          class="btn tiny ghost"
          disabled={loading || sending || !scene}
          bind:this={restoreButton}
          onclick={restoreParts}
        >
          {t('assemblyRestoreParts')}
        </button>
      {/if}
      {#if part}
        <AssemblyControls
          transform={part.transform}
          {mode}
          onMode={(value) => (mode = value)}
          change={(transform) => change(part.id, transform)}
          ground={() => {
            if (scene) change(part.id, scene.ground(part.id, part.transform));
          }}
          fit={() => scene?.frameAll()}
          view={(direction) => scene?.view(direction)}
        />
      {/if}
    </div>
  </div>
  {#snippet footer()}
    {#if jobs.failure}<p class="error-text" role="alert">{jobs.failure}</p>{/if}
    <div class="assembly-foot">
      <p class="hint">
        {tooFew
          ? t('assemblyNeedTwo')
          : tooMany
            ? t('assemblyLimit', { count: ASSEMBLY_LIMIT })
            : t('assemblyCount', { count: draft.parts.length })}
      </p>
      <label class="atlas">
        <span class="label">{t('assemblyAtlas')}</span>
        <select bind:value={draft.atlas}>
          {#each ATLAS_SIZES as size (size)}<option value={size}>
              {digits.format(size)}
            </option>{/each}
        </select>
      </label>
      <button class="btn primary" type="button" disabled={!canMerge} onclick={merge}>
        {t('assemblyMerge')}<Icon name="arrow" />
      </button>
    </div>
  {/snippet}
</StudioDialog>

<style>
  .assembly-layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(17rem, 27%);
    height: clamp(18rem, calc(100dvh - 11rem), 37.5rem);
  }
  .assembly-viewport {
    position: relative;
    min-width: 0;
    min-height: 0;
    background: radial-gradient(circle at 50% 40%, var(--surface-2), var(--bg));
  }
  canvas {
    display: block;
    width: 100%;
    height: 100%;
    touch-action: none;
  }
  .selection-chip {
    position: absolute;
    inset: auto var(--space-3) var(--space-3) auto;
    max-width: calc(100% - 2 * var(--space-3));
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1) var(--space-2);
    border: 1px solid var(--line-strong);
    border-radius: var(--r-pill);
    background: var(--surface);
    font-size: 0.75rem;
    pointer-events: none;
  }
  .selection-chip :global(svg) {
    color: var(--accent);
    width: 14px;
    height: 14px;
  }
  .selection-chip span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .assembly-side {
    display: grid;
    align-content: start;
    gap: var(--space-2);
    min-width: 0;
    padding: var(--space-4);
    border-inline-start: 1px solid var(--line);
    overflow: auto;
  }
  .assembly-list {
    display: grid;
    gap: var(--space-1);
  }
  li {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1);
    border-radius: var(--r-control);
    border: 1px solid var(--line);
    transition:
      border-color 0.15s,
      background 0.15s;
  }
  li:hover {
    border-color: var(--line-strong);
  }
  li.on {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .part {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    flex: 1;
    min-width: 0;
    text-align: start;
    border: 0;
    border-radius: var(--r-control);
    background: transparent;
    padding: 0;
  }
  .part-thumb {
    display: grid;
    place-items: center;
    width: 2.25rem;
    aspect-ratio: 1;
    flex: none;
    overflow: hidden;
    border-radius: calc(7px * var(--r));
    background: var(--surface-2);
  }
  .part img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .part > span:not(.part-thumb) {
    min-width: 0;
    flex: 1;
  }
  .part b,
  .part small {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .part b {
    white-space: nowrap;
    font-size: 0.8125rem;
  }
  .part > :global(svg) {
    width: 15px;
    height: 15px;
    color: var(--accent);
  }
  .assembly-foot {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto minmax(0, 1.2fr);
    align-items: center;
    gap: var(--space-3);
  }
  .atlas {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }
  .atlas select {
    width: auto;
  }
  .assembly-foot .btn {
    white-space: normal;
    min-height: 42px;
    height: auto;
    padding-block: 6px;
  }
  @media (max-width: 760px) {
    .assembly-layout {
      height: auto;
      grid-template-columns: minmax(0, 1fr);
    }
    .assembly-viewport {
      height: clamp(10rem, 39dvh, 23rem);
    }
    .assembly-side {
      padding: var(--space-3);
      border-inline-start: 0;
      border-top: 1px solid var(--line);
      overflow: visible;
    }
    .assembly-foot {
      grid-template-columns: auto minmax(0, 1fr);
      gap: var(--space-1) var(--space-2);
    }
    .assembly-foot .hint {
      grid-column: 1 / -1;
    }
  }
  @media (max-width: 360px) {
    .atlas {
      flex-direction: column;
      align-items: start;
      gap: 0;
    }
    .assembly-foot .btn :global(svg) {
      display: none;
    }
  }
</style>
