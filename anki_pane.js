// All controls live in the regular page. Card markup stays in a private
// WebEngine profile and never reaches the dictionary document or its bridge.
function ankiCell() {
  return [...lookupCells.values()].find(cell =>
    !cell.root.hidden && lookupPaneView(cell) === 'anki');
}

function activateAnkiPane() {
  const cell = ankiCell();
  if (cell) activateLookupCell(cell.id);
}

function openAnkiPage() {
  if (document.getElementById('uki-anki')) return;
  closeSettings();
  const cell = ankiCell();
  if (cell) {
    activateLookupCell(cell.id);
    cell.frame?.focus({preventScroll:true});
    return;
  }
  showAnkiPane();
}

function receiveAnkiState(state) {
  const pane = document.getElementById('uki-anki');
  if (pane?.token === state.token) pane.display(state);
}

function reconnectAnkiPane() {
  document.getElementById('uki-anki')?.attach();
}

// Resolve the dictionary's actual entry styles. This also picks up Book's
// serif type, custom entry colors, and a dictionary theme separate from the app.
function ankiCardAppearance() {
  const doc = window.top.document;
  const sample = doc.createElement('div');
  sample.className = 'dictionary';
  sample.style.display = 'none';
  sample.innerHTML = '<div class="entry"><h3></h3><div class="reading"></div>'+
    '<div class="definition"><span class="example-sentence"></span></div><div class="pitch-row"></div></div>'+
    '<span class="anki-panel-color" style="color:var(--ui-panel,light-dark(#fff,#202124))"></span>'+
    '<span class="anki-muted-color" style="color:var(--muted)"></span>'+
    '<span class="anki-on-color" style="color:var(--ui-on,#201822)"></span>'+
    '<span class="anki-accent-color" style="color:var(--ui-active,var(--accent))"></span>';
  doc.getElementById('lookup-area').append(sample);
  const style = selector => window.top.getComputedStyle(sample.querySelector(selector));
  try {
    const entry = style('.entry'), night = entry.colorScheme !== 'light';
    const darkControls = entry.getPropertyValue('--ui-scheme').trim() !== 'light';
    return {
      night, font:entry.fontFamily, xp:doc.documentElement.dataset.paneTheme==='xp',
      headword:style('h3').color, reading:style('.reading').color, pitch:style('.pitch-row').color,
      definition:style('.definition').color, example:style('.example-sentence').color,
      panel:night === darkControls ? style('.anki-panel-color').color : night ? '#202124' : '#fff',
      muted:style('.anki-muted-color').color, accent:style('.anki-accent-color').color,
      on:style('.anki-on-color').color
    };
  } finally {
    sample.remove();
  }
}

const ankiCommandKey = /Mac/.test(navigator.platform) ? 'Cmd' : 'Ctrl';
const ankiGlyphs = {
  back:'M20 12H4m7-7-7 7 7 7',
  next:'M4 12h16m-7-7 7 7-7 7',
  undo:'M8 4 3 9l5 5M3 9h11a6 6 0 0 1 0 12h-2',
  redo:'M16 4l5 5-5 5m5-5H10a6 6 0 0 0 0 12h2',
  refresh:'M20 11a8 8 0 0 0-14-4L3 10m0-6v6h6m-5 3a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  sync:'M7 20V4L2 9m5-5 5 5m5-5v16l-5-5m5 5 5-5',
  login:'M10 4h9a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1h-9 M3 12h12m-5-5 5 5-5 5',
  logout:'M14 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h9 M9 12h12m-5-5 5 5-5 5',
  import:'M12 3v12m-5-5 5 5 5-5M4 14v6h16v-6',
  browse:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  settings:'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10M7 4h4v4H7zM13 10h4v4h-4zM7 16h4v4H7z',
  gear:'M9.4 3.8 10 2h4l.6 1.8 2 .9 1.8-.8 2.8 2.9-.8 1.7.8 2 1.8.6v3.8l-1.8.6-.8 2 .8 1.7-2.8 2.9-1.8-.8-2 .9L14 24h-4l-.6-1.8-2-.9-1.8.8-2.8-2.9.8-1.7-.8-2-1.8-.6v-3.8l1.8-.6.8-2-.8-1.7 2.8-2.9 1.8.8z M15.5 13a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
  close:'M5 5l14 14M19 5 5 19',
  audio:'M3 9v6h4l5 4V5L7 9H3Zm13-1a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
};
function ankiGlyph(name) {
  return '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + ankiGlyphs[name] + '"/></svg>';
}

function ankiOverviewTable() {
  const groups = [
    ['New','Learning','Review'], ['Mature','Young'],
    ['Learned','Unseen','Buried','Suspended'], ['Total']
  ];
  return '<table class="anki-breakdown" aria-label="Deck progress">' +
    groups.map(group => '<tbody>' + group.map(label =>
      '<tr data-stat="'+label.toLowerCase()+'"><th scope="row">'+label+':</th><td></td>'+
      '<td title="Of all cards"></td><td title="Excluding suspended cards"></td></tr>'
    ).join('')+'</tbody>').join('') +
    '<tbody class="anki-estimate" title="Estimated time to introduce the remaining new cards at the daily limit">'+
      '<tr><th scope="row">Done in:</th><td></td><td>on:</td><td></td></tr></tbody></table>';
}

function ankiStudyTime(ms) {
  const hours = ms > 3600000;
  return Number((ms / (hours ? 3600000 : 60000)).toFixed(2)) + (hours ? ' hrs' : ' min');
}

