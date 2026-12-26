const lookupArea=document.getElementById('lookup-area');
const secondaryQuery=document.getElementById('secondary-query');
const secondaryResults=document.getElementById('secondary-results');
const lookupCells=new Map();
let lookupPresets = null;

function updateLookupPresets(state) {
  lookupPresets = state;
  motion.lookup_pane_groups = state.groups;
  lookupArea.classList.toggle('no-dictionaries', state.empty);
  for (const cell of lookupCells.values()) syncLookupPreset(cell);
}

function dictionaryPresetLabel(name, state) {
  return name===state.selected && state.dirty ? name+' (unsaved changes)' : name;
}

function syncLookupPreset(cell) {
  if (!lookupPresets) return;
  const {names, selected, empty, emptyGroups} = lookupPresets;
  const preset = motion.lookup_split && motion.lookup_pane_groups?.[cell.id] || '';
  cell.root.classList.toggle('no-dictionaries', preset ? emptyGroups.includes(preset) : empty);
  const control = cell.preset;
  control.hidden = !motion.lookup_split || !names.length;
  if (control.hidden) return;
  const select = control.querySelector('select');
  const name = preset || selected;
  const label = dictionaryPresetLabel(name,lookupPresets);
  control.querySelector('span').textContent = label;
  control.title = 'Dictionary preset · ' + label;
  const signature = JSON.stringify([names,selected,lookupPresets.dirty]);
  if (control.optionsKey !== signature) {
    control.optionsKey = signature;
    select.replaceChildren(...names.map(value => new Option(dictionaryPresetLabel(value,lookupPresets),value)));
  }
  if (select.value !== name) select.value = name;
}

function createLookupPreset(cell) {
  const control = document.createElement('label');
  control.className = 'lookup-preset';
  control.hidden = true;
  control.innerHTML = '<span></span><svg width="11" height="11" viewBox="0 0 16 16" aria-hidden="true"><path d="m3 6 5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg><select aria-label="Dictionary preset for this pane"></select>';
  const select = control.querySelector('select');
  select.onchange = () => {
    motion.lookup_pane_groups[cell.id] = select.value;
    syncLookupPreset(cell);
    app.preference('lookup_pane_groups', JSON.stringify(motion.lookup_pane_groups));
    cell.input.focus({preventScroll:true});
  };
  cell.preset = control;
  syncLookupPreset(cell);
}
const initialLookupViews=new Map();
const lookupViewChoices = new Map([
  ['dictionary', {label:'Dictionary'}],
  ['stats', {label:'Profile', icon:'reading-stats-button', render:'showReadingStats'}],
  ['translation', {label:'Translation', icon:'translation-button', render:'openTranslation'}],
  ['capture', {label:'Screen OCR', icon:'screen-ocr-button', render:'openScreenOcr'}],
  ['anki', {label:'UkiAnki', icon:'anki-button', render:'showAnkiPane'}],
  ['dictionaries', {label:'Dictionary settings', icon:'dictionaries', render:'showDictionarySettings'}],
  ['settings', {label:'Settings', icon:'settings', render:'showSettings'}],
]);
const lookupViewRenderers = new Map([
  ...[...lookupViewChoices].map(([view, choice]) => [view, choice.render]),
  ['popup', 'showPopupSettings'], ['collapse-defaults', 'showCollapseSettings'],
]);
let lookupViewDocument;
let activeLookup=0,lookupGridSignature='';
let divider=document.getElementById('lookup-divider');
let lookupDetailToken=0;
function openLookupDetail(id,kind,data){
  const cell=lookupCells.get(id);if(!cell||!app)return;
  if(!cell.detail){
    const saved=document.createDocumentFragment(),scroll=cell.output.scrollTop;
    while(cell.output.firstChild)saved.append(cell.output.firstChild);
    cell.detail={saved,scroll};
  }
  const token=++lookupDetailToken;cell.detail.token=token;
  const view=document.createElement('div');view.className='lookup-detail';
  const back=document.createElement('button');back.type='button';back.className='lookup-detail-back';back.textContent='←';back.title='Back to search results';back.setAttribute('aria-label',back.title);back.onclick=()=>closeLookupDetail(id);
  const body=document.createElement('div');body.className='lookup-detail-body';body.textContent='Loading…';
  view.append(back,body);cell.output.replaceChildren(view);cell.output.scrollTop=0;showPanel();
  animatePaneContent(view);
  app.lookup_detail(kind,JSON.stringify(data),id,token);
}
function closeLookupDetail(id){
  const cell=lookupCells.get(id);if(!cell?.detail)return;
  const {saved,scroll}=cell.detail;cell.detail=null;cell.output.replaceChildren(saved);cell.output.scrollTop=scroll;
  animatePaneContent(cell.output);
  if(id===0)updateBackToTop();
}
function renderLookupDetail(id,token,markup){
  const cell=lookupCells.get(id);if(!cell?.detail||cell.detail.token!==token)return;
  cell.output.querySelector('.lookup-detail-body').innerHTML=markup||'<p class="empty">No additional information in this dictionary.</p>';
}

function activeLookupQuery(){return lookupCells.get(activeLookup)?.input||query;}
function openToolbarPane(action) {
  dismissNavbarTools();
  app?.[action]();
}

function lookupPanePreferences() { return structuredClone(motion); }
const lookupViewRequestKey = crypto.randomUUID() + '-';

function returnToLookup() {
  if (document.getElementById('inline-settings')) closeSettings();
  let cell = lookupCells.get(activeLookup);
  if (!motion.lookup_split && cell?.frame) setLookupPaneView(activeLookup, 'dictionary');
  if (cell?.frame) {
    cell = [...lookupCells.values()].find(pane => !pane.root.hidden && !pane.frame) || cell;
  }
  (cell?.frame || cell?.input || query).focus({preventScroll:true});
}

function lookupPaneBridge(frame) {
  const id = Number(frame.dataset.lookupId);
  const show = view => frame.contentWindow.loadLookupView(view);
  const overrides = {
    reading_stats: () => show('stats'),
    dictionaries: () => show('dictionaries'),
    popup_settings: () => show('popup'),
    collapse_settings: () => show('collapse-defaults'),
    capture_game_history: identifier => frame.contentWindow.loadLookupView('capture-history', identifier),
    panel_visible: visible => {
      if (visible && !panelHiddenByAvatar && panel.classList.contains('faded')) showPanel();
    },
    translation_cancel: () => app.translation_cancel_pane(String(id)),
    search: text => {
      const cell = lookupCells.get(id);
      if (!cell) return;
      setLookupPaneView(id, 'dictionary');
      cell.input.value = text;
      cell.clear.hidden = !text;
      submitLookup(id);
      cell.input.focus({preventScroll:true});
    },
  };
  return new Proxy(app, {get: (bridge, key) => overrides[key] ?? bridge[key]});
}

if (lookupPaneFrame) {
  document.querySelector('[autofocus]')?.removeAttribute('autofocus');
  const activate = () => parent.activateLookupCell(Number(lookupPaneFrame.dataset.lookupId));
  document.addEventListener('focusin', activate);
  document.addEventListener('pointerdown', activate, true);
}

