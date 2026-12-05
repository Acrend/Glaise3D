<script lang="ts">
  import { onMount, untrack } from 'svelte';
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
    close
  }: {
    masterId: string;
    master: string;
    parts: AssemblyPart[];
    close: () => void;
  } = $props();

  const draft = $state(untrack(() => readDraft(masterId, parts)));
  let selected = $state<string | undefined>(untrack(() => draft.parts[0]?.id));
  let mode = $state<AssemblyMode>('translate');
  let canvas: HTMLCanvasElement;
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

  function remove(id: string) {
    draft.parts = draft.parts.filter((part) => part.id !== id);
    errors = errors.filter((failed) => failed !== id);
    if (selected === id) selected = draft.parts[0]?.id;
    scene?.remove(id);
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
    draft.parts = parts.map((part) => existing.get(part.id) ?? part);
    selected ??= draft.parts[0]?.id;
    await loadParts(instance, missing);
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

<StudioDialog title={t('assemble')} subtitle={t('assemblyHint')} {close} wide>
  <div class="assembly-layout">
    <div class="assembly-viewport">
      <!-- svelte-ignore a11y_no_interactive_element_to_noninteractive_role (canvas displays the assembly scene) -->
      <canvas bind:this={canvas} role="img" aria-label={t('viewerLabel')}></canvas>
      {#if loading}<p class="viewer-message" role="status">{t('viewerLoading')}</p>
      {:else if noWebgl}<p class="viewer-message error-text" role="alert">
          {t('viewerNoWebgl')}
        </p>{/if}
    </div>
    <div class="assembly-side">
      <p class="hint">{t('assemblySelectHint')}</p>
      <ul class="assembly-list">
        {#each draft.parts as item (item.id)}
          <li class:on={selected === item.id}>
            <button
              type="button"
              class="part"
              aria-pressed={selected === item.id}
              onclick={() => (selected = item.id)}
            >
              {#if item.thumbnail}<img src={fileUrl(item.thumbnail)} alt="" />{/if}
              <span>
                <b>{title(item)}</b>
                {#if errors.includes(item.id)}<small class="error-text">
                    {t('viewerLoadFailed')}
                  </small>{/if}
              </span>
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
  {#if jobs.failure}<p class="error-text" role="alert">{jobs.failure}</p>{/if}
  {#snippet footer()}
    <div class="assembly-foot">
      <p class="hint">
        {tooFew
          ? t('assemblyNeedTwo')
          : tooMany
            ? t('assemblyLimit', { count: ASSEMBLY_LIMIT })
            : t('assemblyCount', { count: draft.parts.length })}
      </p>
      <label class="field">
        <span class="label">{t('assemblyAtlas')}</span>
        <select bind:value={draft.atlas}>
          {#each ATLAS_SIZES as size (size)}<option value={size}>
              {digits.format(size)}
            </option>{/each}
        </select>
      </label>
      <button class="btn primary" type="button" disabled={!canMerge} onclick={merge}>
        {t('assemblyMerge')}
      </button>
    </div>
  {/snippet}
</StudioDialog>

<style>
  .assembly-layout {
    display: grid;
    grid-template-columns: minmax(0, 7fr) minmax(15rem, 3fr);
    gap: var(--space-4);
    align-items: start;
  }
  .assembly-viewport {
    position: sticky;
    top: 0;
    height: min(60vh, 37rem);
    min-height: 15rem;
    overflow: hidden;
    border: 1px solid var(--line);
    border-radius: var(--r-control);
    background: var(--surface-2);
  }
  canvas {
    display: block;
    width: 100%;
    height: 100%;
    touch-action: none;
  }
  .assembly-side {
    display: grid;
    gap: var(--space-3);
    min-width: 0;
  }
  .assembly-list {
    display: grid;
    gap: var(--space-1);
    list-style: none;
    padding: 0;
    margin: 0;
    max-height: 13rem;
    overflow-y: auto;
  }
  li {
    display: flex;
    align-items: center;
    padding: var(--space-1);
    border-radius: var(--r-control);
    border: 1px solid var(--line);
  }
  li.on {
    border-color: var(--accent);
    background: var(--surface-2);
  }
  .part {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    flex: 1;
    text-align: start;
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .part img {
    width: 2rem;
    height: 2rem;
    object-fit: cover;
    border-radius: var(--r-control);
  }
  .part small {
    display: block;
  }
  .assembly-foot {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: var(--space-3);
  }
  .assembly-foot p {
    flex: 1 1 12rem;
  }
  @media (max-width: 720px) {
    .assembly-layout {
      grid-template-columns: minmax(0, 1fr);
    }
    .assembly-viewport {
      position: relative;
      height: min(37dvh, 22rem);
      min-height: 10rem;
    }
  }
</style>
