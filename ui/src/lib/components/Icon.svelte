<script lang="ts">
  // The few icons the interface needs, drawn inline so nothing is fetched. They are decorative:
  // the meaning is always in the text next to them.
  const PATHS = {
    image:
      'M6 4.5h12A2.5 2.5 0 0 1 20.5 7v10a2.5 2.5 0 0 1-2.5 2.5H6A2.5 2.5 0 0 1 3.5 17V7A2.5 2.5 0 0 1 6 4.5ZM4 17l5-4.5 4 3.5 3-2.5 4 3.5M10.6 10a1.6 1.6 0 1 0-3.2 0 1.6 1.6 0 0 0 3.2 0Z',
    disk: 'M6 4h12l3 11v5H3v-5zM3 15h18M7 17.5h2m3 0h.01',
    memory: 'M6 4h12v16H6zM9 8h6M9 12h6M9 16h6M3 8h3m-3 4h3m-3 4h3m12-8h3m-3 4h3m-3 4h3',
    model: 'M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9',
    rig: 'M14 4.5a2 2 0 1 0-4 0 2 2 0 0 0 4 0ZM12 6.5v7M12 9l-5.5 2.5M12 9l5.5 2.5M12 13.5l-3.5 7M12 13.5l3.5 7',
    cloth: 'M8.5 4 4 7l2 4 2-1v10h8V10l2 1 2-4-4.5-3c-.7 1.4-2 2.2-3.5 2.2S9.2 5.4 8.5 4Z',
    bodyLower: 'M6 4h12l1 16h-5l-2-9-2 9H5L6 4Zm0 4h12M12 8v3',
    bodyHead:
      'M12 3.5c-3.1 0-5.3 2.4-5.3 5.5v3.2c0 3 2.3 5.8 5.3 5.8s5.3-2.8 5.3-5.8V9c0-3.1-2.2-5.5-5.3-5.5ZM9.7 11h.1m4.4 0h.1M7 21l2.4-1.6m5.2 0L17 21',
    bodyBack: 'M9 4.5a3 3 0 0 0 6 0l2 2 2.5 1.3L19 20H5L4.5 7.8 7 6.5 9 4.5Zm3 4v8.5',
    review: 'M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6zM8.8 12l2.3 2.3 4.2-4.6',
    plus: 'M12 5v14M5 12h14',
    edit: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4',
    close: 'M6 6l12 12M18 6L6 18',
    arrow: 'M5 12h14M13 6l6 6-6 6',
    chevron: 'M7 10l5 5 5-5',
    wide: 'M14 6l-6 6 6 6M19 5v14',
    search: 'M17.5 11a6.5 6.5 0 1 0-13 0 6.5 6.5 0 0 0 13 0ZM16 16l4.5 4.5',
    grid: 'M4 4h16v16H4zM4 9.3h16M4 14.7h16M9.3 4v16M14.7 4v16',
    library: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
    list: 'M5 6h14M5 12h14M5 18h14',
    frame: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
    play: 'M7 5l11 7-11 7z',
    pause: 'M9 5v14M15 5v14',
    check: 'M4 12.5l5 5L20 6.5',
    warning: 'M12 4l9 16H3zM12 10v4.5M12 17.5v.01',
    forbidden: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM5.6 5.6l12.8 12.8',
    delete: 'M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 3v7m4-7v7',
    redo: 'M20 12a8 8 0 1 1-2.6-5.9M20 4v5h-5',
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
