<script lang="ts">
  import TaskModelSelect from './TaskModelSelect.svelte';
  import { fileUrl } from '../api/client';
  import type { Creation } from '../api/types';
  import { formatRelativeTime } from '../format';
  import { rigOf } from '../jobs/inspect';
  import { verdictOf } from '../jobs/review';
  import { REVIEW_TASK, reviewLanguage, reviewParams } from '../jobs/params';
  import { jobSummary } from '../labels';
  import type { MessageKey } from '../i18n';
  import {
    coverOf,
    isNarrowed,
    jobToOpen,
    originOf,
    summaryOf,
    unreviewed,
    type LibraryView
  } from '../library/creations';
  import { adjacentTile, isArrow } from '../library/navigation';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { library } from '../state/library.svelte';
  import { system } from '../state/system.svelte';
  import { view } from '../state/view.svelte';
  import { onMount, tick, untrack } from 'svelte';
  import DeleteJob from './DeleteJob.svelte';
  import History from './History.svelte';
  import Icon from './Icon.svelte';
  import PrototypeImport from './PrototypeImport.svelte';

  let {
    showScene,
    panel = $bindable('library')
  }: {
    showScene: () => void;
    panel: 'library' | 'history';
  } = $props();

  let grid = $state(true);
  let deleting = $state<string>();
  let list = $state<HTMLUListElement>();
  let seen = $state<Set<string>>();
  const seenKey = 'glaise3d.openedCreations';

  $effect(() => {
    const id = jobs.selected?.creation;
    if (id) untrack(() => markOpened(id));
  });

  function markOpened(id: string) {
    if (!seen || seen.has(id)) return;
    seen = new Set([...seen, id]);
    try {
      localStorage.setItem(seenKey, JSON.stringify([...seen]));
    } catch {
      // Opened creations stay marked for the session.
    }
  }

  function navigate(event: KeyboardEvent & { currentTarget: HTMLButtonElement }) {
    if (!isArrow(event.key) || event.altKey || event.metaKey || event.ctrlKey) return;
    const button = event.currentTarget;
    const tiles = [
      ...(button.closest('.lib-list')?.querySelectorAll<HTMLButtonElement>('.lib-item') ?? [])
    ];
    const index = tiles.indexOf(button);
    const bounds = tiles.map((tile) => {
      const { x, y, width } = tile.getBoundingClientRect();
      return { x: x + width / 2, y };
    });
    const target = adjacentTile(bounds, index, event.key);
    if (target === index) return;
    event.preventDefault();
    tiles[target]?.focus();
  }

  onMount(() => {
    try {
      grid = localStorage.getItem('glaise3d.libraryView') !== 'list';
      const stored: unknown = JSON.parse(localStorage.getItem(seenKey) ?? '[]');
      seen = new Set(Array.isArray(stored) ? stored.filter((id) => typeof id === 'string') : []);
    } catch {
      seen = new Set();
    }
    if (jobs.selected?.creation) markOpened(jobs.selected.creation);
    return () => clearTimeout(pending);
  });

  function toggleGrid() {
    grid = !grid;
    try {
      localStorage.setItem('glaise3d.libraryView', grid ? 'grid' : 'list');
    } catch {
      // The choice remains available until the page closes.
    }
  }

  const date = $derived(new Intl.DateTimeFormat(language.current, { dateStyle: 'medium' }));
  const items = $derived(
    library.creations.map((creation, index, entries) => {
      const previous = entries[index - 1];
      const day = date.format(creation.updated_at);
      return { day: !previous || day !== date.format(previous.updated_at) ? day : '', creation };
    })
  );

  /** How long the hand must rest before a search is sent: one request per word, not per letter. */
  const SEARCH_DELAY_MS = 250;

  let typed = $state(library.view.search);
  let pending: ReturnType<typeof setTimeout> | undefined;

  function search() {
    clearTimeout(pending);
    pending = setTimeout(
      () => void library.show({ search: typed }, t('errorLoad')),
      SEARCH_DELAY_MS
    );
  }

  // The filter labels stay explicit for assistive technology in the compact controls.
  const PICTURES = [
    ['all', 'libraryPictureAll'],
    ['generated', 'libraryPictureGenerated'],
    ['brought', 'libraryPictureBrought']
  ] as const satisfies readonly (readonly [LibraryView['picture'], MessageKey])[];
  const MODELS = [
    ['all', 'libraryModelsAll', 'libraryFilterAll'],
    ['with', 'libraryModelsWith', 'libraryKind3d'],
    ['without', 'libraryModelsWithout', 'libraryFilterImages']
  ] as const satisfies readonly (readonly [LibraryView['models'], MessageKey, MessageKey])[];
  const ORDERS = [
    ['updated', 'libraryOrderUpdated', 'librarySortUpdated'],
    ['newest', 'libraryOrderNewest', 'librarySortNewest'],
    ['oldest', 'libraryOrderOldest', 'librarySortOldest'],
    ['mark', 'libraryOrderMark', 'librarySortMark']
  ] as const satisfies readonly (readonly [LibraryView['order'], MessageKey, MessageKey])[];

  const wide = $derived(view.current === 'library');

  function chooseOrder(event: Event & { currentTarget: HTMLSelectElement }) {
    void library.show({ order: event.currentTarget.value as LibraryView['order'] }, t('errorLoad'));
  }

  // Relative times age while nobody touches the page: refresh them every 30 seconds.
  let now = $state(Date.now());
  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 30_000);
    return () => clearInterval(timer);
  });

  // The pictures shown that have no mark yet, when a judge is there to review them.
  const waiting = $derived(system.offers(REVIEW_TASK) ? unreviewed(library.creations) : []);
  const reviewOverBudget = $derived(system.overBudget(REVIEW_TASK));
  let asking = $state(false);

  /** Queues a review of each of those pictures; their marks arrive on the cards one by one. */
  async function reviewWaiting() {
    if (reviewOverBudget || asking) return;
    asking = true;
    const locale = reviewLanguage(language.current, system.schema(REVIEW_TASK));
    const each = waiting.map((one) => reviewParams(one.image, one.request, locale));
    const created = await jobs.createMany(REVIEW_TASK, each, t('errorCreate'), false);
    // Shown at once as "in progress", without waiting for the event stream to say so.
    for (const job of created) library.apply(job, t('errorLoad'));
    asking = false;
  }

  /** Shows a creation in the studio, on its most interesting job. */
  function open(creation: Creation) {
    markOpened(creation.id);
    jobs.show(creation.jobs, jobToOpen(creation)?.id);
    showScene();
  }

  const known = $derived([...jobs.list, ...library.creations.flatMap((creation) => creation.jobs)]);

  function title(creation: Creation): string {
    const origin = originOf(creation);
    return origin ? jobSummary(origin, known) : t('historyNoPrompt');
  }

  async function showMore(button: HTMLButtonElement) {
    if (library.loadingMore) return;
    const count = items.length;
    const currentView = library.view;
    await library.more(t('errorLoad'));
    await tick();
    const focused = document.activeElement;
    if (library.view !== currentView || (focused !== button && focused !== document.body)) return;
    list?.querySelectorAll<HTMLButtonElement>('.lib-item')[count]?.focus();
  }

  async function closeDelete(id: string) {
    deleting = undefined;
    await tick();
    const item = document.getElementById(`lib-title-${id}`);
    const entry = item?.closest('.lib-entry');
    (
      entry?.querySelector<HTMLButtonElement>('.lib-del:not(:disabled)') ??
      list?.querySelector<HTMLButtonElement>('.lib-item') ??
      document.getElementById('library-search')
    )?.focus({ preventScroll: true });
  }

  /** Keeps visibility-triggered paging alongside the explicit button. */
  function nearEnd(element: HTMLElement) {
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) void library.more(t('errorLoad'));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }
</script>