function activateLookupCell(id) {
  const cell = lookupCells.get(id);
  if (!cell || cell.root.hidden) return;
  lookupCells.get(activeLookup)?.root.classList.remove('lookup-active-pane');
  activeLookup = id;
  cell.root.classList.add('lookup-active-pane');
}

function lookupMenuAt(x, y) {
  const pane = document.elementFromPoint(x,y)?.closest('.lookup-pane');
  if (!pane || !lookupArea.contains(pane) || pane.classList.contains('lookup-has-view')) return '';
  activateLookupCell(Number(pane.dataset.lookupId));
  return motion.lookup_split ? 'split' : 'single';
}

function loadLookupView(view, identifier = '', initial = null) {
  if (!lookupPaneFrame || !app) return;
  const revision = (lookupPaneFrame.viewRevision || 0) + 1;
  lookupPaneFrame.viewRevision = revision;
  app.lookup_view(view, identifier, response => {
    if (!lookupPaneFrame.isConnected || revision !== lookupPaneFrame.viewRevision) return;
    const {args, error} = JSON.parse(response);
    closeSettings();
    if (error) {
      createAppPage('Pane', 'error').textContent = error;
    } else if (view === 'capture-history') {
      showReadingStats(args[0]);
      openReadingHistory(args[1], () => loadLookupView('capture'));
    } else if (view === 'capture' && initial) {
      openScreenOcr(...args, initial);
    } else if (view === 'translation' && initial?.translation) {
      openTranslation(...args, initial.translation);
    } else {
      window[lookupViewRenderers.get(view)](...args);
      if (view === 'settings') syncNavbarEditor();
    }
  });
}

function hasStatsPane() {
  return !!document.getElementById('reading-stats') || [...lookupCells.values()].some(cell =>
    cell.frame?.contentDocument?.getElementById('reading-stats'));
}

function updateLookupViews(method, ...args) {
  window[method]?.(...args);
  for (const cell of lookupCells.values()) cell.frame?.contentWindow?.[method]?.(...args);
}

function showLookupOcrPreview(image) {
  if (document.getElementById('capture-preview-host')) return showScreenOcrPreview(image);
  const views = [lookupCells.get(activeLookup), ...lookupCells.values()];
  const capture = views.find(cell => cell?.frame?.contentDocument?.getElementById('capture-preview-host'));
  (capture?.frame.contentWindow || window).showScreenOcrPreview(image);
}

function updatePanePreferences(values) {
  if (!lookupPaneFrame) return;
  const {navbar_auto_hide,auto_fade,...settings}=values;
  applyPreferences(settings);
}

function lookupPaneView(cell) {
  const saved = motion.lookup_pane_views?.[cell.id];
  return lookupViewChoices.has(saved) ? saved : 'dictionary';
}

function updateLookupViewLabel(cell) {
  const label = lookupViewChoices.get(lookupPaneView(cell)).label;
  cell.pick.title = `Change pane view · ${label}`;
  cell.pick.setAttribute('aria-label', `Change pane view. Current view: ${label}`);
  cell.root.setAttribute('aria-label', label);
  cell.input.setAttribute('aria-label', 'Dictionary search');
}

function syncLookupPaneView(cell) {
  const view = lookupPaneView(cell);
  updateLookupViewLabel(cell);
  cell.root.classList.toggle('lookup-has-view', view !== 'dictionary');
  cell.search.hidden = cell.content.hidden = view !== 'dictionary';
  if (view === 'dictionary') {
    if (cell.frame) {
      cell.frame.contentWindow?.closeSettings?.();
      cell.frame.remove();
      cell.frame = null;
      if(!cell.root.hidden)queueMicrotask(()=>{
        if(!cell.root.hidden&&lookupCells.get(cell.id)===cell)restoreLookupQuery(cell);
      });
    }
    return;
  }
  if (lookupPaneFrame || !app || document.readyState === 'loading') return;
  cell.detail = null;
  cell.output.replaceChildren();
  const title = lookupViewChoices.get(view).label;
  const loadView = () => {
    const initial = initialLookupViews.get(cell.id);
    initialLookupViews.delete(cell.id);
    cell.frame.contentWindow.loadLookupView?.(initial?.route || lookupPaneView(cell), '', initial);
  };
  if (!cell.frame) {
    if (!lookupViewDocument) {
      const scripts = [...document.querySelectorAll('body > script')].map(script => script.outerHTML).join('');
      const head = document.head.cloneNode(true);
      // Custom CSS is only assigned as text. Never serialize it as iframe HTML.
      head.querySelectorAll('[data-ukijiten-style], #app-highlight-style').forEach(node => node.remove());
      lookupViewDocument = `<!doctype html><html lang="en">${head.outerHTML}<body>${lookupPaneShell}${scripts}</html>`;
    }
    const frame = document.createElement('iframe');
    frame.className = 'lookup-view-frame';
    frame.dataset.lookupId = cell.id;
    frame.addEventListener('load', () => {
      if (frame !== cell.frame) return;
      frame.contentWindow.applyThemeStyles?.(currentThemeStyles);
      loadView();
    });
    frame.srcdoc = lookupViewDocument;
    cell.frame = frame;
    cell.root.append(frame);
  } else if (cell.frame.contentWindow.loadLookupView &&
             (cell.frame.dataset.view !== view || initialLookupViews.has(cell.id))) {
    loadView();
  }
  cell.frame.dataset.view = view;
  cell.frame.title = title;
}

function syncSavedLookupViews() {
  if (lookupPaneFrame) return;
  for (const cell of lookupCells.values()) if (!cell.root.hidden && cell.position) syncLookupPaneView(cell);
}

function setLookupPaneView(id, view) {
  const cell = lookupCells.get(id);
  if (!cell || cell.root.hidden || !lookupViewChoices.has(view)) return;
  activateLookupCell(id);
  closeSettings();
  motion.lookup_pane_views ||= {};
  if (view === 'dictionary') delete motion.lookup_pane_views[id];
  else motion.lookup_pane_views[id] = view;
  deduplicateLookupViews(motion.lookup_grid);
  rememberLookupSlot(cell);
  saveLookupSlots();
  syncSavedLookupViews();
  app?.preference('lookup_pane_views', JSON.stringify(motion.lookup_pane_views));
}

