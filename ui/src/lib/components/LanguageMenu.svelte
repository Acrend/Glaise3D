<script lang="ts">
  import { tick } from 'svelte';
  import { catalogues, LANGUAGES, type Language } from '../i18n';
  import { language, t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  const id = $props.id();
  let open = $state(false);
  let picker: HTMLDivElement;
  let trigger: HTMLButtonElement;
  let menu: HTMLDivElement;

  function outside(event: MouseEvent | FocusEvent) {
    const target = event instanceof FocusEvent ? event.relatedTarget : event.target;
    if (open && (!(target instanceof Node) || !picker.contains(target))) open = false;
  }

  function options() {
    return [...menu.querySelectorAll<HTMLButtonElement>('button')];
  }

  async function show(index = LANGUAGES.indexOf(language.current)) {
    open = true;
    await tick();
    options().at(index)?.focus();
  }

  function close() {
    open = false;
    trigger.focus();
  }

  function choose(code: Language) {
    language.set(code);
    close();
  }

  function keyboard(event: KeyboardEvent) {
    if (!picker.contains(document.activeElement)) return;
    if (!open) {
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
      event.preventDefault();
      void show(event.key === 'ArrowDown' ? 0 : -1);
      return;
    }
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
      return;
    }
    const items = options();
    const current = items.findIndex((item) => item === document.activeElement);
    let next: number;
    switch (event.key) {
      case 'ArrowDown':
        next = (current + 1) % items.length;
        break;
      case 'ArrowUp':
        next = current <= 0 ? items.length - 1 : current - 1;
        break;
      case 'Home':
        next = 0;
        break;
      case 'End':
        next = items.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    items[next]?.focus();
  }
</script>

<svelte:window onclick={outside} onkeydown={keyboard} />

<div class="language-picker" bind:this={picker} onfocusout={outside}>
  <button
    class="chip language-trigger"
    type="button"
    bind:this={trigger}
    aria-label={t('languageMenuLabel', { language: t('languageName') })}
    aria-haspopup="menu"
    aria-expanded={open}
    aria-controls={id}
    onclick={() => (open ? close() : void show())}
  >
    <span>{t('languageName')}</span>
    <Icon name="chevron" />
  </button>
  <div
    class="language-menu"
    {id}
    bind:this={menu}
    role="menu"
    aria-label={t('languageLabel')}
    hidden={!open}
  >
    {#each LANGUAGES as code (code)}
      <button
        type="button"
        role="menuitemradio"
        aria-checked={language.current === code}
        lang={code}
        tabindex="-1"
        onclick={() => choose(code)}
      >
        <span>{catalogues[code].languageName}</span>
        {#if language.current === code}<Icon name="check" />{/if}
      </button>
    {/each}
  </div>
</div>

<style>
  .language-picker {
    position: relative;
  }
  .language-trigger {
    color: var(--text);
    font-size: 0.78125rem;
    font-weight: 600;
    gap: 5px;
  }
  .language-trigger :global(svg) {
    width: 13px;
    height: 13px;
    color: var(--muted);
  }
  .language-trigger[aria-expanded='true'] {
    border-color: var(--accent);
  }
  .language-trigger > span {
    overflow: hidden;
    max-width: 8rem;
    text-overflow: ellipsis;
  }
  .language-menu {
    position: absolute;
    top: calc(100% + 10px);
    right: 0;
    z-index: 30;
    display: grid;
    gap: 4px;
    min-width: 10rem;
    max-width: min(16rem, calc(100vw - 16px));
    max-height: calc(100dvh - 68px);
    overflow: auto;
    padding: 8px;
    border: 1px solid var(--line);
    border-radius: calc(14px * var(--r));
    background: var(--surface);
    box-shadow: var(--shadow);
    animation: rise 0.18s cubic-bezier(0.2, 0.8, 0.2, 1);
  }
  .language-menu button {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 7px 8px;
    border: 1px solid var(--line);
    border-radius: calc(8px * var(--r));
    background: var(--surface-2);
    color: var(--text);
    text-align: left;
    font-size: 0.78125rem;
    font-weight: 600;
    overflow-wrap: anywhere;
    transition:
      border-color 0.15s,
      background 0.15s;
  }
  .language-menu button:hover {
    border-color: var(--line-strong);
  }
  .language-menu button[aria-checked='true'] {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .language-menu button :global(svg) {
    width: 14px;
    height: 14px;
    color: var(--accent);
  }
  @media (max-width: 980px) {
    .language-trigger {
      height: 36px;
    }
    .language-menu {
      top: calc(100% + 8px);
      max-height: calc(100dvh - var(--phone-menu-offset, 58px) - 8px);
    }
  }
  @media (max-width: 460px) {
    .language-trigger {
      padding: 0 8px;
      gap: 3px;
    }
    .language-trigger > span {
      max-width: 4.5rem;
    }
    .language-trigger :global(svg) {
      width: 11px;
      height: 11px;
    }
  }
</style>