function showAnkiPane() {
  const area = createAppPage('UkiAnki','anki');
  const pane = document.createElement('section');
  area.append(pane);
  pane.id = 'uki-anki';
  pane.tabIndex = -1;
  pane.setAttribute('aria-label','UkiAnki');
  pane.innerHTML = [
    '<div class="anki-head">',
      '<button id="anki-home" title="Decks" aria-label="Decks" hidden>'+ankiGlyph('back')+'</button>',
      '<h2>UkiAnki</h2>',
      '<button id="anki-pref-help-button" aria-label="Settings help" title="Settings help" aria-expanded="false" hidden>?</button>',
      '<div class="anki-actions" hidden>',
        '<button id="anki-import" title="Import an Anki deck (.apkg)">'+ankiGlyph('import')+'<span>Import deck…</span></button>',
        '<button id="anki-login" class="anki-primary" title="Log in to AnkiWeb" aria-label="Log in to AnkiWeb">'+ankiGlyph('login')+'<span>Log in to AnkiWeb</span></button>',
      '</div>',
      '<button id="anki-refresh" title="Refresh decks" aria-label="Refresh decks" hidden>'+ankiGlyph('refresh')+'</button>',
      '<button id="anki-settings" title="UkiAnki settings" aria-label="UkiAnki settings" aria-expanded="false" aria-controls="anki-preferences" hidden>'+ankiGlyph('settings')+'</button>',
      '<button id="anki-overview-browse" title="Browse" aria-label="Browse" hidden>'+ankiGlyph('browse')+'<span>Browse</span></button>',
      '<button id="anki-overview-options" title="Deck options" aria-label="Deck options" hidden>'+ankiGlyph('gear')+'</button>',
      '<button id="anki-undo" aria-label="Undo review" aria-keyshortcuts="Control+Z Meta+Z" hidden>'+ankiGlyph('undo')+'<span>Undo</span></button>',
      '<button id="anki-redo" aria-label="Redo review" aria-keyshortcuts="Control+Shift+Z Meta+Shift+Z" hidden>'+ankiGlyph('redo')+'<span>Redo</span></button>',
      '<button id="anki-sync" hidden>'+ankiGlyph('sync')+'<span>Sync</span></button>',
      '<button id="anki-logout" title="Sign out of AnkiWeb" aria-label="Sign out of AnkiWeb" aria-expanded="false" aria-controls="anki-signout" hidden>'+ankiGlyph('logout')+'</button>',
    '</div>',
    '<section id="anki-preferences" aria-label="UkiAnki settings" hidden></section>',
    '<div id="anki-signout" role="group" aria-label="Sign out of AnkiWeb" hidden>',
      '<span></span><button id="anki-confirm-logout">Sign out</button><button id="anki-cancel-logout">Cancel</button>',
    '</div>',
    '<div class="anki-status" role="status" hidden></div>',
    '<div class="anki-media" role="status" hidden></div>',
    '<div class="anki-workspace" hidden>',
    '<div class="anki-home">',
      '<div class="anki-list">',
        '<div class="anki-columns" aria-hidden="true"><span>Deck</span><span>New</span><span>Learn</span><span>Due</span></div>',
        '<div id="anki-decks" role="grid" aria-label="Decks"></div>',
      '</div>',
      '<div class="anki-result" role="status" hidden></div>',
      '<div class="anki-deck-actions">',
        '<button id="anki-browse" disabled>Browse</button>',
        '<button id="anki-study" class="anki-primary" disabled>Study now</button>',
        '<button id="anki-finish-sync" class="anki-primary" hidden>Sync now</button>',
      '</div>',
    '</div>',
    '<section class="anki-options-pane" aria-label="Deck options" inert>',
      '<div class="anki-options-heading"><h3></h3>',
        '<button id="anki-options-close" title="Close deck options" aria-label="Close deck options">'+ankiGlyph('close')+'</button>',
      '</div>',
      '<div id="anki-options-surface"></div>',
      '<div id="anki-discard" role="group" aria-labelledby="anki-discard-title" hidden>',
        '<strong id="anki-discard-title"></strong>',
        '<div><button id="anki-keep-options" class="anki-primary">Keep editing</button>',
        '<button id="anki-discard-options">Discard changes</button></div>',
      '</div>',
      '<form id="anki-filtered" hidden></form>',
    '</section>',
    '</div>',
    '<section class="anki-overview" aria-labelledby="anki-overview-title" hidden>',
      '<h3 id="anki-overview-title"></h3>',
      '<p class="anki-description"></p>',
      ankiOverviewTable(),
      '<p class="anki-availability"></p>',
      '<button id="anki-overview-study">Study Now</button>',
      '<div class="anki-deck-actions">',
        '<button id="anki-unbury">Unbury</button><button id="anki-rebuild">Rebuild</button>',
        '<button id="anki-empty">Empty</button>',
      '</div>',
      '<div class="anki-study-times" role="group" aria-label="Study time">',
        '<div>Total<strong></strong></div><div>Past Total<strong></strong></div>',
        '<div>Past Week<strong></strong></div>',
      '</div>',
    '</section>',
    '<div id="anki-prompt" hidden></div>',
    '<section class="anki-timebox" hidden>',
      '<p></p>',
      '<button id="anki-finish">Finish</button> <button id="anki-continue" class="anki-primary">Continue</button>',
    '</section>',
    '<div class="anki-welcome" hidden>',
      '<p></p>',
    '</div>',
    '<div class="anki-offline" hidden>',
      '<p class="anki-error" role="alert"></p>',
      '<button id="anki-reconnect">Try again</button>',
    '</div>',
    '<div class="anki-session" hidden>',
      '<div class="anki-summary"><span class="anki-deck"></span>',
        '<button id="anki-auto" aria-pressed="false" title="Auto Advance (Shift+A)" hidden>Auto Advance</button>',
        '<span class="anki-clock" role="timer" hidden></span>',
        '<span class="anki-remaining" hidden><span class="anki-new"></span> + <span class="anki-learn"></span> + <span class="anki-due"></span></span>',
        '<form class="anki-search"><input type="search" id="anki-query" autocomplete="off" placeholder="Search cards" aria-label="Search cards"><button>Search</button></form>',
        '<span class="anki-position"></span>',
      '</div>',
      '<div id="anki-card" aria-label="UkiAnki card"></div>',
      '<div class="anki-empty" hidden>No matching cards</div>',
      '<div class="anki-controls">',
        '<button id="anki-previous" aria-label="Previous card" title="Previous card">'+ankiGlyph('back')+'</button>',
        '<button id="anki-play" aria-label="Replay audio" title="Replay audio (R)">'+ankiGlyph('audio')+'</button>',
        '<button id="anki-flip" class="anki-primary">Show answer</button>',
        '<div class="anki-ratings"></div>',
        '<button id="anki-next" aria-label="Next card" title="Next card">'+ankiGlyph('next')+'</button>',
      '</div>',
    '</div>',
  ].join('');
  const $ = selector => pane.querySelector(selector);
  const decks = $('#anki-decks'), queryField = $('#anki-query');
  const rows = new Map();
  const card = $('#anki-card'), ratings = $('.anki-ratings');
  const options = $('.anki-options-pane'), editor = $('#anki-options-surface');
  const prompt = $('#anki-prompt'), prefs = $('#anki-preferences'), filtered = $('#anki-filtered');
  const overview = $('.anki-overview');
  const abort = new AbortController(), {signal} = abort;
  let state = {}, version = -1, selected = '', lastLayout = '', pendingLayout = 0;
  const send = (action, data={}) => app.anki_review(pane.token, action, JSON.stringify(data));
  const act = (action, data={}) => {
    if (!state.busy) send(action, {revision:state.revision, ...data});
  };
  const text = (node, value) => {
    if (node.textContent !== value) node.textContent = value;
  };
  const auto = $('#anki-auto'), clock = $('.anki-clock');
  auto.onclick = () => act('autoAdvance');
  let started = 0, stopped = 0, clockTick = 0;
  function updateClock() {
    clearTimeout(clockTick);
    const elapsed = (stopped || performance.now()) - started;
    const limit = state.timing.maxTaken ?? 60;
    const seconds = Math.min(limit, Math.floor(elapsed / 1000));
    text(clock, Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0'));
    if (!stopped && seconds < limit) clockTick = setTimeout(updateClock, 1000 - elapsed % 1000);
  }
  function showTiming(newCard) {
    const {mode,timing,ready,busy,autoAdvance,back} = state;
    auto.hidden = mode !== 'study' || !(timing.secondsToShowQuestion || timing.secondsToShowAnswer);
    auto.setAttribute('aria-pressed',String(autoAdvance));
    auto.disabled = busy || !ready;
    clock.hidden = mode !== 'study' || !timing.timer;
    if (clock.hidden) {
      clearTimeout(clockTick);
      return;
    }
    if (newCard) {
      started = performance.now();
      stopped = 0;
    }
    if (!stopped && back && timing.stopTimerOnAnswer) stopped = performance.now();
    updateClock();
  }
  const preferences = ankiSettingsPage(prefs,send);
  $('#anki-settings').onclick = () => {
    showSignout(false);
    act('settings');
  };
  $('#anki-pref-help-button').onclick = event => {
    event.currentTarget.setAttribute('aria-expanded', String(preferences.help()));
  };
  $('#anki-continue').onclick = () => act('continue');
  $('#anki-finish').onclick = () => act('home');
  function showOverview() {
    const data = state.overview;
    const {rows, days, finish, totalMs, weekMs} = data.summary;
    text($('#anki-overview-title'),state.deck);
    text($('.anki-description'),data.description || '');
    $('.anki-description').hidden = !data.description;
    const table = $('.anki-breakdown');
    table.hidden = !rows.total[0];
    table.tBodies[0].hidden = !data.counts.some(Boolean);
    for (const row of table.querySelectorAll('[data-stat]')) {
      rows[row.dataset.stat].forEach((value,i) => text(row.cells[i+1], String(value)));
    }
    const estimate = $('.anki-estimate');
    estimate.hidden = days == null || !finish;
    if (!estimate.hidden) {
      text(estimate.rows[0].cells[1],days+(days===1 ? ' day' : ' days'));
      text(estimate.rows[0].cells[3],finish);
    }
    // The reference Study Time Stats layout uses the all-time range in both
    // Total columns. Both values come from the same aggregate.
    const times = $('.anki-study-times');
    times.hidden = table.hidden;
    times.querySelectorAll('strong').forEach((node,i) => text(node,ankiStudyTime(i===2?weekMs:totalMs)));
    let message = '';
    if (table.hidden) message = 'No cards found.';
    else if (!data.available) {
      if (data.nextLearn != null) message = 'Next learning card in '+Math.max(1,Math.ceil(data.nextLearn/60))+' min';
      else message = data.limit ? 'Daily limit reached' : 'No cards due';
    }
    text($('.anki-availability'),message);
    $('.anki-availability').hidden = !message;
    $('#anki-overview-study').hidden = !data.available;
    $('#anki-overview-study').disabled = state.busy || !data.available;
    overview.querySelector('.anki-deck-actions').hidden = !data.buried && !data.filtered;
    $('#anki-unbury').hidden = !data.buried;
    $('#anki-empty').hidden = $('#anki-rebuild').hidden = !data.filtered;
  }
  for (const action of ['study','browse','options']) {
    $('#anki-overview-'+action).onclick = () => act(action,{deck:state.deck});
  }
  for (const action of ['unbury','empty','rebuild']) {
    $('#anki-'+action).onclick = () => act(action);
  }
  $('#anki-options-close').onclick = () => act('home');
  $('#anki-keep-options').onclick = () => act('keepOptions');
  $('#anki-discard-options').onclick = () => act('discardOptions');
  function buildFiltered(data) {
    // Filtered decks use a different form in Anki. Keep both searches and
    // the original enum values, including FSRS-only retrievability orders.
    filtered.dataset.did = data.id;
    filtered.innerHTML = [
      '<label>Name <input name="deckName" required></label>',
      '<fieldset></fieldset>',
      '<label><input type="checkbox" name="second" role="switch">Second filter</label>',
      '<fieldset></fieldset>',
      '<label><input type="checkbox" name="reschedule" role="switch">Reschedule cards based on my answers</label>',
      '<fieldset class="anki-delays"><legend>Preview delays (seconds)</legend></fieldset>',
      '<button class="anki-primary" type="submit">Rebuild</button>',
    ].join('');
    const fields = filtered.elements, groups = filtered.querySelectorAll('fieldset');
    fields.deckName.value = data.name;
    fields.second.checked = data.terms.length > 1;
    fields.reschedule.checked = data.reschedule;
    for (let i=0;i<2;i++) {
      const term = data.terms[i] || {search:'',limit:20,order:1};
      groups[i].innerHTML = '<label>Search <input type="text"></label>'+
        '<label>Limit <input type="number" min="1" max="99999" required></label>'+
        '<label>Order <select></select></label>';
      const [search,limit,order] = groups[i].elements;
      search.value = term.search;
      limit.value = term.limit;
      for (const [value,label] of data.orders) order.add(new Option(label,value));
      order.value = term.order;
      if (order.selectedIndex<0) order.value = 1;
    }
    for (const [i,name] of ['Again','Hard','Good'].entries()) {
      const field = document.createElement('label');
      field.innerHTML = name+' <input type="number" min="0" max="99999" required>';
      field.lastElementChild.value = data.preview[i];
      groups[2].append(field);
    }
    const configure = () => {
      groups[1].hidden = groups[1].disabled = !fields.second.checked;
      groups[2].hidden = groups[2].disabled = fields.reschedule.checked;
    };
    filtered.onchange = configure;
    configure();
    filtered.onsubmit = event => {
      event.preventDefault();
      const terms = Array.from(groups).slice(0,fields.second.checked?2:1).map(group=>{
        const [search,limit,order] = group.elements;
        return {search:search.value,limit:limit.valueAsNumber,order:Number(order.value)};
      });
      act('saveFiltered',{id:data.id,name:fields.deckName.value,terms,
        reschedule:fields.reschedule.checked,preview:Array.from(groups[2].elements,f=>f.valueAsNumber)});
    };
  }
  function choose(option, notify = false) {
    const old = rows.get(selected);
    if (notify && old === option) return;
    if (old) {
      old.setAttribute('aria-selected','false');
      old.tabIndex = -1;
    }
    selected = option?.title || '';
    if (option) {
      option.setAttribute('aria-selected','true');
      option.tabIndex = 0;
      if (notify) act('select',{deck:selected});
    }
  }
  function updateCounts(name, counts) {
    const row = rows.get(name);
    if (!row) return;
    const summary = ['new','learning','due'].map((label,i) => {
      const cell = row.children[i+1], value = counts?.[i] ?? '–';
      text(cell,String(value));
      cell.classList.toggle('anki-zero',!value || value === '–');
      return value+' '+label;
    });
    row.setAttribute('aria-label',[name,...summary].join(', '));
  }
  function showResult() {
    const result = $('.anki-result'), counts = state.deckCounts?.[selected];
    result.hidden = !state.finished || state.busy;
    if (!result.hidden) {
      const summary = counts && !counts.some(Boolean) ? 'No cards due' : 'Session finished';
      text(result,[summary,state.status].filter(Boolean).join(' · '));
    }
  }
  function populate(names) {
    const restoreFocus = decks.contains(document.activeElement);
    rows.clear();
    const fragment = document.createDocumentFragment();
    for (const name of names) {
      const option = document.createElement('div');
      option.className = 'anki-option';
      option.role = 'row';
      option.setAttribute('aria-selected','false');
      option.title = name;
      option.tabIndex = -1;
      option.innerHTML = '<span class="anki-name"></span><span class="anki-new"></span><span class="anki-learn"></span><span class="anki-due"></span>';
      option.firstChild.textContent = name;
      for (const cell of option.children) cell.role = 'gridcell';
      const gear = document.createElement('button');
      gear.className = 'anki-gear';
      gear.title = 'Deck options for '+name;
      gear.setAttribute('aria-label',gear.title);
      gear.innerHTML = ankiGlyph('gear');
      option.append(gear);
      rows.set(name,option);
      updateCounts(name,state.deckCounts[name]);
      fragment.append(option);
    }
    decks.replaceChildren(fragment);
    const option = rows.get(state.deck);
    choose(option);
    if (restoreFocus) option?.focus({preventScroll:true});
    option?.scrollIntoView({block:'nearest'});
  }
  decks.onclick = event => {
    const node = event.target.closest('.anki-option');
    if (!node || state.busy) return;
    if (event.target.closest('.anki-gear')) {
      if (state.mode === 'options' && selected === node.title) act('home');
      else act('options',{deck:node.title});
    } else if (node.title === selected) {
      act('overview',{deck:selected});
    } else if (state.mode === 'options') {
      act('select',{deck:node.title});
    } else choose(node,true);
  };
  let prefix = '', lastTyped = 0;
  decks.onkeydown = event => {
    if (state.busy || event.isComposing || event.target.closest('button') || state.mode==='options') return;
    if (event.key === 'Enter' && selected) {
      event.preventDefault();
      if (!event.repeat) act('overview',{deck:selected});
      return;
    }
    if (!['ArrowDown','ArrowUp','Home','End'].includes(event.key)) {
      if (event.key.length !== 1 || event.ctrlKey || event.altKey || event.metaKey) return;
      event.preventDefault();
      prefix = (event.timeStamp-lastTyped < 800 ? prefix : '') + event.key.toLowerCase();
      lastTyped = event.timeStamp;
      const match = state.decks.find(name => name.toLowerCase().startsWith(prefix));
      if (match) {
        choose(rows.get(match),true);
        rows.get(match).focus();
      }
      return;
    }
    event.preventDefault();
    const items = decks.children;
    const index = state.decks.indexOf(selected);
    const next = event.key==='Home' ? 0 : event.key==='End' ? items.length-1 :
      Math.min(items.length-1,Math.max(0,index + (event.key === 'ArrowDown' ? 1 : -1)));
    choose(items[next],true);
    items[next]?.focus();
  };
  $('#anki-study').onclick = () => act('study',{deck:selected});
  $('#anki-browse').onclick = () => act('browse',{deck:selected});
  $('#anki-refresh').onclick = $('#anki-reconnect').onclick = () => act('home');
  $('#anki-home').onclick = () => state.saving ? send('home') : act('home');
  $('#anki-login').onclick = $('#anki-finish-sync').onclick = $('#anki-sync').onclick = () => act('sync');
  function showSignout(open) {
    $('#anki-signout').hidden = !open;
    $('#anki-logout').setAttribute('aria-expanded', String(open));
    if (open) {
      text($('#anki-signout span'), state.pendingSync ?
        'Changes are waiting to sync. Sign out and keep them on this device?' :
        'Sign out of AnkiWeb? Decks stay on this device.');
      $('#anki-cancel-logout').focus();
    }
  }
  $('#anki-logout').onclick = () => showSignout($('#anki-signout').hidden);
  $('#anki-cancel-logout').onclick = () => {
    showSignout(false);
    $('#anki-logout').focus();
  };
  $('#anki-confirm-logout').onclick = () => {
    showSignout(false);
    act('logout');
  };
  pane.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    if (!$('#anki-signout').hidden) {
      event.preventDefault();
      event.stopPropagation();
      $('#anki-cancel-logout').click();
    } else if (!prefs.hidden || ['options','overview'].includes(state.mode)) {
      event.preventDefault();
      event.stopPropagation();
      if (!prefs.hidden) {
        if (event.target.matches?.('input[data-pref]')) event.target.blur();
        $('#anki-home').click();
      } else act('home');
    }
  });
  $('#anki-undo').title = 'Undo review ('+ankiCommandKey+'+Z)';
  $('#anki-redo').title = 'Redo review ('+ankiCommandKey+'+Shift+Z)';
  for (const name of ['import','flip','next','previous','play','undo','redo']) {
    $('#anki-'+name).onclick = () => act(name);
  }
  $('.anki-search').onsubmit = event => {
    event.preventDefault();
    queryField.blur();
    act('search',{query:queryField.value});
  };
  document.addEventListener('keydown', event => {
    if (!card.isConnected || state.busy || event.isComposing || event.defaultPrevented ||
        event.target.isContentEditable || event.target.closest?.('input,textarea,select,dialog,[popover]') ||
        (lookupPaneFrame && !lookupPaneFrame.checkVisibility()) ||
        document.querySelector('dialog[open],:popover-open')) return;
    if (!pane.contains(event.target) && event.target !== document.body) return;
    const key = event.key.toLowerCase(), plain = !event.ctrlKey && !event.altKey && !event.metaKey;
    if (key === 'z' && (event.ctrlKey || event.metaKey) && !event.altKey) {
      const control = $(event.shiftKey ? '#anki-redo' : '#anki-undo');
      if (control.hidden || control.disabled || !$('#anki-signout').hidden) return;
      event.preventDefault();
      if (!event.repeat) control.click();
      return;
    }
    if (card.hidden || !state.ready) return;
    const study = state.mode === 'study', config = state.preferences;
    let action, index;
    if (plain && event.shiftKey && key === 'a' && !auto.hidden && !state.typing) action = 'autoAdvance';
    if (plain && !event.shiftKey) {
      if ((key === ' ' || key === 'enter') && !state.typing) {
        if (!study || !state.back) action = 'flip';
        else if (config.spaceRates) {
          action = 'rate';
          index = Number(event.target.closest?.('[data-rank]')?.dataset.rank ?? 2);
        } else if (event.target.closest?.('.anki-ratings')) event.preventDefault();
      }
      if (key === 'r' && !state.typing && study) action = 'play';
      if (!study && !state.typing) {
        if (key === 'arrowleft') action = 'previous';
        if (key === 'arrowright') action = 'next';
      }
    }
    if (study && state.back) {
      const keys = config.answerKeys || ['1','2','3','4'];
      const char = {arrowup:'up', arrowleft:'left', arrowright:'right', arrowdown:'down',
        ' ':'space', escape:'esc',enter:'return'}[key] || key;
      const shortcut = [event.metaKey && 'meta',event.ctrlKey && 'ctrl',event.altKey && 'alt',
        event.shiftKey && 'shift',char].filter(Boolean).join('+');
      let matched = keys.findIndex(k=>k && k.toLowerCase() === shortcut);
      if (!config.fourButtons && matched === 1 && shortcut === '2' && keys[2] === '3') matched=2;
      if (matched >= 0 && (config.fourButtons || matched === 0 || matched === 2)) {
        action = 'rate';
        index = matched;
      }
    }
    if (!action) return;
    event.preventDefault();
    if (!event.repeat) act(action, {index});
  },{signal});

  // Keep the isolated card surface inside the visible pane, clear of menus.
  const menus = new Set();
  function layout() {
    pendingLayout = 0;
    if (!card.isConnected) return;
    const frame = lookupPaneFrame?.getBoundingClientRect();
    const outer = window.top, holes = [];
    const surface = state.prompt ? prompt : state.mode === 'options' ? editor : card;
    const paneVisible = pane.checkVisibility({visibilityProperty:true}) &&
      (!frame || (lookupPaneFrame.checkVisibility({visibilityProperty:true}) &&
        !outer.document.querySelector('#inline-settings, .lookup-drag-active')));
    let data = {rect:null,paneVisible};
    if (paneVisible && !surface.hidden && surface.checkVisibility()) {
      const x = frame?.left || 0, y = frame?.top || 0;
      const rect = surface.getBoundingClientRect(), clip = area.getBoundingClientRect();
      const bounds = [rect.left+x,rect.top+y,rect.right+x,rect.bottom+y];
      const limits = [clip.left+x,clip.top+y,clip.right+x,clip.bottom+y];
      if (frame) {
        const grid = outer.document.querySelector('#lookup-area').getBoundingClientRect();
        limits[0] = Math.max(limits[0],grid.left);
        limits[1] = Math.max(limits[1],grid.top);
        limits[2] = Math.min(limits[2],grid.right);
        limits[3] = Math.min(limits[3],grid.bottom);
      }
      for (const node of menus) {
        if (!node.isConnected || !node.matches(':popover-open,dialog[open]')) {
          geometry.unobserve(node);
          menus.delete(node);
        }
      }
      for (const node of outer.document.querySelectorAll(':popover-open,dialog[open]')) {
        if (!menus.has(node)) {
          menus.add(node);
          geometry.observe(node);
        }
        const b = node.getBoundingClientRect();
        if (b.right>bounds[0] && b.left<bounds[2] && b.bottom>bounds[1] && b.top<bounds[3]) {
          holes.push([b.left,b.top,b.right,b.bottom]);
        }
      }
      data = {rect:bounds,clip:limits,holes,paneVisible,active:activePane()};
    }
    const signature = JSON.stringify(data);
    if (lastLayout !== signature) {
      send('layout',data);
      lastLayout = signature;
    }
  }
  function queueLayout() {
    if (!pendingLayout) pendingLayout = requestAnimationFrame(layout);
  }
  function activePane() {
    return !lookupPaneFrame || lookupPaneFrame.parentNode.classList.contains('lookup-active-pane');
  }
  const geometry = new ResizeObserver(queueLayout);
  for (const node of [area, pane, card, editor, prompt, lookupPaneFrame]) if (node) geometry.observe(node);
  const outerPanel = window.top.document.querySelector('.panel');
  let lastAppearance = '', nextAppearance = 0;
  const appearanceChanges = new MutationObserver(() => {
    if (nextAppearance) return;
    nextAppearance = requestAnimationFrame(() => {
      nextAppearance = 0;
      const appearance = ankiCardAppearance();
      const signature = JSON.stringify(appearance);
      if (signature !== lastAppearance) send('appearance',appearance);
      lastAppearance = signature;
    });
  });
  appearanceChanges.observe(window.top.document.documentElement,{attributes:true,
    attributeFilter:['style','data-contrast-scheme','data-pane-theme']});
  appearanceChanges.observe(window.top.document.head,{subtree:true,childList:true});
  const changes = new MutationObserver(queueLayout);
  changes.observe(window.top.document.body,{childList:true});
  changes.observe(outerPanel,{childList:true,attributes:true,attributeFilter:['class','style']});
  if (lookupPaneFrame) {
    changes.observe(lookupPaneFrame.parentNode,{attributes:true,attributeFilter:['style','class','hidden']});
    changes.observe(outerPanel.querySelector('#lookup-area'),{attributes:true,attributeFilter:['style','class']});
  }
  for (const event of ['toggle','scroll','resize','pointerup','transitionend']) {
    window.top.addEventListener(event,queueLayout,{capture:true,signal});
  }
  area.addEventListener('scroll',queueLayout,{signal});
  const highlight = active => {
    const button = window.top.document.getElementById('anki-button');
    button?.setAttribute('aria-pressed', String(active));
  };
  pane.release = () => {
    clearTimeout(clockTick);
    abort.abort();
    geometry.disconnect();
    menus.clear();
    changes.disconnect();
    appearanceChanges.disconnect();
    cancelAnimationFrame(nextAppearance);
    cancelAnimationFrame(pendingLayout);
    send('detach');
    highlight(false);
  };
  pane.attach = () => {
    pane.token = crypto.randomUUID();
    lastLayout = '';
    version = -1;
    highlight(true);
    const appearance = ankiCardAppearance();
    lastAppearance = JSON.stringify(appearance);
    send('attach',{appearance});
  };
  function syncStatus() {
    const {mode, busy, media, connected, finished, pendingSync} = state;
    const home = mode === 'home', offline = mode === 'offline';
    const status = $('.anki-status'), progress = $('.anki-media');
    text(progress, media);
    progress.hidden = !media;
    text(status, state.status);
    status.hidden = offline || !state.status || (home && finished && !busy);
    const pending = pendingSync && connected;
    $('#anki-sync').title = pending ? 'Sync your changes with AnkiWeb' : 'Sync with AnkiWeb';
    $('#anki-sync').classList.toggle('anki-pending', pending);
    const finish = home && finished && pending && !media;
    $('#anki-finish-sync').hidden = !finish;
    $('#anki-study').hidden = finish;
    for (const id of ['sync','logout','import','login','finish-sync']) {
      $('#anki-'+id).disabled = busy || !!media;
    }
    if (home) showResult();
  }
  pane.display = next => {
    if (next.mediaUpdate !== undefined) {
      state.media = next.mediaUpdate;
      if (state.settingsPage && next.mediaLog) state.settingsPage.mediaLog = next.mediaLog;
      if (next.notice) state.status = next.notice;
      syncStatus();
      preferences.media(state);
      return;
    }
    const before = state.mode;
    const newSurface = state.surfaceVersion !== next.surfaceVersion || state.prompt !== next.prompt;
    const newCard = newSurface || next.serial !== state.serial || before !== next.mode;
    if (newSurface) lastLayout = '';
    state = next;
    const {mode,busy,ready,back,connected,history={}} = state;
    const study = mode === 'study', browsing = mode === 'browse';
    const hasCard = study || browsing;
    const home = mode === 'home', offline = mode === 'offline', editing = mode === 'options';
    const listing = (home || editing) && !state.prompt;
    const hasFilter = editing && state.options?.filtered;
    const welcome = home && !state.decks.length && state.deckVersion > 0;
    const settings = mode === 'settings';
    pane.dataset.mode = mode;
    text($('.anki-head h2'), settings ? 'UkiAnki settings' : 'UkiAnki');
    $('#anki-pref-help-button').hidden = !settings || !state.settingsPage || !!state.prompt;
    const config = state.preferences;
    pane.style.zoom = String((config.uiScale || 100) / 100);
    pane.classList.toggle('anki-still',!!config.reduceMotion);
    pane.classList.toggle('anki-minimal',!!config.minimalist);
    pane.classList.toggle('anki-hide-top',study && config.hideTop && (config.hideTopMode || state.fullscreen));
    pane.classList.toggle('anki-hide-bottom',study && config.hideBottom && (config.hideBottomMode || state.fullscreen));
    pane.setAttribute('aria-busy',String(busy));
    $('.anki-workspace').hidden = !listing || !state.decks.length;
    options.inert = !editing;
    prompt.hidden = !state.prompt;
    overview.hidden = mode!=='overview';
    $('#anki-overview-browse').hidden = $('#anki-overview-options').hidden = overview.hidden;
    $('.anki-timebox').hidden = mode !== 'timebox';
    if (state.timebox) {
      const {cards,minutes} = state.timebox;
      text($('.anki-timebox p'),cards+' '+(cards===1?'card':'cards')+' studied in '+
           minutes+' '+(minutes===1?'minute':'minutes'));
    }
    filtered.hidden = !hasFilter;
    const discard = $('#anki-discard'), asking = editing && !!state.discardPrompt;
    const focusAnswer = asking && discard.hidden;
    editor.hidden = !editing || hasFilter || asking;
    discard.hidden = !asking;
    $('.anki-home').inert = asking;
    if (asking) {
      text($('#anki-discard-title'),state.discardPrompt);
      if (focusAnswer) $('#anki-keep-options').focus({preventScroll:true});
    }
    if (editing) text($('.anki-options-heading h3'),state.deck);
    if (hasFilter && filtered.dataset.did !== state.options.id) buildFiltered(state.options);
    if (!editing) filtered.dataset.did = '';
    $('.anki-offline').hidden = !offline;
    $('.anki-session').hidden = !hasCard && mode !== 'empty';
    $('.anki-welcome').hidden = !welcome || !!state.prompt;
    if (offline) text($('.anki-error'),state.status);
    $('#anki-home').hidden = home || offline || editing || !!state.prompt;
    $('#anki-settings').hidden = !home || !state.deckVersion || !!state.prompt;
    $('#anki-settings').setAttribute('aria-expanded',String(settings));
    $('#anki-refresh').hidden = !home || !state.decks.length || !!state.prompt;
    $('#anki-sync').hidden = !connected || offline || editing || !!state.prompt;
    $('#anki-logout').hidden = !home || !connected || !!state.prompt;
    if (busy || !home || !connected) showSignout(false);
    $('#anki-login').hidden = connected;
    const controls = $('.anki-actions');
    controls.hidden = !home || !state.deckVersion || !!state.prompt;
    if (welcome) {
      text($('.anki-welcome p'), connected ? 'No decks in this collection.' :
        'To get your existing decks, choose Download from AnkiWeb when prompted.');
      if (controls.parentNode !== $('.anki-welcome')) $('.anki-welcome').append(controls);
    } else if (controls.parentNode !== $('.anki-head')) $('#anki-refresh').before(controls);
    for (const node of pane.querySelectorAll('select,input,button')) {
      if (node.closest('#anki-preferences') && state.saving) continue;
      node.disabled = busy && !(state.saving && node.id === 'anki-home');
    }
    $('#anki-undo').hidden = $('#anki-redo').hidden =
      !!state.prompt || !(study || history.undo || history.redo);
    $('#anki-undo').disabled = busy || !history.undo;
    $('#anki-redo').disabled = busy || !history.redo;
    preferences.display(state);
    showTiming(newCard);
    if (mode === 'overview') showOverview();
    if (listing) {
      if (version !== state.deckVersion) {
        version = state.deckVersion;
        populate(state.decks);
      } else if (selected !== state.deck) choose(rows.get(state.deck));
      $('.anki-deck-actions').hidden = editing;
      $('#anki-study').disabled = $('#anki-browse').disabled = busy || !selected;
    }
    syncStatus();
    $('.anki-search').hidden = study;
    if (before !== mode || !queryField.matches(':focus')) queryField.value = state.query;
    $('.anki-empty').hidden = mode !== 'empty';
    if (mode === 'empty') text($('.anki-empty'),state.query.startsWith('nid:') ?
      'This note is missing from this profile. Sync the collection that contains it, then sync here.' :
      'No matching cards');
    text($('.anki-deck'),state.cardDeck || state.deck);
    $('.anki-deck').title = $('.anki-deck').textContent;
    text($('.anki-position'),study ? state.reviewed+' reviewed' : mode === 'empty' ? '0 cards' :
      (state.index+1)+' / '+state.total);
    $('.anki-remaining').hidden = !study || !state.preferences.remaining || !state.remaining.length;
    if (!$('.anki-remaining').hidden) {
      $('.anki-remaining').querySelectorAll('span').forEach((node,i)=>text(node,String(state.remaining[i])));
    }
    card.hidden = !hasCard;
    $('.anki-controls').hidden = !hasCard;
    $('#anki-previous').hidden = $('#anki-next').hidden = !browsing;
    $('#anki-previous').disabled = busy || !ready || state.index===0;
    $('#anki-next').disabled = busy || !ready || state.index+1>=state.total;
    $('#anki-play').hidden = !state.audio;
    $('#anki-flip').hidden = study && back;
    text($('#anki-flip'),back?'Show question':'Show answer');
    for (const node of [$('#anki-play'),$('#anki-flip')]) node.disabled = busy || !ready;
    ratings.hidden = !state.ratings.length;
    const four = state.preferences.fourButtons;
    ratings.classList.toggle('anki-binary',!four);
    ratings.replaceChildren(...state.ratings.flatMap(([name,time],index)=>{
      if (!four && index!==0 && index!==2) return [];
      const button = document.createElement('button');
      const interval = document.createElement('small');
      interval.textContent = time;
      const grade = name[0].toUpperCase()+name.slice(1);
      const label = four ? grade : index===0 ? 'Fail' : 'Pass';
      button.append(label);
      if (state.preferences.intervals !== false) button.append(interval);
      const keys = state.preferences.answerKeys || ['1','2','3','4'];
      const shortcut = !four && index===2 && keys[1]==='2' && keys[2]==='3' ? '2 / 3' : keys[index];
      button.title = shortcut ? grade+' ('+shortcut+')' : grade;
      button.dataset.rank = index;
      button.setAttribute('aria-label',four ? grade : label+' · '+grade);
      button.dataset.rating = name;
      button.disabled = busy || !ready;
      button.onclick = () => act('rate',{index});
      return button;
    }));
    if (before !== mode) {
      area.scrollTop = 0;
      lastLayout = '';
      // Hiding the deck grid drops focus onto the document. Keep Space and
      // Escape in Anki without taking focus from another split pane.
      if (!lookupPaneFrame || document.hasFocus()) {
        if (mode === 'overview') {
          const target = state.overview.available ? $('#anki-overview-study') : pane;
          target.focus({preventScroll:true});
        } else if (home && before === 'settings') {
          $('#anki-settings').focus({preventScroll:true});
        } else if (home && before === 'overview') {
          rows.get(selected)?.focus({preventScroll:true});
        }
      }
      // Hiding the native card after the last rating can send keyboard
      // focus to the outer navbar. Keep Undo in the active review pane.
      if (activePane() && ((hasCard && !state.typing) ||
          (before === 'study' && (state.finished || mode === 'timebox')))) {
        pane.focus({preventScroll:true});
      }
      if (before && !busy && !config.reduceMotion && ![mode,before].includes('options')) animatePaneContent(pane);
    }
    queueLayout();
  };
  pane.attach();
}
