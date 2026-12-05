<script lang="ts">
  import { fileUrl } from '../api/client';
  import type { Creation } from '../api/types';
  import { formatRelativeTime } from '../format';
  import { jobSummary } from '../labels';
  import { coverOf, jobToOpen, originOf, summaryOf } from '../library/creations';
  import { jobs } from '../state/jobs.svelte';
  import { language, t } from '../state/language.svelte';
  import { library } from '../state/library.svelte';
  import { view } from '../state/view.svelte';

  /** How long the hand must rest before a search is sent: one request per word, not per letter. */
  const SEARCH_DELAY_MS = 250;

  let typed = $state(library.search);
  let pending: ReturnType<typeof setTimeout> | undefined;

  function search() {
    clearTimeout(pending);
    pending = setTimeout(() => void library.setSearch(typed, t('errorLoad')), SEARCH_DELAY_MS);
  }

  // Relative times age while nobody touches the page: refresh them every 30 seconds.
  let now = $state(Date.now());
  $effect(() => {
    const timer = setInterval(() => (now = Date.now()), 30_000);
    return () => clearInterval(timer);
  });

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

  <!-- Announced when it changes: a search gives no other sign that it has been answered. -->
  <p class="hint" role="status">
    {#if !library.loaded}
      {t('libraryLoading')}
    {:else if library.creations.length === 0}
      {library.search.trim() === '' ? t('libraryEmpty') : t('libraryNoMatch')}
    {:else}
      {t('libraryCount', { count: library.creations.length })}
    {/if}
  </p>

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
    flex-wrap: wrap;
    align-items: end;
    justify-content: space-between;
    gap: var(--space-3) var(--space-5);
  }

  .search {
    flex: 0 1 22rem;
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
