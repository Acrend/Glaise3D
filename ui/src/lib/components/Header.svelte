<script lang="ts">
  import { jobs } from '../state/jobs.svelte';
  import { system } from '../state/system.svelte';
  import { t } from '../state/language.svelte';
  import DemoBadge from './DemoBadge.svelte';
  import Icon from './Icon.svelte';
  import JobActivity from './JobActivity.svelte';
  import MemoryMeters from './MemoryMeters.svelte';
  import ThemeMenu from './ThemeMenu.svelte';
  import ViewSwitch from './ViewSwitch.svelte';
  import WorkerPill from './WorkerPill.svelte';

  let {
    editOpen,
    generateOpen,
    generate,
    edit,
    showScene,
    showLibrary
  }: {
    editOpen: boolean;
    generateOpen: boolean;
    generate: () => void;
    edit: () => void;
    showScene: () => void;
    showLibrary: () => void;
  } = $props();
  const waiting = $derived(jobs.list.filter((job) => job.state === 'queued'));
  // A chip names the model of a stage: a worker that has none (assembly) gets no chip. One
  // that was never reached has no manifest yet and keeps its chip, shown as offline.
  const withModel = $derived(
    system.workers.filter((worker) => !worker.manifest || worker.manifest.models.length > 0)
  );
  const activity = $derived(jobs.list.find((job) => job.state === 'running') ?? waiting.at(-1));
</script>

<header class="topbar" data-busy={activity ? '1' : '0'}>
  <div class="brand">
    <svg class="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="9" fill="var(--accent)" />
      <path
        stroke="var(--accent-ink)"
        stroke-width="2"
        d="M16 6l8 4.5v9L16 24l-8-4.5v-9zM8 10.5l8 4.5 8-4.5M16 15v9"
      />
    </svg>
    <span class="brand-name">{t('brandName')}</span>
    <span class="brand-sub">{t('brandSubtitle')}</span>
    {#if system.mode === 'demo'}<DemoBadge />{/if}
  </div>
  <button
    id="btn-generate"
    class="btn tiny gen-btn"
    class:on={generateOpen}
    type="button"
    aria-label={t('generate')}
    aria-haspopup="dialog"
    aria-keyshortcuts="N"
    onclick={generate}
  >
    <Icon name="plus" />{t('generate')}
  </button>
  <button
    class="btn tiny ghost edit-btn"
    class:on={editOpen}
    type="button"
    aria-expanded={editOpen}
    aria-controls="panel-edit"
    aria-keyshortcuts="E"
    onclick={edit}
  >
    <Icon name="edit" />{t('edit')}
  </button>

  {#if activity}
    {@const active = activity}
    {#key active.id}
      <JobActivity
        job={active}
        queued={active.state === 'queued' && waiting.length === 1 ? 0 : waiting.length}
        onOpen={() => {
          jobs.select(active.id);
          showScene();
        }}
      />
    {/key}
  {/if}

  <div class="sys">
    <ul class="workers" aria-label={t('workersLabel')}>
      {#each withModel as worker (worker.name)}<WorkerPill {worker} />{/each}
    </ul>
    <MemoryMeters />
  </div>

  <div class="top-actions">
    <ViewSwitch {showScene} {showLibrary} />
    <button
      class="icon-btn compact-memory"
      type="button"
      aria-label={t('memoryPanel')}
      aria-haspopup="dialog"
      aria-expanded={system.panel === 'memory'}
      aria-controls="memory-dialog"
      onclick={() => system.openPanel('memory')}
    >
      <Icon name="memory" />
    </button>
    <button
      id="btn-models"
      class="icon-btn"
      type="button"
      aria-label={t('modelsTitle')}
      aria-haspopup="dialog"
      aria-expanded={system.panel === 'models'}
      aria-controls="models-dialog"
      title={t('modelsTitle')}
      onclick={() => system.openPanel('models')}
    >
      <Icon name="download" />
    </button>
    <ThemeMenu />
    {#if system.version}<span class="version num">
        {t('versionLabel', { version: system.version })}
      </span>{/if}
  </div>
</header>

<style>
  .compact-memory {
    display: none;
  }
  .icon-btn[aria-expanded='true'] {
    color: var(--accent);
    border-color: var(--accent);
  }
  /* The version gives its place to the names of the chips on an ordinary laptop screen. */
  @media (max-width: 1500px) {
    .version {
      display: none;
    }
  }
  @media (max-width: 980px) {
    .compact-memory {
      display: inline-flex;
      justify-content: center;
    }
  }
  @media (min-width: 981px) and (max-width: 1180px) {
    .topbar[data-busy='1'] .compact-memory {
      display: inline-flex;
    }
  }
  @media (max-width: 460px) {
    .topbar,
    .brand {
      gap: 6px;
    }
    .top-actions {
      gap: 4px;
    }
    .top-actions .icon-btn {
      width: 34px;
      min-width: 34px;
      height: 36px;
    }
    .topbar[data-busy='1'] {
      gap: 5px;
    }
  }
</style>
