<script lang="ts">
  import { api } from '../api/client';
  import { access } from '../state/access.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import { CUSTOM, SKINS, theme, THEMES } from '../state/theme.svelte';
  import { deriveTokens, exportPalette, importPalette, type CustomPalette } from '../theme/custom';

  const name = $derived(
    theme.current === CUSTOM
      ? t('themeCustom')
      : t(`theme${THEMES.find(([id]) => id === theme.current)?.[1] ?? 'Atelier'}`)
  );
  const tone = $derived(
    theme.current === CUSTOM
      ? t(theme.custom.base === 'dark' ? 'toneCustomDark' : 'toneCustomLight')
      : t(`tone${THEMES.find(([id]) => id === theme.current)?.[1] ?? 'Atelier'}`)
  );
  let editing = $state(false);
  let shared = $state('');
  let importFailed = $state(false);
  let grid: HTMLDivElement;

  const FIELDS = [
    ['bg', 'customBackground'],
    ['surface', 'customSurface'],
    ['text', 'customText'],
    ['accent', 'customAccent'],
    ['info', 'customInfo']
  ] as const;

  function change(key: keyof CustomPalette, value: string) {
    theme.setCustom({ ...theme.custom, [key]: value });
  }

  function openEditor() {
    editing = true;
    shared = exportPalette(theme.custom);
    importFailed = false;
    theme.set(CUSTOM);
  }

  function reset() {
    theme.resetCustom();
    shared = exportPalette(theme.custom);
    importFailed = false;
  }

  function load() {
    const palette = importPalette(shared);
    importFailed = palette === null;
    if (palette) theme.setCustom(palette);
  }

  // The preview of the custom swatch is drawn from its own derived tokens.
  const customTokens = $derived(deriveTokens(theme.custom));

  // Arrow keys move between the swatches of the grid; Home and End jump to the ends.
  function arrows(event: KeyboardEvent) {
    const keys = ['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp', 'Home', 'End'];
    if (!keys.includes(event.key)) return;
    const items = [...grid.querySelectorAll<HTMLButtonElement>('button')];
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    if (at < 0) return;
    const columns = Math.max(1, getComputedStyle(grid).gridTemplateColumns.split(' ').length);
    const step: Record<string, number> = {
      ArrowRight: 1,
      ArrowLeft: -1,
      ArrowDown: columns,
      ArrowUp: -columns
    };
    const next =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? items.length - 1
          : Math.max(0, Math.min(items.length - 1, at + (step[event.key] ?? 0)));
    event.preventDefault();
    items[next]?.focus();
  }
  let open = $state(false);
  let picker: HTMLDivElement;
  let trigger: HTMLButtonElement;

  function outside(event: MouseEvent) {
    if (open && event.target instanceof Node && !picker.contains(event.target)) open = false;
  }

  // Only the control plane can forget the session: the cookie is out of reach of the page.
  async function lock() {
    open = false;
    try {
      await api.leave(t('errorLoad'));
      access.lock();
    } catch (error) {
      jobs.fail(error, t('errorLoad'));
    }
  }

  function escape(event: KeyboardEvent) {
    if (!open || event.key !== 'Escape') return;
    open = false;
    trigger.focus();
  }
</script>

<svelte:window onclick={outside} onkeydown={escape} />

