<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Creation } from '../api/types';
  import { formatRelativeTime } from '../format';
  import { REVIEW_TASK, reviewParams } from '../jobs/params';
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
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { library } from '../state/library.svelte';
  import { system } from '../state/system.svelte';
  import { view } from '../state/view.svelte';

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

  // The choices of the three lists, with the words for each.
  const PICTURES = [
    ['all', 'libraryPictureAll'],
    ['generated', 'libraryPictureGenerated'],
    ['brought', 'libraryPictureBrought']
  ] as const satisfies readonly (readonly [LibraryView['picture'], MessageKey])[];
  const MODELS = [
    ['all', 'libraryModelsAll'],
    ['with', 'libraryModelsWith'],
    ['without', 'libraryModelsWithout']
  ] as const satisfies readonly (readonly [LibraryView['models'], MessageKey])[];
  const ORDERS = [
    ['updated', 'libraryOrderUpdated'],
    ['newest', 'libraryOrderNewest'],
    ['oldest', 'libraryOrderOldest'],
    ['mark', 'libraryOrderMark']
  ] as const satisfies readonly (readonly [LibraryView['order'], MessageKey])[];

  /** A list changed: read its value back as the keyword it holds. */
  function choose<Key extends 'picture' | 'models' | 'order'>(key: Key) {
    return (event: Event & { currentTarget: HTMLSelectElement }) =>
      void library.show(
        { [key]: event.currentTarget.value } as Pick<LibraryView, Key>,
        t('errorLoad')
      );
  }

  // Relative times age while nobody touches the page: refresh them every 30 seconds.
  let now = $state(Date.now());
  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 30_000);
    return () => clearInterval(timer);
  });

  // The pictures shown that have no mark yet, when a judge is there to review them.
  const waiting = $derived(system.offers(REVIEW_TASK) ? unreviewed(library.creations) : []);
  let asking = $state(false);

  /** Queues a review of each of those pictures; their marks arrive on the cards one by one. */
  async function reviewWaiting() {
    if (asking) return;
    asking = true;
    const each = waiting.map((one) => reviewParams(one.image, one.request, language.current));
    const created = await jobs.createMany(REVIEW_TASK, each, t('errorCreate'), false);
    // Shown at once as "in progress", without waiting for the event stream to say so.
    for (const job of created) library.apply(job, t('errorLoad'));
    asking = false;
  }

  /** Shows a creation in the studio, on its most interesting job. */
  function open(creation: Creation) {
    jobs.show(creation.jobs, jobToOpen(creation)?.id);
    view.show('studio');
  }

  function title(creation: Creation): string {
    const origin = originOf(creation);
    return origin ? jobSummary(origin, creation.jobs) : t('historyNoPrompt');
  }
</script>

<section class="panel" aria-labelledby="library-title">
  <div class="head">
    <h2 id="library-title">{t('libraryTitle')}</h2>
    <div class="controls">
      <div>
        <label for="library-picture">{t('libraryPictureLabel')}</label>
        <select id="library-picture" value={library.view.picture} onchange={choose('picture')}>
          {#each PICTURES as [value, label] (value)}
            <option {value}>{t(label)}</option>
          {/each}
        </select>
      </div>
      <div>
        <label for="library-models">{t('libraryModelsLabel')}</label>
        <select id="library-models" value={library.view.models} onchange={choose('models')}>
          {#each MODELS as [value, label] (value)}
            <option {value}>{t(label)}</option>
          {/each}
        </select>
      </div>
      <div>
        <label for="library-order">{t('libraryOrderLabel')}</label>
        <select id="library-order" value={library.view.order} onchange={choose('order')}>
          {#each ORDERS as [value, label] (value)}
            <option {value}>{t(label)}</option>
          {/each}
        </select>
      </div>
      <div class="search">
        <label for="library-search">{t('librarySearchLabel')}</label>
        <input
          id="library-search"
          type="search"
          placeholder={t('librarySearchPlaceholder')}
          bind:value={typed}
          oninput={search}
        />
      </div>
    </div>
  </div>

  <!-- Announced when it changes: a search gives no other sign that it has been answered. -->
  <p class="hint" role="status">
    {#if !library.loaded}
      {t('libraryLoading')}
    {:else if library.creations.length === 0}
      {isNarrowed(library.view) ? t('libraryNoMatch') : t('libraryEmpty')}
    {:else}
      {t('libraryCount', { count: library.creations.length })}
    {/if}
  </p>

  {#if waiting.length > 0}
    <div>
      <button class="button" type="button" onclick={reviewWaiting} disabled={asking}>
        {t('libraryReview', { count: waiting.length })}
      </button>
    </div>
  {/if}

  {#if library.creations.length > 0}
    <ul class="grid">
      {#each library.creations as creation (creation.id)}
        {@const cover = coverOf(creation)}
        {@const summary = summaryOf(creation)}
        <li>
          <button type="button" class="card" onclick={() => open(creation)}>
            <span class="cover">
              {#if cover}
                <!-- Decorative: the title below says what it is. -->
                <img src={fileUrl(cover.path)} alt="" loading="lazy" decoding="async" />
              {:else}
                <span class="hint">{t('libraryNoPicture')}</span>
              {/if}
            </span>
            <span class="title">{title(creation)}</span>
            <span class="facts">
              <span>{t('libraryModels', { count: summary.models })}</span>
              {#if summary.score !== null}
                <span>{t('libraryScore', { score: summary.score })}</span>
              {/if}
              {#if summary.working > 0}
                <span class="working">{t('libraryWorking', { count: summary.working })}</span>
              {/if}
            </span>
            <time datetime={new Date(creation.updated_at).toISOString()}>
              {formatRelativeTime(creation.updated_at, now, language.current)}
            </time>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</section>

<style>
  .head {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
  }

  .controls {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: var(--space-3);
    min-width: 0;
  }

  .controls select {
    width: auto;
    max-width: 100%;
  }

  .search {
    flex: 1 1 16rem;
    min-width: 0;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(9rem, 1fr));
    gap: var(--space-3);
  }

  .card {
    display: flex;
    flex-direction: column;
    gap: var(--space-1);
    width: 100%;
    height: 100%;
    padding: var(--space-2);
    background: var(--surface-raised);
    border: 1px solid var(--border);
    border-radius: var(--radius-small);
    text-align: left;
    cursor: pointer;
  }

  .card:hover {
    border-color: var(--text-muted);
  }

  /* A square frame whatever the picture: portrait and landscape line up in the grid. */
  .cover {
    display: grid;
    place-items: center;
    aspect-ratio: 1;
    margin-bottom: var(--space-1);
    background: var(--surface-input);
    border-radius: var(--radius-small);
    overflow: hidden;
  }

  .cover img {
    width: 100%;
    height: 100%;
    object-fit: contain;
  }

  .title {
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    overflow-wrap: anywhere;
    font-weight: 600;
  }

  .facts {
    display: flex;
    flex-wrap: wrap;
    gap: 0 var(--space-3);
    font-size: 0.8125rem;
    color: var(--text-muted);
  }

  .working {
    color: var(--warn);
  }

  time {
    margin-top: auto;
    font-size: 0.8125rem;
    color: var(--text-muted);
  }
</style>
