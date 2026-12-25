// Profile keeps one layout. Its sections reflect the active learner's history.
const profileYears = new Map();
function releaseProfile() {
  profileYears.clear();
  if (typeof statsAnimeDrafts !== 'undefined') statsAnimeDrafts.clear();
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
function createProfileDashboard(area, data) {
  const dashboard = document.createElement('div');
  dashboard.className = 'stats-dashboard';
  dashboard.innerHTML = `
    <div class="stats-top stats-toolbar">
      <div class="profile-heading">
        <div class="profile-avatar"></div>
        <div class="profile-identity">
          <h2>Profile</h2>
          <button type="button" id="profile-switch" aria-expanded="false" aria-controls="profile-panel"></button>
          <span class="profile-since"></span>
        </div>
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
    <div class="profile-summary" aria-label="Learning progress"></div>
    <div class="stats-stream"></div>`;
  area.replaceChildren(dashboard);
  const select = id => dashboard.querySelector('#'+id);
  const chooser = select('profile-switch');
  chooser.hidden = !data.profiles;
  chooser.onclick = () => toggleProfilePanel(dashboard,chooser,showProfileChooser);
  select('stats-settings').onclick = () => showStatsSourceSettings();
  select('stats-add').onclick = () => {
    closeProfilePanel(dashboard);
    showStatsEntryForm();
  };
  select('stats-refresh').onclick = () => {
    app.stats_refresh();
    const games = select('profile-games');
    if (games) loadProfileGames(games);
  };
  dashboard.onkeydown = event => {
    if (event.key==='Escape' && !select('profile-panel').hidden) {
      event.preventDefault();
      event.stopPropagation();
      closeProfilePanel(dashboard,true);
    }
  };
  return dashboard;
}

function updateProfileHeading(dashboard, data) {
  const chooser = dashboard.querySelector('#profile-switch');
  if (data.profiles) {
    const {active,names} = data.profiles;
    const name = names[active];
    if (chooser.title !== name) {
      chooser.title = name;
      chooser.setAttribute('aria-label','Switch profile · '+name);
      const label = document.createElement('span');
      label.textContent = name;
      chooser.replaceChildren(label);
      dashboard.querySelector('.profile-avatar').replaceChildren(profileBadge(active,name));
    }
  }
  const dates = Object.keys(data.days).sort();
  const since = dashboard.querySelector('.profile-since');
  since.textContent = dates.length ? 'Reading since '+new Date(dates[0]+'T12:00:00').toLocaleDateString(undefined,
    {year:'numeric',month:'short',day:'numeric'}) : '';
  const metrics = [
    ['characters','Characters read',statsNumber(data.total),'All time'],
    ['today','Today',statsNumber(data.today),'Characters read'],
    ['total','Total time',statsDuration(data.seconds),data.anime_seconds?'Reading + Anki + anime':'Reading + Anki reviews'],
    ['streak','Streak',statsDays(data.streak),'Best: '+statsDays(data.longest)]
  ];
  const summary = dashboard.querySelector('.profile-summary');
  const html = metrics.map(([id,label,value,note]) =>
    `<div class="profile-metric stats-card-${id}"><span>${label}</span><strong>${value}</strong><small>${note}</small></div>`
  ).join('');
  if (summary.markup !== html) {
    summary.innerHTML = html;
    summary.markup = html;
  }
}

function profileSection(id, data) {
  if (id==='reading') {
    const days = data.consistency_days || {};
    return statsHeatmapCard('reading-consistency','Reading',statsDays(Object.keys(days).length)+' active',days);
  }
  if (id==='games') return `<section class="stats-surface" id="profile-games">
    <div class="stats-section-head"><h3>Games</h3><span class="profile-game-count"></span></div>
    <div class="profile-games-list" aria-live="polite"></div></section>`;
  if (id==='sources') return `<section class="stats-surface stats-sources" id="stats-by-source"><div class="stats-section-head"><h3>By source</h3><span>${data.sources.length} ${data.sources.length===1?'source':'sources'}</span></div><div class="stats-source-list">${data.sources.length?data.sources.slice(0,8).map((s,i)=>`<div class="stats-source"><div><b>${statsEscape(s.source)}</b><span>${statsNumber(s.characters)}</span></div><div class="stats-source-track"><i style="width:${100*s.characters/Math.max(1,data.sources[0].characters)}%;--source-hue:${160+i*23}"></i></div></div>`).join(''):'<div class="stats-empty">Your reading sources will appear here.</div>'}</div></section>`;
  if (id==='recent') {
    return `<section class="stats-surface" id="stats-recent-reading"><div class="stats-section-head"><h3>Recent reading</h3><div class="history-recent-actions"><button id="stats-history">History…</button></div></div><div class="stats-recent">${data.recent.length?data.recent.map(r=>`<div class="stats-recent-row"><time>${statsEscape(r.day)}</time><b>${statsEscape(r.source)}</b><span class="stats-kind">${r.source.startsWith('Mokuro Browser · ')?'Mokuro':r.kind==='live'?(r.source.startsWith('Screen OCR')||r.source.startsWith('Game OCR · ')?'Local':'Texthooker'):r.kind==='manual'?'Manual':'Import'}</span><strong class="stats-recent-characters">${statsNumber(r.characters)} <small>chars</small></strong><strong class="stats-recent-time" aria-label="Reading time" title="Reading time">${statsDuration(r.seconds)}</strong></div>`).join(''):'<div class="stats-empty">Start OCR capture or import your reading history.</div>'}</div></section>`;
  }
  if (id==='reviews') {
    return `<section class="stats-surface" id="anki-time-summary"><div class="stats-section-head"><h3>Anki review time</h3><span>${statsEscape(data.anki_status||'')}</span></div><div class="stats-anki-decks">${data.anki_decks.map(deck=>`<div class="stats-anki-deck"><span>${statsEscape(deck.deck)}</span><strong>${Math.floor(deck.seconds/3600)}h ${Math.floor(deck.seconds%3600/60)}m</strong><small>${statsNumber(deck.reviews)} reviews</small></div>`).join('')}</div></section>`;
  }
  if (id==='anki') return statsHeatmapCard('anki-consistency','Anki','Selected decks',data.anki_days || {});
  if (id==='jpdb' || id==='renshuu') {
    const activity = data.study_sources[id];
    const subtitle = id==='jpdb' ? statsNumber(activity.reviews)+' reviews' : 'Study-goal completion';
    return statsHeatmapCard('study-'+id,statsSourceLabels[id],subtitle,activity.days);
  }
  if (id==='anime') {
    const rows = Object.entries(data.anime_sources).map(([key,item])=>
      `<div class="stats-anime-row" data-service="${statsEscape(key)}"><span>${statsEscape(statsSourceLabels[key])} · ${statsEscape(item.label)}</span>
        <strong>${statsDuration(item.seconds)}${item.included?'':' · Excluded'}</strong></div>`);
    return `<section class="stats-surface" id="stats-anime-time">
      <div class="stats-section-head"><h3>Anime watch time</h3><span>${statsDuration(data.anime_seconds)}</span></div>
      ${rows.join('')}</section>`;
  }
}

function openProfileCapture(tab) {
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
  const sources = data.sources.filter(row=>row.source.startsWith('Screen OCR · '));
  // Include first activity in a previously unplayed game, but keep the
  // existing rows and input focus when only the totals change.
  const library = JSON.stringify([data.profile_games,data.source_settings?.gsm_history?.path,
    sources.map(row=>row.source).sort()]);
  const activity = JSON.stringify([data.day_cutoff_hour,sources]);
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
  const list = card.querySelector('.profile-games-list');
  const count = card.querySelector('.profile-game-count');
  if (!list || list.hasAttribute('aria-busy')) return;
  const library = card.gameLibrary;
  list.setAttribute('aria-busy','true');
  captureGameCommand('stats_games',{},result=>{
    if (!list.isConnected) return;
    list.removeAttribute('aria-busy');
    if (library!==card.gameLibrary) return loadProfileGames(card);
    const games = (result.games || []).filter(game=>game.reports.some(report=>report.days.length));
    card.hidden = !result.error && !games.length;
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
    manage.className = 'profile-open-games';
    manage.textContent = 'Open Games';
    manage.onclick = () => openProfileCapture('games');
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
function wireProfileSection(card, id) {
  makeStatsSectionCollapsible(card);
  for (const row of card.querySelectorAll('.stats-anime-row')) row.prepend(statsServiceIcon(row.dataset.service));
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
function paintProfileCalendar(card,id,data) {
  const select = card.querySelector('.stats-year-label select');
  if (!select) return;
  const anki = id==='anki';
  select.value = String(anki ? ankiStatsYear : profileYears.get(id) || statsYear);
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
    else profileYears.set(id,year);
    render();
  };
  render();
}
function updateStatsDashboard(area, data) {
  const dashboard = area.querySelector('.stats-dashboard') || createProfileDashboard(area,data);
  updateProfileHeading(dashboard, data);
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
  const stream = dashboard.querySelector('.stats-stream');
  const sections = ['reading'];
  for (const id of ['jpdb','renshuu']) if (data.study_sources?.[id]) sections.push(id);
  if (data.anki_decks?.length) sections.push('reviews');
  if (data.anki_decks?.length || (data.source_settings?.anki?.enabled && data.source_settings.anki.decks.length)) sections.push('anki');
  if (Object.keys(data.anime_sources || {}).length) sections.push('anime');
  if (data.profiles) sections.push('games');
  if (data.sources.length) sections.push('sources');
  sections.push('recent');
  const old = new Map([...stream.children].map(node=>[node.dataset.sectionId,node]));
  const previousInsights = stream.querySelector('#anki-insights');
  // Preserve focus, graph state and scroll positions during live updates.
  sections.forEach((id,index)=>{
    let card = old.get(id);
    old.delete(id);
    const markup = profileSection(id,data);
    if (card?.markup!==markup) {
      const template = document.createElement('template');
      template.innerHTML = markup;
      const next = template.content.firstElementChild;
      next.dataset.sectionId = id;
      next.markup = markup;
      const grid = card?.querySelector('.stats-heatmap');
      if (grid) next.querySelector('.stats-heatmap')?.replaceWith(grid);
      if (card) card.replaceWith(next);
      else stream.append(next);
      card = next;
      wireProfileSection(card,id);
    }
    if (card!==stream.children[index]) stream.insertBefore(card,stream.children[index]);
    if (id==='games') updateProfileGames(card,data);
    paintProfileCalendar(card,id,data);
  });
  old.forEach(card=>card.remove());
  const insights = stream.querySelector('#anki-insights');
  if (insights && insights!==previousInsights) mountAnkiInsights(previousInsights);
  if (!insights && previousInsights) releaseAnkiInsights();
}
