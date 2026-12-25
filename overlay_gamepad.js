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
  if (current) point = current;
  const axis = word => (word.x - point.x) * dx + (word.y - point.y) * dy;
  const cross = word => Math.abs((word.x - point.x) * dy - (word.y - point.y) * dx);
  const sameLine = word => word.line === current?.line;
  const alongLine = current && (current.vertical ? dy !== 0 : dx !== 0);
  const candidates = words.filter(word => word !== current && (!current || alongLine || !sameLine(word)));
  const ahead = candidates.filter(word => axis(word) > 2);
  const onLine = alongLine ? ahead.filter(sameLine) : [];
  const targets = onLine.length ? onLine : ahead.length ? ahead : candidates.filter(word => axis(word) < -2);
  const score = word => (ahead.length ? axis(word) : axis(word) * .25) + cross(word) * 4;
  return targets.reduce((best, word) => !best || score(word) < score(best) ? word : best, null);
}

function nearestWord(words, x, y) {
  let best, nearest = Infinity;
  for (const word of words) {
    const {left, top, right, bottom} = word.rect;
    const distance = Math.max(0, left-x, x-right)**2 + Math.max(0, top-y, y-bottom)**2;
    if (distance < nearest) { best = word; nearest = distance; }
  }
  return best;
}

function inkBounds(rects) {
  const box = {x1:Infinity, y1:Infinity, x3:-Infinity, y3:-Infinity};
  for (const r of rects) {
    box.x1 = Math.min(box.x1,r.x1);
    box.y1 = Math.min(box.y1,r.y1);
    box.x3 = Math.max(box.x3,r.x3);
    box.y3 = Math.max(box.y3,r.y3);
  }
  return box;
}

// The helper evens out the heights and tops of every glyph in a line.
// Restore the scanner's own ink rectangles, preserving the helper's subdivision
// of multi-character boxes (including mixed half- and full-width advances).
function alignGlyphs(win, lines, height) {
  const merged = new Map();
  if (!lines || !win.innerHeight) return merged;
  const boxes = new Map();
  for (const element of win.document.querySelectorAll('.text-box[data-line-index]')) {
    if (!element.textContent.trim()) continue;
    const index = Number(element.dataset.lineIndex);
    if (!boxes.has(index)) boxes.set(index, []);
    boxes.get(index).push(element);
  }
  for (const [index, elements] of boxes) {
    let words = lines[index]?.words?.filter(item => item.text?.trim() && item.bounding_rect);
    if (!words?.length) continue;
    // A run of individual Latin glyphs can become a single span in the
    // helper. Keep its real word boundaries, including gaps of any width.
    if (elements.length === 1 && words.length > 1) {
      const text = elements[0].textContent;
      if (words.map(w=>w.text.trim()).join('') !== text.replace(/\s/g,'') ||
          words.some(w=>Array.from(w.text.trim()).length !== 1)) continue;
      let i = 0;
      const glyphs = Array.from(text, char => {
        if (!char.trim()) return null;
        const r = words[i++].bounding_rect;
        return {x1:r.x1*win.innerWidth,y1:r.y1*height,x3:r.x3*win.innerWidth,y3:r.y3*height};
      });
      merged.set(elements[0], glyphs);
      words = [{text, bounding_rect:inkBounds(words.map(w=>w.bounding_rect))}];
    }
    let start = 0;
    for (const {text, bounding_rect:box} of words) {
      const value = text.replace(/\s/g,'');
      let end = start, actual = '';
      while (end < elements.length && actual.length < value.length) {
        actual += elements[end++].textContent.replace(/\s/g,'');
      }
      if (actual !== value) break;
      const single = end === start + 1;
      const vertical = elements[start].style.writingMode === 'vertical-rl';
      // Retain the helper's advance proportions when a word was split.
      // Percentages of a fractional-scale web viewport can drift by a
      // physical pixel. Project directly into the scanner's display units.
      const pos = vertical ? 'top' : 'left';
      const extent = vertical ? 'height' : 'width';
      const origin = parseFloat(elements[start].style[pos]);
      const last = elements[end-1].style;
      const span = parseFloat(last[pos]) + parseFloat(last[extent]) - origin;
      const left = box.x1 * win.innerWidth, top = box.y1 * height;
      const w = (box.x3 - box.x1) * win.innerWidth, h = (box.y3 - box.y1) * height;
      for (let i = start; i < end; ++i) {
        const style = elements[i].style;
        if (single || vertical) {
          style.left = left + 'px';
          style.width = w + 'px';
        }
        if (single || !vertical) {
          style.top = top + 'px';
          style.height = h + 'px';
        }
        if (!single && span > 0) {
          const unit = (vertical ? h : w) / span;
          style[pos] = ((vertical ? top : left) + (parseFloat(style[pos])-origin)*unit) + 'px';
          style[extent] = parseFloat(style[extent])*unit + 'px';
        }
      }
      start = end;
    }
  }
  return merged;
}

