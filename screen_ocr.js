let screenOcrTab = 'ocr';
let captureSection = 'window';
let screenOcrState;
let mangaOcrState;
let captureLocks = {game:false, manga:false};
let captureTranscript = [];
const captureSectionVisibility = new Map();

function captureDisclosure(section, id, label, initiallyOpen = true) {
  const header = document.createElement('header');
  header.className = 'capture-section-header';
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'capture-section-toggle';
  toggle.textContent = label;
  const body = document.createElement('div');
  body.id = `capture-${id}-section`;
  toggle.setAttribute('aria-controls', body.id);
  const setOpen = open => {
    captureSectionVisibility.set(id, open);
    toggle.setAttribute('aria-expanded', String(open));
    body.hidden = !open;
  };
  setOpen(captureSectionVisibility.get(id) ?? initiallyOpen);
  toggle.onclick = () => setOpen(body.hidden);
  header.append(toggle);
  section.append(header, body);
  return {header, body, setOpen};
}

function openScreenOcr(state, games, transcript, manga, locks, initial = null) {
  closeSettings();
  mangaOcrState = manga;
  captureLocks = locks;
  const area = createAppPage('Capture and games', 'screen-ocr');
  const page = document.createElement('div');
  page.className = 'reading-stats capture-page';
  area.replaceChildren(page);
  const top = document.createElement('header');
  top.className = 'stats-section-head capture-header';
  const activity = document.createElement('div');
  activity.className = 'capture-live-indicators';
  const quickCapture = document.createElement('div');
  quickCapture.className = 'capture-quick-controls';
  quickCapture.append('OCR');
  button(quickCapture, 'capture-quick-toggle', '▶', () => {
    const action = screenOcrState.state === 'running' ? 'capture-pause' : 'capture-start';
    document.getElementById(action).click();
  });
  button(quickCapture, 'capture-quick-stop', '×', () => document.getElementById('capture-stop').click());
  activity.append(quickCapture);
  const quickStats = document.createElement('div');
  quickStats.className = 'capture-quick-controls';
  quickStats.append('Stats');
  button(quickStats, 'capture-quick-stats', '❚❚', () => document.getElementById('capture-toggle-stats').click());
  const statsStatus = document.createElement('span');
  statsStatus.className = 'capture-live-indicator';
  statsStatus.id = 'capture-stats-activity';
  statsStatus.setAttribute('role', 'status');
  statsStatus.append(document.createElement('strong'));
  quickStats.append(statsStatus);
  activity.append(quickStats);

  const overlayStatus = document.createElement('span');
  overlayStatus.className = 'capture-live-indicator';
  overlayStatus.id = 'capture-overlay-activity';
  overlayStatus.setAttribute('role', 'status');
  overlayStatus.append('Overlay', document.createElement('strong'));
  activity.append(overlayStatus);
  const title = document.createElement('h2');
  title.textContent = 'OCR Capture';

  top.append(title, activity);
  page.append(top);
  screenOcrTab = initial?.tab === 'games' ? 'games' : 'ocr';
  const dashboard = document.createElement('div');
  dashboard.className = 'capture-dashboard';
  const controls = document.createElement('section');
  controls.className = 'stats-surface capture-controls';
  controls.innerHTML = `
    <header class="capture-section-header"></header>
    <div id="capture-game-window-section"></div>
    <section class="capture-ocr-settings">
      <header class="capture-section-header"><h3 class="capture-section-title">OCR</h3></header>
      <div id="capture-recognition-section"></div>
    </section>`;
  const ocrSettings = controls.querySelector('.capture-ocr-settings');
  const fields = document.createElement('div');
  fields.className = 'capture-fields capture-ocr-fields';
  const sourceFields = document.createElement('div');
  sourceFields.className = 'capture-fields capture-source-fields';
  const save = patch => {
    app.screen_ocr_save(JSON.stringify(patch));
  };
  function field(key, text, type, options = {}, group = fields) {
    const row = document.createElement('label');
    const input = document.createElement(type === 'select' ? 'select' : 'input');
    input.dataset.captureSetting = key;
    if (type === 'select') {
      for (const [value, label] of Object.entries(options)) input.add(new Option(label, value));
    } else {
      input.type = type;
      Object.assign(input, options);
    }
    if (type === 'checkbox') input.checked = state.settings[key];
    else input.value = state.settings[key] ?? '';
    input.onchange = () => {
      if (input.checkValidity()) {
        save({[key]: type === 'checkbox' ? input.checked : type === 'number' ? input.valueAsNumber : input.value});
        if (type === 'password') input.value = '';
      }
    };
    row.append(document.createTextNode(text), input);
    group.append(row);
    return row;
  }
  const sourceRow = document.createElement('div');
  sourceRow.className = 'capture-actions capture-area-actions';
  const sourceLabel = document.createElement('label');
  const source = document.createElement('select');
  source.id = 'capture-source';
  source.add(new Option(state.native_source_label, 'screen'));
  source.add(new Option('OBS', 'obs'));
  source.value = state.settings.source;
  source.onchange = () => save({source: source.value});
  sourceLabel.append('Capture source', source);
  sourceRow.append(sourceLabel);
  sourceFields.append(sourceRow);
  const obsSourceRow = document.createElement('label');
  obsSourceRow.className = 'capture-obs-field';
  const obsSource = document.createElement('select');
  obsSource.id = 'capture-obs-source';
  obsSource.onfocus = () => app.screen_ocr_action('refresh_obs_sources');
  obsSource.onchange = () => save({obs_source: obsSource.value});
  obsSourceRow.append('OBS source', obsSource);
  sourceFields.append(obsSourceRow);
  if (state.monitors.length > 1) {
    const row = document.createElement('label');
    const monitor = document.createElement('select');
    monitor.id = 'capture-monitor';
    for (const name of state.monitors) monitor.add(new Option(name, name));
    if (state.monitors.includes(state.settings.monitor)) monitor.value = state.settings.monitor;
    monitor.onchange = () => save({monitor: monitor.value});
    row.append(document.createTextNode('Monitor'), monitor);
    row.id = 'capture-monitor-row';
    sourceFields.append(row);
  }
  const connection = document.createElement('div');
  connection.className = 'capture-obs-field capture-obs-connection';
  field('obs_port', 'WebSocket port', 'number', {min: 1, max: 65535, required: true}, connection);
  field('obs_password', '', 'password', {autocomplete: 'off', ariaLabel: 'OBS WebSocket password'}, connection);
  sourceFields.append(connection);
  field('automatic', 'Auto', 'checkbox', {}, ocrSettings.firstElementChild).className = 'capture-auto-setting';
  field('ocr_model', 'Model', 'select', state.ocr_models);
  field('ocr_two_pass', 'Two-pass OCR', 'checkbox');
  const vision = document.createElement('div');
  vision.id = 'capture-vision';
  vision.className = 'capture-fields';
  fields.append(vision);
  const provider = field('vision_provider', 'Provider', 'select', {
    ollama:'Local model · Ollama', lmstudio:'Local model · LM Studio', compatible:'Local OpenAI-compatible server'
  }, vision).lastElementChild;
  provider.onchange = () => save({vision_provider: provider.value, vision_url:state.vision_servers[provider.value], vision_model:''});
  field('vision_url', 'Server URL', 'text', {required:true, maxLength:300}, vision);
  const model = field('vision_model', 'Vision model', 'text', {placeholder:'Enter model ID', maxLength:300}, vision);
  const choices = document.createElement('select');
  choices.id = 'capture-model-choices';
  choices.setAttribute('aria-label', 'Installed models');
  choices.onchange = () => { if (choices.value) save({vision_model:choices.value}); };
  model.append(choices);
  button(model, 'capture-model-load', 'Load models', () => app.screen_ocr_action('vision_models'));
  const info = document.createElement('small');
  info.id = 'capture-model-info';
  vision.append(info);
  field('ocr_stability_model', 'Stability model', 'select', state.ocr_models).className = 'capture-two-pass-field';
  field('ocr_stability_seconds', 'Stability delay (s)', 'number', {min: 0, max: 3, step: 0.05, required: true})
    .className = 'capture-two-pass-field';
  field('ocr_crop_second_pass', 'Crop second pass', 'checkbox').className = 'capture-two-pass-field';
  field('interval', 'Scan interval (s)', 'number', {min: 0.15, max: 10, step: 0.05, required: true});
  field('ocr_scan_scale', 'Scan scale (%)', 'number', {min: 50, max: 100, required: true});
  field('furigana', 'Ignore small text (px)', 'number', {min: 0, max: 100, step: 1, required: true});
  const overlayRow = document.createElement('div');
  overlayRow.className = 'capture-overlay-row';
  const overlayToggle = document.createElement('button');
  overlayToggle.id = 'capture-overlay-toggle';
  overlayToggle.type = 'button';
  overlayToggle.onclick = () => save({overlay: !screenOcrState.settings.overlay});
  const overlayActions = document.createElement('span');
  overlayActions.className = 'capture-overlay-actions';
  overlayActions.append(overlayToggle);
  const optionsLabel = state.local_overlay ? 'UkiYomi' : 'Yomitan options';
  button(overlayActions, 'capture-yomitan-settings', optionsLabel, () => app.screen_ocr_action('yomitan'))
    .setAttribute('aria-label', optionsLabel);
  const align = button(overlayActions, 'capture-obs-align', 'Match monitor', () => save({obs_align: !screenOcrState.settings.obs_align}));
  align.title = 'Use when the OBS image covers the entire selected monitor.';
  overlayRow.append('Overlay', overlayActions);
  const gestures = document.createElement('div');
  gestures.className = 'capture-overlay-gestures';

  const hotkey = document.createElement('button');
  hotkey.type = 'button';
  hotkey.id = 'capture-passthrough-key';
  hotkey.title = 'Passes clicks through overlayed text';
  hotkey.setAttribute('aria-label', 'Change overlay shortcut');
  let recordingKey = false;
  const finishKey = key => {
    recordingKey = false;
    delete hotkey.dataset.recording;
    hotkey.textContent = screenOcrState.passthrough_hotkey || 'F10';
    if (key) app.screen_ocr_action('passthrough_key:' + key);
  };
  hotkey.onclick = () => {
    if (recordingKey) return;
    recordingKey = true;
    hotkey.dataset.recording = 'true';
    hotkey.textContent = 'Press a key or mouse button';
  };
  hotkey.onblur = () => { if (recordingKey) finishKey(); };
  hotkey.onkeydown = event => {
    if (!recordingKey || event.repeat) return;
    const name = event.code.match(/^(?:Key|Digit)([A-Z0-9])$/)?.[1] ||
      ({Space:'Space', Minus:'Minus', Equal:'Equal', BracketLeft:'LeftBrace', BracketRight:'RightBrace',
        Semicolon:'Semicolon', Quote:'Apostrophe', Backquote:'Grave', Backslash:'Backslash',
        Comma:'Comma', Period:'Dot', Slash:'Slash'})[event.code] || event.key;
    if (!/^[A-Za-z0-9_]+$/.test(name)) return;
    event.preventDefault();
    const modifiers = [['Control','Ctrl',event.ctrlKey], ['Shift','Shift',event.shiftKey],
      ['Alt','Alt',event.altKey], ['Meta','Meta',event.metaKey]];
    if (modifiers.some(([key]) => key === event.key)) {
      hotkey.onkeyup = up => {
        if (recordingKey && up.key === event.key) finishKey(modifiers.filter(([, , held]) => held).map(([, label]) => label).join('+'));
      };
      return;
    }
    finishKey([...modifiers.filter(([, , held]) => held).map(([, label]) => label), name].join('+'));
  };
  hotkey.onpointerdown = event => {
    if (!recordingKey) return;
    const mouse = ['Mouse1','Mouse3','Mouse2','Mouse4','Mouse5'][event.button];
    if (!mouse) return;
    event.preventDefault();
    const blocks = type => hotkey.addEventListener(type, click => {
      click.preventDefault();
      click.stopImmediatePropagation();
    }, {once:true,capture:true});
    if (event.button === 0) blocks('click');
    else if (event.button === 2) blocks('contextmenu');
    finishKey(mouse);
  };
  const shortcut = document.createElement('span');
  shortcut.className = 'capture-passthrough-shortcut';
  button(shortcut, 'capture-passthrough-mode', 'Hold to disable', () =>
    save({passthrough_toggle: !screenOcrState.settings.passthrough_toggle}));
  shortcut.append(hotkey);
  gestures.append(shortcut);
  field('double_click_lookup', 'Double-click lookup', 'checkbox', {}, gestures);
  field('triple_click_passthrough', 'Triple-click passthrough', 'checkbox', {}, gestures);
  if (state.local_overlay) gestures.querySelectorAll('label').forEach(row => row.hidden = true);
  overlayRow.append(gestures);
  field('afk_seconds', 'AFK timeout (s)', 'number', {min: 1, max: 86400, required: true});
  ocrSettings.querySelector('#capture-recognition-section').append(fields);
  const advanced = document.createElement('details');
  advanced.className = 'capture-advanced';
  advanced.innerHTML = '<summary class="capture-section-title">Advanced OCR</summary>';
  const extra = document.createElement('div');
  extra.className = 'capture-fields capture-ocr-fields';
  advanced.append(extra);
  const speed = document.createElement('select');
  speed.id = 'capture-speed';
  for (const [name, seconds] of [['Custom',''],['Instant',0.2],['Normal',0.5],['Slow',0.8],['Very slow',1]]) {
    speed.add(new Option(name, seconds));
  }
  speed.onchange = () => {
    if (speed.value) save({interval:Number(speed.value)});
    else {
      const interval = fields.querySelector('[data-capture-setting=interval]');
      interval.focus();
      interval.select();
    }
  };
  const speedRow = document.createElement('label');
  speedRow.append('Text speed', speed);
  extra.append(speedRow);
  field('ocr_preprocess', 'Image cleanup', 'select', {off:'Off', gray:'Grayscale',sharp:'Grayscale + contrast + sharpen'}, extra);
  field('ocr_script', 'Script filter', 'select', {auto:'All detected', ja:'Japanese', zh:'Chinese', ko:'Korean',
    latin:'Latin', cyrillic:'Cyrillic', arabic:'Arabic', devanagari:'Devanagari'}, extra)
    .title = 'Filters recognized lines. MeikiOCR is designed for Japanese.';
  field('repeat_similarity', 'Reading similarity (%)', 'number', {min:50,max:100,required:true}, extra)
    .title = 'Ignore near-duplicate lines in reading stats. Lower values ignore more variations.';
  field('copy_ocr', 'Copy text to clipboard', 'checkbox', {}, extra);
  field('copy_lines', 'Keep line breaks', 'checkbox', {}, extra);
  ocrSettings.append(advanced, captureReadingFilters(save));

  function button(container, id, label, action) {
    const item = document.createElement('button');
    item.type = 'button';
    item.id = id;
    item.textContent = label;
    item.onclick = action;
    container.append(item);
    return item;
  }
  const areaButtons = document.createElement('div');
  areaButtons.className = 'capture-actions';
  sourceRow.append(areaButtons);
  button(areaButtons, 'capture-preview-button', 'Draw area…', () => app.screen_ocr_action('preview'));
  button(areaButtons, 'capture-reset-area', 'Use full monitor', () => {
    save({[captureAreaKeys(screenOcrState).region]: [0, 0, 1, 1]});
    app.screen_ocr_action('region_saved');
  });
  button(sourceRow, 'capture-pick-window', 'Pick window…', () => app.screen_ocr_action('pick_scan_window'));
  button(sourceRow, 'capture-reselect', 'Change shared screen…', () => app.screen_ocr_action('reselect_source'));
  const previewHost = document.createElement('div');
  previewHost.id = 'capture-preview-host';

  const scanning = document.createElement('div');
  scanning.className = 'capture-actions';
  button(scanning, 'capture-start', 'Start capture', () => app.screen_ocr_action('start'));
  button(scanning, 'capture-stop', 'Stop sharing', () => app.screen_ocr_action('stop'));
  button(scanning, 'capture-pause', 'Pause', () => app.screen_ocr_action('pause'));
  button(scanning, 'capture-toggle-stats', 'Pause stat collection', () =>
    app.screen_ocr_action(screenOcrState.stats_paused ? 'resume_stats' : 'pause_stats'));
  button(scanning, 'capture-manual-scan', 'Scan now', () => app.screen_ocr_action('scan'));
  button(scanning, 'capture-match-window', 'Match game window…', () => app.screen_ocr_action('match_obs_window'));
  const reading = document.createElement('section');
  reading.className = 'stats-card capture-timer';
  const timerLabel = document.createElement('span');
  timerLabel.textContent = 'Reading time today';
  const timer = document.createElement('strong');
  timer.id = 'capture-reading-time';
  const timerState = document.createElement('small');
  timerState.id = 'capture-reading-state';
  reading.append(timerLabel, timer, timerState);
  const status = document.createElement('p');
  status.className = 'settings-intro capture-status';
  status.id = 'capture-status';
  status.setAttribute('role', 'status');
  controls.firstElementChild.append(scanning);
  controls.querySelector('#capture-game-window-section').append(overlayRow, status, previewHost, sourceFields);
  const sidebar = document.createElement('div');
  sidebar.className = 'capture-sidebar';
  const card = captureGameCard(id => select('games', id));
  const changeGame = card.querySelector('#capture-change-game');
  changeGame.onclick = () => select(screenOcrTab === 'games' ? 'ocr' : 'games');
  sidebar.append(reading, card);
  const configuration = document.createElement('div');
  configuration.className = 'capture-configuration';
  configuration.id = 'capture-pane-ocr';
  const library = document.createElement('section');
  library.id = 'capture-pane-games';
  library.setAttribute('aria-label', 'Game library');
  library.returnToControls = () => select('ocr');
  dashboard.append(sidebar, configuration, library);
  page.append(dashboard);

  function select(id, openGameId = '') {
    const changed = id !== screenOcrTab;
    const choosing = id === 'games';
    discardLibraryEdit?.(true);
    if (choosing && screenOcrState?.selecting) app.screen_ocr_action('preview_done');
    if (choosing && screenOcrState?.gamepad?.listening) gamepad.command({action:'cancel'});
    screenOcrTab = id;
    configuration.hidden = choosing;
    library.hidden = !choosing;
    changeGame.setAttribute('aria-expanded', String(choosing));
    changeGame.textContent = choosing ? 'Back to controls' : 'Change game';
    if (choosing) loadCaptureLibrary(library, openGameId);
    else {
      library.stopCovers?.();
      library.markSelection = null;
      library.replaceChildren();
      if (changed) changeGame.focus({preventScroll:true});
    }
    syncMangaSection();
    area.scrollTop = 0;
    if (changed) animatePaneContent(choosing ? library : configuration);
  }

  const output = document.createElement('div');
  output.id = 'capture-result';
  output.className = 'stats-surface';
  const recognized = document.createElement('div');
  recognized.id = 'capture-text';
  recognized.setAttribute('role', 'log');
  recognized.setAttribute('aria-label', 'Scanned text');
  recognized.tabIndex = 0;
  const empty = document.createElement('p');
  empty.className = 'game-empty';
  empty.id = 'capture-text-empty';
  empty.textContent = 'Scanned text will appear here.';
  const textActions = document.createElement('div');
  textActions.className = 'capture-actions';
  textActions.id = 'capture-text-actions';
  const lookupHost = lookupPaneFrame ? parent : window;
  const splitOption = document.createElement('label');
  splitOption.className = 'capture-split-lookup';
  const split = document.createElement('input');
  split.type = 'checkbox';
  split.checked = !!lookupHost.captureSplitLookup;
  split.onchange = () => { lookupHost.captureSplitLookup = split.checked; };
  splitOption.append(split, 'Split pane');
  const selectedText = () => {
    const selection = window.getSelection();
    return selection && recognized.contains(selection.anchorNode) && recognized.contains(selection.focusNode)
      ? selection.toString() : '';
  };
  button(textActions, 'capture-copy', 'Copy text', () => app.translation_copy(selectedText() || captureTranscript.at(-1)?.text || ''));
  let selection = '';
  let selectionNode;
  const lookup = button(textActions, 'capture-lookup', 'Look up selection', () => {
    const text = (selectedText().trim() || (recognized.contains(selectionNode) ? selection : '')).replace(/\s+/g, ' ');
    if (!text) return;
    if (split.checked) lookupHost.lookupScannedTextInSplit(text);
    else {
      setQuery(text);
      app.search(query.value);
    }
  });
  lookup.disabled = true;
  textActions.append(splitOption);
  recognized.onpointerup = recognized.onkeyup = () => {
    selection = selectedText().trim();
    selectionNode = window.getSelection().anchorNode;
    lookup.disabled = !selection;
  };
  output.append(empty, recognized, textActions);

  const history = captureMiningHistory();
  const gamepad = captureGamepadSettings(state.local_overlay);
  gamepad.command({action:'refresh', silent:true});
  const mangaHost = document.createElement('div');
  const syncMangaSection = () => {
    if (screenOcrTab === 'ocr' && captureSection === 'manga') {
      if (!mangaHost.firstElementChild) mangaHost.append(createMangaOcr(mangaOcrState));
    } else {
      mangaHost.firstElementChild?.releasePreview();
      mangaHost.replaceChildren();
    }
  };
  captureConfigurationTabs(configuration, [
    ['window', 'Game', controls],
    ['manga', 'Screen', mangaHost],
    ['mining', 'Mined', history],
    ['scanned', 'Scanned text', output],
    ['gamepad', 'Gamepad', gamepad],
  ], id => {
    captureSection = id;
    syncMangaSection();
    if (id === 'gamepad') gamepad.refreshDevices();
    else if (screenOcrState?.gamepad?.listening) gamepad.command({action:'cancel'});
    if (id !== 'window' && screenOcrState?.selecting) app.screen_ocr_action('preview_done');
    if (id === 'mining' && !history.dataset.visited) {
      history.dataset.visited = 'true';
      history.open = true;
    }
    if (id === 'scanned' && !recognized.dataset.visited) {
      recognized.dataset.visited = 'true';
      recognized.scrollTop = recognized.scrollHeight;
    }
  }, initial?.section ?? captureSection);
  captureTranscript = [];
  updateOcrTranscript(transcript);
  updateCaptureGames(games);
  captureGameCommand('profile_catalog');
  updateScreenOcr(state);
  select(screenOcrTab, initial?.gameId);
}