function createLookupViewPicker(cell) {
  const pick = document.createElement('button');
  pick.type = 'button';
  pick.className = 'lookup-view-picker';
  pick.innerHTML = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 10l4 4 4-4"/><rect x="3" y="4" width="18" height="16" rx="3"/></svg>';
  pick.setAttribute('aria-haspopup', 'dialog');
  pick.setAttribute('aria-expanded', 'false');
  const options = document.createElement('div');
  options.className = 'lookup-view-options';
  options.setAttribute('popover', 'auto');
  options.setAttribute('role', 'dialog');
  options.setAttribute('aria-label', 'Pane view');
  for (const [view, {label,icon}] of lookupViewChoices) {
    const item = document.createElement('button');
    item.type = 'button';
    item.dataset.view = view;
    item.title = label;
    item.setAttribute('aria-label', label);
    const toolbarIcon = icon && document.getElementById(icon);
    item.innerHTML = toolbarIcon ? toolbarIcon.innerHTML : '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="10" cy="10" r="5"/><path d="m14 14 5 5"/></svg>';
    item.onclick = () => { options.hidePopover(); setLookupPaneView(cell.id, view); pick.focus(); };
    options.append(item);
  }
  options.addEventListener('toggle', () => pick.setAttribute('aria-expanded', String(options.matches(':popover-open'))));
  pick.onclick = () => {
    if (options.matches(':popover-open')) { options.hidePopover(); return; }
    options.querySelectorAll('button').forEach(item => item.setAttribute('aria-pressed', String(item.dataset.view === lookupPaneView(cell))));
    options.showPopover();
    const bounds = pick.getBoundingClientRect();
    options.style.left = `${Math.max(5, Math.min(bounds.right - options.offsetWidth, innerWidth - options.offsetWidth - 5))}px`;
    options.style.top = `${Math.max(5, bounds.bottom + options.offsetHeight + 4 < innerHeight ? bounds.bottom + 4 : bounds.top - options.offsetHeight - 4)}px`;
  };
  cell.pick = pick;
  cell.viewOptions = options;
  return [pick, options];
}

function dismissLookupViewMenus() {
  for (const cell of lookupCells.values()) if (cell.viewOptions.matches(':popover-open')) cell.viewOptions.hidePopover();
}
window.addEventListener('blur',dismissLookupViewMenus);
window.addEventListener('ukijiten-dismiss-menus',dismissLookupViewMenus);

function followEntryLink(word, id=activeLookup) {
  const cell=lookupCells.get(id);
  if (!cell || cell.root.hidden || lookupPaneView(cell)!=='dictionary') {
    setQuery(word);
    if (!lookupCells.get(0).root.hidden) submitLookup(0);
    return;
  }
  cell.input.value=word;
  cell.clear.hidden=false;
  submitLookup(cell.id);
}

function submitLookup(id){
  const cell=lookupCells.get(id);if(!cell||!app)return;
  rememberLookupQuery(cell);
  closeLookupDetail(id);
  if(id===0)clearTimeout(timer);
  clearTimeout(cell.timer);
  if(id===0)app.search(cell.input.value);
  else if(id===1)app.search_secondary(cell.input.value);
  else app.search_pane(id,cell.input.value);
}

function imageSearchPane(origin) {
  // OCR finishes asynchronously. Use the pane selected at paste time if it
  // still exists, but check for empty search fields only when we have text.
  activateLookupCell(origin);
  const selected = lookupCells.get(activeLookup);
  if (!document.getElementById('inline-settings')) {
    const dictionaries = [...lookupGridSlots(motion.lookup_grid)]
      .map(({id}) => lookupCells.get(id))
      .filter(cell => cell && !cell.root.hidden && lookupPaneView(cell) === 'dictionary');
    const empty = cell => !cell.input.value.trim();
    if (dictionaries.includes(selected) && empty(selected)) return selected;
    const vacant = dictionaries.find(empty);
    if (vacant) return vacant;
    if (dictionaries.includes(selected)) return selected;
  }
  return addLookupDimension('column', {forSearch:true});
}

function lookupScannedTextInSplit(text) {
  const grid = motion.lookup_grid.map(row => [...row]);
  const vacancies = [...lookupGridSlots(grid)].filter(({id}) => {
    const cell = lookupCells.get(id);
    return cell && !cell.root.hidden && lookupPaneView(cell) === 'dictionary' &&
      !cell.input.value.trim() && !cell.output.childElementCount;
  }).map(slot => slot.id);
  let next = Math.max(...grid.flat().map(id => id ?? -1)) + 1;
  const appendRight = () => {
    const width = grid[0].length;
    motion.lookup_column_weights = motion.lookup_column_weights.map(weight => weight * width / (width + 1));
    motion.lookup_column_weights.push(1 / (width + 1));
    for (const row of grid) row.push(next);
    return next++;
  };
  const fullCapture = document.getElementById('inline-settings')?.dataset.page === 'screen-ocr';
  let destination;
  if (fullCapture) {
    const existing = [...lookupGridSlots(grid)].map(({id}) => lookupCells.get(id))
      .find(cell => cell && lookupPaneView(cell) === 'capture');
    if (motion.lookup_split) destination = vacancies.shift();
    const capture = existing?.id ?? vacancies.shift() ?? appendRight();
    const initial = {tab: 'ocr', section: 'scanned'};
    closeSettings({preserveCapture:true});
    motion.lookup_pane_views[capture] = 'capture';
    if (existing?.frame?.contentWindow?.loadLookupView) {
      existing.frame.contentWindow.loadLookupView('capture', '', initial);
    } else initialLookupViews.set(capture, initial);
  }
  destination ??= vacancies.shift() ?? appendRight();
  if (fullCapture || grid[0].length !== motion.lookup_grid[0].length) saveLookupGrid(grid);
  const cell = lookupCells.get(destination);
  cell.input.value = text;
  cell.clear.hidden = false;
  submitLookup(destination);
  showPanel();
}

function rememberLookupQuery(cell, persist=true){
  if(!cell?.position||cell.root.hidden||lookupPaneView(cell)!=='dictionary')return;
  const {position}=cell;
  const value=cell.input.value;
  if((motion.lookup_slot_queries[position]||'')===value)return;
  if(value.trim())motion.lookup_slot_queries[position]=value;
  else delete motion.lookup_slot_queries[position];
  if(persist)saveLookupSlots();
}

function restoreLookupQuery(cell){
  if(lookupPaneView(cell)!=='dictionary')return;
  cell.input.value ||= motion.lookup_slot_queries[cell.position]||'';
  cell.clear.hidden=!cell.input.value;
  if(cell.input.value)submitLookup(cell.id);
}

function saveLookupGrid(grid, {moveSearches=false,restoreMovedSearches=false}={}) {
  const movedSearches=[];
  if(moveSearches){
    for(const {id,row,column} of lookupGridSlots(grid)){
      const cell=lookupCells.get(id);
      if(!cell||cell.root.hidden||lookupPaneView(cell)!=='dictionary'||cell.position===`${row+1}x${column+1}`)continue;
      movedSearches.push(cell);
      if(cell.input.value.trim()&&motion.lookup_slot_queries[cell.position]===cell.input.value){
        delete motion.lookup_slot_queries[cell.position];
      }
    }
  }
  if(deduplicateLookupViews(grid))saveLookupSlots();
  motion.lookup_grid = grid;
  const activeIds = new Set(grid.flat());
  if (grid.length===1 && grid[0].length===1) activeIds.clear();
  for (const id of Object.keys(motion.lookup_pane_groups || {})) {
    if (!activeIds.has(Number(id))) delete motion.lookup_pane_groups[id];
  }
  applyLookupGrid();
  const occupiedSearches=movedSearches.filter(cell=>cell.input.value.trim());
  for(const cell of occupiedSearches)rememberLookupQuery(cell,false);
  if(occupiedSearches.length)saveLookupSlots();
  if(restoreMovedSearches){
    for(const cell of movedSearches)if(!cell.input.value.trim())restoreLookupQuery(cell);
  }
  app?.preference('lookup_grid', JSON.stringify({grid, views:motion.lookup_pane_views,groups:motion.lookup_pane_groups,
    columns:motion.lookup_column_weights, rows:motion.lookup_row_weights}));
}

