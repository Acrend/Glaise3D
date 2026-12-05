<script lang="ts">
  import type { Placement, WorkerInfo } from '../api/types';
  import type { MessageKey } from '../i18n';
  import { t } from '../state/language.svelte';
  import Icon from './Icon.svelte';

  const PLACEMENT_KEYS = {
    gpu: 'placementGpu',
    ram: 'placementRam',
    none: 'placementNone'
  } as const satisfies Record<Placement, MessageKey>;

  const KINDS = {
    image: ['taskImageGenerate', 'image'],
    shape: ['libraryKind3d', 'model'],
    rig: ['taskRigGenerate', 'rig'],
    judge: ['workerJudge', 'review'],
    animation: ['taskAnimationGenerate', 'play']
  } as const;

  let { worker }: { worker: WorkerInfo } = $props();

  const state = $derived(
    !worker.reachable ? 'workerUnreachable' : worker.status?.busy ? 'workerWorking' : 'workerIdle'
  );
  const where = $derived(worker.reachable ? (worker.status?.model.placement ?? 'none') : 'offline');
  const placement = $derived(
    worker.reachable && worker.status ? t(PLACEMENT_KEYS[worker.status.model.placement]) : ''
  );
  const models = $derived(worker.manifest?.models ?? []);
  const title = $derived(
    models.find((model) => model.id === worker.status?.model.id)?.title ?? models[0]?.title
  );
  const kind = $derived(KINDS[worker.name as keyof typeof KINDS]);
  const label = $derived(kind ? t(kind[0]) : worker.name);
</script>

<li
  class="chip"
  data-where={where}
  data-busy={worker.status?.busy && worker.reachable ? '1' : '0'}
  title={[worker.name, label, title, t(state), placement].filter(Boolean).join(' · ')}
>
  <span class="dot" aria-hidden="true"></span>
  <Icon name={kind?.[1] ?? 'model'} />
  <span class="chip-kind" aria-hidden="true">{label}</span>
  <span class="chip-model" aria-hidden="true">{title ?? ''}</span>
  <span class="chip-where" aria-hidden="true">
    {where === 'offline'
      ? t(state)
      : where === 'none'
        ? ''
        : t(where === 'gpu' ? 'memoryVram' : 'memoryRam')}
  </span>
  <span class="visually-hidden">{worker.name} {label} {title ?? ''} {t(state)} {placement}</span>
</li>
