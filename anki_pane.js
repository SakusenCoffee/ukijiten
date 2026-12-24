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

const ankiGlyphs = {
  back:'M20 12H4m7-7-7 7 7 7',
  next:'M4 12h16m-7-7 7 7-7 7',
  refresh:'M20 11a8 8 0 0 0-14-4L3 10m0-6v6h6m-5 3a8 8 0 0 0 14 4l3-3m0 6v-6h-6',
  sync:'M7 20V4L2 9m5-5 5 5m5-5v16l-5-5m5 5 5-5',
  moon:'M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11Z',
  deck:'M3 9h18v12H3zM5 6h14M7 3h10',
  audio:'M3 9v6h4l5 4V5L7 9H3Zm13-1a6 6 0 0 1 0 8m3-11a10 10 0 0 1 0 14',
};
function ankiGlyph(name) {
  return '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + ankiGlyphs[name] + '"/></svg>';
}

function showAnkiPane() {
  const area = createAppPage('ukiAnki','anki');
  const pane = document.createElement('section');
  area.append(pane);
  pane.id = 'uki-anki';
  pane.tabIndex = -1;
  pane.setAttribute('aria-label','ukiAnki');
  pane.innerHTML = [
    '<div class="anki-head">',
      '<button id="anki-home" title="Decks" aria-label="Decks" hidden>'+ankiGlyph('back')+'</button>',
      '<h2>ukiAnki</h2><span class="anki-account"></span>',
      '<button id="anki-night" title="Night mode for cards" aria-label="Night mode for cards" hidden>'+ankiGlyph('moon')+'</button>',
      '<button id="anki-refresh" title="Refresh decks" aria-label="Refresh decks">'+ankiGlyph('refresh')+'</button>',
      '<button id="anki-sync" disabled>'+ankiGlyph('sync')+'<span>Sync</span></button>',
    '</div>',
    '<div class="anki-status" role="status" hidden></div>',
    '<div class="anki-home">',
      '<div class="anki-overview stats-surface">',
        '<div class="anki-heading"><h3>Decks</h3><input type="search" id="anki-filter" placeholder="Filter decks" aria-label="Filter decks" hidden></div>',
        '<div id="anki-decks" role="listbox" aria-label="Decks"></div>',
        '<div class="anki-no-decks" hidden>No matching decks</div>',
      '</div>',
      '<div class="anki-selection stats-surface">',
        '<h3 class="anki-selected"></h3>',
        '<div class="anki-result" role="status" hidden></div>',
        '<div class="anki-counts">',
          '<div><strong>–</strong>New</div><div><strong>–</strong>Learning</div><div><strong>–</strong>Review</div>',
        '</div>',
        '<div class="anki-deck-actions">',
          '<button id="anki-browse" disabled>Browse</button>',
          '<button id="anki-study" class="anki-primary" disabled>Study now</button>',
          '<button id="anki-finish-sync" class="anki-primary" hidden>Sync now</button>',
        '</div>',
        '<button id="anki-resume" hidden></button>',
      '</div>',
    '</div>',
    '<div class="anki-offline stats-surface" hidden><h3>AnkiConnect</h3>',
      '<p class="anki-error" role="alert"></p><button id="anki-reconnect">Reconnect</button>',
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
  const decks = $('#anki-decks'), filter = $('#anki-filter'), queryField = $('#anki-query');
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
    decks.querySelector('[aria-selected=true]')?.setAttribute('aria-selected','false');
    for (const node of decks.querySelectorAll('[tabindex="0"]')) node.tabIndex = -1;
    selected = option?.title || '';
    if (option) {
      option.setAttribute('aria-selected','true');
      option.tabIndex = 0;
      if (notify && selected !== state.deck) act('select',{deck:selected});
    }
    $('.anki-no-decks').hidden = !!selected || state.busy;
    text($('.anki-selected'),selected);
    $('.anki-selection').hidden = !selected;
    for (const node of [$('#anki-browse'),$('#anki-study')]) node.disabled = state.busy || !selected;
    updateCounts();
  }
  function filterDecks() {
    const needle = filter.value.trim().toLowerCase();
    let first, current;
    for (const node of decks.children) {
      node.hidden = !node.title.toLowerCase().includes(needle);
      if (!node.hidden) {
        first ||= node;
        if (node.title === state.deck) current = node;
      }
    }
    choose(current || first, true);
  }
  function populate(names) {
    const fragment = document.createDocumentFragment();
    for (const name of names) {
      const option = document.createElement('div');
      option.className = 'anki-option';
      option.role = 'option';
      option.setAttribute('aria-selected','false');
      option.title = name;
      option.tabIndex = -1;
      option.innerHTML = ankiGlyph('deck')+'<span></span>';
      option.lastChild.textContent = name;
      fragment.append(option);
    }
    decks.replaceChildren(fragment);
    filter.value = '';
    filter.hidden = names.length <= 5;
    filterDecks();
    const option = decks.querySelector('[aria-selected=true]');
    if (option) decks.scrollTop = option.offsetTop - (decks.clientHeight - option.offsetHeight)/2;
  }
  function updateCounts() {
    $('.anki-counts').querySelectorAll('strong').forEach((node, i) => {
      text(node, String(selected && selected === state.deck ? state.counts?.[i] ?? '–' : '–'));
    });
  }
  filter.oninput = filterDecks;
  filter.onkeydown = event => {
    if (event.key === 'Enter' && !event.isComposing && selected) act('study',{deck:selected});
  };
  decks.onclick = event => {
    const node = event.target.closest('.anki-option');
    if (node && !state.busy) choose(node, true);
  };
  decks.ondblclick = event => {
    const node = event.target.closest('.anki-option');
    if (node) act('study',{deck:node.title});
  };
  decks.onkeydown = event => {
    if (state.busy || event.isComposing) return;
    if (event.key === 'Enter' && selected) act('study',{deck:selected});
    if (!['ArrowDown','ArrowUp','Home','End'].includes(event.key)) return;
    event.preventDefault();
    const items = [...decks.children].filter(node => !node.hidden);
    const index = items.findIndex(node => node.title === selected);
    const next = event.key==='Home' ? 0 : event.key==='End' ? items.length-1 :
      Math.min(items.length-1,Math.max(0,index + (event.key === 'ArrowDown' ? 1 : -1)));
    choose(items[next],true);
    items[next]?.focus();
  };
  $('#anki-study').onclick = () => act('study',{deck:selected});
  $('#anki-browse').onclick = () => act('browse',{deck:selected});
  $('#anki-refresh').onclick = $('#anki-reconnect').onclick = $('#anki-home').onclick = () => act('home');
  $('#anki-finish-sync').onclick = $('#anki-sync').onclick = () => act('sync');
  for (const name of ['resume','flip','next','previous','play','night']) {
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

  // The active card has its own restricted WebEngine profile. Position it in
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
    cancelAnimationFrame(pendingLayout);
    send('detach');
    highlight(false);
  };
  pane.attach = () => {
    pane.token = crypto.randomUUID();
    lastLayout = '';
    version = -1;
    highlight(true);
    send('attach');
  };
  pane.display = next => {
    const before = state.mode;
    state = next;
    const {mode,busy,ready,back,night} = state;
    const study = mode === 'study', browsing = mode === 'browse';
    const hasCard = study || browsing;
    const home = mode === 'home', offline = mode === 'offline';
    pane.dataset.mode = mode;
    pane.setAttribute('aria-busy',String(busy));
    $('.anki-home').hidden = !home;
    $('.anki-offline').hidden = !offline;
    $('.anki-session').hidden = home || offline;
    text($('.anki-account'),offline ? '' : [state.profile,state.scheduler].filter(Boolean).join('  ·  '));
    $('.anki-account').title = $('.anki-account').textContent;
    text($('.anki-status'),state.status);
    $('.anki-status').hidden = offline || !state.status || (home && state.finished && !busy);
    if (offline) text($('.anki-error'),state.status);
    $('#anki-home').hidden = home || offline;
    $('#anki-refresh').hidden = !home;
    $('#anki-sync').hidden = offline;
    $('#anki-sync').title = state.pendingSync ? 'Sync your latest reviews' : 'Sync with Anki';
    $('#anki-night').hidden = !hasCard;
    $('#anki-night').setAttribute('aria-pressed',String(night));
    for (const node of pane.querySelectorAll('input,button')) node.disabled = busy;
    if (home) {
      const anyDue = state.counts?.some(value => value>0);
      const result = $('.anki-result');
      result.hidden = !state.finished || busy;
      if (!result.hidden) {
        const summary = anyDue ? 'Session finished' : 'No cards due';
        text(result,[summary,state.status].filter(Boolean).join(' · '));
      }
      if (version !== state.deckVersion) {
        version = state.deckVersion;
        populate(state.decks);
      }
      $('#anki-resume').hidden = !state.resume;
      text($('#anki-resume'),'Resume · '+state.resume);
      $('#anki-resume').title = 'Continue in ' + state.resume;
      $('#anki-study').hidden = state.finished && state.pendingSync;
      $('#anki-finish-sync').hidden = !$('#anki-study').hidden;
      $('#anki-study').disabled = $('#anki-browse').disabled = busy || !selected;
      updateCounts();
    }
    $('.anki-search').hidden = study;
    if (before !== mode || !queryField.matches(':focus')) queryField.value = state.query;
    $('.anki-empty').hidden = mode !== 'empty';
    text($('.anki-deck'),state.cardDeck || state.deck);
    $('.anki-deck').title = $('.anki-deck').textContent;
    text($('.anki-position'),study ? state.reviewed+' reviewed' : mode === 'empty' ? '0 cards' :
      (state.index+1)+' / '+state.total+(state.more?'+':''));
    card.hidden = !hasCard;
    $('.anki-controls').hidden = !hasCard;
    $('#anki-previous').hidden = $('#anki-next').hidden = !browsing;
    $('#anki-previous').disabled = busy || !ready || state.index===0;
    $('#anki-next').disabled = busy || !ready || (!state.more && state.index+1>=state.total);
    $('#anki-play').hidden = !study;
    $('#anki-flip').hidden = study && back;
    text($('#anki-flip'),back?'Show question':'Show answer');
    for (const node of [$('#anki-night'),$('#anki-play'),$('#anki-flip')]) node.disabled = busy || !ready;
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
