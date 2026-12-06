import { cardName, defaultVram, referenceVram, vramTiers } from '../budget';

const meter = document.getElementById('meter');
const range = document.querySelector<HTMLInputElement>('#vram-range');
const controls = document.getElementById('budget-controls');
const fill = document.getElementById('fill');
const value = document.getElementById('vram');
const device = document.getElementById('device');
const reference = document.getElementById('device-reference');

if (meter && range && controls && fill && value && device && reference) {
  const presets = controls.querySelectorAll<HTMLButtonElement>('[data-vram]');
  const rows = [...meter.querySelectorAll<HTMLElement>('.fit')].map((row) => ({
    row,
    min: Number(row.dataset.min),
    unavailable: row.querySelector<HTMLElement>('[data-unavailable]'),
    notes: [...row.querySelectorAll<HTMLElement>('[data-from]')],
  }));

  const setVram = (vram: number) => {
    const name = cardName(meter.dataset.card ?? '', vram);
    const isReference = vram === referenceVram;
    const label = isReference ? `${name}: ${reference.textContent}` : name;

    range.valueAsNumber = vram;
    range.setAttribute('aria-valuetext', label);
    value.textContent = String(vram);
    device.textContent = name;
    reference.hidden = !isReference;
    fill.style.setProperty(
      '--p',
      `${((vram - defaultVram) / (referenceVram - defaultVram)) * 100}%`,
    );

    for (const { row, min, unavailable, notes } of rows) {
      const fits = vram >= min;
      row.classList.toggle('yes', fits);
      row.classList.toggle('no', !fits);
      if (unavailable) unavailable.hidden = fits;
      const activeNote = notes.filter((note) => vram >= Number(note.dataset.from)).at(-1);
      notes.forEach((note) => (note.hidden = note !== activeNote));
    }
    for (const button of presets) {
      const active = Number(button.dataset.vram) === vram;
      button.classList.toggle('on', active);
      button.setAttribute('aria-pressed', String(active));
    }
  };

  // Keep the distance between marks proportional to VRAM while selecting only documented tiers.
  range.addEventListener('input', () => {
    const raw = range.valueAsNumber;
    const nearest = vramTiers.reduce((best, tier) =>
      Math.abs(raw - tier) <= Math.abs(raw - best) ? tier : best,
    );
    setVram(nearest);
  });
  range.addEventListener('keydown', (event) => {
    const previous = ['ArrowLeft', 'ArrowDown'].includes(event.key);
    const next = ['ArrowRight', 'ArrowUp'].includes(event.key);
    if (!previous && !next) return;
    event.preventDefault();
    const current = vramTiers.findIndex((tier) => tier === range.valueAsNumber);
    const tier = vramTiers[current + (previous ? -1 : 1)];
    if (tier !== undefined) setVram(tier);
  });
  presets.forEach((button) => {
    button.addEventListener('click', () => setVram(Number(button.dataset.vram)));
  });
  setVram(range.valueAsNumber);
  controls.hidden = false;
}
