<script lang="ts">
  import {
    IDENTITY_TRANSFORM,
    roundTransform,
    type Axes,
    type Transform
  } from '../assembly/transforms';
  import type { AssemblyMode, AssemblyView } from '../assembly/scene';
  import { t } from '../state/language.svelte';

  let {
    transform,
    mode,
    onMode,
    change,
    ground,
    fit,
    view
  }: {
    transform: Transform;
    mode: AssemblyMode;
    onMode: (mode: AssemblyMode) => void;
    change: (transform: Transform) => void;
    ground: () => void;
    fit: () => void;
    view: (view: AssemblyView) => void;
  } = $props();

  const modes = [
    ['translate', 'assemblyMove'],
    ['rotate', 'assemblyRotate'],
    ['scale', 'assemblyScale']
  ] as const;
  const views = [
    ['front', 'viewFront'],
    ['profile', 'assemblyProfile'],
    ['back', 'viewBack'],
    ['top', 'assemblyTop']
  ] as const;
  const groups = [
    ['position', 'assemblyPosition', 0.001],
    ['rotation', 'assemblyRotation', 0.1]
  ] as const;
  const axes = ['axisX', 'axisY', 'axisZ'] as const;

  function axisValue(group: 'position' | 'rotation', index: number, value: number) {
    if (!Number.isFinite(value)) return;
    const axes = [...transform[group]] as Axes;
    axes[index] = value;
    change(roundTransform({ ...transform, [group]: axes }));
  }

  function scaleValue(value: number) {
    if (Number.isFinite(value)) change(roundTransform({ ...transform, scale: value }));
  }
</script>

<div class="seg mode" role="group" aria-label={t('assemblyTransformTools')}>
  {#each modes as [option, label] (option)}
    <button
      type="button"
      class:on={mode === option}
      aria-pressed={mode === option}
      onclick={() => onMode(option)}
    >
      {t(label)}
    </button>
  {/each}
</div>
<div class="tools" role="group" aria-label={t('assemblyPartActions')}>
  <button
    class="btn tiny ghost"
    type="button"
    aria-pressed={transform.mirror}
    onclick={() => change({ ...transform, mirror: !transform.mirror })}
  >
    {t('assemblyMirror')}
  </button>
  <button class="btn tiny ghost" type="button" onclick={ground}>{t('assemblyGround')}</button>
  <button class="btn tiny ghost" type="button" onclick={() => change(IDENTITY_TRANSFORM)}>
    {t('assemblyReset')}
  </button>
</div>
<div class="seg views" role="group" aria-label={t('assemblyCamera')}>
  {#each views as [option, label] (option)}
    <button type="button" onclick={() => view(option)}>{t(label)}</button>
  {/each}
  <button type="button" onclick={fit}>{t('assemblyFit')}</button>
</div>
<div class="transform-fields">
  {#each groups as [group, label, step] (group)}
    <fieldset>
      <legend class="label">{t(label)}</legend>
      <div class="numbers">
        {#each axes as axis, index (axis)}
          <label class="number-field axis">
            <span>{t(axis)}</span>
            <input
              type="number"
              {step}
              value={transform[group][index]}
              aria-label={`${t(label)} ${t(axis)}`}
              onchange={(event) => axisValue(group, index, event.currentTarget.valueAsNumber)}
            />
          </label>
        {/each}
      </div>
    </fieldset>
  {/each}
  <label class="field scale">
    <span class="label">{t('assemblyScale')}</span>
    <input
      type="number"
      step="0.001"
      min="0.001"
      value={transform.scale}
      onchange={(event) => scaleValue(event.currentTarget.valueAsNumber)}
    />
  </label>
</div>

<style>
  .mode button.on {
    color: var(--accent);
    background: var(--accent-soft);
  }
  .seg button {
    min-width: 0;
    height: auto;
    min-height: 34px;
    padding: 4px;
    font-size: 0.8125rem;
    white-space: normal;
  }
  .views {
    flex-wrap: wrap;
    background: var(--surface);
  }
  .views button {
    flex: 1 0 auto;
  }
  .tools {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1);
  }
  .tools .btn {
    flex: 1 1 auto;
  }
  .tools .btn[aria-pressed='true'] {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .transform-fields {
    display: grid;
    gap: var(--space-2);
    border-top: 1px solid var(--line);
    padding-top: var(--space-2);
  }
  .transform-fields legend {
    margin-bottom: var(--space-1);
  }
  .numbers {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--space-2);
  }
  .axis span {
    position: absolute;
    inset-inline-start: var(--space-2);
    font: 600 0.75rem var(--font-num);
    pointer-events: none;
  }
  .axis input {
    padding: 6px 4px 6px 1.4rem;
  }
  .scale {
    max-width: 8rem;
  }
</style>