function forgetLookupSlot(position){
  const remembered=Object.hasOwn(motion.lookup_slot_views,position)||Object.hasOwn(motion.lookup_slot_sizes,position);
  delete motion.lookup_slot_views[position];
  delete motion.lookup_slot_sizes[position];
  return remembered;
}

function deduplicateLookupViews(grid){
  const slots=[...lookupGridSlots(grid)].sort((a,b)=>(a.row+a.column)-(b.row+b.column)||a.column-b.column);
  const seen=new Set();
  let memoryChanged=false;
  for(const {id,row,column} of slots){
    const view=motion.lookup_pane_views[id];
    if(!lookupViewChoices.has(view)||view==='dictionary')continue;
    const position=`${row+1}x${column+1}`;
    if(seen.has(view)){
      delete motion.lookup_pane_views[id];
      initialLookupViews.delete(id);
      memoryChanged=forgetLookupSlot(position)||memoryChanged;
    }else{
      seen.add(view);
      for(const slot of Object.keys(motion.lookup_slot_views)){
        if(slot!==position&&motion.lookup_slot_views[slot]===view)memoryChanged=forgetLookupSlot(slot)||memoryChanged;
      }
    }
  }
  return memoryChanged;
}

function rememberLookupSlot(cell) {
  const {position} = cell;
  const view = lookupPaneView(cell);
  if (view === 'dictionary') {
    rememberLookupQuery(cell,false);
    forgetLookupSlot(position);
  } else {
    motion.lookup_slot_views[position] = view;
    const {lookupRow,lookupRowEnd,lookupColumn,lookupColumnEnd}=cell.root.dataset;
    motion.lookup_slot_sizes[position]={
      column:motion.lookup_column_weights.slice(Number(lookupColumn),Number(lookupColumnEnd)).reduce((a,b)=>a+b,0),
      row:motion.lookup_row_weights.slice(Number(lookupRow),Number(lookupRowEnd)).reduce((a,b)=>a+b,0),
    };
  }
}

function saveLookupSlots(){
  app?.preference('lookup_slot_views',JSON.stringify({views:motion.lookup_slot_views,sizes:motion.lookup_slot_sizes,queries:motion.lookup_slot_queries}));
}

function nextLookupEmptySlot(grid) {
  return grid.flat().reduce((lowest, id) => Math.min(lowest, id ?? 0), 0) - 1;
}

function swapLookupPanes(cell, row, column) {
  const before = motion.lookup_grid;
  const target = before[row]?.[column];
  if (target === undefined || target === cell.id) return;
  const sourceIsSpanning = before.flat().filter(id => id === cell.id).length > 1;
  const vacant = target === null && sourceIsSpanning ? nextLookupEmptySlot(before) : target;
  const grid = before.map((cells, r) => cells.map((id, c) => {
    if (id === cell.id) return vacant;
    if (target === null ? r === row && c === column : id === target) return cell.id;
    return id;
  }));
  activateLookupCell(cell.id);
  saveLookupGrid(grid,{moveSearches:true});
}

function closeLookupPane(cell) {
  if (!motion.lookup_split) return;
  const grid = motion.lookup_grid.map(row => row.map(id => id === cell.id ? null : id));
  rememberLookupSlot(cell);
  saveLookupSlots();
  cell.input.value = '';
  cell.clear.hidden = true;
  cell.detail = null;
  cell.output.replaceChildren();
  compactLookupGrid(grid);
  if (cell.id === 0) app?.search('');
  else if (cell.id === 1) app?.search_secondary('');
}

function compactLookupGrid(grid) {
  const occupied = id => id !== null && id >= 0;
  if (grid.flat().every(occupied)) {
    saveLookupGrid(grid,{moveSearches:true});
    return;
  }
  const rows = grid.length, columns = grid[0].length;
  while (grid.some(row => row.some(id => !occupied(id)))) {
    let best = [];
    const panes = [...lookupGridSlots(grid)].filter(slot => occupied(slot.id));
    for (const {id, row, rowEnd, column, columnEnd} of panes) {
      for (const [dr, dc] of [[0, 1], [1, 0], [0, -1], [-1, 0]]) {
        const cells = [];
        const edge = dc ? (dc > 0 ? columnEnd : column - 1) : (dr > 0 ? rowEnd : row - 1);
        for (let track = edge; track >= 0 && track < (dc ? columns : rows); track += dc || dr) {
          const strip = [];
          for (let cross = dc ? row : column; cross < (dc ? rowEnd : columnEnd); cross++) {
            strip.push(dc ? [cross, track, id] : [track, cross, id]);
          }
          if (strip.some(([r, c]) => occupied(grid[r][c]))) break;
          cells.push(...strip);
        }
        if (cells.length > best.length) best = cells;
      }
    }
    if (!best.length) {
      // If no pane can grow while staying rectangular, keep the panes in reading order.
      grid = [panes.map(pane => pane.id)];
      motion.lookup_row_weights = [1];
      motion.lookup_column_weights = normalizedLookupWeights([], grid[0].length);
      break;
    }
    for (const [r, c, id] of best) grid[r][c] = id;
  }
  if (!grid[0].length) {
    resetLookupGrid();
    return;
  }
  const rowWeights = [...motion.lookup_row_weights];
  const columnWeights = [...motion.lookup_column_weights];
  for (let r = grid.length - 1; r > 0; r--) {
    if (grid[r].every((id, c) => id === grid[r - 1][c])) {
      grid.splice(r, 1);
      rowWeights[r - 1] += rowWeights.splice(r, 1)[0];
    }
  }
  for (let c = grid[0].length - 1; c > 0; c--) {
    if (grid.every(row => row[c] === row[c - 1])) {
      for (const row of grid) row.splice(c, 1);
      columnWeights[c - 1] += columnWeights.splice(c, 1)[0];
    }
  }
  motion.lookup_row_weights = rowWeights;
  motion.lookup_column_weights = columnWeights;
  saveLookupGrid(grid,{moveSearches:true});
}

