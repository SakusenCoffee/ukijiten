'use strict';

const vectors = {left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]};

// The GSM scanner in some helper releases unconditionally uses newlines as
// sentence boundaries. Separate the invisible OCR glyphs at the profile's
// punctuation without changing the boxes, their hit areas or the OCR feed.
function separateSentences(doc, stops) {
  for (const old of doc.querySelectorAll('.ukijiten-sentence-break')) old.remove();
  if (!stops) return;
  let last = null;
  for (const box of doc.querySelectorAll('.text-block-container .text-box[data-line-index]')) {
    const text = box.textContent.trim();
    if (!text) continue;
    if (last && !stops.includes(text[0])) {
      const separator = doc.createElement('span');
      separator.className = 'ukijiten-sentence-break';
      separator.style.cssText = 'position:absolute;white-space:pre;pointer-events:none';
      separator.textContent = '\n';
      last.after(separator);
    }
    last = stops.includes(text.at(-1)) ? box : null;
  }
}

function nextWord(words, point, direction, current) {
  const [dx, dy] = vectors[direction];
  const axis = word => (word.x - point.x) * dx + (word.y - point.y) * dy;
  const cross = word => Math.abs((word.x - point.x) * dy - (word.y - point.y) * dx);
  const sameLine = word => word.line === current?.line;
  const alongLine = current && (current.vertical ? dy !== 0 : dx !== 0);
  const candidates = current && !alongLine ? words.filter(word => !sameLine(word)) : words;
  const ahead = candidates.filter(word => axis(word) > 2);
  const onLine = alongLine ? ahead.filter(sameLine) : [];
  const targets = onLine.length ? onLine : ahead.length ? ahead : candidates.filter(word => axis(word) < -2);
  const score = word => (ahead.length ? axis(word) : axis(word) * .25) + cross(word) * 4;
  return targets.reduce((best, word) => !best || score(word) < score(best) ? word : best, null);
}

