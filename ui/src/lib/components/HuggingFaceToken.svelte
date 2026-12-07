<script lang="ts">
  import { onMount, tick } from 'svelte';
  import type { ModelDescriptor } from '../api/types';
  import { huggingFace, validToken } from '../state/hugging-face.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  const TOKENS_PAGE = 'https://huggingface.co/settings/tokens';

  let token = $state('');
  let shown = $state(false);
  let busy = $state(false);
  let message = $state('');
  let failure = $state('');
  let section = $state<HTMLElement>();
  let field = $state<HTMLInputElement>();

  const source = $derived(huggingFace.state?.source);
  const stateLabel = $derived(
    source === 'interface'
      ? 'hfStateInterface'
      : source === 'environment'
        ? 'hfStateEnvironment'
        : 'hfStateNone'
  );
  // Each page once, whichever worker or variant points to it.
  const gated = $derived.by(() => {
    const pages = new Map<string, ModelDescriptor>();
    for (const worker of system.workers)
      for (const model of worker.manifest?.models ?? [])
        if (model.access_url && !pages.has(model.access_url)) pages.set(model.access_url, model);
    return [...pages];
  });

  onMount(() => {
    huggingFace.load(t('hfFailed')).catch((error: unknown) => {
      failure = error instanceof Error ? error.message : t('hfFailed');
    });
  });

  // A failed download asks for this section: bring it into view, ready to type in.
  let seen = huggingFace.revealed;
  $effect(() => {
    if (huggingFace.revealed === seen) return;
    seen = huggingFace.revealed;
    void tick().then(() => {
      section?.scrollIntoView({ block: 'center' });
      field?.focus({ preventScroll: true });
    });
  });

  async function run(action: () => Promise<void>, done: string) {
    busy = true;
    message = '';
    failure = '';
    try {
      await action();
      message = done;
    } catch (error) {
      failure = error instanceof Error ? error.message : t('hfFailed');
    } finally {
      busy = false;
    }
  }

  async function save(event: SubmitEvent) {
    event.preventDefault();
    const entered = token.trim();
    if (!validToken(entered)) {
      message = '';
      failure = t('hfInvalid');
      return;
    }
    await run(async () => {
      await huggingFace.save(entered, t('hfFailed'));
      token = '';
    }, t('hfSaved'));
  }

  const remove = () => run(() => huggingFace.remove(t('hfFailed')), t('hfRemoved'));
</script>

<section class="hf" bind:this={section} aria-labelledby="hf-title">
  <details bind:open={huggingFace.open}>
    <summary>
      <h3 id="hf-title">{t('hfTitle')}</h3>
      {#if huggingFace.state}<small class="state" data-source={source ?? 'none'}>
          {t(stateLabel)}
        </small>{/if}
    </summary>

    <div class="body">
      <p>{t('hfIntro')}</p>
      <ol>
        <li>
          {t('hfStep1')}
          {#if gated.length}
            <span class="models-intro">{t('hfStep1Models')}</span>
            <ul>
              {#each gated as [url, model] (url)}
                <li>
                  <a href={url} target="_blank" rel="noopener noreferrer">{model.title}</a>
                </li>
              {/each}
            </ul>
          {/if}
        </li>
        <li>
          {t('hfStep2')}
          <a href={TOKENS_PAGE} target="_blank" rel="noopener noreferrer">
            huggingface.co/settings/tokens
          </a>
        </li>
        <li>{t('hfStep3')}</li>
      </ol>

      <form onsubmit={save}>
        <div class="field">
          <label class="label" for="hf-token">{t('hfTokenLabel')}</label>
          <div class="entry">
            <input
              id="hf-token"
              type={shown ? 'text' : 'password'}
              autocomplete="off"
              spellcheck="false"
              bind:value={token}
              bind:this={field}
            />
            <button
              class="btn tiny ghost"
              type="button"
              aria-pressed={shown}
              onclick={() => (shown = !shown)}
            >
              {shown ? t('hfHide') : t('hfShow')}
            </button>
          </div>
        </div>
        <div class="actions">
          <button class="btn tiny primary" type="submit" disabled={busy || token.trim() === ''}>
            {t('hfSave')}
          </button>
          {#if source === 'interface'}
            <button class="btn tiny ghost danger" type="button" disabled={busy} onclick={remove}>
              {t('hfRemove')}
            </button>
          {/if}
        </div>
        <p class="hint" role="status">{message}</p>
        <p class="hint error-text" role="alert">{failure}</p>
      </form>

      <p class="where">{t('hfWhere')}</p>
    </div>
  </details>
</section>

<style>
  .hf {
    border: 1px solid var(--line);
    border-radius: calc(12px * var(--r));
    background: var(--surface-2);
  }
  summary {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 2px 10px;
    padding: 11px 14px;
    cursor: pointer;
  }
  summary h3 {
    font-size: 0.96875rem;
    font-weight: 800;
    letter-spacing: -0.01em;
  }
  .state {
    color: var(--muted);
    font-size: 0.78125rem;
  }
  .state[data-source='interface'],
  .state[data-source='environment'] {
    color: var(--ok);
  }
  .body {
    display: grid;
    gap: 10px;
    padding: 0 14px 14px;
    font-size: 0.8125rem;
    line-height: 1.5;
  }
  ol {
    display: grid;
    gap: 6px;
    margin: 0;
    padding-inline-start: 1.4em;
  }
  ul {
    margin: 4px 0 0;
    padding-inline-start: 1.2em;
  }
  .models-intro {
    display: block;
    margin-top: 4px;
    color: var(--muted);
  }
  a {
    color: inherit;
    text-decoration: underline;
    overflow-wrap: anywhere;
  }
  form {
    display: grid;
    gap: 8px;
    max-width: 34rem;
  }
  .entry {
    display: flex;
    gap: 6px;
  }
  .entry input {
    flex: 1;
    min-width: 0;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: calc(10px * var(--r));
    padding: 9px 11px;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .danger {
    color: var(--danger);
  }
  .where {
    color: var(--muted);
    font-size: 0.75rem;
  }
</style>
