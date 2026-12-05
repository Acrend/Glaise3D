<script lang="ts">
  import { IMAGE_CHARACTER_TASK, IMAGE_EDIT_TASK } from '../jobs/params';
  import { jobs } from '../state/jobs.svelte';
  import { t } from '../state/language.svelte';
  import { system } from '../state/system.svelte';
  import CharacterDialog from './CharacterDialog.svelte';

  let { image }: { image: string } = $props();
  let instruction = $state('');
  let sending = $state(false);
  let character = $state(false);
  const examples = ['editHat', 'editHeld', 'editCape', 'editPose'] as const;
  const editBlocked = $derived(system.overBudget(IMAGE_EDIT_TASK));
  const characterBlocked = $derived(system.overBudget(IMAGE_CHARACTER_TASK));

  async function edit(event: SubmitEvent) {
    event.preventDefault();
    if (!instruction.trim() || sending || editBlocked || !system.offers(IMAGE_EDIT_TASK)) return;
    sending = true;
    await jobs.create(
      IMAGE_EDIT_TASK,
      { image, instruction: instruction.trim() },
      t('errorCreate')
    );
    sending = false;
  }
</script>

{#if system.offers(IMAGE_EDIT_TASK)}
  <form class="rig-card" onsubmit={edit}>
    <h3>{t('editPicture')}</h3>
    <p class="hint">{t('editPictureHint')}</p>
    <label class="field">
      <span class="label">{t('instructionLabel')}</span>
      <textarea rows="2" bind:value={instruction} placeholder={t('editHair')}></textarea>
    </label>
    <div class="chips">
      {#each examples as example (example)}
        <button class="btn ghost tiny" type="button" onclick={() => (instruction = t(example))}>
          {t(example)}
        </button>
      {/each}
    </div>
    <button
      class="btn primary"
      type="submit"
      disabled={!instruction.trim() || sending || editBlocked}
    >
      {t(editBlocked ? 'modelDoesNotFit' : 'editPictureGo')}
    </button>
  </form>
{/if}

{#if system.offers(IMAGE_CHARACTER_TASK)}
  <section class="rig-card">
    <button
      class="btn ghost"
      type="button"
      aria-haspopup="dialog"
      disabled={characterBlocked}
      onclick={() => {
        jobs.clearFailure();
        character = true;
      }}
    >
      {t(characterBlocked ? 'modelDoesNotFit' : 'characterAction')}
    </button>
  </section>
{/if}

{#if character}<CharacterDialog {image} close={() => (character = false)} />{/if}

<style>
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-2);
  }
</style>
