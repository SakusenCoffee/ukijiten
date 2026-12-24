// Widget types are shared. The layout and data belong to the active learner.
const profileMetrics = {
  characters:'Characters read', today:'Today', total:'Total time', streak:'Streak',
  readingTime:'Reading time', reviewTime:'Review time', watchTime:'Watch time', days:'Days read'
};
const profileWidgetGroups = [
  ['Overview', profileMetrics],
  ['Activity', {reading:'Reading', games:'Games', recent:'Recent reading', sources:'By source',
                ocr:'OCR', manual:'Manual entries', reviews:'Anki review time', anime:'Anime watch time'}],
  ['Services', statsSourceLabels],
  ['Mokuro connections', statsProviders]
];
const profileWidgetLabels = Object.assign({}, ...profileWidgetGroups.map(group=>group[1]));
const wideWidgets = new Set(['reading','anki','jpdb','renshuu','reviews','recent']);
const profileIcons = {
  reading:'M2 5q5-2 10 1 5-3 10-1v14q-5-2-10 1-5-3-10-1ZM12 6v14',
  games:'M6 6h12q2 0 3 5l1 6q0 5-5 0l-2-2H9l-2 2q-5 5-5 0l1-6q1-5 3-5ZM8 9v5m-2.5-2.5h5M16 12h.2M18 10h.2',
  recent:'M3 5v5h5M3 10a9 9 0 1 1 1 7M12 7v6l4 2',
  sources:'M3 4h18l-7 9v6l-4 2v-8Z', ocr:'M3 8V3h5m8 0h5v5m0 8v5h-5M8 21H3v-5M8 9h8m-4 0v7',
  manual:'m4 16 12-12 4 4L8 20H4Zm10-10 4 4',
  anime:'M3 4h18v14H3zM8 21h8M10 8l5 3-5 3z', characters:'M3 19V6h10m-5 0v13M6 19h4m5-8h6m-3-3v11',
  streak:'M13 2c1 7-6 8-3 13-2 0-4-2-4-4C0 23 21 26 20 13q0-4-3-6 0 3-2 4 2-4-2-9Z',
  days:'M4 5h16v16H4ZM8 3v4M16 3v4M4 10h16M8 15l3 3 5-5',
  total:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l4 2'
};
function widgetIcon(id) {
  const service = id === 'reviews' || id === 'reviewTime' ? 'anki' : id;
  if (Object.hasOwn(statsSourceLabels,service) || Object.hasOwn(statsProviders,service)) return statsServiceIcon(service);
  const icon = document.createElement('span');
  icon.className = 'stats-service-icon';
  icon.setAttribute('aria-hidden','true');
  icon.innerHTML = `<svg viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${profileIcons[id] || profileIcons.total}"/></svg>`;
  return icon;
}
function widgetSpec(id) {
  return {id, width:Object.hasOwn(profileMetrics,id) ? 1 : wideWidgets.has(id) ? 4 : 2};
}
function profileLayout(data) {
  if (data.widgets) return data.widgets.filter(item=>Object.hasOwn(profileWidgetLabels,item.id));
  const ids = ['characters','today','total','streak','reading'];
  for (const id of ['jpdb','renshuu']) if (data.study_sources?.[id]) ids.push(id);
  if (data.anki_decks?.length) ids.push('reviews');
  if (data.anki_decks?.length || (data.source_settings?.anki?.enabled && data.source_settings.anki.decks.length)) ids.push('anki');
  if (Object.keys(data.anime_sources || {}).length) ids.push('anime');
  if (data.profiles) ids.push('games');
  ids.push('sources','recent');
  return ids.map(widgetSpec);
}
let widgetEditing = false, widgetDrag = null, widgetSavePending = false, widgetReturn = null;
const widgetYears = new Map();

