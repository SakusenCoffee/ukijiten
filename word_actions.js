// Used by the dictionary, split panes, and the native lookup popup.
const wordRequests = new Map();
const primaryAudio = new Map();
let wordSequence = 0, wordMenu, wordToast, wordToastTimer, wordChannel;
let pronunciation, playbackSequence = 0;
const wordPrefix = Math.random().toString(36).slice(2);

function wordNotice(text) {
  if (!wordToast) {
    wordToast = document.createElement('div');
    wordToast.className = 'word-notice';
    wordToast.setAttribute('role', 'status');
    document.body.append(wordToast);
  }
  wordToast.textContent = text;
  wordToast.hidden = false;
  clearTimeout(wordToastTimer);
  wordToastTimer = setTimeout(() => wordToast.hidden = true, 3500);
}

function wordRequest(action, payload = {}) {
  if (window.parent !== window && parent.wordRequest) return parent.wordRequest(action, payload);
  return new Promise((resolve, reject) => {
    if (!app) return reject(new Error('Dictionary is still loading.'));
    if (!wordChannel) {
      wordChannel = app.word_reply;
      wordChannel.connect((token, raw) => {
        if (!token.startsWith(wordPrefix + '-')) return;
        const result = JSON.parse(raw);
        wordRequests.get(token)?.(result);
        wordRequests.delete(token);
      });
    }
    const token = wordPrefix + '-' + (++wordSequence);
    const timeout = setTimeout(() => {
      wordRequests.delete(token);
      reject(new Error('The request timed out. Check the source before retrying.'));
    }, action === 'index' ? 300000 : 60000);
    wordRequests.set(token, result => {
      clearTimeout(timeout);
      if (result.error) reject(new Error(result.error));
      else resolve(result);
    });
    app.word_action(token, action, JSON.stringify(payload));
  });
}

function wordButton(label, icon) {
  const button = document.createElement('button');
  button.type = 'button';
  button.title = label;
  button.setAttribute('aria-label', label);
  button.className = 'word-button word-' + icon;
  return button;
}

function addWordButtons(heading) {
  if (heading.querySelector('.word-buttons')) return;
  const buttons = document.createElement('span');
  buttons.className = 'word-buttons';
  const add = wordButton('Add to Anki', 'add');
  const audio = wordButton('Play audio · Right-click for recordings', 'audio');
  audio.setAttribute('aria-haspopup', 'menu');
  buttons.append(add, audio);
  heading.append(buttons);
}

function entryWord(heading) {
  const article = heading.closest('article');
  const term = heading.dataset.headword;
  const reading = article.querySelector('.reading')?.textContent || '';
  return {term, reading, clip: primaryAudio.get(JSON.stringify([term, reading]))};
}

function entryNote(heading) {
  const article = heading.closest('article');
  const selection = getSelection();
  return {...entryWord(heading),
    context: article.closest('[data-mining-context]')?.dataset.miningContext,
    dictionary: article.closest('details')?.querySelector('summary h2')?.textContent || article.querySelector('small')?.textContent || '',
    glossary: article.querySelector('.definition')?.innerText.trim() || '',
    selection: article.contains(selection.anchorNode) ? selection.toString() : '',
    frequency: [...article.querySelectorAll('.frequency-source')].map(x => x.innerText).join(' · '),
    pitch: [...article.querySelectorAll('.pitch-position')].map(x => x.textContent).join(', ')
  };
}

async function invokeWordButton(button, action, data) {
  if (button.disabled) return;
  const current = action === 'play' ? ++playbackSequence : null;
  button.disabled = true;
  try {
    const reply = await wordRequest(action, data);
    if (action === 'play' && playbackSequence === current) {
      stopPronunciation();
      const player = pronunciation = new Audio(reply.src);
      player.onended = () => { if (pronunciation === player) stopPronunciation(); };
      try {
        await player.play();
      } catch (error) {
        if (pronunciation === player) {
          stopPronunciation();
          wordNotice('Could not play this recording. Try another source.');
        }
      }
    }
    if (action === 'add') {
      button.dataset.note = reply.note;
      button.classList.replace('word-add', 'word-browse');
      button.title = 'Browse in UkiAnki';
      button.setAttribute('aria-label', button.title);
      wordNotice('Added ' + data.term + (reply.target === 'connect' ? ' via AnkiConnect' : ' to UkiAnki'));
    }
  } catch (error) {
    wordNotice(error.message);
  } finally {
    button.disabled = false;
  }
}

