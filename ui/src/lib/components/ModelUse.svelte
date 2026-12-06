<script lang="ts">
  import { roleTitle } from '../models/presentation';
  import { choices } from '../state/choices.svelte';
  import { t } from '../state/language.svelte';

  let { role, id, title, active }: { role: string; id: string; title: string; active: boolean } =
    $props();

  const action = $derived(t('modelUseFor', { role: roleTitle(role) }));
</script>

<label class:active>
  <input
    type="radio"
    name={'model-role-' + role}
    value={id}
    checked={active}
    aria-label={t('modelUseChoice', { action, model: title })}
    onchange={() => choices.set({ [role]: id })}
  />
  <span>{active ? t('modelInUse') : action}</span>
</label>

<style>
  label {
    display: inline-flex;
    width: fit-content;
    align-items: center;
    gap: 5px;
    min-height: 27px;
    padding: 2px 7px;
    border: 1px solid var(--line);
    border-radius: calc(7px * var(--r));
    color: var(--muted);
    font-size: 0.75rem;
    cursor: pointer;
    transition:
      border-color 0.15s,
      background 0.15s;
  }
  label:hover {
    border-color: var(--line-strong);
    color: var(--text);
  }
  label.active {
    border-color: color-mix(in srgb, var(--accent) 55%, var(--line));
    background: var(--accent-soft);
    color: var(--text);
  }
  input {
    flex: none;
    width: 0.875rem;
    height: 0.875rem;
    padding: 0;
    margin: 0;
    accent-color: var(--accent);
  }
</style>