function createLookupPaneHandle(cell) {
  const handle = document.createElement('button');
  handle.type = 'button';
  handle.className = 'lookup-pane-handle';
  handle.title = 'Drag to swap panes';
  handle.setAttribute('aria-label', 'Swap panes with a drag or the arrow keys');
  handle.innerHTML = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v18M3 12h18M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3m12-6 3 3-3 3"/></svg>';
  let drag = null, target = null;

  function paneAt(event) {
    for (const node of document.elementsFromPoint(event.clientX, event.clientY)) {
      const root = node.closest('[data-lookup-row]');
      if (root?.parentElement === lookupArea && root !== cell.root) return root;
      if (node === lookupArea) break;
    }
    return null;
  }

  function clearDrag(event) {
    if (event.pointerId !== drag?.pointerId) return;
    drag = null;
    target?.classList.remove('lookup-swap-target');
    target = null;
    cell.root.style.removeProperty('translate');
    cell.root.classList.remove('lookup-pane-dragging');
    lookupArea.classList.remove('lookup-drag-active');
    lookupArea.style.removeProperty('--drag-scrollbar-width');
    lookupArea.style.removeProperty('--drag-scrollbar-height');
  }

  handle.onpointerdown = event => {
    if (!event.isPrimary || event.button !== 0 || drag) return;
    handle.setPointerCapture(event.pointerId);
    drag = {pointerId:event.pointerId, x:event.clientX, y:event.clientY, moving:false};
  };
  handle.onpointermove = event => {
    if (event.pointerId !== drag?.pointerId) return;
    const x = event.clientX - drag.x, y = event.clientY - drag.y;
    if (!drag.moving) {
      if (Math.hypot(x, y) < 4) return;
      drag.moving = true;
      // Keep the pane sizes fixed when hiding scrollbars during the drag.
      lookupArea.style.setProperty('--drag-scrollbar-width', `${lookupArea.offsetWidth - lookupArea.clientWidth}px`);
      lookupArea.style.setProperty('--drag-scrollbar-height', `${lookupArea.offsetHeight - lookupArea.clientHeight}px`);
      lookupArea.classList.add('lookup-drag-active');
      cell.root.classList.add('lookup-pane-dragging');
    }
    cell.root.style.translate = `${x}px ${y}px`;
    const next = paneAt(event);
    if (next === target) return;
    target?.classList.remove('lookup-swap-target');
    target = next;
    target?.classList.add('lookup-swap-target');
  };
  handle.onpointerup = event => {
    if (event.pointerId !== drag?.pointerId) return;
    const destination = drag.moving ? paneAt(event) : null;
    clearDrag(event);
    if (destination) swapLookupPanes(cell, Number(destination.dataset.lookupRow), Number(destination.dataset.lookupColumn));
  };
  handle.onpointercancel = handle.onlostpointercapture = clearDrag;
  handle.onkeydown = event => {
    const direction = {ArrowLeft:[0,-1], ArrowRight:[0,1], ArrowUp:[-1,0], ArrowDown:[1,0]}[event.key];
    if (!direction || event.repeat) return;
    event.preventDefault();
    const {lookupRow, lookupColumn, lookupRowEnd, lookupColumnEnd} = cell.root.dataset;
    const row = direction[0] > 0 ? Number(lookupRowEnd) : Number(lookupRow) + direction[0];
    const column = direction[1] > 0 ? Number(lookupColumnEnd) : Number(lookupColumn) + direction[1];
    swapLookupPanes(cell, row, column);
  };
  return handle;
}

function dismissDefinitionHint(){
  motion.definition_search_used=true;
  for(const {input} of lookupCells.values()) input.placeholder='';
}
function registerLookupCell(id,root){
  const input=root.querySelector('input'),output=root.querySelector('.results'),clear=root.querySelector('.search-clear');
  if(!motion.definition_search_used) input.placeholder='/word for definition search';
  root.dataset.lookupId=id;
  new ResizeObserver(()=>{if(document.documentElement.classList.contains('vertical-entries'))scheduleVerticalFit();}).observe(root);
  const cell={id,root,input,output,clear,search:input.closest('.searchbar'),timer:null,composing:false};lookupCells.set(id,cell);
  createLookupPreset(cell);
  const setup=document.createElement('div');
  setup.className='dictionary-setup';
  setup.innerHTML='<strong>0 dictionaries enabled</strong><span>Open Dictionaries to enable a word dictionary or drop a Yomitan ZIP here.</span>';
  const manage=document.createElement('button');
  manage.type='button';
  manage.innerHTML=navbarActionSymbol('dictionaries');
  manage.append('Dictionaries');
  manage.onclick=()=>openToolbarPane('dictionaries');
  setup.append(manage);
  cell.search.after(setup);
  const content=document.createElement('div');content.className='lookup-content';
  output.before(content);content.append(output);cell.content=content;
  const actions=document.createElement('div');actions.className='lookup-pane-actions';
  cell.handle = createLookupPaneHandle(cell);
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'lookup-pane-close';
  close.title = 'Close pane';
  close.setAttribute('aria-label', close.title);
  close.innerHTML = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m9 9 6 6m0-6-6 6"/></svg>';
  close.onclick = () => closeLookupPane(cell);
  actions.append(cell.preset,...createLookupViewPicker(cell),cell.handle,close);root.append(actions);
  const top=id===0?document.getElementById('back-to-top'):document.createElement('button');
  top.removeAttribute('style');top.type='button';top.className='lookup-back-to-top';top.title='Back to top';top.setAttribute('aria-label','Back to top');top.textContent='↑';top.hidden=true;root.append(top);cell.top=top;
  if(id!==0){
    const refreshTop=()=>{if(output.scrollTop<=180)top._dismissed=false;setBackToTopVisible(top,output.scrollTop>180&&!top._dismissed);};
    output.addEventListener('scroll',refreshTop);
    top.onclick=()=>{top._dismissed=true;setBackToTopVisible(top,false);output.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});};
  }
  const history=root.querySelector('.search-icon');
  if(history){history.innerHTML=searchHistoryIcon;history.onclick=()=>openSearchHistory(id,history);}
  input.addEventListener('focus',()=>activateLookupCell(id));
  input.addEventListener('input',()=>rememberLookupQuery(cell));
  if(id===0)return cell;
  input.setAttribute('aria-label','Lookup '+(id+1));
  clear.hidden=!input.value;
  const changed=event=>{
    clear.hidden=!input.value;clearTimeout(cell.timer);showPanel();
    if(cell.composing||event?.isComposing)return;
    for(let i=0;i<input.value.length;i++){
      if(input.value[i]==='\\'){i++;continue;}
      if('*?'.includes(input.value[i]))return;
    }
    cell.timer=setTimeout(()=>submitLookup(id),180);
  };
  input.addEventListener('input',changed);
  input.addEventListener('compositionstart',()=>{cell.composing=true;clearTimeout(cell.timer);});
  input.addEventListener('compositionend',()=>{cell.composing=false;changed();});
  input.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.isComposing&&!cell.composing&&event.keyCode!==229)submitLookup(id);});
  clear.onclick=()=>{input.value='';clear.hidden=true;submitLookup(id);input.focus();};

  output.addEventListener('mouseup',event=>{if(!event.target.closest('summary,.dictionary-collapse-defaults')&&!window.getSelection().toString())input.focus({preventScroll:true});});
  return cell;
}
registerLookupCell(0,document.getElementById('primary-lookup'));
registerLookupCell(1,document.getElementById('secondary-lookup'));
lookupArea.addEventListener('pointerdown',event=>{const pane=event.target.closest('[data-lookup-id]');if(pane)activateLookupCell(Number(pane.dataset.lookupId));});
function createLookupCell(id){
  if(lookupCells.has(id))return lookupCells.get(id);
  const root=document.createElement('section');root.className='lookup-pane';root.id='lookup-pane-'+id;
  root.innerHTML='<div class="searchbar"><button class="search-icon" type="button" title="Search history" aria-label="Search history" aria-haspopup="dialog" aria-expanded="false">⌕</button><input type="text" autocomplete="off"><button class="search-clear" type="button" title="Clear search" aria-label="Clear search" hidden>×</button></div><div class="results"></div>';
  return registerLookupCell(id,root);
}
function normalizedLookupWeights(values,count){
  if(!Array.isArray(values)||values.length!==count||values.some(value=>!Number.isFinite(value)||value<=0))return Array(count).fill(1/count);
  const sum=values.reduce((a,b)=>a+b,0);return values.map(value=>value/sum);
}