function lineWords(elements, ranges, merged) {
  const text = elements.map(element => element.textContent).join('');
  const words = [];
  let index = 0, offset = 0;
  for (const [start, end] of ranges(text)) {
    let first, left = Infinity, right = -Infinity, top = Infinity, bottom = -Infinity;
    while (index < elements.length && offset < end) {
      const element = elements[index];
      const count = Array.from(element.textContent).length;
      const next = offset + count;
      if (next > start && count) {
        const rect = element.getBoundingClientRect();
        if (rect.width && rect.height) {
          const vertical = element.style.writingMode === 'vertical-rl';
          // Lexical OCR can put several words into one DOM node.
          const visible = Array.from(element.textContent.trimEnd()).length || count;
          const a = Math.min(1, Math.max(0, start - offset) / visible);
          const b = Math.min(1, (end - offset) / visible);
          const ink = merged.get(element)?.slice(Math.max(0,start-offset),end-offset).filter(Boolean);
          const bounds = ink?.length ? inkBounds(ink) : null;
          const x1 = bounds?.x1 ?? rect.left + (vertical ? 0 : rect.width * a);
          const x2 = bounds?.x3 ?? rect.left + (vertical ? rect.width : rect.width * b);
          const y1 = bounds?.y1 ?? rect.top + (vertical ? rect.height * a : 0);
          const y2 = bounds?.y3 ?? rect.top + (vertical ? rect.height * b : rect.height);
          first ??= {element, line:element.dataset.lineIndex, vertical, offset:Math.max(0,start-offset),
            lookupX:(x1+x2)/2, lookupY:(y1+y2)/2};
          left = Math.min(left,x1); right = Math.max(right,x2);
          top = Math.min(top,y1); bottom = Math.max(bottom,y2);
        }
      }
      if (next > end) break;
      offset = next;
      ++index;
    }
    if (first) words.push({...first, x:(left+right)/2, y:(top+bottom)/2, rect:{left,top,right,bottom}});
  }
  return words;
}

