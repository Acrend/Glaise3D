import { reducedMotion } from './motion';

const steps = document.querySelectorAll<HTMLButtonElement>('#steps .step');
const stage = document.getElementById('stage');
const caption = document.getElementById('caption');
const progress = document.getElementById('progress');
const duration = 4200;

if (stage && caption && progress) {
  const images = stage.querySelectorAll('img');
  let active = 0;
  let timer: number | undefined;
  let animation: Animation | undefined;
  let visible = false;
  let manual = false;

  function select(index: number) {
    active = index;
    steps.forEach((step, position) => {
      step.classList.toggle('active', position === index);
      step.setAttribute('aria-pressed', String(position === index));
      images[position].classList.toggle('on', position === index);
      images[position].setAttribute('aria-hidden', String(position !== index));
    });
    if (caption) caption.textContent = steps[index].dataset.caption ?? '';
  }

  function updatePlayback() {
    window.clearTimeout(timer);
    animation?.cancel();
    if (manual || !visible || reducedMotion.matches) return;
    animation = progress?.animate([{ width: '0' }, { width: '100%' }], duration);
    timer = window.setTimeout(() => {
      select((active + 1) % steps.length);
      updatePlayback();
    }, duration);
  }

  function stopAutoplay() {
    manual = true;
    updatePlayback();
  }

  document.getElementById('steps')?.classList.add('interactive');
  steps.forEach((step, index) => {
    step.disabled = false;
    step.addEventListener('focus', stopAutoplay);
    step.addEventListener('click', () => {
      stopAutoplay();
      select(index);
    });
  });
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(
      ([entry]) => {
        visible = entry.isIntersecting;
        updatePlayback();
      },
      { threshold: 0.3 },
    ).observe(stage);
  }
  reducedMotion.addEventListener('change', updatePlayback);
}
