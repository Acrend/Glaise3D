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
    <p class="gate-lead">{t('accessPrompt')}</p>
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
    min-height: 0;
    padding: max(var(--space-4), env(safe-area-inset-top)) var(--space-4)
      max(var(--space-4), env(safe-area-inset-bottom));
    overflow: auto;
    background: radial-gradient(120% 90% at 50% 30%, var(--stage-a), var(--stage-b));
  }
  .access-card {
    width: min(26rem, 100%);
    display: flex;
    flex-direction: column;
    gap: var(--space-4);
    padding: clamp(1rem, 5vw, 2rem);
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: var(--r-card);
    box-shadow: var(--shadow);
    animation: rise 0.18s cubic-bezier(0.2, 0.8, 0.2, 1);
  }
  .gate-lead {
    color: var(--muted);
    font-size: 0.9375rem;
  }
  input {
    min-height: 42px;
    font-size: 1rem;
  }
  .access-card #access-error {
    display: block;
    min-height: 2lh;
  }
  input[aria-invalid='true'] {
    border-color: var(--danger);
  }
  .btn {
    flex: none;
  }
</style>
