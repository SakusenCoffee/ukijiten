((action, options) => {
  if (!['http:', 'https:', 'file:'].includes(location.protocol)) return 'null';

  const key = Symbol.for('ukijiten.manga.ocr');
  const state = window[key] ||= { images: new WeakMap(), serial: 0 };
  const clear = () => {
    state.layer?.remove();
    state.layer = null;
    state.frame = null;
  };
  if (action === 'clear') {
    state.expires = 0;
    state.hotkey = '';
    state.requested = false;
    clear();
    return 'null';
  }

  function visibleBox(element) {
    const bounds = element.getBoundingClientRect();
    const width = element.clientWidth;
    const height = element.clientHeight;
    if (!width || !height || !element.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return null;
    const left = Math.max(0, bounds.left);
    const top = Math.max(0, bounds.top);
    const right = Math.min(innerWidth, bounds.right);
    const bottom = Math.min(innerHeight, bounds.bottom);
    if (right - left < 48 || bottom - top < 48) return null;
    return [left, top, right - left, bottom - top];
  }

  function findFrame() {
    const candidates = [];
    for (const element of document.images) {
      if (!element.complete || element.naturalWidth < 200 || element.naturalHeight < 260) continue;
      const box = visibleBox(element);
      if (box) candidates.push({element, box, area: box[2] * box[3]});
    }
    candidates.sort((a, b) => b.area - a.area);
    const candidate = options.mode === 'image' ? candidates[0] : null;
    if (!candidate && options.mode !== 'area') return null;
    const element = candidate?.element;
    const box = candidate?.box || [0, 0, innerWidth, innerHeight];
    if (element && !state.images.has(element)) state.images.set(element, ++state.serial);
    const viewport = options.mode === 'area' ? [
      Math.round(scrollX), Math.round(scrollY), innerWidth, innerHeight,
      ...candidates.slice(0, 3).map(item => item.element.currentSrc.slice(0, 1000)),
      canvasFingerprint(),
    ] : [];
    const id = JSON.stringify([location.href, performance.timeOrigin, options.mode,
      element?.currentSrc?.slice(0, 3000), state.images.get(element), ...viewport]);
    return {id, element, box};
  }

  function canvasFingerprint() {
    const source = Array.from(document.querySelectorAll('canvas')).find(canvas =>
      canvas.width >= 200 && canvas.height >= 260 && visibleBox(canvas));
    if (!source) return '';
    const sample = document.createElement('canvas');
    sample.width = sample.height = 12;
    try {
      sample.getContext('2d').drawImage(source, 0, 0, 12, 12);
      return sample.toDataURL();
    } catch (_) {
      return '';
    }
  }

  function placeLayer() {
    if (!state.layer || !state.frame) return;
    const {element, geometry} = state.frame;
    const bounds = element?.getBoundingClientRect();
    const [left, top, width, height] = geometry;
    const box = bounds ?
      [bounds.left + bounds.width * left, bounds.top + bounds.height * top, bounds.width * width, bounds.height * height] :
      [left - scrollX, top - scrollY, width, height];
    Object.assign(state.layer.style, {left: box[0] + 'px', top: box[1] + 'px',
      width: box[2] + 'px', height: box[3] + 'px'});
  }

  if (!state.initialized) {
    state.initialized = true;
    addEventListener('scroll', placeLayer, {capture: true, passive: true});
    addEventListener('resize', placeLayer, {passive: true});
    addEventListener('keydown', event => {
      if (!event.isTrusted || Date.now() > state.expires || !state.hotkey || event.repeat || event.isComposing ||
          event.target.closest?.('input, textarea, select, [contenteditable]:not([contenteditable="false"])')) return;
      const pressed = [event.ctrlKey && 'Ctrl', event.altKey && 'Alt', event.shiftKey && 'Shift',
        event.metaKey && 'Meta', event.code].filter(Boolean).join('+');
      if (pressed === state.hotkey) {
        event.preventDefault();
        event.stopImmediatePropagation();
        state.requested = true;
      }
    }, true);
  }

  state.hotkey = options.hotkey;
  state.expires = Date.now() + 3500;
  clearTimeout(state.expiryCheck);
  state.expiryCheck = setTimeout(() => {
    state.requested = false;
    clear();
  }, 3500);

  const frame = findFrame();
  if (state.frame && state.frame.id !== frame?.id) clear();
  if (action === 'probe') {
    if (!options.overlay) clear();
    placeLayer();
    const requested = Boolean(state.requested);
    state.requested = false;
    return JSON.stringify({id: frame?.id || '', title: document.title, visible: !document.hidden, requested});
  }
  if (!frame || frame.id !== options.id) return 'null';
  const {element, box} = frame;
  if (action === 'capture') {
    clear();
    const [x, y, width, height] = box;
    const clip = [x + scrollX, y + scrollY, width, height];
    if (!element) return JSON.stringify({clip, geometry: clip});
    const bounds = element.getBoundingClientRect();
    const geometry = [(x - bounds.left) / bounds.width, (y - bounds.top) / bounds.height,
      width / bounds.width, height / bounds.height];
    // Draw decoded pixels when the page can access them. Cross-origin images use the browser's clip.
    const canvas = document.createElement('canvas');
    const scale = Math.min(1, 2800 / Math.max(element.naturalWidth, element.naturalHeight));
    canvas.width = Math.max(1, Math.round(element.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(element.naturalHeight * scale));
    const style = getComputedStyle(element);
    let imageGeometry;
    if (style.objectFit === 'fill') imageGeometry = [0, 0, 1, 1];
    else if (style.objectFit === 'contain' && style.objectPosition === '50% 50%') {
      const ratio = Math.min(bounds.width / element.naturalWidth, bounds.height / element.naturalHeight);
      const w = element.naturalWidth * ratio / bounds.width, h = element.naturalHeight * ratio / bounds.height;
      imageGeometry = [(1 - w) / 2, (1 - h) / 2, w, h];
    }
    try {
      if (imageGeometry) {
        canvas.getContext('2d').drawImage(element, 0, 0, canvas.width, canvas.height);
        const image = canvas.toDataURL('image/jpeg', .94).split(',')[1];
        return JSON.stringify({image, geometry: imageGeometry});
      }
    } catch (error) {
      if (error.name !== 'SecurityError') throw error;
    }
    const url = imageGeometry && /^https?:\/\//i.test(element.currentSrc) ? element.currentSrc : '';
    return JSON.stringify({clip, geometry, url, image_geometry: imageGeometry});
  }
  if (action === 'overlay') {
    clear();
    state.frame = {...frame, geometry: options.geometry};
    const layer = document.createElement('div');
    state.layer = layer;
    Object.assign(layer.style, {position: 'fixed', zIndex: '2147483646', pointerEvents: 'none'});
    for (const {text, box, vertical} of options.lines) {
      const line = document.createElement('span');
      line.textContent = text;
      line.lang = 'ja';
      const [x, y, w, h] = box;
      Object.assign(line.style, {position: 'absolute', left: x * 100 + '%', top: y * 100 + '%',
        minWidth: w * 100 + '%', minHeight: h * 100 + '%', pointerEvents: 'auto', userSelect: 'text',
        writingMode: vertical ? 'vertical-rl' : 'horizontal-tb', whiteSpace: 'nowrap',
        color: 'transparent', background: 'transparent', textShadow: 'none',
        font: '16px/1.25 sans-serif', padding: '0', margin: '0'});
      line.onpointerenter = () => { line.style.color = '#fff'; line.style.background = '#181820e8'; };
      line.onpointerleave = () => { line.style.color = 'transparent'; line.style.background = 'transparent'; };
      layer.append(line);
    }
    document.documentElement.append(layer);
    placeLayer();
    return 'true';
  }
  return 'null';
})