function lookupGridSlots(grid) {
  const slots = new Map();
  grid.forEach((cells, row) => cells.forEach((id, column) => {
    const key = id ?? Symbol();
    const slot = slots.get(key);
    if (slot) {
      slot.rowEnd = row + 1;
      slot.columnEnd = Math.max(slot.columnEnd, column + 1);
    } else slots.set(key, {id, row, column, rowEnd:row+1, columnEnd:column+1});
  }));
  return slots.values();
}

function applyLookupGrid(){
  const grid=motion.lookup_grid||[[0]];
  const rows=grid.length,columns=grid[0].length;
  motion.lookup_split=rows*columns>1;
  syncNavbarEditor();
  document.getElementById('lookup-close-extras').hidden=!motion.lookup_split;
  motion.lookup_column_weights=normalizedLookupWeights(motion.lookup_column_weights,columns);
  motion.lookup_row_weights=normalizedLookupWeights(motion.lookup_row_weights,rows);
  panel.classList.toggle('lookup-split',motion.lookup_split);
  const slots=[...lookupGridSlots(grid)];
  const template=(weights,minimum,start,end)=>{
    // A fractional track below 1fr can leave space unused when another track hits its minimum.
    const smallest=Math.max(1e-12,Math.min(...weights));
    return weights.map((value,index)=>{
      const min=slots.some(slot=>slot[start]===index&&slot[end]===index+1)?minimum:0;
      return `minmax(${min}px,${Math.max(1,value/smallest)}fr)`;
    }).join(' 8px ');
  };
  lookupArea.style.gridTemplateColumns=template(motion.lookup_column_weights,140,'column','columnEnd');
  lookupArea.style.gridTemplateRows=template(motion.lookup_row_weights,110,'row','rowEnd');
  const signature=JSON.stringify(grid);
  if(signature===lookupGridSignature){syncSavedLookupViews();return;}
  lookupGridSignature=signature;
  const visible=new Set(grid.flat().filter(id=>id!==null&&id>=0));
  lookupArea.querySelectorAll(':scope > .lookup-grid-divider, :scope > #lookup-divider, :scope > .lookup-empty-slot').forEach(node=>node.remove());
  for(const {id,row,column,rowEnd,columnEnd} of slots){
    const cell=visible.has(id)?createLookupCell(id):null;
    const root=cell?.root||document.createElement('div');
    if(cell){
      cell.position=`${row+1}x${column+1}`;
      root.dataset.position=cell.position;
      syncLookupPreset(cell);
      root.hidden=false;
      root.style.flex='';
    } else root.className='lookup-empty-slot';
    Object.assign(root.dataset,{lookupRow:row,lookupColumn:column,lookupRowEnd:rowEnd,lookupColumnEnd:columnEnd});
    root.style.gridRow=`${row*2+1} / ${rowEnd*2}`;
    root.style.gridColumn=`${column*2+1} / ${columnEnd*2}`;
    if(!root.isConnected)lookupArea.append(root);
    else lookupArea.moveBefore?.(root,null);
    if(cell)syncLookupPaneView(cell);
  }
  addLookupDividers('column',columns,rows,(row,column)=>grid[row][column]);
  addLookupDividers('row',rows,columns,(column,row)=>grid[row][column]);
  for(const [id,cell] of lookupCells)if(!visible.has(id)){
    cell.root.hidden=true;
    clearTimeout(cell.timer);
    cell.detail=null;
    cell.output.replaceChildren();
    forgetLookupView(cell);
    if(id===0||id===1)lookupArea.append(cell.root);
    else {cell.root.remove();lookupCells.delete(id);}
  }
  if(!document.getElementById('lookup-divider')){const hidden=document.createElement('div');hidden.id='lookup-divider';hidden.hidden=true;lookupArea.append(hidden);}
  divider=document.getElementById('lookup-divider');
  activateLookupCell(visible.has(activeLookup)?activeLookup:visible.values().next().value??0);
}
function balanceLookupSplit(tracks,weights,id,axis,position,rememberedView){
  // Work in the split direction. The other dimension describes the lane occupied by the new pane.
  const slots=[...lookupGridSlots(tracks)];
  const added=slots.find(slot=>slot.id===id);
  const lane=slots.filter(slot=>slot.id!==null&&slot.id>=0&&slot.column===added.column&&slot.columnEnd===added.columnEnd);
  let start=added.row,end=added.rowEnd;
  while(lane.some(slot=>slot.rowEnd===start))start=lane.find(slot=>slot.rowEnd===start).row;
  while(lane.some(slot=>slot.row===end))end=lane.find(slot=>slot.row===end).rowEnd;
  const panes=lane.filter(slot=>slot.row>=start&&slot.rowEnd<=end);
  const edges=[0];
  for(const weight of weights)edges.push(edges.at(-1)+weight);
  const available=edges[end]-edges[start];
  const regular=panes.filter(slot=>!motion.lookup_pane_views[slot.id]);
  const saved=motion.lookup_pane_views[id]===rememberedView?motion.lookup_slot_sizes[position]?.[axis]:undefined;
  if(!regular.length&&!saved)return {tracks,weights};
  const pixels=axis==='column'?lookupArea.clientWidth:lookupArea.clientHeight;
  const minimum=Math.min((axis==='column'?140:110)/Math.max(1,pixels),available/(panes.length*2));
  const restored=saved?Math.max(minimum,Math.min(saved,available-minimum*(panes.length-1))):0;
  const fixed=new Map(panes.filter(slot=>motion.lookup_pane_views[slot.id]&&!(saved&&slot.id===id))
    .map(slot=>[slot.id,edges[slot.rowEnd]-edges[slot.row]]));
  const totalFixed=[...fixed.values()].reduce((sum,width)=>sum+width,0);
  const fixedBudget=available-restored-minimum*regular.length;
  const factor=totalFixed ? (regular.length?Math.min(1,fixedBudget/totalFixed):fixedBudget/totalFixed) : 1;
  const equal=regular.length?(available-restored-totalFixed*factor)/regular.length:0;
  const boundaries=[edges[start]];
  for(const slot of panes){
    const size=saved&&slot.id===id?restored:fixed.has(slot.id)?fixed.get(slot.id)*factor:equal;
    boundaries.push(boundaries.at(-1)+size);
  }
  boundaries[boundaries.length-1]=edges[end];
  const cuts=[...edges,...boundaries].sort((a,b)=>a-b).filter((edge,i,all)=>!i||edge-all[i-1]>1e-8);
  const updated=[],sizes=[];
  for(let index=1;index<cuts.length;index++){
    const low=cuts[index-1],high=cuts[index],middle=(low+high)/2;
    const track=[...tracks[edges.findIndex(edge=>edge>middle)-1]];
    if(middle>=edges[start]&&middle<edges[end]){
      const pane=panes[boundaries.findIndex(edge=>edge>middle)-1];
      track.fill(pane.id,added.column,added.columnEnd);
    }
    if(updated.at(-1)?.every((value,column)=>value===track[column]))sizes[sizes.length-1]+=high-low;
    else {updated.push(track);sizes.push(high-low);}
  }
  return {tracks:updated,weights:sizes};
}

