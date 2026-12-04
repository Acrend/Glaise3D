<script lang="ts">
  // The few icons the interface needs, drawn inline so nothing is fetched. They are decorative:
  // the meaning is always in the text next to them.
  const PATHS = {
    check: 'M4 12.5l5 5L20 6.5',
    warning: 'M12 4l9 16H3zM12 10v4.5M12 17.5v.01',
    forbidden: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM5.6 5.6l12.8 12.8',
    download: 'M12 4v11M7 11l5 5 5-5M5 20h14'
  } as const;

  let { name }: { name: keyof typeof PATHS } = $props();
</script>

<svg
  class="icon"
  viewBox="0 0 24 24"
  width="16"
  height="16"
  fill="none"
  stroke="currentColor"
  stroke-width="2"
  stroke-linecap="round"
  stroke-linejoin="round"
  aria-hidden="true"
>
  <path d={PATHS[name]} />
</svg>

<style>
  .icon {
    flex: none;
  }
</style>
