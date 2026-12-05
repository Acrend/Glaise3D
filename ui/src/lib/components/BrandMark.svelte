<!-- The logo of the application: in the header, and on the screen that asks for the token.
     Its three layers take their colours from the accent of the palette. -->
<script lang="ts">
  import { MARK_LAYERS, MARK_VIEW_BOX, markColours } from '../brand';

  const colours = markColours('var(--accent)');
</script>

<svg class="brand-mark" viewBox={MARK_VIEW_BOX} aria-hidden="true">
  {#each MARK_LAYERS as d, index (index)}
    <path style:fill={colours[index]} {d} />
  {/each}
</svg>
