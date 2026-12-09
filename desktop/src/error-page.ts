// The one screen of the window that is not the interface: shown when the control plane did not
// start, or ended while the window was open. It gives the error the control plane ended on when
// it wrote one, names the logs folder and offers two actions,
// written as links that the window reads as requests (see links.ts): the page runs no script.
// The links ask for a new window (`target="_blank"`) so that the page itself stays as it is.
import { SHELL_LINK } from './links.js';

export type Problem = 'did-not-start' | 'stopped';

interface Words {
  title: Record<Problem, string>;
  explanation: string;
  itSaid: string;
  openLogs: string;
  tryAgain: string;
}

const WORDS: Record<'en' | 'fr', Words> = {
  en: {
    title: { 'did-not-start': 'Glaise3D could not start', stopped: 'Glaise3D has stopped' },
    explanation: 'The program behind this window is not running. The logs of this folder say why:',
    itSaid: 'What it said when it ended:',
    openLogs: 'Open the logs folder',
    tryAgain: 'Try again'
  },
  fr: {
    title: {
      'did-not-start': 'Glaise3D n’a pas pu démarrer',
      stopped: 'Glaise3D s’est arrêté'
    },
    explanation:
      'Le programme derrière cette fenêtre ne tourne pas. Les journaux de ce dossier disent pourquoi :',
    itSaid: 'Ce qu’il a dit en s’arrêtant (en anglais) :',
    openLogs: 'Ouvrir le dossier des journaux',
    tryAgain: 'Réessayer'
  }
};

/**
 * The page, in the language of the system when it is French, in English otherwise. `said` is
 * the error the control plane ended on, when it wrote one: its own words, in English.
 */
export function errorPage(
  problem: Problem,
  logsDir: string,
  locale: string,
  said?: string
): string {
  const language = locale.toLowerCase().startsWith('fr') ? 'fr' : 'en';
  const words = WORDS[language];
  const itSaid =
    said === undefined
      ? ''
      : `<p>${words.itSaid}</p>\n  <code lang="en">${escapeHtml(said)}</code>\n  `;
  return `<!doctype html>
<html lang="${language}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Glaise3D</title>
<style>
  :root { color-scheme: light dark; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center;
    font: 16px/1.5 system-ui, sans-serif; background: #f6f1ea; color: #2b2024; }
  main { max-width: 34rem; padding: 2rem; }
  h1 { font-size: 1.5rem; margin: 0 0 0.75rem; }
  code { display: block; margin: 0.75rem 0 1.5rem; padding: 0.75rem 1rem; border-radius: 0.5rem;
    background: #2b202414; overflow-wrap: anywhere; user-select: all; }
  a { display: inline-block; margin: 0 0.75rem 0.75rem 0; padding: 0.6rem 1.1rem;
    border-radius: 999px; border: 1px solid #c5552b; color: #c5552b; text-decoration: none;
    font-weight: 600; }
  a.main { background: #c5552b; color: #fff; }
  @media (prefers-color-scheme: dark) {
    body { background: #1d1518; color: #f3e9e2; }
    code { background: #ffffff14; }
    a { border-color: #fba253; color: #fba253; }
    a.main { background: #fba253; color: #1d1518; }
  }
</style>
</head>
<body>
<main>
  <h1>${words.title[problem]}</h1>
  ${itSaid}<p>${words.explanation}</p>
  <code>${escapeHtml(logsDir)}</code>
  <a class="main" target="_blank" href="${SHELL_LINK}try-again">${words.tryAgain}</a>
  <a target="_blank" href="${SHELL_LINK}open-logs">${words.openLogs}</a>
</main>
</body>
</html>
`;
}

export function escapeHtml(text: string): string {
  return text
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}
