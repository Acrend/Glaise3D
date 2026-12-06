<script lang="ts">
  import { t } from '../state/language.svelte';
</script>

<!-- A button, so that keyboard users can reach it and read the explanation as well. -->
<span class="demo">
  <button type="button" class="mock-badge" aria-describedby="demo-explanation">
    {t('demoBadge')}
  </button>
  <span id="demo-explanation" role="tooltip" class="tip">{t('demoExplanation')}</span>
</span>
