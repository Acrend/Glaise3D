<script lang="ts">
  import { onMount, tick } from 'svelte';
  import { MediaQuery } from 'svelte/reactivity';
  import type { FilesState, Placement, WorkerInfo } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { workerModelChoice } from '../models/choices';
  import { diskSize } from '../models/presentation';
  import { leftToDownloadMb, modelEntry } from '../models/workflows';
  import { choices } from '../state/choices.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import Icon from './Icon.svelte';
  import LicenceBadge from './LicenceBadge.svelte';

  const PLACEMENT_KEYS = {
    gpu: 'placementGpu',
    ram: 'placementRam',
    none: 'placementNone'
  } as const satisfies Record<Placement, MessageKey>;

  const KINDS = {
    image: ['taskImageGenerate', 'image'],
    shape: ['libraryKind3d', 'model'],
    rig: ['taskRigGenerate', 'rig'],
    judge: ['workerJudge', 'review'],
    animation: ['taskAnimationGenerate', 'play']
  } as const;

  // The widest the menu gets, and the room it keeps from the edges of the window.
  const MENU_WIDTH = 320;
  const MARGIN = 8;

  let { worker }: { worker: WorkerInfo } = $props();

  // On a phone the list of workers is only read aloud (phone.css clips it to one pixel): its
  // chips stay out of the tab order there, and the Models button of the header chooses instead.
  const phone = new MediaQuery('max-width: 980px');

  const id = $props.id();
  let open = $state(false);
  let place = $state({ top: 0, left: 0 });
  let trigger: HTMLButtonElement;
  let menu: HTMLDivElement;

  const condition = $derived(
    !worker.reachable ? 'workerUnreachable' : worker.status?.busy ? 'workerWorking' : 'workerIdle'
  );
  const models = $derived(worker.manifest?.models ?? []);
  const choice = $derived(workerModelChoice(worker));
  // The chip names the model the next job of this stage will use. What is in memory is shown
  // only when it is that model: another one there leaves at the next job.
  const chosen = $derived(choice && choices.forTask(choice, 'model'));
  const loaded = $derived(worker.status?.model.id ?? undefined);
  const shown = $derived(chosen ?? loaded);
  const title = $derived(
    models.find((model) => model.id === shown)?.title ?? models[0]?.title ?? ''
  );
  const where = $derived(
    !worker.reachable
      ? 'offline'
      : loaded && loaded === shown
        ? (worker.status?.model.placement ?? 'none')
        : 'none'
  );
  const placement = $derived(where === 'offline' ? '' : t(PLACEMENT_KEYS[where]));
  const options = $derived(
    (choice?.field.ids ?? []).flatMap((option) => models.filter(({ id }) => id === option))
  );
  const kind = $derived(KINDS[worker.name as keyof typeof KINDS]);
  const label = $derived(kind ? t(kind[0]) : worker.name);

  // The list of chips hides what overflows it: the menu lives at the end of the page instead,
  // placed under its chip when it opens.
  onMount(() => {
    document.body.append(menu);
    return () => menu.remove();
  });

  function items() {
    return [...menu.querySelectorAll<HTMLButtonElement>('button')];
  }

  async function show(index?: number) {
    const box = trigger.getBoundingClientRect();
    const width = Math.min(MENU_WIDTH, window.innerWidth - 2 * MARGIN);
    place = {
      top: box.bottom + MARGIN,
      left: Math.max(MARGIN, Math.min(box.left, window.innerWidth - width - MARGIN))
    };
    open = true;
    await tick();
    const all = items();
    const current = all.findIndex((item) => item.getAttribute('aria-checked') === 'true');
    all.at(index ?? Math.max(current, 0))?.focus();
  }

  function close(focus = true) {
    if (!open) return;
    open = false;
    if (focus) trigger.focus();
  }

  function choose(model: string) {
    if (choice) choices.set({ [choice.field.role]: model });
    close();
  }

  function manage() {
    // The chip has the focus when the window opens: closing the window gives it back there.
    close();
    system.openPanel('models');
  }

  /** Whether the files of a model are here, as the Models window says it. */
  function filesText(
    state: FilesState | 'running' | 'unknown',
    diskMb: number | undefined,
    left: number | undefined
  ) {
    const toDownload = left === undefined ? '' : ` · ${diskSize(left)}`;
    if (state === 'complete') return t('filesSizeOnDisk', { size: diskSize(diskMb ?? 0) });
    if (state === 'partial') return t('filesPartial') + toDownload;
    if (state === 'missing') return t('modelNotDownloaded') + toDownload;
    if (state === 'running') return t('filesDownloading');
    return t('filesUnknown');
  }

  function outside(event: MouseEvent) {
    const target = event.target;
    if (target instanceof Node && (trigger.contains(target) || menu.contains(target))) return;
    close(false);
  }

  function keyboard(event: KeyboardEvent) {
    const inside =
      trigger.contains(document.activeElement) || menu.contains(document.activeElement);
    if (!inside) return;
    if (!open) {
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
      event.preventDefault();
      void show(event.key === 'ArrowDown' ? 0 : -1);
      return;
    }
    if (event.key === 'Escape' || event.key === 'Tab') {
      // Tab goes on from the chip, as if the menu had not been opened: the focus moves back to
      // the chip before the browser moves it to the next control or the previous one.
      if (event.key === 'Escape') event.preventDefault();
      close();
      return;
    }
    const all = items();
    const current = all.findIndex((item) => item === document.activeElement);
    const next = {
      ArrowDown: (current + 1) % all.length,
      ArrowUp: current <= 0 ? all.length - 1 : current - 1,
      Home: 0,
      End: all.length - 1
    }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    all[next]?.focus();
  }