<div class="theme-picker" bind:this={picker}>
  <button
    type="button"
    class="chip"
    id="btn-theme"
    bind:this={trigger}
    aria-label={t('themePalette')}
    title={t('themePalette')}
    aria-expanded={open}
    aria-controls="theme-menu"
    onclick={() => (open = !open)}
  >
    <span class="swatch"></span><span id="theme-name">{name}</span>
  </button>
  <div class="theme-menu" id="theme-menu" hidden={!open}>
    <h4>{t('themeSkin')}</h4>
    <div class="skins">
      {#each SKINS as id (id)}
        <button
          type="button"
          class="skin-opt"
          class:on={theme.skin === id}
          aria-pressed={theme.skin === id}
          onclick={() => theme.setSkin(id)}
        >
          <span class="skin-ico" data-skin-ico={id}><i></i><i></i></span>
          <span>
            {t(id === 'atelier' ? 'skinAtelier' : id === 'planche' ? 'skinPlanche' : 'skinGalet')}
            <small>
              {t(
                id === 'atelier'
                  ? 'skinAtelierTone'
                  : id === 'planche'
                    ? 'skinPlancheTone'
                    : 'skinGaletTone'
              )}
            </small>
          </span>
        </button>
      {/each}
    </div>
    <h4>{t('themePalette')}</h4>
    <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
    <div
      class="palette-grid"
      bind:this={grid}
      role="group"
      aria-label={t('themePalette')}
      onkeydown={arrows}
    >
      {#each THEMES as [id, label] (id)}
        <button
          type="button"
          class="palette-opt"
          class:on={theme.current === id}
          aria-pressed={theme.current === id}
          title={t(`theme${label}`)}
          aria-label={t(`theme${label}`)}
          onclick={() => theme.set(id)}
        >
          <span class="swatch" data-theme={id}></span>
          <span class="palette-name">{t(`theme${label}`)}</span>
        </button>
      {/each}
      <button
        type="button"
        class="palette-opt"
        class:on={theme.current === CUSTOM}
        aria-pressed={theme.current === CUSTOM}
        title={t('themeCustom')}
        aria-label={t('themeCustom')}
        onclick={openEditor}
      >
        <span
          class="swatch swatch-custom"
          style:--surface={customTokens['--surface'] ?? ''}
          style:--accent={customTokens['--accent'] ?? ''}
          style:--c-image={customTokens['--info'] ?? ''}
        ></span>
        <span class="palette-name">{t('themeCustom')}</span>
      </button>
    </div>
    <p class="palette-current" aria-live="polite">
      <b>{name}</b>
      <small>{tone}</small>
    </p>
    {#if editing || theme.current === CUSTOM}
      <div class="custom-editor">
        <h4>{t('themeCustom')}</h4>
        <div class="custom-base" role="group" aria-label={t('customBase')}>
          {#each ['dark', 'light'] as const as base (base)}
            <button
              type="button"
              class="skin-opt"
              class:on={theme.custom.base === base}
              aria-pressed={theme.custom.base === base}
              onclick={() => change('base', base)}
            >
              {t(base === 'dark' ? 'customDark' : 'customLight')}
            </button>
          {/each}
        </div>
        {#each FIELDS as [key, label] (key)}
          <label class="custom-field">
            <input
              type="color"
              value={theme.custom[key]}
              oninput={(event) => change(key, event.currentTarget.value)}
            />
            <span>{t(label)}</span>
            <code class="num">{theme.custom[key]}</code>
          </label>
        {/each}
        <label class="custom-share">
          <span>{t('customShare')}</span>
          <textarea
            rows="3"
            spellcheck="false"
            bind:value={shared}
            aria-invalid={importFailed}
            oninput={() => (importFailed = false)}></textarea>
        </label>
        {#if importFailed}<p class="custom-error" role="alert">{t('customImportFailed')}</p>{/if}
        <div class="custom-actions">
          <button type="button" class="btn tiny ghost" onclick={load}>{t('customImport')}</button>
          <button
            type="button"
            class="btn tiny ghost"
            onclick={() => (shared = exportPalette(theme.custom))}
          >
            {t('customExport')}
          </button>
          <button type="button" class="btn tiny ghost" onclick={reset}>{t('customReset')}</button>
        </div>
      </div>
    {/if}
    {#if system.version}
      <p class="version num">{t('versionLabel', { version: system.version })}</p>
    {/if}
    {#if access.required}
      <button type="button" class="lock-opt" onclick={lock}>{t('accessLock')}</button>
    {/if}
  </div>
</div>
