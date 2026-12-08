<script lang="ts">
  // Under the clips of a rig in the Rig & animation tab: writes a few more movements and asks
  // for one clip of this rig per movement.
  import ChoiceStepper from './ChoiceStepper.svelte';
  import CustomClipFields from './CustomClipFields.svelte';
  import { EMPTY_CUSTOM_CLIP, writtenClips, type CustomClip } from '../jobs/chain';
  import { ANIMATION_TASK, ANIMATION_TRIES, animationParams } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';

  /** `rig` is the `path` of the rig artefact the clips are made for. */
  let { rig }: { rig: string } = $props();
  const id = $props.id();

  let open = $state(false);
  let clips = $state<CustomClip[]>([{ ...EMPTY_CUSTOM_CLIP }]);
  let tries = $state(1);
  let sending = $state(false);

  const written = $derived(writtenClips(clips));
  const overBudget = $derived(system.overBudget(ANIMATION_TASK));

  async function ask(event: SubmitEvent) {
    event.preventDefault();
    if (written.length === 0 || overBudget || sending) return;
    sending = true;
    try {
      // Never `download` from here: the consent card of a failed job is the only way to send it.
      const each = written.map((clip) => animationParams(rig, clip.prompt, tries, clip.loop));
      await jobs.createMany(ANIMATION_TASK, each, t('errorCreate'), false);
      clips = [{ ...EMPTY_CUSTOM_CLIP }];
      open = false;
    } finally {
      sending = false;
    }
  }
</script>

{#if system.offers(ANIMATION_TASK)}
  {#if open}
    <form class="more-clips" onsubmit={ask} aria-labelledby={`${id}-title`}>
      <h4 id={`${id}-title`}>{t('customClipsMore')}</h4>
      <CustomClipFields bind:clips disabled={sending} />
      <div class="row">
        <div>
          <label class="label" for={`${id}-tries`}>{t('clipTriesLabel')}</label>
          <ChoiceStepper id={`${id}-tries`} options={ANIMATION_TRIES} bind:value={tries} />
        </div>
        <button class="btn ghost" type="button" disabled={sending} onclick={() => (open = false)}>
          {t('cancel')}
        </button>
        <button
          class="btn primary"
          type="submit"
          disabled={written.length === 0 || overBudget || sending}
        >
          {overBudget ? t('modelDoesNotFit') : t('customClipsAsk', { count: written.length })}
        </button>
      </div>
    </form>
  {:else}
    <button class="btn ghost more-clips-open" type="button" onclick={() => (open = true)}>
      {t('customClipsMore')}
    </button>
  {/if}
{/if}

<style>
  .more-clips {
    display: grid;
    gap: var(--space-2);
    margin-top: var(--space-2);
  }

  h4 {
    margin: 0;
    font-size: 0.875rem;
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: var(--space-2) var(--space-3);
  }

  .more-clips-open {
    margin-top: var(--space-2);
  }
</style>
