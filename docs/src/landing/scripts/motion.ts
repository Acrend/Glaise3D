export const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

const nav = document.getElementById('nav');
const preview = document.getElementById('window');

function updateWindow() {
  const y = window.scrollY;
  nav?.classList.toggle('scrolled', y > 20);
  if (reducedMotion.matches) return;
  const progress = Math.min(1, y / 520);
  preview?.style.setProperty('--tilt', `${18 * (1 - progress)}deg`);
  preview?.style.setProperty('--zoom', String(0.94 + 0.06 * progress));
}

window.addEventListener('scroll', updateWindow, { passive: true });
reducedMotion.addEventListener('change', updateWindow);
updateWindow();

if ('IntersectionObserver' in window && !reducedMotion.matches) {
  const reveals = new IntersectionObserver(
    (entries) => {
      for (const { target, isIntersecting } of entries) {
        if (!isIntersecting) continue;
        target.classList.add('in');
        reveals.unobserve(target);
      }
    },
    { threshold: 0.12 },
  );

  for (const element of document.querySelectorAll('.reveal')) {
    reveals.observe(element);
  }
  document.body.classList.add('reveal-on-scroll');
}

for (const card of document.querySelectorAll<HTMLElement>('.card')) {
  card.addEventListener('pointermove', (event) => {
    if (reducedMotion.matches) return;
    const rect = card.getBoundingClientRect();
    card.style.setProperty('--mx', `${event.clientX - rect.left}px`);
    card.style.setProperty('--my', `${event.clientY - rect.top}px`);
  });
}

const typed = document.getElementById('typed');
if (typed && 'IntersectionObserver' in window) {
  const prompts: string[] = JSON.parse(typed.dataset.prompts ?? '[]');
  let promptIndex = 0;
  let length = prompts[0].length;
  let writing = false;
  let timer: number | undefined;

  function typeNext() {
    if (!typed || reducedMotion.matches) return;
    const prompt = prompts[promptIndex];
    length += writing ? 1 : -1;
    typed.textContent = prompt.slice(0, length);
    let delay = writing ? 38 + Math.random() * 40 : 14;
    if (length === prompt.length) {
      writing = false;
      delay = 1900;
    } else if (length === 0) {
      promptIndex = (promptIndex + 1) % prompts.length;
      writing = true;
      delay = 350;
    }
    timer = window.setTimeout(typeNext, delay);
  }

  let visible = false;
  function updateTyping() {
    window.clearTimeout(timer);
    if (reducedMotion.matches) {
      if (typed) typed.textContent = prompts[0];
      promptIndex = 0;
      length = prompts[0].length;
      writing = false;
    } else if (visible) {
      timer = window.setTimeout(typeNext, 1900);
    }
  }

  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    updateTyping();
  }).observe(typed);
  reducedMotion.addEventListener('change', updateTyping);
}
