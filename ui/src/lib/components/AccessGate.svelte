<script lang="ts">
  // The whole screen while this browser has no session and the control plane asks for the
  // token (ADR 0027). The token is sent once; the session that comes back is a cookie the
  // browser keeps by itself, and the token is never stored.
  import { onMount } from 'svelte';
  import { api } from '../api/client';
  import { access } from '../state/access.svelte';
  import { t } from '../state/language.svelte';
  import BrandMark from './BrandMark.svelte';

  let token = $state('');
  let error = $state('');
  let busy = $state(false);
  let field: HTMLInputElement;

  onMount(() => field.focus());

  async function submit(event: SubmitEvent) {
    event.preventDefault();
    // The control plane trims the token it was given: a pasted space must not make it wrong.
    const given = token.trim();
    if (busy || given === '') return;
    busy = true;
    error = '';
    try {
      const entry = await api.enter(given, t('errorLoad'));
      if (entry.outcome === 'granted') {
        token = '';
        access.enter();
        return;
      }
      error =
        entry.outcome === 'wrong'
          ? t('accessWrong')
          : t('accessWaiting', { minutes: Math.ceil(entry.seconds / 60) });
      field.select();
    } catch (failure) {
      error = failure instanceof Error ? failure.message : t('errorLoad');
    } finally {
      busy = false;
    }
  }
</script>

<main class="access-gate">
  <form class="access-card" aria-labelledby="access-title" onsubmit={submit}>
    <div class="brand">
      <BrandMark />
      <h1 class="brand-name" id="access-title">{t('brandName')}</h1>
    </div>
    <p class="hint">{t('accessPrompt')}</p>
    <div class="field">
      <label class="label" for="access-token">{t('accessToken')}</label>
      <input
        id="access-token"
        type="password"
        autocomplete="current-password"
        spellcheck="false"
        required
        aria-invalid={error !== ''}
        aria-describedby="access-error"
        bind:value={token}
        bind:this={field}
      />
      <p class="hint error-text" id="access-error" role="alert">{error}</p>
    </div>
    <button class="btn primary" type="submit" disabled={busy}>{t('accessEnter')}</button>
  </form>
</main>

<style>
  .access-gate {
    flex: 1;
    display: grid;
    place-items: center;
    padding: 16px;
    overflow: auto;
  }
  .access-card {
    width: min(380px, 100%);
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 28px;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: var(--r-card);
    box-shadow: var(--shadow);
    animation: rise 0.18s cubic-bezier(0.2, 0.8, 0.2, 1);
  }
  .brand h1 {
    font-weight: 560;
  }
  input {
    width: 100%;
    background: var(--surface-2);
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    padding: 9px 11px;
  }
  input[aria-invalid='true'] {
    border-color: var(--danger);
  }
  .btn {
    flex: none;
  }
</style>
