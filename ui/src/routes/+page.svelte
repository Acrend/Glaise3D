<script lang="ts">
  import { onMount, tick, untrack } from 'svelte';
  import EditPanel from '../lib/components/EditPanel.svelte';
  import GenerateDialog from '../lib/components/GenerateDialog.svelte';
  import Header from '../lib/components/Header.svelte';
  import Library from '../lib/components/Library.svelte';
  import MemoryPopover from '../lib/components/MemoryPopover.svelte';
  import ModelsWindow from '../lib/components/ModelsWindow.svelte';
  import MobileNav from '../lib/components/MobileNav.svelte';
  import Stage from '../lib/components/Stage.svelte';
  import type { GenerateFocus } from '../lib/stage/generate-focus';
  import { focusVariantForm } from '../lib/stage/variant-form';
  import { jobs } from '../lib/state/jobs.svelte';
  import { t } from '../lib/state/language.svelte';
  import { system } from '../lib/state/system.svelte';
  import { view } from '../lib/state/view.svelte';

  let dialog: GenerateDialog;
  let dialogOpen = $state(false);
  let editOpen = $state(false);
  let phone = $state(false);
  let libraryPanel = $state<'library' | 'history'>('library');
  let phoneTab = $state<'create' | 'stage'>('stage');
  const wide = $derived(view.current === 'library');
  const current = $derived(wide ? 'library' : phoneTab);
  let previousSelection: string | null = null;

  onMount(() => {
    try {
      editOpen = localStorage.getItem('glaise3d.edit') === 'open';
    } catch {
      // Folding still works for the session when browser storage is disabled.
    }
    const query = matchMedia('(max-width: 980px)');
    const resize = () => (phone = query.matches);
    resize();
    query.addEventListener('change', resize);
    return () => query.removeEventListener('change', resize);
  });

  // Starting a job or selecting another entry from the edit panel returns the phone to the scene.
  $effect(() => {
    const selected = jobs.selectedId;
    if (selected !== previousSelection && untrack(() => phone && phoneTab === 'create')) {
      phoneTab = 'stage';
    }
    previousSelection = selected;
  });

  function showScene() {
    phoneTab = 'stage';
    view.show('studio');
  }

  $effect(() => {
    if (wide) libraryPanel = 'library';
  });

  function showLibrary() {
    libraryPanel = 'library';
    view.show('library');
  }

  function showMobile(tab: 'create' | 'stage' | 'library') {
    if (tab === 'library') showLibrary();
    else {
      phoneTab = tab;
      view.show('studio');
    }
  }

  function setEdit(open: boolean) {
    if (phone) {
      showMobile(open ? 'create' : 'stage');
      return;
    }
    editOpen = open;
    if (open && wide) showScene();
    try {
      localStorage.setItem('glaise3d.edit', open ? 'open' : 'closed');
    } catch {
      // The panel keeps its state in memory.
    }
  }

  async function editVariant() {
    setEdit(true);
    await tick();
    focusVariantForm(document);
  }

  function generate() {
    void dialog.open();
  }

  function continueWith(focus: GenerateFocus) {
    void dialog.open(focus);
  }

  function shortcuts(event: KeyboardEvent) {
    if (
      dialogOpen ||
      document.querySelector('dialog[open]') ||
      system.panel !== null ||
      event.repeat ||
      event.altKey ||
      event.ctrlKey ||
      event.metaKey ||
      (event.target instanceof HTMLElement &&
        event.target.closest('input, textarea, select, [contenteditable="true"]'))
    )
      return;
    if (event.key.toLowerCase() === 'n') {
      event.preventDefault();
      generate();
    } else if (event.key.toLowerCase() === 'e') {
      event.preventDefault();
      setEdit(phone ? current !== 'create' : !editOpen);
    }
  }
</script>

<svelte:window onkeydown={shortcuts} />

<Header
  editOpen={editOpen && !wide}
  generateOpen={dialogOpen}
  {generate}
  edit={() => setEdit(wide || !editOpen)}
  {showScene}
  {showLibrary}
/>

{#if !system.connected}
  <p class="notice" role="status">{t('connectionLost')}</p>
{/if}
{#if jobs.failure && !dialogOpen}
  <p class="notice error-text" role="alert">{jobs.failure}</p>
{/if}

<main
  class="layout"
  data-create={editOpen ? 'open' : 'closed'}
  data-lib={wide ? 'wide' : 'narrow'}
  data-mtab={current}
>
  <EditPanel close={() => setEdit(false)} {generate} />
  <Stage
    active={!wide && (!phone || current === 'stage')}
    {generate}
    edit={editVariant}
    {continueWith}
  />
  <Library {showScene} bind:panel={libraryPanel} />
</main>

<MobileNav {current} select={showMobile} />
<GenerateDialog bind:this={dialog} bind:dialogOpen onCreated={showScene} />

<MemoryPopover />
<ModelsWindow />
