<script lang="ts">
  import { t } from '../state/language.svelte';
</script>

<!-- A button, so that keyboard users can reach it and read the explanation as well. -->
<span class="demo">
  <button type="button" class="badge" aria-describedby="demo-explanation">{t('demoBadge')}</button>
  <span id="demo-explanation" role="tooltip" class="tip">{t('demoExplanation')}</span>
</span>

<style>
  .demo {
    position: relative;
  }

  .badge {
    padding: 0.1rem var(--space-3);
    background: transparent;
    border: 1px solid var(--accent);
    border-radius: 999px;
    color: var(--accent-strong);
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    cursor: help;
  }

  .tip {
    position: absolute;
    z-index: 10;
    top: calc(100% + var(--space-2));
    left: 0;
    width: min(18rem, 80vw);
    padding: var(--space-3);
    background: var(--surface-raised);
    border: 1px solid var(--border-strong);
    border-radius: var(--radius-small);
    font-size: 0.8125rem;
    visibility: hidden;
  }

  /* On a phone the tip spans the screen width. `fixed` keeps it out of the page's scrollable
     width even while hidden; `top: auto` leaves it just under the badge. */
  @media (max-width: 40rem) {
    .tip {
      position: fixed;
      top: auto;
      left: var(--space-4);
      right: var(--space-4);
      width: auto;
      margin-top: var(--space-2);
    }
  }

  .demo:hover .tip,
  .demo:focus-within .tip {
    visibility: visible;
  }
</style>
