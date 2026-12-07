// Chosen palette and skin, applied before the first paint so that the page never flashes.
// A file rather than an inline script: the Content-Security-Policy allows only the start-up
// script of SvelteKit inline, by its hash (see vite.config.ts).
try {
  const theme = localStorage.getItem('glaise3d.theme');
  if (
    /^(atelier|encre|graphite|ocean|foret|minuit|bordeaux|neon|porcelaine|sable|lavande|cerise|papier|contraste|cuivre|marine|prune|terracotta|menthe|solaire)$/.test(
      theme
    )
  ) {
    document.documentElement.dataset.theme = theme;
  } else if (theme === 'custom') {
    // The custom palette keeps its derived tokens ready, so that nothing is computed here.
    const tokens = JSON.parse(localStorage.getItem('glaise3d.custom.tokens'));
    const root = document.documentElement;
    for (const name in tokens) {
      if (/^(--[a-z0-9-]+|color-scheme)$/.test(name)) {
        root.style.setProperty(name, String(tokens[name]));
      }
    }
    root.dataset.theme = 'custom';
  }
  const skin = localStorage.getItem('glaise3d.skin');
  if (/^(atelier|planche|galet)$/.test(skin)) document.documentElement.dataset.skin = skin;
} catch {
  // The default palette is available when storage is disabled.
}