<aside class="panel library">
  <div class="lib-head">
    <div class="seg tiny" role="group" aria-label={t('libraryTabs')}>
      <button
        type="button"
        class:on={panel === 'library'}
        aria-pressed={panel === 'library'}
        onclick={() => (panel = 'library')}
      >
        {t('libraryTitle')}
      </button>
      <button
        type="button"
        class:on={panel === 'history'}
        aria-pressed={panel === 'history'}
        onclick={() => (panel = 'history')}
      >
        {t('historyTitle')}
      </button>
    </div>
    <div class="lib-tools">
      {#if panel === 'library'}
        <button
          type="button"
          class="icon-btn small"
          aria-label={t(grid ? 'libraryList' : 'libraryGrid')}
          title={t(grid ? 'libraryList' : 'libraryGrid')}
          onclick={toggleGrid}
        >
          <Icon name={grid ? 'list' : 'library'} />
        </button>
      {/if}
      <a
        class="icon-btn small"
        id="btn-lib-wide"
        class:on={view.current === 'library'}
        href={view.href(view.current === 'library' ? 'studio' : 'library')}
        aria-label={t(view.current === 'library' ? 'libraryNarrow' : 'libraryWide')}
        title={t(view.current === 'library' ? 'libraryNarrow' : 'libraryWide')}
      >
        <Icon name="wide" />
      </a>
    </div>
  </div>

  <section class="library-content" aria-label={t('libraryTitle')} hidden={panel !== 'library'}>
    <div class="lib-filters">
      <label class="lib-search">
        <Icon name="search" />
        <input
          id="library-search"
          type="search"
          aria-label={t('librarySearchLabel')}
          placeholder={t('librarySearchPlaceholder')}
          bind:value={typed}
          oninput={search}
        />
      </label>
      <div class="lib-row">
        <div class="seg tiny" role="group" aria-label={t('libraryModelsLabel')}>
          {#each MODELS as [value, label, compact] (value)}
            <button
              type="button"
              class:on={library.view.models === value}
              aria-pressed={library.view.models === value}
              aria-label={t(label)}
              title={t(label)}
              onclick={() => void library.show({ models: value }, t('errorLoad'))}
            >
              {t(compact)}
            </button>
          {/each}
        </div>
        <select
          id="lib-sort"
          aria-label={t('libraryOrderLabel')}
          value={library.view.order}
          onchange={chooseOrder}
        >
          {#each ORDERS as [value, label, compact] (value)}
            <option {value} aria-label={t(label)}>{t(wide ? label : compact)}</option>
          {/each}
        </select>
      </div>
      <div class="lib-chips" role="group" aria-label={t('libraryPictureLabel')}>
        {#each PICTURES as [value, label] (value)}
          <button
            type="button"
            class="lib-chip"
            class:on={library.view.picture === value}
            aria-pressed={library.view.picture === value}
            onclick={() => void library.show({ picture: value }, t('errorLoad'))}
          >
            {t(label)}
          </button>
        {/each}
      </div>
      <p class="count num" role="status">
        {#if !library.loaded}
          {t('libraryLoading')}
        {:else if items.length === 0}
          {isNarrowed(library.view) ? t('libraryNoMatch') : t('libraryEmpty')}
        {:else if library.total > items.length}
          {t('libraryCountOf', { count: items.length, total: library.total })}
        {:else}
          {t('libraryCount', { count: items.length })}
        {/if}
      </p>
      <PrototypeImport />
      {#if waiting.length}
        <div class="lib-review-row">
          <TaskModelSelect task={REVIEW_TASK} compact disabled={asking} />
          <button
            class="btn tiny ghost lib-review"
            type="button"
            aria-label={reviewOverBudget
              ? t('modelDoesNotFit')
              : t('libraryReview', { count: waiting.length })}
            onclick={reviewWaiting}
            disabled={reviewOverBudget || asking}
          >
            {reviewOverBudget
              ? t('modelDoesNotFit')
              : t(wide ? 'libraryReview' : 'libraryReviewShort', { count: waiting.length })}
          </button>
        </div>
      {/if}
    </div>

    {#if items.length}
      <ul class="lib-list" data-view={grid ? 'grid' : 'list'} role="list" bind:this={list}>
        {#each items as { day, creation } (creation.id)}
          {@const cover = coverOf(creation)}
          {@const summary = summaryOf(creation)}
          {@const rigged = creation.jobs.some((job) => !!rigOf(job))}
          {@const current = jobs.selected?.creation === creation.id}
          {@const description = title(creation)}
          {@const origin = originOf(creation)}
          {@const tagged =
            summary.models > 0 || rigged || summary.score !== null || summary.working > 0}
          {#if day}<li class="lib-day" role="presentation">{day}</li>{/if}
          <li class="lib-entry">
            <button
              type="button"
              class="lib-item"
              class:on={current}
              aria-current={current ? 'true' : undefined}
              aria-label={description}
              title={description}
              onkeydown={navigate}
              onclick={() => open(creation)}
            >
              <span class="lib-thumb">
                {#if cover}
                  <img src={fileUrl(cover.path)} alt="" loading="lazy" decoding="async" />
                {:else}
                  <span class="hint">{t('libraryNoPicture')}</span>
                {/if}
                {#if seen && !seen.has(creation.id)}<span class="lib-new">
                    {t('libraryNew')}
                  </span>{/if}
                {#if summary.score !== null}
                  <span class="score {verdictOf(summary.score)}" aria-hidden="true">
                    {summary.score}
                  </span>
                {/if}
                {#if summary.models || rigged}
                  <span class="stack" class:rigged>
                    {t(rigged ? 'libraryKindRig' : 'libraryKind3d')}
                  </span>
                {/if}
              </span>
              <span class="lib-meta">
                <span class="lib-title" id={`lib-title-${creation.id}`}>{description}</span>
                {#if tagged}<span class="lib-tags">
                    {#if summary.models > 0}<span class="tag has3d">
                        {t('libraryModels', { count: summary.models })}
                      </span>{/if}
                    {#if rigged}<span class="tag rigged">{t('libraryKindRig')}</span>{/if}
                    {#if summary.score !== null}<span class="tag">
                        {t('libraryScore', { score: summary.score })}
                      </span>{/if}
                    {#if summary.working > 0}<span class="tag">
                        {t('libraryWorking', { count: summary.working })}
                      </span>{/if}
                  </span>{/if}
                <time class="lib-time" datetime={new Date(creation.updated_at).toISOString()}>
                  {formatRelativeTime(creation.updated_at, now, language.current)}
                </time>
              </span>
            </button>
            {#if view.current === 'library' && origin}
              {#if deleting === creation.id}
                <DeleteJob
                  job={origin}
                  confirmImmediately
                  onClose={() => void closeDelete(creation.id)}
                />
              {:else}
                <button
                  class="icon-btn small lib-del"
                  type="button"
                  disabled={summary.working > 0}
                  aria-label={t('deleteCreation')}
                  aria-describedby={`lib-title-${creation.id}`}
                  title={t('deleteAction')}
                  onclick={() => {
                    jobs.show(creation.jobs, undefined);
                    deleting = creation.id;
                  }}
                >
                  <Icon name="delete" />
                </button>
              {/if}
            {/if}
          </li>
        {/each}
      </ul>
      {#if library.total > items.length}
        <footer class="lib-paging">
          <button
            class="btn tiny ghost lib-more"
            type="button"
            aria-label={t('libraryMore')}
            title={t('libraryMore')}
            aria-disabled={library.loadingMore}
            onclick={(event) => void showMore(event.currentTarget)}
            {@attach nearEnd}
          >
            <span class="lib-more-label">{t('libraryMore')}</span>
            {#if library.loadingMore}<span class="pending-ring" aria-hidden="true"></span>
            {:else}<Icon name="chevron" />{/if}
          </button>
        </footer>
      {/if}
    {/if}
  </section>

  <History hidden={panel !== 'history'} {showScene} />
</aside>
