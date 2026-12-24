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
// serif type, custom entry colors, and a dictionary theme separate from Main.
function ankiCardAppearance() {
  const doc = window.top.document;
  const sample = doc.createElement('div');
  sample.className = 'dictionary';
  sample.style.display = 'none';
  sample.innerHTML = '<div class="entry"><h3></h3><div class="reading"></div>'+
    '<div class="definition"><span class="example-sentence"></span></div><div class="pitch-row"></div></div>'+
    '<span class="anki-panel-color" style="color:var(--ui-panel,light-dark(#fff,#202124))"></span>'+
    '<span class="anki-muted-color" style="color:var(--muted)"></span>'+
    '<span class="anki-accent-color" style="color:var(--ui-active,var(--accent))"></span>';
  doc.getElementById('lookup-area').append(sample);
  const style = selector => window.top.getComputedStyle(sample.querySelector(selector));
  try {
    const entry = style('.entry'), night = entry.colorScheme !== 'light';
    const darkControls = entry.getPropertyValue('--ui-scheme').trim() !== 'light';
    return {
      night, font:entry.fontFamily,
      headword:style('h3').color, reading:style('.reading').color, pitch:style('.pitch-row').color,
      definition:style('.definition').color, example:style('.example-sentence').color,
      panel:night === darkControls ? style('.anki-panel-color').color : night ? '#202124' : '#fff',
      muted:style('.anki-muted-color').color, accent:style('.anki-accent-color').color
    };
  } finally {
    sample.remove();
  }
}

const ankiGlyphs = {
  back:'M20 12H4m7-7-7 7 7 7',
  next:'M4 12h16m-7-7 7 7-7 7',
  refresh:'M20 11a8 8 0 0 0-14-4L3 10m0-6v6h6m-5 3a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  sync:'M7 20V4L2 9m5-5 5 5m5-5v16l-5-5m5 5 5-5',
  globe:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z',
  external:'M14 4h6v6m0-6-10 10m0-9H4v15h15v-6',
  audio:'M3 9v6h4l5 4V5L7 9H3Zm13-1a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
};
function ankiGlyph(name) {
  return '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + ankiGlyphs[name] + '"/></svg>';
}