function releaseStatsWidgets() {
  widgetEditing = widgetSavePending = false;
  widgetDrag = widgetReturn = null;
  widgetYears.clear();
  if (typeof statsAnimeDrafts !== 'undefined') statsAnimeDrafts.clear();
}
function restoreWidgetPosition() {
  if (!widgetReturn) return;
  const {id,top} = widgetReturn;
  widgetReturn = null;
  const card = document.querySelector('[data-widget="'+id+'"]');
  if (!card) return;
  card.querySelector('[data-connect],.stats-section-toggle')?.focus({preventScroll:true});
  document.getElementById('inline-settings').scrollTop = top;
}
function profileBadge(id, name) {
  const badge = document.createElement('span');
  badge.className = 'profile-badge';
  badge.setAttribute('aria-hidden','true');
  const hue = [...id].reduce((total,c)=>(total*31+c.charCodeAt(0))%360, 0);
  badge.style.setProperty('--profile-hue', hue);
  badge.textContent = [...name][0]?.toLocaleUpperCase() || '•';
  return badge;
}
function showProfileChooser(host, data) {
  const {active,names} = data.profiles;
  const tiles = document.createElement('div');
  tiles.className = 'profile-tiles';
  const footer = document.createElement('div');
  footer.className = 'profile-form';
  const error = document.createElement('div');
  error.className = 'profile-error';
  error.setAttribute('role','alert');
  function change(action, values) {
    if (host.inert) return;
    host.inert = true;
    app.stats_profile(JSON.stringify({action,active,...values}), raw=>{
      if (!host.isConnected) return;
      host.inert = false;
      const result = JSON.parse(raw);
      if (result.error) { error.textContent = result.error; return; }
      closeProfilePanel(host.closest('.stats-dashboard'));
    });
  }
  function edit(action) {
    error.textContent = '';
    const form = document.createElement('form');
    form.innerHTML = '<input type="text" aria-label="Profile name" placeholder="Profile name" required maxlength="48" autocomplete="off">'+
      '<button type="submit">'+(action==='create' ? 'Create profile' : 'Rename')+'</button>'+
      '<button type="button">Cancel</button>';
    const input = form.querySelector('input');
    if (action === 'rename') input.value = names[active];
    form.onsubmit = event=>{event.preventDefault(); change(action,{name:input.value});};
    form.querySelector('button[type=button]').onclick = () => showProfileChooser(host, data);
    footer.replaceChildren(form);
    input.focus({preventScroll:true});
    input.select();
  }
  for (const [id,name] of Object.entries(names)) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.learner = id;
    button.setAttribute('aria-pressed',String(id===active));
    button.append(profileBadge(id,name), name);
    button.onclick = () => id === active ? closeProfilePanel(host.closest('.stats-dashboard')) : change('switch',{id});
    tiles.append(button);
  }
  const create = document.createElement('button');
  create.type = 'button';
  create.id = 'profile-create';
  create.innerHTML = '<span aria-hidden="true" class="profile-badge">+</span>New profile';
  create.onclick = () => edit('create');
  tiles.append(create);
  const rename = document.createElement('button');
  rename.type = 'button';
  rename.id = 'profile-rename';
  rename.textContent = 'Rename profile';
  rename.onclick = () => edit('rename');
  footer.append(rename);
  host.replaceChildren(tiles,footer,error);
}
function closeProfilePanel(dashboard, focus=false) {
  const host = dashboard.querySelector('.profile-panel');
  const toggle = dashboard.querySelector('.stats-toolbar [aria-expanded=true]');
  toggle?.setAttribute('aria-expanded','false');
  if (focus) toggle?.focus({preventScroll:true});
  host.replaceChildren();
  host.hidden = true;
}
function toggleProfilePanel(dashboard, button, render) {
  const wasOpen = button.getAttribute('aria-expanded') === 'true';
  closeProfilePanel(dashboard);
  if (wasOpen) return;
  button.setAttribute('aria-expanded','true');
  const host = dashboard.querySelector('.profile-panel');
  host.hidden = false;
  render(host,readingStats);
  if (!matchMedia('(prefers-reduced-motion:reduce)').matches) {
    host.animate([{opacity:0,transform:'translateY(-5px)'},{opacity:1,transform:'none'}],{duration:150,easing:'ease-out'});
  }
}
function showWidgetPicker(host,data) {
  const current = new Set(profileLayout(data).map(item=>item.id));
  for (const [title,entries] of profileWidgetGroups) {
    const group = document.createElement('div');
    group.className = 'widget-choices';
    const heading = document.createElement('h3');
    heading.textContent = title;
    group.append(heading);
    for (const [id,label] of Object.entries(entries)) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.addWidget = id;
      button.disabled = current.has(id);
      button.append(widgetIcon(id),label);
      button.setAttribute('aria-label',button.disabled ? label+' added' : 'Add '+label);
      button.onclick = () => {
        const items = profileLayout(readingStats);
        if (items.some(item=>item.id===id)) return;
        saveWidgetLayout([...items,widgetSpec(id)],id,true);
      };
      group.append(button);
    }
    host.append(group);
  }
}
function saveWidgetLayout(widgets, focusId='', added=false) {
  if (widgetSavePending) return;
  const active = readingStats.profiles.active;
  const dashboard = document.querySelector('.stats-dashboard');
  widgetSavePending = true;
  app.stats_save_widgets(JSON.stringify({active,widgets}), raw=>{
    if (!dashboard.isConnected || readingStats?.profiles?.active!==active) return;
    widgetSavePending = false;
    const result = JSON.parse(raw);
    if (result.error) {
      window.statsImportNotice(result.error);
      updateReadingStats(readingStats);
      return;
    }
    if (added) closeProfilePanel(dashboard);
    readingStats.widgets = widgets;
    updateReadingStats(readingStats);
    const card = dashboard.querySelector('[data-widget="'+focusId+'"]');
    if (!card) return;
    if (added) {
      card.scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});
      card.querySelector('[data-connect]')?.focus({preventScroll:true});
    } else card.querySelector('.widget-move')?.focus({preventScroll:true});
  });
}
function moveWidget(id, destination) {
  const items = profileLayout(readingStats);
  const source = items.findIndex(item=>item.id===id);
  if (source<0 || destination<0 || destination>=items.length || source===destination) return;
  items.splice(destination,0,items.splice(source,1)[0]);
  saveWidgetLayout(items,id);
}
function widgetTools(card, spec, index, count) {
  const {id,width} = spec;
  const tools = document.createElement('div');
  tools.className = 'widget-tools';
  tools.setAttribute('role','group');
  tools.setAttribute('aria-label','Edit '+profileWidgetLabels[id]);
  const add = (text,title,action)=>{
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = text;
    button.title = title;
    button.setAttribute('aria-label',title);
    button.onclick = action;
    tools.append(button);
    return button;
  };
  const move = add('⠿','Drag or use arrow keys to move '+profileWidgetLabels[id],()=>{});
  move.className = 'widget-move';
  move.draggable = true;
  move.onkeydown = event=>{
    if (!['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    moveWidget(id,index+(['ArrowUp','ArrowLeft'].includes(event.key)?-1:1));
  };
  move.ondragstart = event=>{
    widgetDrag = {id};
    event.dataTransfer.effectAllowed = 'move';
    event.dataTransfer.setData('application/x-ukijiten-widget',id);
    card.classList.add('widget-moving');
  };
  move.ondragend = finishWidgetDrag;
  add('←','Move earlier',()=>moveWidget(id,index-1)).disabled=index===0;
  add('→','Move later',()=>moveWidget(id,index+1)).disabled=index===count-1;
  const sizes = Object.hasOwn(profileMetrics,id) ? [1,2,4] : [2,4];
  const next = sizes[(sizes.indexOf(width)+1)%sizes.length];
  const widthLabels = {1:'¼',2:'½',4:'Full'};
  add(widthLabels[width],'Change width to '+widthLabels[next],()=>{
    saveWidgetLayout(profileLayout(readingStats).map(item=>item.id===id?{id,width:next}:item),id);
  }).className = 'widget-width';
  add('×','Remove '+profileWidgetLabels[id],()=>{
    saveWidgetLayout(profileLayout(readingStats).filter(item=>item.id!==id));
  }).className = 'widget-remove';
  card.prepend(tools);
}
function finishWidgetDrag() {
  widgetDrag = null;
  document.querySelectorAll('.widget-drop,.widget-moving').forEach(node=>node.classList.remove('widget-drop','widget-moving'));
}
function bindWidgetDrag(stream) {
  stream.ondragover = event=>{
    if (!widgetDrag) return;
    const target = event.target.closest('[data-widget]');
    if (!target) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = 'move';
    if (target === widgetDrag.target) return;
    widgetDrag.target?.classList.remove('widget-drop');
    widgetDrag.target = target;
    target.classList.toggle('widget-drop',target.dataset.widget!==widgetDrag.id);
  };
  stream.ondrop = event=>{
    if (!widgetDrag) return;
    event.preventDefault();
    const target = event.target.closest('[data-widget]');
    const id = widgetDrag.id;
    finishWidgetDrag();
    if (target) moveWidget(id,[...stream.children].indexOf(target));
  };
}

function createProfileDashboard(area, data) {
  widgetSavePending = false;
  const dashboard = document.createElement('div');
  dashboard.className = 'stats-dashboard';
  dashboard.innerHTML = `
    <div class="stats-top stats-toolbar">
      <div class="profile-heading">
        <h2>Profile</h2>
        <button type="button" id="profile-switch" aria-expanded="false" aria-controls="profile-panel"></button>
      </div>
      <div class="widget-actions">
        <button type="button" id="stats-add-widget" aria-expanded="false" aria-controls="profile-panel">
          <svg viewBox="0 0 20 20" width="16" height="16" stroke="currentColor" stroke-width="1.7" fill="none" aria-hidden="true"><rect x="2" y="2" width="6" height="6" rx="1"/><rect x="2" y="12" width="6" height="6" rx="1"/><rect x="12" y="2" width="6" height="6" rx="1"/><path d="M11 15h8m-4-4v8"/></svg>
          Add widget
        </button>
        <button type="button" id="stats-edit-widgets" aria-pressed="false">Edit</button>
        <button type="button" id="stats-restore" hidden>Restore layout</button>
      </div>
    <div class="stats-actions" role="group" aria-label="Profile actions">
      <button id="stats-refresh" class="stats-refresh" title="Refresh enabled sources" aria-label="Refresh enabled sources">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 7a7 7 0 0 1 11.6-1L20 9M4 15l2.3 3A7 7 0 0 0 18 17"/></svg><span>Refresh</span>
      </button>
      <button id="stats-settings" title="Profile settings" aria-label="Profile settings">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path stroke-linecap="round" stroke-linejoin="round" d="M10 3h4l.6 2.5 2 .9 2.3-.9 2 3.5-1.8 1.7v2.6l1.8 1.7-2 3.5-2.3-.9-2 .9L14 21h-4l-.6-2.5-2-.9-2.3.9-2-3.5 1.8-1.7v-2.6L3.1 9l2-3.5 2.3.9 2-.9Z"/><circle cx="12" cy="12" r="3"/></svg><span>Settings</span>
      </button>
      <button id="stats-add" class="stats-add" title="Add reading entry" aria-label="Add reading entry">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 20h4L21 7l-4-4L4 16zM14 6l4 4"/></svg><span>Add entry</span>
      </button>
    </div>
    </div>
    <div class="profile-panel stats-surface" id="profile-panel" hidden></div>
    <div class="stats-stream"></div>
    <div class="widget-empty" hidden><button type="button">Add your first widget</button></div>`;
  area.replaceChildren(dashboard);
  const select = id => dashboard.querySelector('#'+id);
  const chooser = select('profile-switch');
  const picker = select('stats-add-widget');
  const edit = select('stats-edit-widgets');
  if (!data.profiles) {
    chooser.hidden = true;
    picker.parentElement.hidden = true;
  }
  chooser.onclick = () => toggleProfilePanel(dashboard,chooser,showProfileChooser);
  picker.onclick = () => toggleProfilePanel(dashboard,picker,showWidgetPicker);
  dashboard.querySelector('.widget-empty button').onclick = () => {
    if (picker.getAttribute('aria-expanded') !== 'true') picker.click();
    picker.focus();
  };
  edit.onclick = () => {
    closeProfilePanel(dashboard);
    widgetEditing = !widgetEditing;
    updateReadingStats(readingStats);
  };
  select('stats-restore').onclick = () => {closeProfilePanel(dashboard);saveWidgetLayout(null);};
  select('stats-settings').onclick = () => showStatsSourceSettings();
  select('stats-add').onclick = () => {
    closeProfilePanel(dashboard);
    showStatsEntryForm();
  };
  select('stats-refresh').onclick = () => {
    app.stats_refresh();
    const games = dashboard.querySelector('[data-widget=games]');
    if (games) loadProfileGames(games);
  };
  dashboard.onkeydown = event => {
    if (event.key==='Escape' && !select('profile-panel').hidden) {
      event.preventDefault();
      event.stopPropagation();
      closeProfilePanel(dashboard,true);
    }
  };
  bindWidgetDrag(dashboard.querySelector('.stats-stream'));
  return dashboard;
}
function profileMetric(id, data) {
  const label = profileMetrics[id];
  const metrics = {
    characters:[statsNumber(data.total),'All time'],
    today:[statsNumber(data.today),'Characters read'],
    total:[statsDuration(data.seconds),data.anime_seconds?'Reading + Anki + anime':'Reading + Anki reviews'],
    streak:[statsDays(data.streak),'Best: '+statsDays(data.longest)],
    readingTime:[statsDuration(data.reading_seconds),'All time'],
    reviewTime:[statsDuration(data.anki_seconds),'Anki'],
    watchTime:[statsDuration(data.anime_seconds),'Anime'],
    days:[statsNumber(data.active_days),'All time']
  };
  const [value,note] = metrics[id];
  return `<article class="stats-card stats-card-${id}"><span>${label}</span><strong>${value}</strong><small>${note}</small></article>`;
}
function widgetSection(id, content, detail='') {
  const sectionId = {anime:'stats-anime-time',reviews:'anki-time-summary'}[id] || 'widget-'+id;
  return `<section class="stats-surface" id="${sectionId}">
    <div class="stats-section-head"><h3>${profileWidgetLabels[id]}</h3>${detail}</div>${content}</section>`;
}
function widgetConnect(service) {
  return `<button type="button" class="widget-connect" data-connect="${service}">${['files','ttsu','gsm_history'].includes(service)?'Import':'Connect'} ${profileWidgetLabels[service]}…</button>`;
}
function serviceWidget(id, data) {
  const provider = Object.hasOwn(statsProviders,id);
  const record = provider ? data.imported_files?.find(file=>file.id==='cloud:'+id) : data.service_totals?.[id];
  const hasData = !!record;
  const conf = provider ? data.source_settings?.mokuro?.[id] : data.source_settings?.[id];
  const ready = conf?.enabled && (!provider || (id==='webdav' ? conf.webdav_server_url &&
    (conf.webdav_token_saved || conf.webdav_password_saved) : id==='local_folder' ? conf.path :
    data.cloud_connections?.[id]?.configured));
  const controls = hasData ? '' : id==='manual' ? '<button data-manual>Add reading entry</button>'
    : id==='ocr' ? '<button data-capture="ocr">Open OCR</button>'
    : ready && !['files','ttsu','gsm_history'].includes(id)
      ? '<button data-connect="'+id+'">Settings</button>' : widgetConnect(id);
  const numbers = record ? `<div class="widget-values">
    <span><strong>${statsNumber(record.characters)}</strong>Characters</span>
    <span><strong>${statsDuration(record.seconds)}</strong>Reading time</span>
    ${record.days!=null?'<span><strong>'+statsNumber(record.days)+'</strong>Days</span>':''}
  </div>` : '';
  const last = record?.last ? '<span>'+statsEscape(record.last)+'</span>' : '';
  return widgetSection(id,numbers+controls,last);
}
function widgetHTML(id, data) {
  if (Object.hasOwn(profileMetrics,id)) return profileMetric(id,data);
  if (id==='reading') {
    const days = data.consistency_days || {};
    return statsHeatmapCard('reading-consistency','Reading',statsDays(Object.keys(days).length)+' active',days);
  }
  if (id==='games') return widgetSection(id,'<div class="widget-games" aria-live="polite"></div>','<span class="widget-game-count"></span>');
  if (id==='sources') return `<section class="stats-surface stats-sources" id="stats-by-source"><div class="stats-section-head"><h3>By source</h3><span>${data.sources.length} ${data.sources.length===1?'source':'sources'}</span></div><div class="stats-source-list">${data.sources.length?data.sources.slice(0,8).map((s,i)=>`<div class="stats-source"><div><b>${statsEscape(s.source)}</b><span>${statsNumber(s.characters)}</span></div><div class="stats-source-track"><i style="width:${100*s.characters/Math.max(1,data.sources[0].characters)}%;--source-hue:${160+i*23}"></i></div></div>`).join(''):'<div class="stats-empty">Your reading sources will appear here.</div>'}</div></section>`;
  if (id==='recent') {
    const dates = Object.keys(data.days).sort();
    return `<section class="stats-surface" id="stats-recent-reading"><div class="stats-section-head"><h3>Recent reading</h3><div class="history-recent-actions"><span>${dates[0]?'Since '+statsEscape(dates[0]):''}</span><button id="stats-history">History…</button></div></div><div class="stats-recent">${data.recent.length?data.recent.map(r=>`<div class="stats-recent-row"><time>${statsEscape(r.day)}</time><b>${statsEscape(r.source)}</b><span class="stats-kind">${r.source.startsWith('Mokuro Browser · ')?'Mokuro':r.kind==='live'?(r.source.startsWith('Screen OCR')||r.source.startsWith('Game OCR · ')?'Local':'Texthooker'):r.kind==='manual'?'Manual':'Import'}</span><strong class="stats-recent-characters">${statsNumber(r.characters)} <small>chars</small></strong><strong class="stats-recent-time" aria-label="Reading time" title="Reading time">${statsDuration(r.seconds)}</strong></div>`).join(''):'<div class="stats-empty">Start OCR capture or import your reading history.</div>'}</div></section>`;
  }
  if (id==='reviews') {
    if (!data.anki_decks?.length) return widgetSection(id,widgetConnect('anki'));
    return `<section class="stats-surface" id="anki-time-summary"><div class="stats-section-head"><h3>Anki review time</h3><span>${statsEscape(data.anki_status||'')}</span></div><div class="stats-anki-decks">${data.anki_decks.map(deck=>`<div class="stats-anki-deck"><span>${statsEscape(deck.deck)}</span><strong>${Math.floor(deck.seconds/3600)}h ${Math.floor(deck.seconds%3600/60)}m</strong><small>${statsNumber(deck.reviews)} reviews</small></div>`).join('')}</div></section>`;
  }
  if (id==='anki') {
    if (!data.anki_decks?.length && !data.source_settings?.anki?.decks?.length)
      return widgetSection(id,widgetConnect(id));
    return statsHeatmapCard('anki-consistency','Anki','Selected decks',data.anki_days || {});
  }
  if (id==='jpdb' || id==='renshuu') {
    const activity = data.study_sources?.[id];
    if (!activity) return widgetSection(id,widgetConnect(id));
    const subtitle = id==='jpdb' ? statsNumber(activity.reviews)+' reviews' : 'Study-goal completion';
    return statsHeatmapCard('study-'+id,statsSourceLabels[id],subtitle,activity.days);
  }
  if (id==='anime' || statsAnime.includes(id)) {
    const sources = Object.entries(data.anime_sources || {}).filter(([key])=>key===id||id==='anime');
    const rows = sources.map(([key,item])=>
      `<div class="stats-anime-row" data-service="${key}"><span>${id==='anime'?statsSourceLabels[key]+' · ':''}${statsEscape(item.label)}</span>
        <strong>${statsDuration(item.seconds)}${item.included?'':' · Excluded'}</strong></div>`);
    if (!rows.length) for (const key of id==='anime' ? statsAnime : [id]) rows.push(widgetConnect(key));
    return widgetSection(id,rows.join(''),id==='anime' && sources.length ? '<span>'+statsDuration(data.anime_seconds)+'</span>' : '');
  }
  return serviceWidget(id,data);
}
function openWidgetCapture(tab) {
  const options = {tab};
  if (lookupPaneFrame) return loadLookupView('capture','',options);
  app.lookup_view('capture','',raw=>{
    const {args,error} = JSON.parse(raw);
    if (!document.querySelector('.stats-dashboard')) return;
    if (error) window.statsImportNotice(error);
    else openScreenOcr(...args,options);
  });
}
function updateProfileGames(card, data) {
  const library = JSON.stringify([data.profile_games,data.source_settings?.gsm_history?.path]);
  const activity = JSON.stringify([data.day_cutoff_hour,
    data.sources.filter(row=>row.source.startsWith('Screen OCR · '))]);
  if (card.gameLibrary!==library) {
    card.gameLibrary = library;
    loadProfileGames(card);
  } else if (card.gameActivity!==activity && card.gameRows?.size) {
    // A running OCR session can update every few seconds. Keep the search
    // field, focus and external GSM reports in place and refresh local days.
    const rows = card.gameRows;
    captureGameCommand('stats_game_days',{},result=>{
      if (!card.isConnected || card.gameRows!==rows || !result.days) return;
      for (const [id,update] of rows) update(result.days['Screen OCR · '+id] || []);
    });
  }
  card.gameActivity = activity;
}
function loadProfileGames(card) {
  const list = card.querySelector('.widget-games');
  const count = card.querySelector('.widget-game-count');
  if (!list || list.hasAttribute('aria-busy')) return;
  list.setAttribute('aria-busy','true');
  captureGameCommand('stats_games',{},result=>{
    if (!list.isConnected) return;
    list.removeAttribute('aria-busy');
    const games = result.games || [];
    count.textContent = games.length+' '+(games.length===1?'game':'games');
    const filter = list.querySelector('input')?.value || '';
    const oldTop = list.querySelector('.game-quick-list')?.scrollTop || 0;
    list.replaceChildren();
    if (result.error) {
      const error = document.createElement('p');
      error.className = 'profile-error';
      error.textContent = result.error;
      list.append(error);
    }
    const rows = document.createElement('div');
    rows.className = 'game-quick-list';
    card.gameRows = new Map();
    for (const game of games) {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'game-quick-row';
      const name = document.createElement('strong');
      name.textContent = game.title;
      const details = document.createElement('span');
      row.append(name,details);
      const render = localDays=>{
        if (localDays) game.reports[0].days = localDays;
        const days = combinedGameDays(game.reports);
        const characters = days.reduce((n,d)=>n+d.characters,0);
        const seconds = days.reduce((n,d)=>n+(d.seconds||0),0);
        details.textContent = days.length ? statsNumber(characters)+' chars · '+statsDuration(seconds) : 'No activity';
        row.onclick = () => showProfileGame(row, game, days);
      };
      if (game.local_id) card.gameRows.set(game.local_id,render);
      render();
      rows.append(row);
    }
    if (games.length>6) {
      const search = document.createElement('input');
      search.type = 'search';
      search.placeholder = 'Find a game';
      search.setAttribute('aria-label',search.placeholder);
      search.value = filter;
      search.oninput = () => {
        const query = search.value.trim().toLocaleLowerCase();
        for (const row of rows.children) row.hidden = !row.firstChild.textContent.toLocaleLowerCase().includes(query);
      };
      search.oninput();
      list.append(search);
    }
    const manage = document.createElement('button');
    manage.type = 'button';
    manage.className = 'widget-connect';
    manage.textContent = 'Open Games';
    manage.onclick = () => openWidgetCapture('games');
    list.append(rows,manage);
    rows.scrollTop = oldTop;
  });
}
function showProfileGame(row,game,days) {
  const dashboard = row.closest('.stats-dashboard');
  const scroll = document.getElementById('inline-settings');
  const top = scroll.scrollTop;
  const detail = document.createElement('div');
  detail.id = 'profile-game-detail';
  detail.innerHTML = '<div class="stats-top"><button type="button">← Profile</button><h2></h2></div><section class="stats-surface game-activity"></section>';
  detail.querySelector('h2').textContent = game.title;
  const back = detail.querySelector('button');
  back.onclick = () => {
    detail.remove();
    dashboard.hidden = false;
    updateReadingStats(readingStats);
    scroll.scrollTop = top;
    row.focus({preventScroll:true});
  };
  dashboard.hidden = true;
  dashboard.after(detail);
  renderGameActivity(detail.querySelector('.game-activity'),days.length ? {days} : null);
  if (game.local_id) showGameWords(detail,game.local_id);
  scroll.scrollTop = 0;
  back.focus({preventScroll:true});
}
function wireWidget(card,id) {
  if (card.matches('section')) {
    makeStatsSectionCollapsible(card);
    if (!['reading','recent','sources','anime'].includes(id)) {
      card.querySelector('.stats-section-toggle').prepend(widgetIcon(id));
    }
  }
  for (const button of card.querySelectorAll('[data-connect]')) {
    button.onclick = () => {
      widgetReturn = {id,top:document.getElementById('inline-settings').scrollTop};
      showStatsSourceSettings();
      openStatsSource(button.dataset.connect);
    };
  }
  for (const row of card.querySelectorAll('.stats-anime-row')) row.prepend(widgetIcon(row.dataset.service));
  const capture = card.querySelector('[data-capture]');
  if (capture) capture.onclick = () => openWidgetCapture(capture.dataset.capture);
  const manual = card.querySelector('[data-manual]');
  if (manual) manual.onclick = () => {
    showStatsEntryForm();
    document.querySelector('#stats-entry-form')?.scrollIntoView({block:'nearest'});
  };
  if (id==='recent') {
    card.querySelector('#stats-history').onclick = () => openReadingHistory();
    card.querySelectorAll('.stats-recent-row').forEach((row,index)=>{
      row.setAttribute('role','button');
      row.tabIndex = 0;
      row.onclick = () => {
        const entry = readingStats.recent[index];
        openReadingHistory({day:entry.day,source:entry.source});
      };
      row.onkeydown = event=>{
        if (event.key==='Enter' || event.key===' ') {event.preventDefault();row.click();}
      };
    });
  }
}
function paintWidgetCalendar(card,id,data) {
  const select = card.querySelector('.stats-year-label select');
  if (!select) return;
  const anki = id==='anki';
  select.value = String(anki ? ankiStatsYear : widgetYears.get(id) || statsYear);
  if (!select.value) select.selectedIndex = 0;
  const render = () => {
    const year = Number(select.value);
    if (id==='reading') renderReadingPace(year,data.pace_days || {},data.today_day);
    if (id==='reading' || anki) {
      renderStatsHeatmap(year,card.id,(anki?data.anki_days:data.consistency_days)||{},anki);
    } else renderStudyHeatmap(year,card.id,data.study_sources[id].days,id);
  };
  select.onchange = () => {
    const year = Number(select.value);
    if (anki) ankiStatsYear=year;
    else if (id==='reading') statsYear=year;
    else widgetYears.set(id,year);
    render();
  };
  render();
}
function updateStatsDashboard(area, data) {
  const dashboard = area.querySelector('.stats-dashboard') || createProfileDashboard(area,data);
  const chooser = dashboard.querySelector('#profile-switch');
  if (data.profiles) {
    const {active,names} = data.profiles;
    const name = names[active];
    if (chooser.title!==name) {
      chooser.title = name;
      const label = document.createElement('span');
      label.textContent = name;
      chooser.replaceChildren(profileBadge(active,name),label);
    }
  }
  const refresh = dashboard.querySelector('#stats-refresh');
  refresh.disabled = !!data.refreshing;
  refresh.classList.toggle('is-refreshing',refresh.disabled);
  refresh.setAttribute('aria-busy',String(refresh.disabled));
  const message = data.refresh_notice || statsNotice;
  const notice = dashboard.querySelector('.stats-import-notice');
  if (message) {
    const status = notice || document.createElement('p');
    status.className = 'stats-import-notice';
    status.setAttribute('role','status');
    status.textContent = message;
    if (!notice) dashboard.querySelector('.stats-stream').before(status);
  } else notice?.remove();
  if (widgetDrag) return;
  const edit = dashboard.querySelector('#stats-edit-widgets');
  edit.textContent = widgetEditing ? 'Done' : 'Edit';
  edit.setAttribute('aria-pressed',String(widgetEditing));
  const restore = dashboard.querySelector('#stats-restore');
  restore.hidden = !widgetEditing || !data.widgets;
  const stream = dashboard.querySelector('.stats-stream');
  const widgets = profileLayout(data);
  dashboard.querySelector('.widget-empty').hidden = widgets.length!==0;
  stream.classList.toggle('editing-widgets',widgetEditing);
  const old = new Map([...stream.children].map(node=>[node.dataset.widget,node]));
  const previousInsights = stream.querySelector('#anki-insights');
  // Retain unmodified cards, open graphs, scroll positions and calendar tiles across live updates.
  widgets.forEach(({id,width},index)=>{
    let card = old.get(id);
    old.delete(id);
    const markup = widgetHTML(id,data);
    if (card?.widgetMarkup!==markup) {
      const template = document.createElement('template');
      template.innerHTML = markup;
      const next = template.content.firstElementChild;
      next.dataset.widget = id;
      next.widgetMarkup = markup;
      const grid = card?.querySelector('.stats-heatmap');
      if (grid) next.querySelector('.stats-heatmap')?.replaceWith(grid);
      if (card) card.replaceWith(next);
      else stream.append(next);
      card = next;
      wireWidget(card,id);
    }
    if (card!==stream.children[index]) stream.insertBefore(card,stream.children[index]);
    card.dataset.width = width;
    const key = widgetEditing ? [index,width,widgets.length].join('-') : '';
    if (card.editKey!==key) {
      card.querySelector('.widget-tools')?.remove();
      if (widgetEditing) widgetTools(card,{id,width},index,widgets.length);
      card.editKey=key;
    }
    if (id==='games') updateProfileGames(card,data);
    paintWidgetCalendar(card,id,data);
  });
  old.forEach(card=>card.remove());
  const insights = stream.querySelector('#anki-insights');
  if (insights && insights!==previousInsights) mountAnkiInsights(previousInsights);
  if (!insights && previousInsights) releaseAnkiInsights();
}
