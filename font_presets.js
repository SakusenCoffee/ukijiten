// Entry palettes have no layout, font or image preferences.
const entryColorSamples = {
  headword:'h3', reading:'.reading', definition:'.definition', example:'.example-sentence',
  frequency:'.frequency-value', pitch:'.pitch-word'
};

// Read the rendered sample so scoped themes and light-dark() resolve just
// as they do for entries. Never copy a displayed color into personal settings.
function syncEntrySwatches(values = motion) {
  const preview = document.querySelector('.settings-font-example');
  if (!preview) return;
  const themed = (currentThemeStyles.dictionary ?? currentThemeStyles.base).includes('--ui-entry-headword');
  for (const input of document.querySelectorAll('[data-entry-color]')) {
    const part = input.dataset.entryColor;
    const check = input.parentElement.querySelector('.entry-color-toggle');
    check.checked = !!values['entry_override_'+part];
    input.disabled = !check.checked;
    // Default inherits the app text and muted colors when overrides are
    // off. Its presets must still keep those switches off when saved.
    const sample = preview.querySelector(entryColorSamples[part]);
    const color = sample && getComputedStyle(sample).color;
    const rgb = color && color.match(/^rgba?\((\d+), (\d+), (\d+)/);
    input.toggleAttribute('data-theme-swatch',themed && !values.entry_override_theme);
    input.value = rgb ? '#' + rgb.slice(1).map(c=>Number(c).toString(16).padStart(2,'0')).join('') :
      values['entry_color_'+part] || '#ffffff';
    input.title = input.value;
  }
}

function syncThemeColorControl() {
  const button = document.querySelector('.entry-theme-colors');
  if (!button) return;
  const styles = currentThemeStyles;
  button.hidden = ![styles.dictionary ?? styles.base,styles.popupBase ?? styles.base]
    .some(css => css.includes('--ui-entry-headword'));
  button.setAttribute('aria-pressed',String(!motion.entry_override_theme));
  syncEntrySwatches();
}
function setPersonalColors(enabled) {
  motion.entry_override_theme = enabled;
  applyEntryFonts(motion);
  syncThemeColorControl();
  app.preference('entry_override_theme', JSON.stringify(enabled));
}
function usePersonalColorsIfThemed() {
  if (!motion.entry_override_theme && document.querySelector('.entry-theme-colors:not([hidden])')) setPersonalColors(true);
}
function updateColorPresets(data) {
  if (data.values) {
    Object.assign(motion, data.values);
    applyEntryFonts(motion);
    syncThemeColorControl();
  }
  if (data.items) document.querySelector('.entry-palettes')?.renderItems(data.items);
}

function createColorPresetControls() {
  const bar = document.createElement('div');
  bar.className = 'entry-palettes';
  bar.innerHTML =
    '<button type="button" class="palette-save">Save color preset</button>' +
    '<div class="palette-strip" role="group" aria-label="Saved entry colors"></div>' +
    '<div class="palette-menu" popover="auto" role="menu" aria-label="Color preset">' +
    '<button type="button" role="menuitem" data-command="load">Load</button>' +
    '<button type="button" role="menuitem" data-command="delete">Delete</button></div>' +
    '<span role="status"></span>';
  const save = bar.querySelector('.palette-save');
  const strip = bar.querySelector('.palette-strip');
  const menu = bar.querySelector('.palette-menu');
  const status = bar.querySelector('[role=status]');
  let trigger, events, busy = false, drag = null, suppressClick = false;

  function run(action, id = '', before = '') {
    if (busy) return;
    busy = true;
    if (menu.matches(':popover-open')) menu.hidePopover();
    status.textContent = '';
    const focusIndex = [...strip.children].indexOf(trigger);
    const colors = {};
    if (action === 'save' && !motion.entry_override_theme) {
      for (const input of document.querySelectorAll('[data-entry-color][data-theme-swatch]')) {
        colors[input.dataset.entryColor] = input.value;
      }
    }
    app.entry_color_preset(action, id, before, JSON.stringify(colors), raw => {
      busy = false;
      const result = JSON.parse(raw);
      if (result.error) { status.textContent = result.error; return; }
      if (action === 'list') bar.renderItems(result.items);
      else window.parent.updateLookupViews('updateColorPresets', result);
      if (!bar.isConnected) return;
      if (action === 'save') {
        strip.scrollLeft = strip.scrollWidth;
        if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
          strip.lastElementChild.animate([{opacity:0, transform:'scale(.8)'}, {opacity:1, transform:'none'}],
                                        {duration:150, easing:'ease-out'});
        }
      } else if (action === 'move') {
        strip.querySelector('[data-font-preset="' + id + '"]')?.focus({preventScroll:true});
      } else if (action === 'delete') {
        (strip.children[focusIndex] || strip.lastElementChild || save).focus();
      }
    });
  }

  bar.renderItems = items => {
    cancelDrag();
    if (menu.matches(':popover-open')) menu.hidePopover();
    const buttons = items.map((item, i) => {
      const button = document.createElement('button');
      const colors = defaultEntryOrder.map(part => item.values['entry_color_' + part]);
      button.type = 'button';
      button.dataset.fontPreset = item.id;
      button.title = 'Color preset ' + (i + 1) + ' · Drag to reorder';
      button.setAttribute('aria-label', 'Color preset ' + (i + 1));
      button.setAttribute('aria-keyshortcuts', 'Alt+ArrowLeft Alt+ArrowRight');
      button.setAttribute('aria-haspopup', 'menu');
      button.setAttribute('aria-expanded', 'false');
      button.style.setProperty('--palette', 'linear-gradient(115deg,' + colors.join(',') + ')');
      return button;
    });
    strip.replaceChildren(...buttons);
  };
  save.onclick = () => run('save');

  function openMenu(event) {
    const button = event.target.closest('[data-font-preset]');
    if (!button || busy || drag || (event.detail && suppressClick)) return;
    event.preventDefault();
    if (menu.matches(':popover-open')) menu.hidePopover();
    trigger = button;
    button.setAttribute('aria-expanded', 'true');
    menu.showPopover();
    const rect = button.getBoundingClientRect();
    menu.style.left = Math.max(6, Math.min(rect.left, innerWidth - menu.offsetWidth - 6)) + 'px';
    menu.style.top = Math.max(6, rect.bottom + menu.offsetHeight + 10 <= innerHeight ?
      rect.bottom + 4 : rect.top - menu.offsetHeight - 4) + 'px';
    events = new AbortController();
    const dismiss = () => menu.hidePopover();
    const options = {signal:events.signal};
    document.addEventListener('scroll', dismiss, {...options, capture:true});
    for (const type of ['resize', 'blur', 'ukijiten-dismiss-menus']) window.addEventListener(type, dismiss, options);
    menu.firstElementChild.focus({preventScroll:true});
  }
  menu.addEventListener('beforetoggle', event => {
    if (event.newState === 'closed') {
      trigger?.setAttribute('aria-expanded', 'false');
      events?.abort();
    }
  });
  menu.onclick = event => {
    const action = event.target.dataset.command;
    if (action) run(action, trigger.dataset.fontPreset);
  };
  menu.onkeydown = event => {
    if (['ArrowUp','ArrowDown'].includes(event.key)) {
      event.preventDefault();
      (event.target === menu.firstElementChild ? menu.lastElementChild : menu.firstElementChild).focus();
    }
  };
  strip.onclick = strip.oncontextmenu = openMenu;
  strip.onkeydown = event => {
    if (!event.altKey || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    const item = event.target;
    const left = event.key === 'ArrowLeft';
    if (left ? !item.previousElementSibling : !item.nextElementSibling) return;
    event.preventDefault();
    const before = left ? item.previousElementSibling : item.nextElementSibling.nextElementSibling;
    run('move', item.dataset.fontPreset, before?.dataset.fontPreset);
  };

  // Keep the DOM order fixed until release so motion never changes hit testing.
  function cancelDrag() {
    if (!drag) return;
    cancelAnimationFrame(drag.frame);
    drag.events.abort();
    strip.classList.remove('sorting');
    for (const item of strip.children) {
      item.classList.remove('dragging');
      item.style.removeProperty('transform');
    }
    drag = null;
  }
  function move() {
    if (!drag || !strip.isConnected) return cancelDrag();
    const {item, x, start, step, scroll, index} = drag;
    const rect = strip.getBoundingClientRect();
    const last = strip.children.length - 1;
    const previousScroll = strip.scrollLeft;
    if (x < rect.left + 12) strip.scrollLeft -= 6;
    else if (x > rect.right - 12) strip.scrollLeft += 6;
    const delta = Math.max(-index * step, Math.min((last - index) * step, x - start + strip.scrollLeft - scroll));
    drag.to = index + Math.round(delta / step);
    for (const [i, button] of [...strip.children].entries()) {
      const offset = button === item ? delta : i > index && i <= drag.to ? -step : i < index && i >= drag.to ? step : 0;
      button.style.transform = 'translateX(' + offset + 'px)';
    }
    if (strip.scrollLeft !== previousScroll) drag.frame = requestAnimationFrame(move);
  }
  strip.onpointerdown = event => {
    const item = event.target.closest('[data-font-preset]');
    if (!item || busy || event.button !== 0 || !event.isPrimary) return;
    suppressClick = false;
    const index = [...strip.children].indexOf(item);
    drag = {item, index, to:index, start:event.clientX, scroll:strip.scrollLeft, pointer:event.pointerId,
            step:item.offsetWidth + parseFloat(getComputedStyle(strip).columnGap), events:new AbortController()};
    item.setPointerCapture(event.pointerId);
    const options = {signal:drag.events.signal};
    window.addEventListener('keydown', e => { if (e.key === 'Escape') cancelDrag(); }, options);
    for (const type of ['blur','ukijiten-dismiss-menus']) window.addEventListener(type, cancelDrag, options);
  };
  strip.onpointermove = event => {
    if (event.pointerId !== drag?.pointer) return;
    drag.x = event.clientX;
    if (!suppressClick && Math.abs(drag.x - drag.start) < 4) return;
    suppressClick = true;
    strip.classList.add('sorting');
    drag.item.classList.add('dragging');
    cancelAnimationFrame(drag.frame);
    move();
  };
  strip.onpointerup = event => {
    if (event.pointerId !== drag?.pointer) return;
    const {item, index, to} = drag;
    const before = strip.children[to > index ? to + 1 : to];
    cancelDrag();
    if (to !== index) run('move', item.dataset.fontPreset, before?.dataset.fontPreset);
  };
  strip.onpointercancel = strip.onlostpointercapture = cancelDrag;
  run('list');
  return bar;
}