function stopPronunciation() {
  if (!pronunciation) return;
  pronunciation.pause();
  pronunciation.removeAttribute('src');
  pronunciation.load();
  pronunciation = null;
}
window.addEventListener('pagehide', stopPronunciation);

function positionWordMenu(button) {
  if (!wordMenu) return;
  const box = button.getBoundingClientRect(), menu = wordMenu.getBoundingClientRect();
  wordMenu.style.left = Math.max(5, Math.min(box.right - menu.width, innerWidth - menu.width - 5)) + 'px';
  wordMenu.style.top = Math.max(5, Math.min(box.bottom + 5, innerHeight - menu.height - 5)) + 'px';
}

function closeWordMenu() {
  wordMenu?.remove();
  wordMenu = null;
}

async function recordingsMenu(button) {
  closeWordMenu();
  const data = entryWord(button.closest('[data-headword]'));
  const key = JSON.stringify([data.term, data.reading]);
  const menu = wordMenu = document.createElement('div');
  menu.className = 'recording-menu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', 'Recordings for ' + data.term);
  menu.textContent = 'Loading recordings…';
  document.body.append(menu);
  positionWordMenu(button);
  try {
    const {clips, warnings} = await wordRequest('list', data);
    if (menu !== wordMenu || !button.isConnected) return menu.remove();
    menu.replaceChildren();
    const update = () => {
      for (const pin of menu.querySelectorAll('.word-pin')) {
        pin.setAttribute('aria-pressed', String(primaryAudio.get(key) === pin.dataset.clip));
      }
    };
    let group;
    for (const clip of clips) {
      if (group !== clip.group) {
        const label = document.createElement('small');
        label.textContent = group = clip.group;
        menu.append(label);
      }
      const row = document.createElement('div');
      const play = wordButton('Play ' + clip.name, 'audio');
      play.textContent = clip.name;
      play.setAttribute('role', 'menuitem');
      play.onclick = () => invokeWordButton(play, 'play', {...data, clip: clip.id});
      const pin = wordButton('Use for playback and Anki', 'pin');
      pin.dataset.clip = clip.id;
      pin.onclick = () => {
        if (primaryAudio.get(key) === clip.id) primaryAudio.delete(key);
        else primaryAudio.set(key, clip.id);
        if (primaryAudio.size > 150) primaryAudio.delete(primaryAudio.keys().next().value);
        update();
      };
      row.append(play, pin);
      menu.append(row);
    }
    if (!clips.length) menu.textContent = 'No recordings found.';
    if (warnings.length) {
      const warning = document.createElement('small');
      warning.textContent = warnings.join(' · ');
      menu.append(warning);
    }
    update();
    menu.querySelector('button')?.focus({preventScroll: true});
  } catch (error) {
    menu.textContent = error.message;
  }
  if (menu === wordMenu) positionWordMenu(button);
}

document.addEventListener('click', event => {
  const button = event.target.closest('.word-buttons button');
  if (!button) return;
  event.stopPropagation();
  event.preventDefault();
  const heading = button.closest('[data-headword]');
  if (button.dataset.note) invokeWordButton(button, 'browse', {note: button.dataset.note});
  else if (button.classList.contains('word-add')) invokeWordButton(button, 'add', entryNote(heading));
  else invokeWordButton(button, 'play', entryWord(heading));
}, true);
document.addEventListener('contextmenu', event => {
  const button = event.target.closest('.word-buttons .word-audio');
  if (!button) return;
  event.preventDefault();
  event.stopPropagation();
  recordingsMenu(button);
}, true);
document.addEventListener('pointerdown', event => {
  if (wordMenu && !wordMenu.contains(event.target)) closeWordMenu();
}, true);
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && wordMenu) {
    event.preventDefault();
    event.stopPropagation();
    closeWordMenu();
  }
  if (event.key === 'ArrowDown' && event.target.closest?.('.word-buttons .word-audio')) {
    event.preventDefault();
    recordingsMenu(event.target);
  }
}, true);
document.addEventListener('scroll', event => {
  if (wordMenu && !wordMenu.contains(event.target)) closeWordMenu();
}, true);