function captureGamepadSettings(local) {
  const lookupName = local ? 'Dictionary' : 'Yomitan';
  const panel = document.createElement('section');
  panel.id = 'capture-gamepad-settings';
  panel.className = 'stats-surface';
  panel.innerHTML = `
    <label class="capture-gamepad-device">Input device <select data-setting="device"></select></label>
    <div class="capture-gamepad-bindings">
      <div><span>Overlay controls</span><button type="button" data-binding="activate"></button><select data-setting="activation_mode" aria-label="Overlay activation mode"><option value="hold">Hold</option><option value="toggle">Toggle</option></select></div>
      <div><span>${lookupName} lookup</span><button type="button" data-binding="lookup"></button><select data-setting="lookup_mode" aria-label="${lookupName} lookup mode"><option value="toggle">Toggle</option><option value="hold">Hold</option></select></div>
      <div class="capture-cursor-row">
        <span>Cursor</span>
        <select data-setting="stick" aria-label="Cursor control">
          <option value="left">L-stick</option><option value="right">R-stick</option>
          <option value="touchpad">DualSense touchpad</option>
        </select>
        <button type="button" class="capture-cursor-preview" aria-controls="capture-cursor-settings"
          aria-expanded="false" title="Change cursor style and size" aria-label="Change cursor style and size"><img alt=""></button>
      </div>
      <section id="capture-cursor-settings" hidden>
        <div class="capture-cursor-sample"><img alt="Cursor preview"></div>
        <div>
          <label>Style <select data-setting="cursor_style">
            <option value="ring">Ring</option><option value="dot">Dot</option>
            <option value="crosshair">Crosshair</option><option value="arrow">Arrow</option>
            <option value="image">Custom image</option>
          </select></label>
          <label>Size <input type="range" min="8" max="72" data-setting="cursor_size"><output></output></label>
          <div><button type="button" class="capture-cursor-choose">Choose image…</button>
            <button type="button" class="capture-cursor-remove" title="Remove cursor image" aria-label="Remove cursor image">×</button></div>
        </div>
      </section>
      <div><span>Move left</span><button type="button" data-binding="left"></button></div>
      <div><span>Move right</span><button type="button" data-binding="right"></button></div>
      <div><span>Move up</span><button type="button" data-binding="up"></button></div>
      <div><span>Move down</span><button type="button" data-binding="down"></button></div>
    </div>
    <div class="capture-gamepad-options">
      <label><input type="checkbox" data-setting="auto_lookup"> Look up selected words automatically</label>
      <div><label><input type="checkbox" data-setting="auto_hide"> Auto-hide ${lookupName}</label><label><input type="number" data-setting="hide_seconds" aria-label="${lookupName} auto-hide delay in seconds" min="1" max="120" step="1" required> s</label></div>
      <div><label><input type="checkbox" data-setting="show_boxes"> Outline scanned words</label>
        <input type="color" data-setting="box_color" title="Word outline color" aria-label="Word outline color"></div>
    </div>
    <p class="capture-gamepad-status" role="status"></p>`;
  panel.command = request => app.screen_ocr_action('gamepad:' + JSON.stringify(request));
  const fields = [...panel.querySelectorAll('[data-setting]')];
  const bindings = [...panel.querySelectorAll('[data-binding]')];
  const device = fields[0];
  const preview = panel.querySelector('.capture-cursor-preview');
  const editor = panel.querySelector('#capture-cursor-settings');
  const size = editor.querySelector('[data-setting=cursor_size]');
  const remove = editor.querySelector('.capture-cursor-remove');
  preview.onclick = () => {
    editor.hidden = !editor.hidden;
    preview.setAttribute('aria-expanded', String(!editor.hidden));
  };
  editor.querySelector('.capture-cursor-choose').onclick = () => app.screen_ocr_action('choose_cursor');
  remove.onclick = () => panel.command({action:'remove_image'});
  size.oninput = () => {
    editor.querySelector('output').textContent = size.value+' px';
    panel.style.setProperty('--cursor-size', size.value+'px');
  };
  let refresh, previousState;
  panel.refreshDevices = () => {
    panel.command({action:'refresh'});
    clearInterval(refresh);
    refresh = setInterval(() => {
      if (!panel.isConnected || panel.closest('[role=tabpanel]').hidden) clearInterval(refresh);
      else panel.command({action:'refresh', silent:true});
    }, 1300);
  };
  for (const field of fields) field.onchange = () => {
    if (field.checkValidity()) panel.command({action:'configure', key:field.dataset.setting,
      value:field.type === 'checkbox' ? field.checked : ['number','range'].includes(field.type) ? field.valueAsNumber : field.value});
  };
  for (const button of bindings) {
    const accept = document.createElement('button');
    const cancel = document.createElement('button');
    accept.type = cancel.type = 'button';
    accept.textContent = '✓';
    cancel.textContent = '×';
    accept.title = 'Save binding';
    cancel.title = 'Cancel binding';
    accept.setAttribute('aria-label', accept.title);
    cancel.setAttribute('aria-label', cancel.title);
    accept.hidden = cancel.hidden = true;
    accept.className = 'binding-accept';
    cancel.className = 'binding-cancel';
    accept.onclick = () => panel.command({action:'accept', binding:button.dataset.binding});
    cancel.onclick = () => panel.command({action:'cancel'});
    button.after(accept, cancel);
    button.onkeydown = event => {
      const data=screenOcrState?.gamepad;
      if (data?.listening && !data.pending && data.settings.device === 'keyboard') {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    button.onclick = () => {
      const binding = button.dataset.binding;
      panel.command({action:'listen', binding});
    };
  }
  panel.update = data => {
    const state = JSON.stringify(data);
    if (state === previousState) return;
    previousState = state;
    const {settings, listening, available, devices, selected, chord, waiting} = data;
    const choices = [['auto', selected && settings.device === 'auto' ? 'Auto detect · ' + selected : 'Auto detect'],
      ['keyboard', 'Keyboard'], ...devices.map(item => [item.id, item.name])];
    if (!choices.some(([id]) => id === settings.device)) choices.push([settings.device, 'Disconnected controller']);
    const fingerprint = JSON.stringify(choices);
    if (device.dataset.options !== fingerprint) {
      device.dataset.options = fingerprint;
      device.replaceChildren(...choices.map(([id, name]) => new Option(name, id)));
    }
    for (const field of fields) {
      const key = field.dataset.setting;
      if (field.type === 'checkbox') field.checked = settings[key];
      else if (!field.matches('input[type=number]:focus,input[type=range]:active')) field.value = settings[key];
      field.disabled = !available || (key === 'auto_hide' || key === 'lookup_mode') && settings.auto_lookup ||
        key === 'hide_seconds' && (settings.auto_lookup || !settings.auto_hide) || key === 'box_color' && !settings.show_boxes;
      if (key === 'stick') field.hidden = settings.device === 'keyboard';
    }
    for (const img of panel.querySelectorAll('img')) if (img.src !== data.cursor_src) img.src = data.cursor_src;
    editor.querySelector('option[value=image]').disabled = !data.has_image;
    remove.hidden = !data.has_image;
    size.oninput();
    for (const button of bindings) {
      const key = button.dataset.binding;
      button.parentElement.querySelector('.binding-accept').hidden = key !== listening || !data.pending;
      button.parentElement.querySelector('.binding-cancel').hidden = key !== listening;
      button.classList.toggle('recording', key === listening);
      const label = key === listening ? chord || (waiting ? 'Finding input device…' : 'Press a key or button…') : data.bindings[key];
      if (button.textContent !== label) button.textContent = label;
      button.setAttribute('aria-label', button.parentElement.firstElementChild.textContent + ' · ' + button.textContent);
      button.disabled = !available || key === 'lookup' && settings.auto_lookup;
    }
    panel.querySelector('.capture-gamepad-status').textContent = !available ? 'Controller input support is unavailable.' :
      data.error || (listening ? data.pending ? 'Click ✓ to save, or the binding to try again.' :
        chord ? 'Release all buttons to review.' : 'Press an input or a combination.' :
        settings.device !== 'keyboard' && settings.stick === 'touchpad' ?
          data.has_touchpad ? 'Touch the pad to select the nearest word.' : 'Select a DualSense controller with a readable touchpad.' :
        data.active ? 'Overlay controls active' : '');
  };
  return panel;
}

function captureConfigurationTabs(host, sections, onSelect, initialSection) {
  const tabs = document.createElement('div');
  tabs.className = 'settings-section-tabs capture-configuration-tabs';
  tabs.setAttribute('role', 'tablist');
  tabs.setAttribute('aria-label', 'OCR Capture sections');
  host.append(tabs);
  const items = sections.map(([id, label, ...content], index) => {
    if (index) {
      const separator = document.createElement('span');
      separator.textContent = '|';
      separator.setAttribute('aria-hidden', 'true');
      tabs.append(separator);
    }
    const tab = document.createElement('button');
    tab.type = 'button';
    tab.id = `capture-configuration-tab-${id}`;
    tab.textContent = label;
    tab.setAttribute('role', 'tab');
    tab.setAttribute('aria-controls', `capture-configuration-${id}`);
    const section = document.createElement('div');
    section.id = `capture-configuration-${id}`;
    section.className = 'capture-configuration-panel';
    section.setAttribute('role', 'tabpanel');
    section.setAttribute('aria-labelledby', tab.id);
    section.append(...content);
    tabs.append(tab);
    host.append(section);
    tab.onclick = () => select(index);
    tab.onkeydown = event => {
      const next = {ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: sections.length - 1}[event.key];
      if (next === undefined) return;
      event.preventDefault();
      const target = (next + sections.length) % sections.length;
      select(target);
      items[target].tab.focus();
    };
    return {tab, section};
  });
  function select(index) {
    items.forEach(({tab, section}, item) => {
      const selected = item === index;
      if (selected && section.hidden) animatePaneContent(section);
      tab.tabIndex = selected ? 0 : -1;
      tab.setAttribute('aria-selected', String(selected));
      section.hidden = !selected;
    });
    onSelect(sections[index][0]);
  }
  select(Math.max(0, sections.findIndex(([id]) => id === initialSection)));
}

function updateOcrTranscript(entries) {
  const list = document.getElementById('capture-text');
  if (!list) return;
  const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 30;
  const previous = captureTranscript;
  captureTranscript = entries;
  const appendFrom = previous.every((row, index) => entries[index]?.text === row.text && entries[index]?.time === row.time)
    ? previous.length : 0;
  if (!appendFrom) list.replaceChildren();
  for (const entry of entries.slice(appendFrom)) {
    const row = document.createElement('div');
    row.className = 'capture-text-row';
    const time = document.createElement('time');
    time.textContent = entry.time;
    const text = document.createElement('span');
    text.textContent = entry.text;
    row.append(time, text);
    list.append(row);
  }
  document.getElementById('capture-text-empty').hidden = !!entries.length;
  document.getElementById('capture-text-actions').hidden = !entries.length;
  list.hidden = !entries.length;
  if (atBottom) list.scrollTop = list.scrollHeight;
}

function captureReadingFilters(save) {
  const card = document.createElement('section');
  card.className = 'capture-filters';
  card.innerHTML = `
    <header class="capture-section-header"><h3 class="capture-section-title">Reading filters</h3></header>
    <div id="capture-reading-filters-section"></div>`;
  function iconButton(label, icon) {
    const button = document.createElement('button');
    button.type = 'button';
    button.title = label;
    button.setAttribute('aria-label', label);
    button.innerHTML = icon;
    return button;
  }
  const add = iconButton('Add reading filter', '+');
  add.className = 'capture-filter-add';
  card.firstElementChild.append(add);
  const list = document.createElement('div');
  list.id = 'capture-filter-list';
  const editor = document.createElement('form');
  editor.hidden = true;
  const pattern = document.createElement('input');
  pattern.type = 'text';
  pattern.required = true;
  pattern.maxLength = 256;
  pattern.placeholder = 'Regex pattern';
  pattern.setAttribute('aria-label', 'Regex pattern');
  const submit = document.createElement('button');
  submit.type = 'submit';
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.textContent = 'Cancel';
  const error = document.createElement('p');
  error.id = 'capture-filter-error';
  error.setAttribute('role', 'status');
  editor.append(pattern, submit, cancel);
  let editing = '';
  let pending;
  let opener;
  function openEditor(item, button) {
    if (pending) return;
    editing = item?.id || '';
    opener = button;
    pattern.value = item?.pattern || '';
    submit.textContent = editing ? 'Save' : 'Add filter';
    editor.hidden = false;
    pattern.focus();
  }
  add.onclick = () => openEditor(null, add);
  cancel.onclick = () => {
    editor.hidden = true;
    opener.focus();
  };
  editor.onsubmit = event => {
    event.preventDefault();
    if (pending) return;
    const filters = screenOcrState.settings.filters;
    const expression = pattern.value;
    const id = editing || String(Date.now());
    const updated = editing
      ? filters.map(rule => rule.id === id ? {...rule, pattern: expression} : rule)
      : [...filters, {id, name: '', pattern: expression, enabled: true}];
    pending = {id, expression};
    document.getElementById('capture-start').captureKey = null;
    submit.disabled = cancel.disabled = true;
    save({filters: updated});
  };
  card.lastElementChild.append(list, editor, error);
  card.addEventListener('capture-filters-update', () => {
    const {settings, filter_error: filterError} = screenOcrState;
    error.textContent = filterError || '';
    if (pending && (filterError || settings.filters.some(rule => rule.id === pending.id && rule.pattern === pending.expression))) {
      pending = undefined;
      submit.disabled = cancel.disabled = false;
      if (!filterError) {
        editor.hidden = true;
        add.focus();
      }
    }
    const fingerprint = JSON.stringify(settings.filters);
    if (list.dataset.filters === fingerprint) return;
    list.dataset.filters = fingerprint;
    list.replaceChildren(...settings.filters.map(item => {
      const row = document.createElement('div');
      const label = document.createElement('label');
      const active = document.createElement('input');
      active.type = 'checkbox';
      active.className = 'capture-filter-switch';
      active.checked = item.enabled;
      active.onchange = () => save({filters: settings.filters.map(rule =>
        rule.id === item.id ? {...rule, enabled: active.checked} : rule)});
      const description = document.createElement('span');
      const expression = document.createElement('code');
      expression.textContent = item.pattern;
      expression.title = item.pattern;
      if (item.name) description.append(document.createTextNode(item.name), expression);
      else description.append(expression);
      label.append(active, description);
      const name = item.name || item.pattern;
      const edit = iconButton(`Edit ${name}`, '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5 5 5M4 20l4.5-1 12-12-3.5-3.5-12 12L4 20Z"/></svg>');
      edit.onclick = () => openEditor(item, edit);
      const remove = iconButton(`Remove ${name}`, '×');
      remove.onclick = () => save({filters: settings.filters.filter(rule => rule.id !== item.id)});
      const actions = document.createElement('div');
      actions.className = 'capture-filter-actions';
      actions.append(edit, remove);
      row.append(label, actions);
      return row;
    }));
  });
  return card;
}

function leaveCapturePane() {
  if (document.getElementById('inline-settings')?.dataset.page === 'screen-ocr') {
    if (screenOcrState?.gamepad?.listening) app?.screen_ocr_action('gamepad:{"action":"cancel"}');
    app?.screen_ocr_action('leave');
    captureTranscript = [];
    captureGamesState = screenOcrState = mangaOcrState = null;
    document.getElementById('capture-pane-games')?.stopCovers?.();
    captureGameReplies.clear();
  }
}

function updateOcrGamepad(data) {
  if (!data) return;
  if (screenOcrState) screenOcrState.gamepad = data;
  document.getElementById('capture-gamepad-settings')?.update(data);
}

function updateCaptureLocks(locks) {
  captureLocks = locks;
  if (screenOcrState) updateScreenOcr(screenOcrState);
  if (mangaOcrState) updateMangaOcr(mangaOcrState);
}

function updateCaptureClock(state, shared) {
  const elapsed = state.elapsed;
  const profile = document.getElementById('capture-game');
  if (profile && captureGamesState?.active && elapsed % 5 === 0 && profile.dataset.reportTick !== String(elapsed)) {
    profile.dataset.reportTick = String(elapsed);
    captureGameCommand('profile_reports', {}, result => {
      if (profile.isConnected && result.active === captureGamesState.active) renderCaptureProfileStats(profile, result.reports);
    });
  }
  const clock = (elapsed < 3600 ? [Math.floor(elapsed / 60), elapsed % 60] :
    [Math.floor(elapsed / 3600), Math.floor(elapsed / 60) % 60, elapsed % 60])
    .map(value => String(value).padStart(2, '0')).join(':');
  const timer = document.getElementById('capture-reading-time');
  if (timer.textContent !== clock) timer.textContent = clock;
  const timerState = document.getElementById('capture-reading-state');
  const label = state.paused || state.stats_paused ? 'Paused' : shared && state.afk ? 'AFK' :
    shared && state.reading_active ? 'Active' : '';
  if (timerState.textContent !== label) timerState.textContent = label;
  timerState.hidden = !label;
}

function updateScreenOcr(state) {
  screenOcrState = state;
  updateOcrGamepad(state.gamepad);
  const start = document.getElementById('capture-start');
  if (!start) return;
  const running = state.state === 'running';
  const shared = state.state === 'ready' || running;
  updateCaptureClock(state, shared);
  // A scan or a timer tick rarely changes the form. Keep the user's selection
  // and in-progress inputs intact unless their backing settings changed.
  const {gamepad, elapsed, recognized, ...controls} = state;
  const key = JSON.stringify([controls, Boolean(recognized), captureLocks.manga]);
  if (start.captureKey === key) return;
  start.captureKey = key;
  updateCaptureIndicators(state, shared);
  const idle = state.state === 'idle';
  const obs = state.settings.source === 'obs';
  for (const control of document.querySelectorAll('.capture-ocr-settings [data-capture-setting]')) {
    const value = state.settings[control.dataset.captureSetting];
    if (control.type === 'checkbox') control.checked = Boolean(value);
    else if (control !== document.activeElement) control.value = value ?? '';
  }
  const settings = state.settings;
  const speed = document.getElementById('capture-speed');
  speed.value = String(settings.interval);
  if (speed.selectedIndex === -1) speed.value = '';
  document.querySelector('[data-capture-setting=copy_lines]').disabled = !settings.copy_ocr;
  const vision = document.getElementById('capture-vision');
  vision.hidden = !(settings.ocr_model === 'vision' || (settings.ocr_two_pass && settings.ocr_stability_model === 'vision'));
  const catalogState = state.vision_catalog || {};
  document.getElementById('capture-model-load').disabled = Boolean(catalogState.loading);
  const choices = document.getElementById('capture-model-choices');
  const names = catalogState.names || [];
  if (choices.dataset.names !== JSON.stringify(names)) {
    choices.dataset.names = JSON.stringify(names);
    choices.replaceChildren(new Option('Choose…',''), ...names.map(name => new Option(name,name)));
    choices.hidden = !names.length;
  }
  choices.value = names.includes(settings.vision_model) ? settings.vision_model : '';
  document.getElementById('capture-model-info').textContent = catalogState.error ||
    (catalogState.loading ? 'Loading models…' : catalogState.names && !names.length ? 'No models found.' :
    'The local server receives each scan image. Choose a vision model that returns text coordinates.');
  for (const row of document.querySelectorAll('.capture-two-pass-field')) row.hidden = !state.settings.ocr_two_pass;
  const source = document.getElementById('capture-source');
  if (source.value !== settings.source) source.value = settings.source;
  source.disabled = !idle;
  for (const row of document.querySelectorAll('.capture-obs-field')) {
    row.hidden = !obs;
    for (const input of row.querySelectorAll('select, input')) input.disabled = !idle;
  }
  const obsSource = document.getElementById('capture-obs-source');
  const selectedSource = state.settings.obs_source || '';
  const sourceNames = [...new Set([...(state.obs_sources || []), selectedSource])].filter(Boolean);
  const autoLabel = state.obs_auto_source ? `Auto · ${state.obs_auto_source}` : 'Auto';
  const catalog = JSON.stringify([autoLabel, sourceNames]);
  if (obsSource.dataset.catalog !== catalog) {
    obsSource.dataset.catalog = catalog;
    // Refreshing OBS on focus must leave existing options (including the
    // keyboard or mouse target in an open picker) in place.
    const options = new Map([...obsSource.options].map(option => [option.value, option]));
    for (const [index, name] of ['', ...sourceNames].entries()) {
      const option = options.get(name) || new Option(name, name);
      if (!name && option.text !== autoLabel) option.text = autoLabel;
      if (obsSource.options[index] !== option) obsSource.insertBefore(option, obsSource.options[index] || null);
      options.delete(name);
    }
    for (const option of options.values()) option.remove();
  }
  if (obsSource.value !== selectedSource) obsSource.value = selectedSource;
  const password = document.querySelector('.capture-obs-field input[type=password]');
  password.placeholder = state.obs_password_saved ? 'Saved' : 'Password';
  const available = !captureLocks.manga && (idle || shared) && !state.selecting && !state.paused && !state.popup_open && !state.picking_window;
  const pick = document.getElementById('capture-pick-window');
  pick.hidden = obs || !state.can_pick_window || state.shared_region;
  pick.disabled = !available;
  const manualScan = document.getElementById('capture-manual-scan');
  manualScan.hidden = !running;
  manualScan.disabled = !available;
  start.hidden = running;
  start.disabled = !available;
  const stop = document.getElementById('capture-stop');
  stop.hidden = idle;
  stop.textContent = state.state === 'starting' ? 'Cancel' :
    running ? 'Stop capture' : obs ? 'Disconnect source' : 'Stop sharing';
  stop.disabled = state.state === 'stopping';
  const pause = document.getElementById('capture-pause');
  pause.hidden = !running;
  pause.disabled = state.selecting || state.picking_window;
  pause.textContent = state.paused ? 'Resume' : 'Pause';
  const quickToggle = document.getElementById('capture-quick-toggle');
  const quickLabel = running ? `${pause.textContent} capture` : start.textContent;
  quickToggle.textContent = running && !state.paused ? '❚❚' : '▶';
  quickToggle.title = quickLabel;
  quickToggle.setAttribute('aria-label', quickLabel);
  quickToggle.disabled = running ? pause.disabled : start.disabled;
  const quickStop = document.getElementById('capture-quick-stop');
  quickStop.disabled = stop.hidden || stop.disabled;
  quickStop.title = idle ? 'Stop capture' : stop.textContent;
  quickStop.setAttribute('aria-label', quickStop.title);
  const statsToggle = document.getElementById('capture-toggle-stats');
  statsToggle.textContent = state.stats_paused ? 'Resume stat collection' : 'Pause stat collection';
  statsToggle.setAttribute('aria-pressed', String(state.stats_paused));
  statsToggle.disabled = state.selecting || state.picking_window;
  const quickStats = document.getElementById('capture-quick-stats');
  quickStats.textContent = state.stats_paused ? '▶' : '❚❚';
  quickStats.title = statsToggle.textContent;
  quickStats.setAttribute('aria-label', quickStats.title);
  quickStats.disabled = statsToggle.disabled;

  const match = document.getElementById('capture-match-window');
  match.hidden = !obs || !shared || !state.settings.overlay || !state.can_pick_window;
  match.disabled = !available;
  const align = document.getElementById('capture-obs-align');
  align.hidden = !obs || !shared || !state.settings.overlay || (state.overlay_located && !state.settings.obs_align);
  align.disabled = !available;
  align.textContent = state.settings.obs_align ? 'Use automatic placement' : 'Match monitor';
  document.querySelector('.capture-filters')?.dispatchEvent(new Event('capture-filters-update'));
  const preview = document.getElementById('capture-preview-button');
  preview.textContent = state.shared_region ? 'Draw exclusions…' : 'Draw area…';
  preview.disabled = !available;
  const reselect = document.getElementById('capture-reselect');
  reselect.hidden = obs || !state.wayland || !shared;
  reselect.disabled = !available;
  const area = state.settings[captureAreaKeys(state).region];
  const fullMonitor = area.every((value, index) => value === [0, 0, 1, 1][index]);
  const reset = document.getElementById('capture-reset-area');
  reset.textContent = obs ? 'Use full source' : 'Use full monitor';
  reset.disabled = fullMonitor || !available;
  reset.hidden = state.shared_region;
  const overlay = document.getElementById('capture-overlay-toggle');
  const hotkey = document.getElementById('capture-passthrough-key');
  document.getElementById('capture-passthrough-mode').textContent =
    state.settings.passthrough_toggle ? 'Toggle to disable' : 'Hold to disable';
  if (!hotkey.dataset.recording) hotkey.textContent = state.passthrough_hotkey || 'F10';
  overlay.textContent = state.settings.overlay ? 'Disable overlay' : 'Enable overlay';
  const monitor = document.getElementById('capture-monitor');
  if (monitor) {
    monitor.disabled = !idle;
    document.getElementById('capture-monitor-row').hidden = state.wayland && !obs;
  }
  let overlayHint = state.overlay_status;
  if (state.shared_region && !state.overlay_located && state.settings.overlay && available) {
    overlayHint = 'To position the overlay, share a monitor and select the game text in the preview.';
  } else if (obs && state.settings.overlay && shared && !state.overlay_located) {
    overlayHint = state.can_pick_window
      ? 'Use Match game window to place the overlay, or select the game’s capture input directly.'
      : 'Select the game’s capture input directly, or use Match monitor if the OBS image fills the screen.';
  } else if (state.passthrough_disabled) {
    overlayHint = 'Lookups disabled by the overlay shortcut.';
  } else if (state.overlay_active && state.recognized) {
    overlayHint = state.local_overlay ? 'Hold Shift over text to look it up in Ukijiten.' :
      'Yomitan is ready over the game text.';
  }
  document.getElementById('capture-status').textContent = captureLocks.manga && idle
    ? 'Stop Screen OCR before starting Game OCR.' : state.paused
    ? (obs ? 'OCR paused.' : 'OCR paused. Screen sharing is still active.')
    : [state.profile_pause ? 'Reading stats paused after switching game profiles.' : state.status, overlayHint].filter(Boolean).join(' ');
  if (!state.selecting) document.getElementById('capture-preview-host').replaceChildren();
}

function updateCaptureIndicators(state, shared) {
  const set = (id, label, tone) => {
    const badge = document.getElementById(`capture-${id}-activity`);
    badge.dataset.tone = tone;
    const text = badge.querySelector('strong');
    const status = label === 'Stopped' ? '' : label;
    if (text.textContent !== status) text.textContent = status;
  };
  const overlay = !state.settings.overlay ? ['Off', 'idle'] :
    state.state === 'stopping' ? ['Stopping', 'waiting'] :
    state.paused ? ['Paused', 'waiting'] :
    state.selecting ? ['Selecting area', 'waiting'] :
    state.passthrough_disabled ? ['Disabled', 'waiting'] :
    state.overlay_active && state.recognized ? ['Running', 'active'] :
    state.state === 'starting' ? ['Starting', 'waiting'] :
    !shared || (state.state === 'ready' && !state.overlay_status) ? ['Stopped', 'idle'] :
    state.overlay_failed || !state.overlay_located ? ['Unavailable', 'waiting'] : ['Waiting for text', 'waiting'];
  const stats = state.stats_paused ? ['Paused', 'waiting'] : state.state !== 'running' ? ['Stopped', 'idle'] :
    state.paused ? ['Paused', 'waiting'] : state.afk ? ['AFK', 'waiting'] :
    state.reading_active ? ['Collecting', 'active'] : ['Ready', 'waiting'];
  set('overlay', ...overlay);
  set('stats', ...stats);
}

function captureAreaKeys(state) {
  if (state.shared_region) return {region: 'region', exclusions: 'shared_exclusions'};
  if (state.settings.source === 'obs') return {region: 'obs_region', exclusions: 'obs_exclusions'};
  return {region: 'region', exclusions: 'exclusions'};
}

function dismissCapturePreview() {
  const host = document.getElementById('capture-preview-host');
  if (!host?.querySelector('.capture-preview[open]')) return;
  host.replaceChildren();
  app?.screen_ocr_action('preview_done');
}

function showScreenOcrPreview(base64) {
  const host = document.getElementById('capture-preview-host');
  if (!host || host.closest('[role=tabpanel]').hidden || !screenOcrState.selecting) return;
  const preview = document.createElement('dialog');
  preview.className = 'capture-preview';
  preview.setAttribute('aria-label', 'OCR scan areas');
  preview.oncancel = event => { event.preventDefault(); dismissCapturePreview(); };
  preview.addEventListener('click', event => {
    if (event.target !== preview) return;
    const bounds = preview.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right ||
        event.clientY < bounds.top || event.clientY > bounds.bottom) dismissCapturePreview();
  });
  const hint = document.createElement('p');
  hint.textContent = 'Drag on the preview to draw a capture area or add an exclusion.';
  const stage = document.createElement('div');
  stage.className = 'capture-preview-stage';
  const image = document.createElement('img');
  image.alt = 'Capture source';
  image.draggable = false;
  image.src = 'data:image/jpeg;base64,' + base64;
  const outline = document.createElement('div');
  outline.className = 'capture-region';
  const masks = document.createElement('div');
  const draft = document.createElement('div');
  draft.className = 'capture-region capture-exclusion';
  draft.hidden = true;
  const state = screenOcrState;
  const keys = captureAreaKeys(state);
  let selection = state.shared_region ? [0, 0, 1, 1] : state.settings[keys.region];
  const exclusions = [...state.settings[keys.exclusions]];
  let exclude = state.shared_region;
  let start;
  function point(event) {
    const rect = stage.getBoundingClientRect();
    const clamp = value => Math.max(0, Math.min(1, value));
    return [clamp((event.clientX - rect.left) / rect.width),
            clamp((event.clientY - rect.top) / rect.height)];
  }
  function draw(element, [x, y, width, height]) {
    Object.assign(element.style, {
      left: x * 100 + '%', top: y * 100 + '%', width: width * 100 + '%', height: height * 100 + '%',
    });
  }
  function drawExclusions() {
    masks.replaceChildren(...exclusions.map(region => {
      const element = document.createElement('div');
      element.className = 'capture-region capture-exclusion';
      draw(element, region);
      return element;
    }));
    undo.disabled = !exclusions.length;
  }
  function regionAt(event) {
    const end = point(event);
    return [Math.min(start[0], end[0]), Math.min(start[1], end[1]),
            Math.abs(end[0] - start[0]), Math.abs(end[1] - start[1])];
  }
  stage.onpointerdown = event => {
    if (event.button !== 0 || (exclude && exclusions.length >= 12)) return;
    start = point(event);
    stage.setPointerCapture(event.pointerId);
    if (exclude) {
      draw(draft, [...start, 0, 0]);
      draft.hidden = false;
    }
  };
  stage.onpointermove = event => { if (start) draw(exclude ? draft : outline, regionAt(event)); };
  stage.onpointercancel = () => { start = null; draft.hidden = true; draw(outline, selection); };
  stage.onpointerup = event => {
    if (!start) return;
    const region = regionAt(event);
    start = null;
    draft.hidden = true;
    const minimum = exclude ? 0.005 : 0.01;
    if (region[2] < minimum || region[3] < minimum) {
      draw(outline, selection);
      return;
    }
    if (exclude) {
      exclusions.push(region);
      drawExclusions();
    } else {
      selection = region;
      draw(outline, selection);
    }
  };
  const actions = document.createElement('div');
  actions.className = 'capture-actions';
  const apply = document.createElement('button');
  apply.type = 'button';
  apply.textContent = 'Use areas';
  apply.onclick = () => {
    const patch = {[keys.exclusions]: exclusions};
    if (!state.shared_region) patch[keys.region] = selection;
    app.screen_ocr_save(JSON.stringify(patch));
    app.screen_ocr_action('region_saved');
  };
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.textContent = 'Cancel';
  cancel.onclick = dismissCapturePreview;
  const captureMode = document.createElement('button');
  captureMode.type = 'button';
  captureMode.textContent = 'Capture area';
  captureMode.disabled = state.shared_region;
  const exclusionMode = document.createElement('button');
  exclusionMode.type = 'button';
  exclusionMode.textContent = 'Exclusion area';
  function setMode(value) {
    exclude = value;
    captureMode.setAttribute('aria-pressed', String(!value));
    exclusionMode.setAttribute('aria-pressed', String(value));
  }
  captureMode.onclick = () => setMode(false);
  exclusionMode.onclick = () => setMode(true);
  setMode(exclude);
  const undo = document.createElement('button');
  undo.type = 'button';
  undo.textContent = 'Remove last exclusion';
  undo.onclick = () => { exclusions.pop(); drawExclusions(); };
  actions.append(captureMode, exclusionMode, undo, apply, cancel);
  draw(outline, selection);
  drawExclusions();
  stage.append(image, outline, masks, draft);
  preview.append(hint, stage, actions);
  host.replaceChildren(preview);
  preview.showModal();
}
