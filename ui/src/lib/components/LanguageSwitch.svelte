<script lang="ts">
  import { LANGUAGES } from '../i18n';
  import { language, t } from '../state/language.svelte';

  // Each language is named in itself, so it can be found even when the interface is unreadable to you.
  const NAMES = { en: 'English', fr: 'Français' } as const;
</script>

<div class="switch" role="group" aria-label={t('languageLabel')}>
  {#each LANGUAGES as code (code)}
    <button
      type="button"
      lang={code}
      aria-pressed={language.current === code}
      onclick={() => language.set(code)}
    >
      {NAMES[code]}
    </button>
  {/each}
</div>

<style>
  .switch {
    display: inline-flex;
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-small);
    overflow: hidden;
  }

  button {
    padding: var(--space-1) var(--space-3);
    background: transparent;
    border: 0;
    font-size: 0.8125rem;
    cursor: pointer;
  }

  button[aria-pressed='true'] {
    background: var(--accent);
    color: var(--on-accent);
    font-weight: 700;
  }

  button:focus-visible {
    outline-offset: -2px;
  }
</style>
