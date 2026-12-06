const views = document.getElementById('views');
const images = document.querySelectorAll<HTMLImageElement>('#viewer-media img');

if (views) {
  const buttons = views.querySelectorAll('button');
  buttons.forEach((button, index) => {
    button.addEventListener('click', () => {
      buttons.forEach((option, position) => {
        option.classList.toggle('on', position === index);
        option.setAttribute('aria-pressed', String(position === index));
        images[position].classList.toggle('on', position === index);
        images[position].setAttribute('aria-hidden', String(position !== index));
      });
    });
  });
  views.hidden = false;
}