function addLookupDimension(axis, {forSearch=false}={}){
  const area=document.getElementById('inline-settings');
  const columnSplit=axis==='column';
  let transfer=null, vacant=null;
  if(area){
    const route=area.querySelector('#reading-stats')?'stats':area.dataset.page==='screen-ocr'?'capture':area.dataset.page||'settings';
    const view=['popup','collapse-defaults'].includes(route)?'dictionaries':route;
    if(lookupViewChoices.has(view)){
      transfer={view,route};
      if(view==='translation')transfer.translation=translationState;
      if(view==='capture'){
        transfer.tab=screenOcrTab;
        transfer.section=captureSection;
        transfer.gameId=area.querySelector('.capture-library-detail')?.dataset.gameId;
      }
      const grid=motion.lookup_grid;
      vacant=grid.flat().map(id=>lookupCells.get(id)).find(cell=>cell&&!cell.root.hidden&&
        lookupPaneView(cell)==='dictionary'&&!cell.input.value.trim()&&!cell.output.childElementCount);
      if(forSearch){
        const existing=[...lookupCells.values()].find(cell=>!cell.root.hidden&&lookupPaneView(cell)===view);
        vacant=existing ?? vacant ?? lookupCells.get(activeLookup);
      }
      const edge=columnSplit?grid[0].at(-1):grid.at(-1)[0];
      if(vacant)activateLookupCell(vacant.id);
      else activateLookupCell(edge);
    }
    closeSettings({preserveCapture:transfer?.view==='capture'});
  }
  if(lookupCells.get(activeLookup)?.root.hidden)resetLookupGrid();
  const cell=lookupCells.get(activeLookup);
  const {lookupRow,lookupRowEnd,lookupColumn,lookupColumnEnd}=cell.root.dataset;
  const start=Number(columnSplit?lookupColumn:lookupRow);
  const end=Number(columnSplit?lookupColumnEnd:lookupRowEnd);
  const key=columnSplit?'lookup_column_weights':'lookup_row_weights';
  const weights=[...motion[key]];
  const half=weights.slice(start,end).reduce((sum,weight)=>sum+weight,0)/2;
  const tolerance=half*1e-8;
  const before=motion.lookup_grid;
  const tracks=columnSplit?before[0].map((_,c)=>before.map(row=>row[c])):before.map(row=>[...row]);
  let boundary=start, remaining=half;
  while(remaining-weights[boundary]>tolerance){remaining-=weights[boundary];boundary++;}
  if(weights[boundary]-remaining>tolerance){
    let empty=nextLookupEmptySlot(before);
    const track=tracks[boundary].map(id=>id??empty--);
    tracks.splice(boundary,1,track,[...track]);
    weights.splice(boundary,1,remaining,weights[boundary]-remaining);
  }
  boundary++;
  const id=before.flat().reduce((highest,pane)=>Math.max(highest,pane??-1),-1)+1;
  for(const track of tracks.slice(boundary))for(let i=0;i<track.length;i++)if(track[i]===cell.id)track[i]=id;
  const row=columnSplit?Number(lookupRow):boundary;
  const column=columnSplit?boundary:Number(lookupColumn);
  const position=`${row+1}x${column+1}`;
  // A scan needs a dictionary even if another page used to occupy this slot.
  const view=forSearch ? undefined : motion.lookup_slot_views[position];
  if(lookupViewChoices.has(view)){
    if(Object.values(motion.lookup_pane_views).includes(view)){
      if(forgetLookupSlot(position))saveLookupSlots();
    }else motion.lookup_pane_views[id]=view;
  }
  if(transfer){
    const destination=vacant?.id??id;
    motion.lookup_pane_views[destination]=transfer.view;
    initialLookupViews.set(destination,transfer);
  }
  const balanced=balanceLookupSplit(tracks,weights,id,axis,position,view);
  const grid=columnSplit?balanced.tracks[0].map((_,r)=>balanced.tracks.map(track=>track[r])):balanced.tracks;
  motion[key]=balanced.weights;
  saveLookupGrid(grid,{moveSearches:true,restoreMovedSearches:true});
  if(!forSearch)restoreLookupQuery(lookupCells.get(id));
  return lookupCells.get(id);
}
function resetLookupGrid(){
  motion.lookup_column_weights=[1];motion.lookup_row_weights=[1];
  saveLookupGrid([[0]]);
}
function forgetLookupView(cell) {
  if (motion.lookup_pane_views) delete motion.lookup_pane_views[cell.id];
  if (cell.position) syncLookupPaneView(cell);
}
function closeExtraLookups(){
  if(!motion.lookup_split)return;
  if(document.getElementById('inline-settings'))closeSettings();
  for(const cell of lookupCells.values())if(!cell.root.hidden)rememberLookupSlot(cell);
  saveLookupSlots();
  const firstView=motion.lookup_slot_views['1x1'];
  motion.lookup_pane_groups={};
  if(firstView)motion.lookup_pane_views[0]=firstView;
  else delete motion.lookup_pane_views[0];
  secondaryQuery.value='';
  secondaryResults.replaceChildren();
  lookupCells.get(1).clear.hidden=true;
  app?.search_secondary('');
  resetLookupGrid();
  query.value=motion.lookup_slot_queries['1x1']||'';
  restoreLookupQuery(lookupCells.get(0));
  (lookupCells.get(0).frame || query).focus({preventScroll:true});
}
// Keep distant definitions as markup until the user scrolls near them. Each
// placeholder lives inside its own dictionary, so collapsed groups stay cheap.
const deferredEntries = new WeakMap();
const entryObserver = new IntersectionObserver(records => {
  for (const {target, isIntersecting} of records) {
    if (!isIntersecting || !target.isConnected) continue;
    entryObserver.unobserve(target);
    const markup = deferredEntries.get(target);
    deferredEntries.delete(target);
    if (markup) target.outerHTML = markup;
  }
}, {rootMargin:'1200px 0px'});

function fillLookupResults(output, markup) {
  if (output.childElementCount) {
    for (const slot of output.querySelectorAll('.pending-entry')) entryObserver.unobserve(slot);
    retireView();
  }
  const pending = [];
  let count = 0;
  const visible = markup.replace(/<article class="entry">[\s\S]*?<\/article>/g, entry => {
    if (++count <= 12) return entry;
    pending.push(entry);
    return '<div class="pending-entry" aria-hidden="true"></div>';
  });
  output.innerHTML = visible;
  output.querySelectorAll('.pending-entry').forEach((slot, index) => {
    deferredEntries.set(slot, pending[index]);
    entryObserver.observe(slot);
  });
}

