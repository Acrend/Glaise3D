<script lang="ts">
  import { api } from '../api/client';
  import { access } from '../state/access.svelte';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import { SKINS, theme, THEMES } from '../state/theme.svelte';

  const name = $derived(THEMES.find(([id]) => id === theme.current)?.[1] ?? 'Atelier');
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
    <span class="swatch"></span><span id="theme-name">{t(`theme${name}`)}</span>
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
    {#each THEMES as [id, label] (id)}
      <button
        type="button"
        class="theme-opt"
        class:on={theme.current === id}
        aria-pressed={theme.current === id}
        onclick={() => theme.set(id)}
      >
        <span class="swatch" data-theme={id}></span>
        <span>{t(`theme${label}`)}<small>{t(`tone${label}`)}</small></span>
      </button>
    {/each}
    {#if system.version}
      <p class="version num">{t('versionLabel', { version: system.version })}</p>
    {/if}
    {#if access.required}
      <button type="button" class="lock-opt" onclick={lock}>{t('accessLock')}</button>
    {/if}
  </div>
</div>