function attachOverlayGamepad(ipc, win = window) {
  const doc = win.document;
  const ranges = require('./ocr_words.js');
  const cursor = doc.createElement('img');
  cursor.alt = '';
  cursor.className = 'ukijiten-input-cursor';
  cursor.hidden = true;
  cursor.setAttribute('aria-hidden', 'true');
  const guideStyle = 'position:fixed;pointer-events:none;user-select:none;box-sizing:border-box;';
  cursor.style.cssText = guideStyle + 'object-fit:contain;z-index:99999';
  const outlines = doc.createElement('div');
  outlines.style.cssText = 'display:contents;pointer-events:none;user-select:none';
  outlines.setAttribute('aria-hidden','true');
  doc.body.append(outlines, cursor);
  let active = false, region, scope = '', position, options = {};
  let sourceLines, merged = new Map(), awaitingScan = false;
  let words = [], wordsDirty = true, selected, popupWord, popupOpen = false, popupPending = false, hideTimer;
  let frame, savedAt = 0, pendingMemory, targetSequence = 0;
  // Some helper versions reserve the very last desktop row to avoid entering
  // fullscreen. Coordinates are still relative to the full captured monitor.
  const displayHeight = () => win.screen?.height === win.innerHeight + 1 ? win.screen.height : win.innerHeight;
  const bounds = () => {
    if (!region) return null;
    const [x, y, w, h] = region;
    return {x: x * win.innerWidth, y: y * displayHeight(), w: w * win.innerWidth, h: h * displayHeight()};
  };
  const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
  const control = (action, values = {}) => win.postMessage({type:'gsm-yomitan-control', action, ...values}, '*');

  function drawOutlines() {
    const nodes = [];
    if (active && options.show_boxes !== false) {
      for (const {rect:{left,top,right,bottom}} of words) {
        const box = doc.createElement('i');
        // The native helper includes this class in the transparent window shape.
        box.className = 'ukijiten-word-outline ukijiten-input-cursor';
        box.style.cssText = guideStyle + 'z-index:998;border:1px solid ' + (options.box_color || '#88d7bc');
        Object.assign(box.style, {left:left+'px',top:top+'px',width:(right-left)+'px',height:(bottom-top)+'px'});
        nodes.push(box);
      }
    }
    outlines.replaceChildren(...nodes);
  }

  function getWords() {
    if (!wordsDirty) return words;
    wordsDirty = false;
    const area = bounds();
    const lines = new Map();
    for (const element of doc.querySelectorAll('.text-box[data-line-index]')) {
      const key = element.dataset.lineIndex;
      if (!lines.has(key)) lines.set(key, []);
      lines.get(key).push(element);
    }
    words = [...lines.values()].flatMap(elements => lineWords(elements, ranges, merged)).filter(({x,y}) =>
      x >= 0 && x < win.innerWidth && y >= 0 && y < win.innerHeight &&
      (!area || x >= area.x - 2 && x <= area.x + area.w + 2 && y >= area.y - 2 && y <= area.y + area.h + 2));
    drawOutlines();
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
    popupWord = word;
    popupPending = true;
    let targetId, x = word.lookupX, y = word.lookupY;
    if (!word.offset) {
      targetId = 'ukijiten-' + ++targetSequence;
      const attribute = 'data-gsm-yomitan-lookup-target';
      word.element.setAttribute(attribute, targetId);
      setTimeout(() => {
        if (word.element.getAttribute(attribute) === targetId) word.element.removeAttribute(attribute);
      }, 1200);
    } else if (word.element.firstChild?.nodeType === 3) {
      // A target ID always starts at character zero. For later words in one
      // lexical span, use Yomitan's point lookup at the actual first character.
      const range = doc.createRange();
      const chars = Array.from(word.element.textContent);
      const start = chars.slice(0, word.offset).join('').length;
      range.setStart(word.element.firstChild, start);
      range.setEnd(word.element.firstChild, start + chars[word.offset].length);
      const rect = range.getBoundingClientRect();
      if (rect.width && rect.height) {
        x = rect.left + rect.width * .25;
        y = rect.top + rect.height / 2;
      }
    }
    ipc.send('screen-ocr-lookup-start');
    control('lookup-point', {targetId, x, y});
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
    if (!active || !area || awaitingScan) { cursor.hidden = true; return; }
    const available = getWords();
    if (!available.length) {
      cursor.hidden = true;
      selected = null;
      if (popupWord) hideLookup();
      return;
    }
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
    if (options.auto_lookup && word && word !== previous) lookup(word);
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
    if (!position || wordsDirty) render();
    if (!position || !words.length) return;
    const x = area.x + position[0], y = area.y + position[1];
    const word = message.action === 'move' ? nextWord(words, {x, y}, message.direction, selected) :
      message.action === 'touch' ? nearestWord(words, area.x + message.x*area.w, area.y + message.y*area.h) : null;
    if (!word && message.action !== 'stick') return;
    if (word && x === word.x && y === word.y) return;
    const nextX = clamp(word?.x ?? x + message.x, Math.max(0, area.x), Math.min(win.innerWidth - 1, area.x + area.w));
    const nextY = clamp(word?.y ?? y + message.y, Math.max(0, area.y), Math.min(win.innerHeight - 1, area.y + area.h));
    position = [nextX - area.x, nextY - area.y];
    render(true);
    savePosition();
  }

  let stops = process.env.UKIJITEN_SENTENCE_STOPS;
  // Capture the original normalized boxes before the helper lays out its spans.
  ipc.prependListener('overlay-websocket-data', (_event, payload) => {
    if (payload?.type !== 'ws2' || typeof payload.data !== 'string') return;
    let result;
    try { result = JSON.parse(payload.data); } catch { return; }
    if (result.type === 'overlay_clear') sourceLines = null;
    if (result.type === 'word_coordinates') {
      sourceLines = result.navigation_region && Array.isArray(result.data) ? result.data : null;
    }
  });
  function alignAndRepaint() {
    merged = alignGlyphs(win, sourceLines, displayHeight());
    repaint();
  }
  win.addEventListener('ukijiten-ocr-render', () => {
    awaitingScan = false;
    if (stops) separateSentences(doc, stops);
    alignAndRepaint();
  });
  ipc.on('ukijiten-sentence-stops', (_event, value) => {
    stops = value;
    separateSentences(doc, stops);
  });
  win.addEventListener('resize', alignAndRepaint);
  ipc.on('screen-ocr-gamepad-popup', (_event, open) => {
    popupOpen = open;
    popupPending = false;
    if (!open) popupWord = null;
  });
  ipc.on('screen-ocr-gamepad', (_event, message) => {
    switch (message.action) {
      case 'options':
        if (options.auto_lookup !== message.auto_lookup || options.lookup_mode !== message.lookup_mode) {
          hideLookup();
          selected = null;
        }
        options = message;
        if (options.cursor_src) cursor.src = options.cursor_src;
        cursor.style.width = cursor.style.height = (options.cursor_size || 16) + 'px';
        cursor.style.transform = options.cursor_style === 'arrow' ? 'translate(-8.333%, -8.333%)' : 'translate(-50%, -50%)';
        if (active) {
          drawOutlines();
          render();
        }
        break;
      case 'geometry':
        if (message.scope !== scope) {
          savePosition(true);
          hideLookup();
          position = message.position;
          selected = null;
          // Geometry precedes its scan. Don't seed a new game's position
          // or trigger automatic lookup using the previous game's spans.
          if (scope) {
            awaitingScan = true;
            words = [];
            outlines.replaceChildren();
            cursor.hidden = true;
          }
        }
        scope = message.scope;
        region = message.region;
        repaint();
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
          outlines.replaceChildren();
        }
        break;
      case 'reset':
        savePosition(true);
        active = false;
        hideLookup();
        cursor.hidden = true;
        outlines.replaceChildren();
        sourceLines = null;
        awaitingScan = false;
        merged.clear();
        words = [];
        wordsDirty = true;
        scope = '';
        region = position = selected = null;
        break;
      case 'move':
      case 'stick':
      case 'touch':
        move(message);
        break;
      case 'lookup':
        if (!active || options.auto_lookup) break;
        render();
        if (options.lookup_mode === 'toggle' && (popupOpen || popupPending) &&
            (!options.auto_hide || popupWord === selected)) hideLookup();
        else lookup(selected);
        break;
      case 'lookup_release':
        if (!options.auto_hide) hideLookup();
        break;
    }
  });
}

module.exports = {attachOverlayGamepad, nextWord, separateSentences};