function attachOverlayGamepad(ipc, win = window) {
  const doc = win.document;
  const cursor = doc.createElement('i');
  cursor.className = 'ukijiten-input-cursor';
  cursor.hidden = true;
  cursor.setAttribute('aria-hidden', 'true');
  cursor.style.cssText = 'position:fixed;pointer-events:none;width:12px;height:12px;border:2px solid #88d7bc;' +
    'border-radius:50%;background:#10161b;transform:translate(-50%,-50%);z-index:99999;box-shadow:0 0 0 1px #10161b;';
  doc.body.append(cursor);
  let active = false, region, scope = '', position, options = {};
  let words = [], wordsDirty = true, selected, popupWord, popupOpen = false, popupPending = false, hideTimer;
  let frame, savedAt = 0, pendingMemory, targetSequence = 0;
  const bounds = () => {
    if (!region) return null;
    const [x, y, w, h] = region;
    return {x: x * win.innerWidth, y: y * win.innerHeight, w: w * win.innerWidth, h: h * win.innerHeight};
  };
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const control = (action, values = {}) => win.postMessage({type:'gsm-yomitan-control', action, ...values}, '*');

  function getWords() {
    if (!wordsDirty) return words;
    wordsDirty = false;
    const area = bounds();
    words = [...doc.querySelectorAll('.text-box[data-line-index]')].flatMap(element => {
      if (!/[\p{L}\p{N}]/u.test(element.textContent)) return [];
      const rect = element.getBoundingClientRect();
      const x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
      if (!rect.width || !rect.height || x < 0 || x >= win.innerWidth || y < 0 || y >= win.innerHeight ||
          (area && (x < area.x - 2 || x > area.x + area.w + 2 || y < area.y - 2 || y > area.y + area.h + 2))) return [];
      return [{element, x, y, rect, line:element.dataset.lineIndex, vertical:element.style.writingMode === 'vertical-rl'}];
    });
    return words;
  }

  function hideLookup() {
    clearTimeout(hideTimer);
    if (popupPending || popupOpen) control('hide-popup', {preserveFocus:true});
    popupPending = popupOpen = false;
    popupWord = null;
  }

  function lookup(word) {
    if (!active || !word) return;
    clearTimeout(hideTimer);
    popupWord = word.element;
    popupPending = true;
    const targetId = 'ukijiten-' + ++targetSequence;
    const attribute = 'data-gsm-yomitan-lookup-target';
    word.element.setAttribute(attribute, targetId);
    setTimeout(() => {
      if (word.element.getAttribute(attribute) === targetId) word.element.removeAttribute(attribute);
    }, 1200);
    ipc.send('screen-ocr-lookup-start');
    control('lookup-point', {targetId, x:word.x, y:word.y});
    if (options.auto_hide && !options.auto_lookup) {
      hideTimer = setTimeout(hideLookup, options.hide_seconds * 1000);
    }
  }

  function savePosition(immediate = false) {
    if (!position || !scope) return;
    const save = () => {
      clearTimeout(pendingMemory);
      savedAt = Date.now();
      ipc.send('screen-ocr-gamepad-cursor', {scope, position});
    };
    if (immediate || Date.now() - savedAt > 180) save();
    else {
      clearTimeout(pendingMemory);
      pendingMemory = setTimeout(save, 180);
    }
  }

  function render(moved = false) {
    const area = bounds();
    if (!active || !area) { cursor.hidden = true; return; }
    const available = getWords();
    if (!position && available.length) {
      position = [available[0].x - area.x, available[0].y - area.y];
    }
    cursor.hidden = !position;
    if (!position) return;
    const point = {
      x: clamp(area.x + position[0], Math.max(0, area.x), Math.min(win.innerWidth - 1, area.x + area.w)),
      y: clamp(area.y + position[1], Math.max(0, area.y), Math.min(win.innerHeight - 1, area.y + area.h)),
    };
    position = [point.x - area.x, point.y - area.y];
    cursor.style.left = point.x + 'px';
    cursor.style.top = point.y + 'px';
    const word = available.find(({rect}) => point.x >= rect.left && point.x <= rect.right &&
                                           point.y >= rect.top && point.y <= rect.bottom);
    const previous = selected;
    selected = word ?? null;
    if (moved && !options.auto_hide && !options.auto_lookup) hideLookup();
    if (options.auto_lookup && word && word.element !== previous?.element) lookup(word);
  }

  function repaint() {
    wordsDirty = true;
    if (!active || frame) return;
    frame = win.requestAnimationFrame(() => {
      frame = null;
      render();
    });
  }

  function move(message) {
    const area = bounds();
    if (!active || !area) return;
    if (!position) render();
    if (!position) {
      if (message.action !== 'stick') return;
      position = [area.w / 2, area.h / 2];
    }
    const x = area.x + position[0], y = area.y + position[1];
    const word = message.action === 'move' ? nextWord(getWords(), {x, y}, message.direction, selected) : null;
    if (!word && message.action !== 'stick') return;
    const nextX = clamp(word?.x ?? x + message.x, Math.max(0, area.x), Math.min(win.innerWidth - 1, area.x + area.w));
    const nextY = clamp(word?.y ?? y + message.y, Math.max(0, area.y), Math.min(win.innerHeight - 1, area.y + area.h));
    position = [nextX - area.x, nextY - area.y];
    render(true);
    savePosition();
  }

  let stops = process.env.UKIJITEN_SENTENCE_STOPS;
  win.addEventListener('ukijiten-ocr-render', () => {
    if (stops) separateSentences(doc, stops);
    repaint();
  });
  ipc.on('ukijiten-sentence-stops', (_event, value) => {
    stops = value;
    separateSentences(doc, stops);
  });
  win.addEventListener('resize', repaint);
  ipc.on('screen-ocr-gamepad-popup', (_event, open) => {
    popupOpen = open;
    popupPending = false;
    if (!open) popupWord = null;
  });
  ipc.on('screen-ocr-gamepad', (_event, message) => {
    switch (message.action) {
      case 'options':
        options = message;
        hideLookup();
        selected = null;
        repaint();
        break;
      case 'geometry':
        if (message.scope !== scope) {
          savePosition(true);
          hideLookup();
          position = message.position;
          selected = null;
        }
        scope = message.scope;
        region = message.region;
        wordsDirty = true;
        break;
      case 'activate':
        active = message.active;
        selected = null;
        if (active) {
          wordsDirty = true;
          render();
        } else {
          savePosition(true);
          hideLookup();
          cursor.hidden = true;
        }
        break;
      case 'reset':
        savePosition(true);
        active = false;
        hideLookup();
        cursor.hidden = true;
        scope = '';
        region = position = selected = null;
        break;
      case 'move':
      case 'stick':
        move(message);
        break;
      case 'lookup':
        if (!active || options.auto_lookup) break;
        render();
        if (options.lookup_mode === 'toggle' && (popupOpen || popupPending) &&
            (!options.auto_hide || popupWord === selected?.element)) hideLookup();
        else lookup(selected);
        break;
      case 'lookup_release':
        if (!options.auto_hide) hideLookup();
        break;
    }
  });
}

module.exports = {attachOverlayGamepad, nextWord, separateSentences};