</script>

<svelte:window
  onclick={outside}
  onkeydown={keyboard}
  onresize={() => close(false)}
  onscroll={() => close(false)}
/>

<!-- The menu is written in the item for the page as it is first served, then moved. -->
<li>
  <button
    class="chip"
    type="button"
    bind:this={trigger}
    data-where={where}
    data-busy={worker.status?.busy && worker.reachable ? '1' : '0'}
    aria-label={t('workerChipLabel', { stage: label, model: title, state: t(condition) })}
    aria-haspopup="menu"
    aria-expanded={open}
    aria-controls={id}
    tabindex={phone.current ? -1 : undefined}
    title={[label, title, t(condition), placement].filter(Boolean).join(' · ')}
    onclick={() => (open ? close() : void show())}
  >
    <span class="dot" aria-hidden="true"></span>
    <Icon name={kind?.[1] ?? 'model'} />
    <span class="chip-kind" aria-hidden="true">{label}</span>
    <span class="chip-model" aria-hidden="true">{title}</span>
    <span class="chip-where" aria-hidden="true">
      {where === 'offline'
        ? t(condition)
        : where === 'none'
          ? ''
          : t(where === 'gpu' ? 'memoryVram' : 'memoryRam')}
    </span>
  </button>

  <div
    class="stage-menu"
    {id}
    bind:this={menu}
    role="menu"
    aria-label={t('workerChooseModel', { stage: label })}
    hidden={!open}
    style:top="{place.top}px"
    style:left="{place.left}px"
  >
    <p class="menu-title">{t('workerChooseModel', { stage: label })}</p>
    {#each options as model (model.id)}
      {@const entry = modelEntry(worker, model)}
      {@const left = leftToDownloadMb(model, entry.files)}
      <button
        type="button"
        role="menuitemradio"
        aria-checked={model.id === chosen}
        tabindex="-1"
        onclick={() => choose(model.id)}
      >
        <span class="option-head">
          <span class="option-name">{model.title}</span>
          {#if model.id === chosen}<Icon name="check" />{/if}
        </span>
        <span class="option-facts">
          <LicenceBadge use={model.licence.commercial_use} compact />
          <span class="option-licence">{model.licence.name}</span>
          <span class="option-files">{filesText(entry.state, entry.files?.disk_mb, left)}</span>
        </span>
      </button>
    {/each}
    <button type="button" role="menuitem" class="manage" tabindex="-1" onclick={manage}>
      <Icon name="download" />{t('workerManageModels')}
    </button>
  </div>
</li>

<style>
  .stage-menu {
    position: fixed;
    z-index: 40;
    display: grid;
    gap: 4px;
    width: min(320px, calc(100vw - 16px));
    max-height: calc(100dvh - 80px);
    overflow: auto;
    padding: 8px;
    border: 1px solid var(--line);
    border-radius: calc(14px * var(--r));
    background: var(--surface);
    box-shadow: var(--shadow);
    animation: rise 0.18s cubic-bezier(0.2, 0.8, 0.2, 1);
  }
  .stage-menu[hidden] {
    display: none;
  }
  .menu-title {
    padding: 2px 4px 4px;
    color: var(--muted);
    font-size: 0.6875rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }
  .stage-menu button {
    display: grid;
    gap: 4px;
    padding: 8px 9px;
    border: 1px solid var(--line);
    border-radius: calc(9px * var(--r));
    background: var(--surface-2);
    color: var(--text);
    text-align: left;
    transition:
      border-color 0.15s,
      background 0.15s;
  }
  .stage-menu button:hover,
  .stage-menu button:focus-visible {
    border-color: var(--line-strong);
  }
  .stage-menu button[aria-checked='true'] {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .option-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.8125rem;
    font-weight: 600;
  }
  .option-name {
    overflow-wrap: anywhere;
  }
  .option-head :global(svg) {
    flex: none;
    width: 14px;
    height: 14px;
    color: var(--accent);
  }
  .option-facts {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 10px;
    font-size: 0.75rem;
  }
  .option-licence,
  .option-files {
    color: var(--muted);
  }
  .stage-menu .manage {
    display: flex;
    align-items: center;
    gap: 7px;
    margin-top: 2px;
    border-style: dashed;
    background: transparent;
    color: var(--muted);
    font-size: 0.78125rem;
    font-weight: 600;
  }
  .stage-menu .manage:hover {
    color: var(--text);
  }
  .manage :global(svg) {
    width: 14px;
    height: 14px;
  }
</style>