function renderPaneResults(id,markup,expectedQuery){
  const cell=lookupCells.get(id);if(!cell||cell.root.hidden||lookupPaneView(cell)!=='dictionary'||cell.input.value.trim()!==expectedQuery)return;
  cell.detail=null;
  const prefix=id===1?'right-dict-':'pane-'+id+'-dict-';
  fillLookupResults(cell.output,markup.replaceAll('id="dict-','id="'+prefix).replaceAll('href="#dict-','href="#'+prefix));
  animatePaneContent(cell.output);
  cell.output.scrollTop=0;
  if (!cell.root.hidden) {
    updateDictionaryNavToggle(cell.output);
    if (!panelHiddenByAvatar) showPanel();
  }
}
function renderSecondaryResults(markup,expectedQuery){renderPaneResults(1,markup,expectedQuery);}
window.addEventListener('resize',()=>{for(const cell of lookupCells.values())if(!cell.root.hidden)updateDictionaryNavToggle(cell.output);});
function addLookupDividers(axis,count,crossCount,cellAt){
  for(let index=1;index<count;index++){
    let start=null;
    for(let cross=0;cross<=crossCount;cross++){
      const separates=cross<crossCount&&cellAt(cross,index-1)!==cellAt(cross,index);
      const connected=separates&&start!==null&&[index-1,index].some(track=>
        cellAt(cross,track)!==null&&cellAt(cross,track)===cellAt(cross-1,track));
      if(start!==null&&!connected){
        lookupArea.append(makeLookupDivider(axis,index,start,cross));
        start=null;
      }
      if(separates)start??=cross;
    }
  }
}

function moveLookupDivider(column,index,start,end){
  const grid=motion.lookup_grid;
  const tracks=column?grid[0].map((_,c)=>grid.map(row=>row[c])):grid;
  const key=column?'lookup_column_weights':'lookup_row_weights';
  const edges=[0];
  for(const weight of motion[key])edges.push(edges.at(-1)+weight);
  const current=edges[index];
  let lower=0,upper=edges.at(-1);
  for(let cross=start;cross<end;cross++){
    let left=index-1,right=index;
    while(left>0&&tracks[left-1][cross]===tracks[index-1][cross])left--;
    while(right+1<tracks.length&&tracks[right+1][cross]===tracks[index][cross])right++;
    lower=Math.max(lower,edges[left]);
    upper=Math.min(upper,edges[right+1]);
  }
  const style=getComputedStyle(lookupArea);
  const pixels=(column?style.gridTemplateColumns:style.gridTemplateRows).split(' ')
    .reduce((total,value,i)=>total+(i%2===0?parseFloat(value):0),0);
  const min=Math.min((column?140:110)/pixels,current-lower,upper-current);
  return delta=>{
    let target=delta===null?(lower+upper)/2:Math.max(lower+min,Math.min(upper-min,current+delta/pixels));
    const existing=edges.find(edge=>Math.abs(edge-target)*pixels<1);
    if(existing!==undefined)target=existing;
    const boundaries=[...new Set([...edges,target])].sort((a,b)=>a-b);
    const updated=[],weights=[];
    let original=0;
    for(let i=0;i<boundaries.length-1;i++){
      const from=boundaries[i],to=boundaries[i+1];
      while(from>=edges[original+1])original++;
      const track=[...tracks[original]];
      if(from>=Math.min(current,target)&&to<=Math.max(current,target)){
        for(let cross=start;cross<end;cross++)track[cross]=tracks[target>current?index-1:index][cross];
      }
      if(updated.at(-1)?.every((id,c)=>id===track[c]))weights[weights.length-1]+=to-from;
      else {updated.push(track);weights.push(to-from);}
    }
    motion[key]=weights;
    motion.lookup_grid=column?updated[0].map((_,r)=>updated.map(track=>track[r])):updated;
    applyLookupGrid();
    let edge=0;
    return weights.findIndex(weight=>Math.abs((edge+=weight)-target)*pixels<1)+1;
  };
}

function makeLookupDivider(axis,index,start,end){
  const column=axis==='column';
  const node=document.createElement('div');node.className='lookup-grid-divider';node.dataset.axis=axis;node.tabIndex=0;
  Object.assign(node.dataset,{index,start,end});
  if(column&&index===1&&!document.getElementById('lookup-divider'))node.id='lookup-divider';
  node.setAttribute('role','separator');node.setAttribute('aria-orientation',column?'vertical':'horizontal');
  node.setAttribute('aria-label','Resize lookup '+(axis==='column'?'columns':'rows'));
  const crossSpan=`${start*2+1} / ${end*2}`;
  node.style.gridColumn=column?String(index*2):crossSpan;
  node.style.gridRow=column?crossSpan:String(index*2);
  if(!column)for(let segmentIndex=0;segmentIndex<end-start;segmentIndex++){
    const segment=document.createElement('span');segment.className='lookup-row-segment';segment.style.gridColumn=String(segmentIndex*2+1);node.append(segment);
  }
  node.addEventListener('pointerdown',event=>{
    if(event.button!==0||!event.isPrimary)return;
    event.preventDefault();
    const {pointerId}=event;
    const coordinate=event=>column?event.clientX:event.clientY;
    const initial=coordinate(event);
    const move=moveLookupDivider(column,index,start,end);
    const listeners=new AbortController();
    lookupArea.setPointerCapture(pointerId);
    lookupArea.addEventListener('pointermove',event=>{
      if(event.pointerId===pointerId)move(coordinate(event)-initial);
    },{signal:listeners.signal});
    lookupArea.addEventListener('lostpointercapture',event=>{
      if(event.pointerId!==pointerId)return;
      listeners.abort();
      saveLookupGrid(motion.lookup_grid);
    },{signal:listeners.signal});
  });
  node.addEventListener('keydown',event=>{
    const backward=axis==='column'?'ArrowLeft':'ArrowUp',forward=axis==='column'?'ArrowRight':'ArrowDown';
    if(![backward,forward,'Home'].includes(event.key))return;event.preventDefault();
    const move=moveLookupDivider(column,index,start,end);
    const destination=move(event.key==='Home'?null:event.key===forward?16:-16);
    saveLookupGrid(motion.lookup_grid);
    if(!node.isConnected) {
      const replacement=[...lookupArea.querySelectorAll(`.lookup-grid-divider[data-axis="${axis}"][data-index="${destination}"]`)]
        .find(divider=>Number(divider.dataset.start)<end&&Number(divider.dataset.end)>start);
      replacement?.focus({preventScroll:true});
    }
  });
  return node;
}
// Compatibility for existing two-column divider shortcuts and saved ratios.
function changeLookupRatio(value){
  motion.lookup_ratio=Math.max(.15,Math.min(.85,value));motion.lookup_column_weights=[motion.lookup_ratio,1-motion.lookup_ratio];applyLookupGrid();
}
document.getElementById('lookup-split').onclick=()=>addLookupDimension('column');
document.getElementById('lookup-add-row').onclick=()=>addLookupDimension('row');
document.getElementById('lookup-close-extras').onclick=closeExtraLookups;
applyLookupLayout();
if (!lookupPaneFrame) document.addEventListener('DOMContentLoaded', syncSavedLookupViews, {once:true});
if(motion.navbar_auto_hide)hideNavbar();
