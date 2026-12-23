function createMangaOcr(state) {
  const page = document.createElement('div');
  page.id = 'manga-ocr';
  page.className = 'manga-ocr-page';
  page.innerHTML = `
      <section class="stats-surface manga-ocr-controls">
        <div class="manga-ocr-row">
          <label>Source <select data-key="source"></select></label>
          <button type="button" data-action="open">Share browser window…</button>
          <button type="button" data-action="close" hidden>Stop sharing</button>
        </div>
        <form class="manga-ocr-row" data-image-only hidden>
          <label>Image address <input type="url" data-image-url required placeholder="https://"></label>
          <button type="submit" data-scan-url>Scan image</button>
          <button type="button" data-action="scan_clipboard">Scan clipboard</button>
        </form>
        <div class="manga-ocr-row" data-live-only>
          <label><input type="checkbox" data-enabled> Screen OCR</label>
          <button type="button" data-action="scan">Scan now</button>
          <button type="button" data-action="areas_preview" data-window-only>Draw scan areas…</button>
          <label><input type="checkbox" data-key="auto"> Auto scan</label>
        </div>
        <div class="manga-ocr-row">
          <label data-window-only><input type="checkbox" data-key="yomitan"> <span data-overlay-title>Yomitan overlay</span></label>
          <button type="button" data-action="align_overlay" data-window-only>Align overlay…</button>
          <button type="button" data-yomitan-options>Yomitan options</button>
          <span role="status" class="manga-ocr-status" data-window-only data-overlay-status></span>
        </div>
        <div class="manga-ocr-row">
          <span data-live-only>Scan shortcut</span>
          <button type="button" data-live-only data-bind title="Set the Screen OCR shortcut"></button>
          <button type="button" data-live-only data-clear title="Clear scan shortcut" aria-label="Clear scan shortcut">×</button>
          <span role="status" class="manga-ocr-status" data-status></span>
        </div>
      </section>
      <section class="stats-surface manga-ocr-output" hidden>
        <div class="manga-ocr-preview" hidden><canvas width="0" height="0" role="img" aria-label="Scanned manga image"></canvas><div data-boxes></div></div>
        <div class="manga-ocr-transcript">
          <h3>Scanned text</h3>
          <div data-lines lang="ja"></div>
          <div class="manga-ocr-row">
            <button type="button" data-copy>Copy text</button>
            <button type="button" data-lookup>Look up selection</button>
          </div>
        </div>
      </section>
  `;
  const field = selector => page.querySelector(selector);
  const send = (action, fields = {}) => app.manga_ocr_action(JSON.stringify({action, ...fields}));
  const settings = (key, value) => send('setting', {key, value});
  field('[data-image-only]').onsubmit = event => {
    event.preventDefault();
    send('scan_url', {url: field('[data-image-url]').value});
  };
  const source = field('[data-key=source]');
  const enabled = field('[data-enabled]');
  const bind = field('[data-bind]');
  const output = field('.manga-ocr-output');
  const lines = field('[data-lines]');
  const preview = field('.manga-ocr-preview');
  const image = preview.querySelector('canvas');
  const boxes = field('[data-boxes]');
  const lookup = field('[data-lookup]');
  let current, recording = false, selected = '', resultId, requestedResult;
  let transcript = [];

  for (const control of page.querySelectorAll('[data-key]')) {
    control.onchange = () => settings(control.dataset.key, control.type === 'checkbox' ? control.checked : control.value);
  }
  let waitingForPreview = false;
  for (const action of page.querySelectorAll('[data-action]')) action.onclick = () => {
    if (action.dataset.action === 'areas_preview') waitingForPreview = true;
    send(action.dataset.action);
  };
  field('[data-yomitan-options]').onclick = () => app.screen_ocr_action('yomitan');
  enabled.onchange = () => send('enable', {value: enabled.checked});
  bind.onclick = () => {
    recording = !recording;
    bind.textContent = recording ? 'Press a shortcut…' : mangaShortcutLabel(current.settings.hotkey);
  };
  field('[data-clear]').onclick = () => {
    recording = false;
    settings('hotkey', '');
  };
  page.addEventListener('keydown', event => {
    if (event.repeat || event.isComposing) return;
    const shortcut = [event.ctrlKey && 'Ctrl', event.altKey && 'Alt', event.shiftKey && 'Shift',
      event.metaKey && 'Meta', event.code].filter(Boolean).join('+');
    if (recording) {
      event.preventDefault();
      event.stopPropagation();
      if (/^(Control|Alt|Shift|Meta)(Left|Right)$/.test(event.code)) return;
      if (!/^(?:Tab|CapsLock|NumLock|ContextMenu|Unidentified)$/.test(event.code) && event.key !== 'Escape') {
        settings('hotkey', shortcut);
      }
      recording = false;
      bind.textContent = mangaShortcutLabel(current.settings.hotkey);
    } else if (current.enabled && shortcut === current.settings.hotkey && !event.target.closest('button, select, input')) {
      event.preventDefault();
      send('shortcut');
    }
  }, true);

  function updateSelection() {
    const selection = window.getSelection();
    selected = output.contains(selection?.anchorNode) ? selection.toString().trim() : '';
    lookup.disabled = !selected;
  }
  output.onpointerup = output.onkeyup = updateSelection;
  lookup.onclick = () => {
    if (!selected) return;
    const word = selected.replace(/\s+/g, ' ');
    setQuery(word);
    app.search(word);
  };
  field('[data-copy]').onclick = () => app.translation_copy(lines.innerText);

  function releasePreview() {
    image.width = image.height = 0;
  }
  page.releasePreview = releasePreview;

  page.setResult = result => {
    if ((result?.id || '') === resultId) return;
    resultId = result?.id || '';
    output.hidden = !result;
    preview.hidden = !result?.image || image.width === 0;
    if (result?.image) {
      const bytes = Uint8Array.from(atob(result.image), character => character.charCodeAt(0));
      createImageBitmap(new Blob([bytes], {type:'image/jpeg'})).then(bitmap => {
        try {
          if (!page.isConnected || result.id !== resultId) return;
          if (image.width !== bitmap.width || image.height !== bitmap.height) {
            image.width = bitmap.width;
            image.height = bitmap.height;
          }
          image.getContext('2d', {alpha:false}).drawImage(bitmap, 0, 0);
          preview.hidden = false;
        } finally {
          bitmap.close();
        }
      }).catch(() => {
        if (result.id === resultId) preview.hidden = true;
      });
    } else releasePreview();
    const nextLines = result?.lines || [];
    if (transcript.length !== nextLines.length || nextLines.some((line, index) => line.text !== transcript[index])) {
      transcript = nextLines.map(line => line.text);
      lines.replaceChildren(...transcript.map(text => {
        const paragraph = document.createElement('p');
        paragraph.textContent = text;
        return paragraph;
      }));
      lookup.disabled = true;
      selected = '';
    }
    boxes.replaceChildren();
    if (!result?.image) return;
    for (const line of nextLines) {
      const label = document.createElement('span');
      label.textContent = line.text;
      const [x, y, w, h] = line.box.map(value => value * 100 + '%');
      Object.assign(label.style, {left: x, top: y, minWidth: w, minHeight: h});
      if (line.vertical) label.className = 'vertical';
      boxes.append(label);
    }
  };

  page.showAreaPreview = snapshot => {
    if (!waitingForPreview) return;
    waitingForPreview = false;
    const dialog = document.createElement('dialog');
    dialog.className = 'capture-preview manga-area-editor';
    dialog.setAttribute('aria-label', 'Manga scan areas');
    dialog.innerHTML = `
      <p>Drag a box around each manga image to scan.</p>
      <div class="capture-preview-stage"><img alt="Shared browser window" draggable="false"><div data-areas></div></div>
      <div class="capture-actions">
        <button type="button" data-undo>Undo last area</button>
        <button type="button" data-reset>Clear areas</button>
        <button type="button" data-apply>Use areas</button>
        <button type="button" data-cancel>Cancel</button>
      </div>`;
    const stage = dialog.querySelector('.capture-preview-stage');
    const backdrop = dialog.querySelector('[data-areas]');
    stage.querySelector('img').src = 'data:image/jpeg;base64,' + snapshot;
    const areas = [...current.settings.areas];
    const undo = dialog.querySelector('[data-undo]');
    const reset = dialog.querySelector('[data-reset]');
    let start, draft;
    const clamp = value => Math.max(0, Math.min(1, value));
    const point = event => {
      const bounds = stage.getBoundingClientRect();
      return [clamp((event.clientX - bounds.left) / bounds.width), clamp((event.clientY - bounds.top) / bounds.height)];
    };
    const boxAt = event => {
      const [x, y] = point(event);
      return [Math.min(x, start[0]), Math.min(y, start[1]), Math.abs(x - start[0]), Math.abs(y - start[1])];
    };
    function render() {
      backdrop.replaceChildren(...[...areas, ...(draft ? [draft] : [])].map(([x, y, w, h]) => {
        const box = document.createElement('div');
        box.className = 'capture-region';
        Object.assign(box.style, {left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%'});
        return box;
      }));
      undo.disabled = reset.disabled = areas.length === 0;
    }
    stage.onpointerdown = event => {
      if (event.button !== 0 || areas.length === 8) return;
      start = point(event);
      stage.setPointerCapture(event.pointerId);
    };
    stage.onpointermove = event => {
      if (!start) return;
      draft = boxAt(event);
      render();
    };
    stage.onpointerup = event => {
      if (!start) return;
      const box = boxAt(event);
      start = draft = null;
      if (box[2] >= .01 && box[3] >= .01) areas.push(box);
      render();
    };
    stage.onpointercancel = () => { start = draft = null; render(); };
    undo.onclick = () => { areas.pop(); render(); };
    reset.onclick = () => { areas.length = 0; render(); };
    dialog.querySelector('[data-apply]').onclick = () => { settings('areas', areas); dialog.close(); };
    dialog.querySelector('[data-cancel]').onclick = () => dialog.close();
    dialog.onclose = () => dialog.remove();
    page.append(dialog);
    render();
    dialog.showModal();
  };

  page.update = next => {
    current = next;
    for (const control of page.querySelectorAll('[data-key]:not([data-key=source])')) {
      const value = next.settings[control.dataset.key];
      if (control.type === 'checkbox') control.checked = value;
      else control.value = value;
    }
    const ready = next.browser_state === 'ready';
    const closed = next.browser_state === 'closed';
    const desktop = next.settings.source === 'desktop';
    const sharedWindow = desktop || next.settings.source === 'window';
    const monitors = next.monitors || [];
    const selectedSource = desktop ? 'display:' + next.settings.monitor : next.settings.source;
    const disconnected = desktop && next.settings.monitor !== 'all' &&
      !monitors.some(display => display.id === next.settings.monitor);
    const sourceList = JSON.stringify([monitors, disconnected ? selectedSource : '']);
    if (source.dataset.list !== sourceList) {
      source.dataset.list = sourceList;
      const counts = new Map();
      for (const {label} of monitors) counts.set(label, (counts.get(label) || 0) + 1);
      const displays = monitors.map(({id, label}) =>
        new Option(counts.get(label) > 1 ? `${label} (${id})` : label, 'display:' + id));
      if (disconnected) {
        const option = new Option(next.settings.monitor + ' (disconnected)', selectedSource);
        option.disabled = true;
        displays.push(option);
      }
      source.replaceChildren(...displays, new Option('All displays', 'display:all'),
        new Option('Existing browser window', 'window'), new Option('Image link or clipboard', 'url'));
    }
    source.value = selectedSource;
    const overlayControl = field('[data-key=yomitan], [data-key=desktop_overlay]');
    overlayControl.dataset.key = desktop ? 'desktop_overlay' : 'yomitan';
    overlayControl.checked = Boolean(next.settings[overlayControl.dataset.key]);
    const imageSource = next.settings.source === 'url';
    for (const control of page.querySelectorAll('[data-window-only]')) control.hidden = !sharedWindow;
    for (const control of page.querySelectorAll('[data-live-only]')) control.hidden = imageSource;
    field('[data-image-only]').hidden = !imageSource;
    const blocked = captureLocks.game;
    field('[data-scan-url]').disabled = field('[data-action=scan_clipboard]').disabled = next.busy || blocked;
    source.disabled = !closed || next.busy;
    field('[data-action=open]').textContent = desktop ? 'Share screen…' : 'Share browser window…';
    field('[data-action=open]').hidden = !closed || imageSource;
    field('[data-action=open]').disabled = blocked || disconnected;
    field('[data-action=close]').hidden = closed;
    field('[data-action=close]').disabled = next.browser_state === 'closing';
    enabled.disabled = blocked || !ready;
    enabled.checked = next.enabled;
    field('[data-action=areas_preview]').hidden = desktop || !sharedWindow;
    field('[data-action=areas_preview]').disabled = blocked || !ready;
    field('[data-action=scan]').disabled = blocked || !next.enabled || (!desktop && !next.settings.areas.length);
    overlayControl.disabled = !ready && !desktop;
    if (next.local_overlay) {
      field('[data-overlay-title]').textContent = 'Dictionary overlay';
      field('[data-yomitan-options]').textContent = 'Popup settings';
    }
    const align = field('[data-action=align_overlay]');
    align.hidden = desktop || !sharedWindow || !next.settings.yomitan || !next.can_align;
    align.disabled = !next.enabled;
    const overlayStatus = field('[data-overlay-status]');
    const overlayMessage = next.overlay_status || '';
    if (overlayStatus.textContent !== overlayMessage) overlayStatus.textContent = overlayMessage;
    const shortcutLabel = mangaShortcutLabel(next.settings.hotkey);
    if (!recording && bind.textContent !== shortcutLabel) bind.textContent = shortcutLabel;
    const status = field('[data-status]');
    const message = blocked ? 'Stop Game OCR before starting Screen OCR.' : next.status ||
      ({opening: desktop ? 'Share the selected displays…' : 'Choose your browser window…', closing: 'Stopping…'})[next.browser_state] || '';
    if (status.textContent !== message) status.textContent = message;
    if (!next.result_id) page.setResult(null);
    if (next.result_id !== requestedResult) {
      requestedResult = next.result_id;
      const identifier = requestedResult;
      if (identifier) app.manga_ocr_result(identifier, payload => {
        if (page.isConnected && requestedResult === identifier) page.setResult(JSON.parse(payload));
      });
    }
  };
  page.update(state);
  return page;
}

function mangaShortcutLabel(shortcut) {
  return shortcut ? shortcut.replace(/\bKey(?=[A-Z]\b)|\bDigit(?=\d\b)/g, '').replaceAll('+', ' + ') : 'Set shortcut';
}

function updateMangaOcr(state) {
  mangaOcrState = state;
  document.getElementById('manga-ocr')?.update(state);
}

function showMangaAreaPreview(image) {
  document.getElementById('manga-ocr')?.showAreaPreview(image);
}