function showAnkiPane() {
  const area = createAppPage('Anki','anki');
  const pane = document.createElement('section');
  area.append(pane);
  pane.id = 'uki-anki';
  pane.tabIndex = -1;
  pane.setAttribute('aria-label','Anki');
  pane.innerHTML = [
    '<div class="anki-head">',
      '<button id="anki-home" title="Decks" aria-label="Decks" hidden>'+ankiGlyph('back')+'</button>',
      '<h2>Anki</h2>',
      '<button id="anki-web" title="Log in to AnkiWeb and review online">'+ankiGlyph('globe')+'<span>AnkiWeb</span></button>',
      '<span id="anki-web-host" hidden></span>',
      '<button id="anki-external" title="Open AnkiWeb in your browser" aria-label="Open AnkiWeb in your browser" hidden>'+ankiGlyph('external')+'</button>',
      '<button id="anki-refresh" title="Refresh decks" aria-label="Refresh decks">'+ankiGlyph('refresh')+'</button>',
      '<button id="anki-sync" aria-label="Sync" disabled>'+ankiGlyph('sync')+'<span>Sync</span></button>',
    '</div>',
    '<div class="anki-status" role="status" hidden></div>',
    '<div class="anki-home" hidden>',
      '<div class="anki-list">',
        '<div class="anki-columns" aria-hidden="true"><span>Deck</span><span>New</span><span>Learn</span><span>Due</span></div>',
        '<div id="anki-decks" role="listbox" aria-label="Decks"></div>',
      '</div>',
      '<div class="anki-result" role="status" hidden></div>',
      '<div class="anki-deck-actions">',
        '<button id="anki-resume" hidden></button>',
        '<button id="anki-browse" disabled>Browse</button>',
        '<button id="anki-study" class="anki-primary" disabled>Study now</button>',
        '<button id="anki-finish-sync" class="anki-primary" hidden>Sync now</button>',
      '</div>',
    '</div>',
    '<div class="anki-offline" hidden>',
      '<p class="anki-error" role="alert"></p>',
      '<div class="anki-deck-actions"><button id="anki-reconnect">Reconnect</button>',
      '<button id="anki-login" class="anki-primary">'+ankiGlyph('globe')+'<span>Log in to AnkiWeb</span></button></div>',
    '</div>',
    '<div class="anki-session" hidden>',
      '<div class="anki-summary"><span class="anki-deck"></span>',
        '<form class="anki-search"><input type="search" id="anki-query" autocomplete="off" placeholder="Search cards" aria-label="Search cards"><button>Search</button></form>',
        '<span class="anki-position"></span>',
      '</div>',
      '<div id="anki-card" aria-label="Anki card"></div>',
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
  const abort = new AbortController(), {signal} = abort;
  let state = {}, version = -1, selected = '', lastLayout = '', pendingLayout = 0;
  const send = (action, data={}) => app.anki_review(pane.token, action, JSON.stringify(data));
  const act = (action, data={}) => {
    if (!state.busy) send(action, {revision:state.revision, ...data});
  };
  const text = (node, value) => {
    if (node.textContent !== value) node.textContent = value;
  };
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
    rows.clear();
    const fragment = document.createDocumentFragment();
    for (const name of names) {
      const option = document.createElement('div');
      option.className = 'anki-option';
      option.role = 'option';
      option.setAttribute('aria-selected','false');
      option.title = name;
      option.tabIndex = -1;
      option.innerHTML = '<span class="anki-name"></span><span class="anki-new"></span><span class="anki-learn"></span><span class="anki-due"></span>';
      option.firstChild.textContent = name;
      rows.set(name,option);
      updateCounts(name,state.deckCounts[name]);
      fragment.append(option);
    }
    decks.replaceChildren(fragment);
    const option = rows.get(state.deck);
    choose(option);
    option?.scrollIntoView({block:'nearest'});
  }
  decks.onclick = event => {
    const node = event.target.closest('.anki-option');
    if (node && !state.busy) choose(node, true);
  };
  decks.ondblclick = event => {
    const node = event.target.closest('.anki-option');
    if (node) act('study',{deck:node.title});
  };
  let prefix = '', lastTyped = 0;
  decks.onkeydown = event => {
    if (state.busy || event.isComposing) return;
    if (event.key === 'Enter' && selected) {
      event.preventDefault();
      if (!event.repeat) act('study',{deck:selected});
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
  $('#anki-web').onclick = $('#anki-login').onclick = () => send('web');
  $('#anki-external').onclick = () => send('external');
  $('#anki-home').onclick = () => act(state.mode === 'web' ? 'desktop' : 'home');
  $('#anki-refresh').onclick = $('#anki-reconnect').onclick = () => act(state.mode === 'web' ? 'reload' : 'home');
  $('#anki-finish-sync').onclick = $('#anki-sync').onclick = () => act('sync');
  for (const name of ['resume','flip','next','previous','play']) {
    $('#anki-'+name).onclick = () => act(name);
  }
  $('.anki-search').onsubmit = event => {
    event.preventDefault();
    queryField.blur();
    act('search',{query:queryField.value});
  };
  document.addEventListener('keydown', event => {
    if (!card.isConnected || card.hidden || !state.ready || state.busy ||
        event.isComposing || event.ctrlKey || event.altKey || event.metaKey || event.shiftKey ||
        event.target.closest?.('input,textarea,select,dialog,[popover],[contenteditable=true]') ||
        (lookupPaneFrame && !lookupPaneFrame.checkVisibility()) ||
        document.querySelector('dialog[open],:popover-open')) return;
    if (!pane.contains(event.target) && event.target !== document.body) return;
    let action;
    const key = event.key.toLowerCase();
    if (key === ' ' && !state.typing && (state.mode === 'browse' || !state.back)) action = 'flip';
    if (key === 'r' && !state.typing && state.mode === 'study') action = 'play';
    if (state.mode === 'browse' && !state.typing) {
      if (key === 'arrowleft') action = 'previous';
      if (key === 'arrowright') action = 'next';
    }
    if (state.mode === 'study' && state.back && /^[1-4]$/.test(key)) action = 'rate';
    if (!action) return;
    event.preventDefault();
    if (!event.repeat) act(action,action==='rate'?{index:Number(key)-1}:{});
  },{signal});

  // The card and AnkiWeb each have an isolated browser profile. Position them in
  // page coordinates, including the offset of a split pane. Clip it around
  // floating menus and grid dividers rather than covering those controls.
  const menus = new Set();
  function layout() {
    pendingLayout = 0;
    if (!card.isConnected) return;
    const frame = lookupPaneFrame?.getBoundingClientRect();
    const outer = window.top, holes = [];
    let data = {rect:null};
    if (!card.hidden && card.checkVisibility() &&
        (!frame || (lookupPaneFrame.checkVisibility({visibilityProperty:true}) &&
          !outer.document.querySelector('#inline-settings, .lookup-drag-active')))) {
      const x = frame?.left || 0, y = frame?.top || 0;
      const rect = card.getBoundingClientRect(), clip = area.getBoundingClientRect();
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
      data = {rect:bounds,clip:limits,holes,
        active:!frame || lookupPaneFrame.parentNode.classList.contains('lookup-active-pane')};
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
  const geometry = new ResizeObserver(queueLayout);
  for (const node of [area, pane, card, lookupPaneFrame]) if (node) geometry.observe(node);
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
    attributeFilter:['style','data-contrast-scheme']});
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
  pane.display = next => {
    if (next.row !== undefined) {
      if (state.mode === 'home' && next.deckVersion === version) {
        state.deckCounts[next.row] = next.counts;
        updateCounts(next.row,next.counts);
        if (selected === next.row) showResult();
      }
      return;
    }
    const before = state.mode;
    state = next;
    const {mode,busy,ready,back} = state;
    const study = mode === 'study', browsing = mode === 'browse';
    const hasCard = study || browsing;
    const home = mode === 'home', offline = mode === 'offline', web = mode === 'web';
    pane.dataset.mode = mode;
    pane.setAttribute('aria-busy',String(busy));
    $('.anki-home').hidden = !home || !state.decks?.length;
    $('.anki-offline').hidden = !offline;
    $('.anki-session').hidden = home || offline;
    $('.anki-summary').hidden = web;
    text($('h2'),web ? 'AnkiWeb' : 'Anki');
    const status = web && state.pendingSync ? 'Sync Anki Desktop to include your latest local reviews.' : state.status;
    text($('.anki-status'),status);
    $('.anki-status').hidden = offline || !status || (home && state.finished && !busy) ||
      (state.connecting && state.decks?.length > 0);
    if (offline) text($('.anki-error'),state.status);
    $('#anki-home').hidden = home || offline;
    $('#anki-home').title = web ? 'Back to local decks' : 'Decks';
    $('#anki-home').setAttribute('aria-label',$('#anki-home').title);
    $('#anki-web').hidden = !home;
    $('#anki-web-host').hidden = !web;
    text($('#anki-web-host'),state.webHost || '');
    $('#anki-external').hidden = !web;
    $('#anki-refresh').hidden = !home && !web;
    $('#anki-refresh').title = web ? 'Open AnkiWeb decks' : 'Refresh decks';
    $('#anki-refresh').setAttribute('aria-label',$('#anki-refresh').title);
    $('#anki-sync').hidden = offline || web;
    $('#anki-sync').title = state.pendingSync ? 'Sync your latest reviews' : 'Sync with Anki';
    for (const node of pane.querySelectorAll('input,button')) node.disabled = busy;
    $('#anki-web').disabled = busy && !state.connecting;
    if (home) {
      if (version !== state.deckVersion) {
        version = state.deckVersion;
        populate(state.decks);
      }
      showResult();
      $('#anki-resume').hidden = !state.resume;
      text($('#anki-resume'),'Resume · '+state.resume);
      $('#anki-resume').title = 'Continue in ' + state.resume;
      $('#anki-study').hidden = state.finished && state.pendingSync;
      $('#anki-finish-sync').hidden = !$('#anki-study').hidden;
      $('#anki-study').disabled = $('#anki-browse').disabled = busy || !selected;
    }
    $('.anki-search').hidden = study;
    if (before !== mode || !queryField.matches(':focus')) queryField.value = state.query;
    $('.anki-empty').hidden = mode !== 'empty';
    text($('.anki-deck'),state.cardDeck || state.deck);
    $('.anki-deck').title = $('.anki-deck').textContent;
    text($('.anki-position'),study ? state.reviewed+' reviewed' : mode === 'empty' ? '0 cards' :
      (state.index+1)+' / '+state.total+(state.more?'+':''));
    card.hidden = !hasCard && !web;
    card.setAttribute('aria-label',web ? 'AnkiWeb' : 'Anki card');
    $('.anki-controls').hidden = !hasCard;
    $('#anki-previous').hidden = $('#anki-next').hidden = !browsing;
    $('#anki-previous').disabled = busy || !ready || state.index===0;
    $('#anki-next').disabled = busy || !ready || (!state.more && state.index+1>=state.total);
    $('#anki-play').hidden = !study;
    $('#anki-flip').hidden = study && back;
    text($('#anki-flip'),back?'Show question':'Show answer');
    for (const node of [$('#anki-play'),$('#anki-flip')]) node.disabled = busy || !ready;
    ratings.hidden = !state.ratings.length;
    ratings.replaceChildren(...state.ratings.map(([name,time],index)=>{
      const button = document.createElement('button');
      const interval = document.createElement('small');
      interval.textContent = time;
      const label = name[0].toUpperCase()+name.slice(1);
      button.append(label,interval);
      button.title = label+' ('+(index+1)+')';
      button.dataset.rating = name;
      button.disabled = busy || !ready;
      button.onclick = () => act('rate',{index});
      return button;
    }));
    if (before !== mode) {
      area.scrollTop = 0;
      lastLayout = '';
      if (hasCard && !state.typing && !lookupPaneFrame) pane.focus({preventScroll:true});
      if (before && !busy) animatePaneContent(pane);
    }
    queueLayout();
  };
  pane.attach();
}