function setWordTarget(target) {
  document.querySelector('.audio-anki-target')?.setTarget(target);
}

function appendAudioSettings(page, navigation, area) {
  const card = document.createElement('section');
  card.className = 'stats-surface dictionary-source-settings dictionary-word-settings';
  const section = makeSettingsSection('Audio', 'main-audio');
  const anki = makeSettingsSection('UkiAnki', 'dictionary-anki');
  section.className = anki.className = 'metadata-selector';
  section.innerHTML += '<div class="audio-main controls-row">' +
    '<label title="Ask the Anki add-on for recordings. Anki must be running."><input type="checkbox" class="audio-addon">Local Audio Server for Yomitan</label>' +
    '<button type="button" class="audio-folder" title="Read recordings directly from another folder, even with Anki closed.">Add folder…</button>' +
    '<button type="button" class="audio-url" title="Get audio files or a Yomitan JSON list from a server.">Add URL…</button></div>' +
    '<div class="audio-settings"><div class="audio-server controls-row"><label>Server <input type="url"></label>' +
    '<button type="button">Reset</button></div><div class="audio-sources"></div>' +
    '<form class="audio-add-source controls-row" hidden><input name="title" placeholder="Source name" aria-label="Source name">' +
    '<select name="type" aria-label="Source format"><option value="json">Yomitan JSON</option><option value="url">Audio file</option></select>' +
    '<input required type="url" name="address" aria-label="URL" placeholder="https://…?term={term}&reading={reading}">' +
    '<button>Add</button><button type="reset">Cancel</button></form>' +
    '</div>';
  anki.innerHTML += '<div class="audio-settings">' +
    '<div class="controls-row"><label>Add to<select class="audio-anki-target" disabled>' +
    '<option value="private">UkiAnki</option><option value="connect">AnkiConnect</option></select></label>' +
    '<label><input type="checkbox" class="audio-follow">Use Yomitan settings</label>' +
    '<select class="audio-format" aria-label="Yomitan card format"></select>' +
    '<button type="button" class="audio-import">Load settings file…</button>' +
    '<button type="button" class="audio-choices">Load decks and note types</button></div>' +
    '<div class="controls-row audio-note"><label>Deck<select class="audio-deck"></select></label>' +
    '<label>Note type<select class="audio-model"></select></label>' +
    '<label>Tags<input class="audio-tags" type="text"></label></div>' +
    '<details class="audio-mapping"><summary>Fields</summary><div class="audio-fields"></div></details></div>';
  const message = document.createElement('p');
  message.className = 'audio-info';
  message.setAttribute('role','status');
  card.append(section, anki, message);
  page.append(card);
  const shortcut = document.createElement('button');
  shortcut.id = 'dictionary-audio';
  shortcut.innerHTML = dictionaryIcon('audio');
  shortcut.append('Audio & UkiAnki');
  shortcut.onclick = () => {
    section.open = anki.open = true;
    if (shortcut.matches(':focus-visible')) section.querySelector('summary').focus({preventScroll:true});
    const top = card.getBoundingClientRect().top - area.getBoundingClientRect().top + area.scrollTop - 12;
    area.scrollTo({top,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
  };
  navigation.append(shortcut);
  const get = selector => card.querySelector(selector);
  const addon = get('.audio-addon'), follow = get('.audio-follow'), server = get('.audio-server input');
  const formats = get('.audio-format'), deck = get('.audio-deck'), model = get('.audio-model');
  const destination = get('.audio-anki-target');
  const tags = get('.audio-tags'), form = get('form');
  const folder = get('.audio-folder'), url = get('.audio-url');
  const note = text => { get('.audio-info').textContent = text; };
  const report = error => note(error.message);
  let values, profiles, imported, fetching = false;
  let savedTarget;
  destination.selectedIndex = -1;
  destination.setTarget = target => {
    savedTarget = destination.value = target;
    if (values) renderNote();
  };
  const save = () => app.save_word_preferences(JSON.stringify(values), error => {
    if (error) note(error);
  });
  const override = () => {
    follow.checked = values.follow = false;
    save();
  };
  const change = (name, input) => {
    values[name] = input.value;
    override();
  };
  function renderSources() {
    const list = get('.audio-sources');
    list.replaceChildren();
    values.sources.forEach((item, index) => {
      const row = document.createElement('div');
      row.className = 'controls-row';
      const label = document.createElement('label');
      const toggle = document.createElement('input');
      toggle.type = 'checkbox';
      toggle.checked = item.enabled;
      toggle.onchange = () => { item.enabled = toggle.checked; save(); };
      label.append(toggle, item.name);
      label.title = item.type === 'folder' ? 'Play files directly from this folder, even with Anki closed.' :
        item.type === 'json' ? 'Get a list of recordings from this URL.' : 'Get a recording from this URL.';
      const hint = document.createElement('span');
      hint.textContent = hint.title = item.path;
      row.append(label, hint);
      function control(icon, title, handler, disabled = false) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = icon;
        button.title = title;
        button.setAttribute('aria-label', title);
        button.disabled = disabled;
        button.onclick = handler;
        row.append(button);
      }
      const move = n => {
        values.sources.splice(index, 1);
        if (n !== null) values.sources.splice(index + n, 0, item);
        save();
        renderSources();
      };
      if (item.type === 'folder') control('↻', 'Refresh recordings', () => indexFolder(item.path));
      control('↑', 'Move up', () => move(-1), index === 0);
      control('↓', 'Move down', () => move(1), index === values.sources.length - 1);
      control('×', 'Remove source', () => move(null));
      list.append(row);
    });
  }
  async function indexFolder(path) {
    note('Indexing recordings…');
    try { note((await wordRequest('index', {path})).message); } catch (error) { report(error); }
  }
  function renderFields() {
    const box = get('.audio-fields');
    box.replaceChildren();
    for (const [key, value] of Object.entries(values.fields)) {
      const label = document.createElement('label'), input = document.createElement('input');
      input.type = 'text';
      input.value = value;
      input.spellcheck = false;
      input.onchange = () => { values.fields[key] = input.value; override(); };
      label.append(key, input);
      box.append(label);
    }
  }
  function options(select, names, chosen) {
    select.replaceChildren(...[...new Set([chosen, ...names])].map(name => new Option(name || 'Select…', name)));
    select.value = chosen;
  }
  function renderNote() {
    options(deck, [], values.deck);
    options(model, [], values.model);
    tags.value = values.tags;
    renderFields();
  }
  function loadFormat() {
    const source = (imported || profiles).find(f => f.name === formats.value);
    if (!source) return;
    Object.assign(values, source, {fields: {...source.fields}, format: source.name, follow: !imported});
    follow.checked = values.follow;
    renderNote();
    save();
  }
  async function load() {
    if (fetching) return;
    fetching = true;
    try {
      const response = await wordRequest('settings');
      // The destination is shared with every pane and saved independently of
      // the audio sources and Yomitan field mappings.
      const {anki_target, ...settings} = response.values;
      values = settings;
      profiles = response.formats;
      imported = null;
      addon.checked = values.addon;
      server.value = values.server;
      savedTarget = destination.value = savedTarget ?? anki_target;
      destination.disabled = false;
      get('.audio-server').hidden = !addon.checked;
      follow.checked = values.follow && profiles.length > 0;
      follow.disabled = !profiles.length;
      options(formats, profiles.map(f => f.name), values.format || profiles[0]?.name || '');
      formats.hidden = !profiles.length;
      folder.disabled = url.disabled = addon.disabled = false;
      for (const box of card.querySelectorAll('.audio-settings')) box.inert = false;
      renderSources();
      renderNote();
    } catch (error) { report(error); } finally { fetching = false; }
  }
  folder.disabled = url.disabled = addon.disabled = true;
  for (const box of card.querySelectorAll('.audio-settings')) box.inert = true;
  addon.onchange = () => {
    values.addon = addon.checked;
    get('.audio-server').hidden = !addon.checked;
    save();
  };
  server.onchange = () => {
    if (!server.value || !server.checkValidity()) { server.value = values.server; return; }
    values.server = server.value;
    values.inherit_server = false;
    save();
  };
  get('.audio-server button').onclick = () => {
    values.inherit_server = true;
    values.server = 'http://127.0.0.1:5050/?term={term}&reading={reading}';
    app.save_word_preferences(JSON.stringify(values), error => error ? note(error) : load());
  };
  folder.onclick = () => app.choose_audio_directory(path => {
    if (!path) return;
    if (!values.sources.some(item => item.path === path)) {
      values.sources.push({type: 'folder', path, name: path.split('/').pop() || 'Local audio', enabled: true});
      save();
      renderSources();
    }
    if (!section.open) section.open = true;
    indexFolder(path);
  });
  url.onclick = () => {
    section.open = true;
    form.hidden = false;
    form.elements.title.focus({preventScroll: true});
  };
  form.onreset = () => form.hidden = true;
  form.onsubmit = event => {
    event.preventDefault();
    const path = form.elements.address.value.trim();
    if (!/^https?:\/\//i.test(path)) return note('Enter an HTTP or HTTPS URL.');
    const name = form.elements.title.value.trim() || new URL(path).hostname;
    values.sources.push({type: form.elements.type.value, name, path, enabled: true});
    save();
    renderSources();
    form.reset();
    note('');
  };
  formats.onchange = loadFormat;
  destination.onchange = () => {
    destination.disabled = true;
    note('');
    app.save_word_preferences(JSON.stringify({anki_target: destination.value}), error => {
      destination.disabled = false;
      if (error) {
        destination.value = savedTarget;
        note(error);
      }
    });
  };
  follow.onchange = () => {
    if (follow.checked) {
      imported = null;
      options(formats, profiles.map(f => f.name), profiles.find(f => f.name === values.format)?.name || profiles[0]?.name || '');
      loadFormat();
    } else override();
  };
  get('.audio-import').onclick = () => app.import_yomitan_format(raw => {
    if (!raw) return;
    const {formats: choices, sync, error} = JSON.parse(raw);
    if (error) return note(error);
    if (sync) {
      profiles = choices;
      imported = null;
      follow.disabled = false;
    } else imported = choices;
    options(formats, choices.map(f => f.name), choices[0].name);
    formats.hidden = false;
    loadFormat();
    note(sync ? 'Loaded. OCR will use these Anki settings when Yomitan opens.' : 'Loaded Anki settings.');
  });
  async function loadFields() {
    if (!model.value) return;
    const chosen = model.value, target = destination.value;
    try {
      const reply = await wordRequest('fields', {model: chosen});
      if (model.value !== chosen || target !== destination.value) return;
      values.fields = reply.fields;
      values.model = chosen;
      values.deck = deck.value;
      override();
      renderFields();
    } catch (error) { model.value = values.model; report(error); }
  }
  get('.audio-choices').onclick = async event => {
    const button = event.currentTarget;
    const target = destination.value;
    button.disabled = true;
    try {
      const choices = await wordRequest('choices');
      if (target !== destination.value) return;
      options(deck, choices.decks, values.deck || choices.deck);
      options(model, choices.models, values.model || choices.model);
      if (!values.model && choices.model) await loadFields();
      if (values.deck && !choices.decks.includes(values.deck)) note('Select a deck in this collection.');
      else if (values.model && !choices.models.includes(values.model)) note('Select a note type in this collection.');
      else note('');
    } catch (error) { report(error); } finally { button.disabled = false; }
  };
  model.onchange = loadFields;
  deck.onchange = () => change('deck', deck);
  tags.onchange = () => change('tags', tags);
  for (const group of [section, anki]) {
    group.addEventListener('toggle', () => {
      if (group.open && group.isConnected && !values) load();
    });
  }
  if (section.open || anki.open) load();
}
