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

<div class="seg" role="group" aria-label={t('assemblyMove')}>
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
<div class="tools">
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
  <button class="btn tiny ghost" type="button" onclick={fit}>{t('assemblyFit')}</button>
</div>
<div class="seg" role="group" aria-label={t('viewsTitle')}>
  {#each views as [option, label] (option)}
    <button type="button" onclick={() => view(option)}>{t(label)}</button>
  {/each}
</div>
{#each groups as [group, label, step] (group)}
  <fieldset>
    <legend class="label">{t(label)}</legend>
    <div class="numbers">
      {#each axes as axis, index (axis)}
        <label>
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
<label class="field">
  <span class="label">{t('assemblyScale')}</span>
  <input
    type="number"
    step="0.001"
    min="0.001"
    value={transform.scale}
    onchange={(event) => scaleValue(event.currentTarget.valueAsNumber)}
  />
</label>

<style>
  .seg,
  .tools {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1);
  }
  .numbers {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: var(--space-2);
  }
  input {
    min-width: 0;
    width: 100%;
  }
</style>
