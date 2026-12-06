const options = document.getElementById('install-options');
const tabList = document.getElementById('tabs');
const thumb = document.getElementById('thumb');

if (options && tabList && thumb) {
  const tabs = [...tabList.querySelectorAll('button')];
  let selected = 0;

  const moveThumb = () => {
    thumb.style.left = `${tabs[selected].offsetLeft}px`;
    thumb.style.width = `${tabs[selected].offsetWidth}px`;
  };

  const selectTab = (index: number) => {
    selected = index;
    tabs.forEach((tab, position) => {
      const active = position === index;
      tab.classList.toggle('on', active);
      tab.tabIndex = active ? 0 : -1;
      tab.setAttribute('aria-selected', String(active));
      const panel = document.getElementById(tab.getAttribute('aria-controls') ?? '');
      if (panel) {
        panel.hidden = !active;
        panel.setAttribute('role', 'tabpanel');
        panel.setAttribute('aria-labelledby', tab.id);
      }
    });
    moveThumb();
  };

  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => selectTab(index));
    tab.addEventListener('keydown', (event) => {
      let next = index;
      switch (event.key) {
        case 'ArrowLeft':
          next = (index - 1 + tabs.length) % tabs.length;
          break;
        case 'ArrowRight':
          next = (index + 1) % tabs.length;
          break;
        case 'Home':
          next = 0;
          break;
        case 'End':
          next = tabs.length - 1;
          break;
        default:
          return;
      }
      event.preventDefault();
      selectTab(next);
      tabs[next].focus();
    });
  });

  options.classList.add('is-tabbed');
  tabList.hidden = false;
  selectTab(0);
  new ResizeObserver(moveThumb).observe(tabList);
  void document.fonts.ready.then(moveThumb);
}

for (const button of document.querySelectorAll<HTMLButtonElement>('.copy')) {
  const label = button.querySelector('span');
  const status = button.parentElement?.querySelector('.copy-status');
  const code = button.closest('.term')?.querySelector('code');
  if (!label || !status || !code) continue;

  const initialLabel = label.textContent;
  let timer: number | undefined;
  button.hidden = false;
  button.addEventListener('click', async () => {
    window.clearTimeout(timer);
    let copied = false;
    try {
      await navigator.clipboard.writeText(button.dataset.copy ?? '');
      copied = true;
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(code);
      selection?.removeAllRanges();
      selection?.addRange(range);
    }
    button.classList.toggle('done', copied);
    label.textContent = (copied ? button.dataset.success : button.dataset.failure) ?? '';
    status.textContent = label.textContent;

    timer = window.setTimeout(() => {
      button.classList.remove('done');
      label.textContent = initialLabel;
      status.textContent = '';
    }, 1800);
  });
}
