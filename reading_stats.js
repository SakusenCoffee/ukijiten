let readingStats = null;
let statsYear = new Date().getFullYear();
let ankiStatsYear = new Date().getFullYear();
let statsNotice = '';
let statsNoticeTimer = null;
let statsEntryDraft = null;
let lastStatsPacket = null;
function releaseReadingStats() {
  releaseReadingHistory();
  releaseAnkiInsights();
  readingStats = lastStatsPacket = statsEntryDraft = statsSettingsDraft = statsDeckRequest = null;
  statsDeckNames = [];
  clearTimeout(statsNoticeTimer);
  statsNotice = '';
}
function receiveReadingStats(payload) {
  if(!document.getElementById('reading-stats')||payload===lastStatsPacket)return;
  lastStatsPacket=payload;
  updateReadingStats(JSON.parse(payload));
}
window.statsImportNotice = message => {
  statsNotice=message;clearTimeout(statsNoticeTimer);
  const status=document.getElementById('stats-source-save-status');
  if (status) status.textContent=message;
  statsNoticeTimer=setTimeout(()=>{
    statsNotice='';
    if (status?.textContent===message) status.textContent='';
    if(readingStats)updateReadingStats(readingStats);
  },5000);
};
const statsDays = n => statsNumber(n)+' '+(n===1?'day':'days');
function statsNumber(n) { return Number(n || 0).toLocaleString(); }
function statsDuration(seconds) {
  const total=Math.max(0,Math.floor(Number(seconds)||0));
  const minutes=Math.floor(total/60);
  return minutes>=60?Math.floor(minutes/60)+'h '+minutes%60+'m':minutes?minutes+'m':total+'s';
}
function statsEscape(s) { const node=document.createElement('span');node.textContent=String(s);return node.innerHTML.replaceAll('"','&quot;').replaceAll("'",'&#39;'); }
function statsDate(date) { const d=new Date(date);d.setMinutes(d.getMinutes()-d.getTimezoneOffset());return d.toISOString().slice(0,10); }
function updateReadingStats(data) {
  const area=document.getElementById('reading-stats');
  if(!area)return;
  readingStats=data;
  if(typeof readingHistoryState!=='undefined'&&readingHistoryState&&area.querySelector('#reading-history'))return;
  if(typeof statsSettingsDraft !== 'undefined' && statsSettingsDraft){updateStatsSourceCards();return;}
  if(statsEntryDraft && area.querySelector('#stats-entry-form'))return;
  const scroll=document.getElementById('inline-settings').scrollTop;
  if (area.childElementCount) retireView();
  const oldGrids = new Map([...area.querySelectorAll('section[id] .stats-heatmap')].map(grid => [grid.closest('section').id, grid]));
  const previousAnkiInsights=area.querySelector('#anki-insights');
  const dates=Object.keys(data.days).sort();
  const notice=data.refresh_notice||statsNotice;
  const cards=[['Characters read',statsNumber(data.total),'All time'],['Today',statsNumber(data.today),'Japanese characters'],['Streak',statsDays(data.streak),'Best: '+statsDays(data.longest)],['Total time',Math.floor(data.seconds/3600)+'h '+Math.floor(data.seconds%3600/60)+'m','Reading + Anki reviews']];
  if (data.anime_seconds) cards[3][2]='Reading + Anki + anime';
  const sectionsOpen = !!area.querySelector('.stats-index[open]');
  area.innerHTML=`<div class="stats-top stats-toolbar">
    <div class="stats-overview-heading">
      <details class="stats-index" ${sectionsOpen?'open':''}>
        <summary aria-label="Statistics sections"><h2>Statistics</h2></summary>
        <nav class="stats-jump" aria-label="Statistics sections"></nav>
      </details>
      <span class="stats-status ${data.active_reading_sources?.length?'is-live':''}"><i aria-hidden="true"></i>${statsEscape(data.status||'No active reading source')}</span>
    </div>
    <div class="stats-actions" role="group" aria-label="Statistics actions">
      <button id="stats-refresh" class="stats-refresh ${data.refreshing?'is-refreshing':''}" title="Refresh enabled sources" aria-label="Refresh enabled sources" aria-busy="${!!data.refreshing}" ${data.refreshing?'disabled':''}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 7a7 7 0 0 1 11.6-1L20 9M4 15l2.3 3A7 7 0 0 0 18 17"/></svg><span>Refresh</span>
      </button>
      <button id="stats-settings" title="Stats settings" aria-label="Stats settings">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7"><path stroke-linecap="round" stroke-linejoin="round" d="M10 3h4l.6 2.5 2 .9 2.3-.9 2 3.5-1.8 1.7v2.6l1.8 1.7-2 3.5-2.3-.9-2 .9L14 21h-4l-.6-2.5-2-.9-2.3.9-2-3.5 1.8-1.7v-2.6L3.1 9l2-3.5 2.3.9 2-.9Z"/><circle cx="12" cy="12" r="3"/></svg><span>Settings</span>
      </button>
      <button id="stats-add" class="stats-add" title="Add reading entry" aria-label="Add reading entry">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg><span>Add entry</span>
      </button>
    </div>
  </div>
    ${notice?'<p class="stats-import-notice" role="status">'+statsEscape(notice)+'</p>':''}<div class="stats-cards">${cards.map(([label,value,note])=>`<article class="stats-card ${label==='Total time'?'stats-card-total':label==='Streak'?'stats-card-streak':''}"><span>${label}</span><strong>${value}</strong><small>${note}</small></article>`).join('')}</div>
    <section class="stats-surface stats-sources"><div class="stats-section-head"><h3>By source</h3><span>${data.sources.length} ${data.sources.length===1?'source':'sources'}</span></div><div class="stats-source-list">${data.sources.length?data.sources.slice(0,8).map((s,i)=>`<div class="stats-source"><div><b>${statsEscape(s.source)}</b><span>${statsNumber(s.characters)}</span></div><div class="stats-source-track"><i style="width:${100*s.characters/Math.max(1,data.sources[0].characters)}%;--source-hue:${160+i*23}"></i></div></div>`).join(''):'<div class="stats-empty">Your reading sources will appear here.</div>'}</div></section>
    ${data.anki_decks?.length?`<section class="stats-surface" id="anki-time-summary"><div class="stats-section-head"><h3>Anki review time</h3><span>${statsEscape(data.anki_status||'')}</span></div><div class="stats-anki-decks">${data.anki_decks.map(deck=>`<div class="stats-anki-deck"><span>${statsEscape(deck.deck)}</span><strong>${Math.floor(deck.seconds/3600)}h ${Math.floor(deck.seconds%3600/60)}m</strong><small>${statsNumber(deck.reviews)} reviews</small></div>`).join('')}</div></section>`:''}
    ${(data.source_settings?.anki?.enabled&&data.source_settings.anki.decks?.length||data.anki_decks?.length)?statsHeatmapCard('anki-consistency','Anki','Selected decks',data.anki_days||{}):''}
    ${statsHeatmapCard('reading-consistency','Reading',''+statsDays(Object.keys(data.consistency_days||{}).length)+' active',data.consistency_days||{})}
    <section class="stats-surface"><div class="stats-section-head"><h3>Recent reading</h3><div class="history-recent-actions"><span>${dates[0]?'Since '+dates[0]:''}</span><button id="stats-history">History…</button></div></div><div class="stats-recent">${data.recent.length?data.recent.map(r=>`<div class="stats-recent-row"><time>${r.day}</time><b>${statsEscape(r.source)}</b><span class="stats-kind">${r.source.startsWith('Mokuro Browser · ')?'Mokuro':r.kind==='live'?(r.source.startsWith('Screen OCR')||r.source.startsWith('Game OCR · ')?'Local':'Texthooker'):r.kind==='manual'?'Manual':'Import'}</span><strong class="stats-recent-characters">${statsNumber(r.characters)} <small>chars</small></strong><strong class="stats-recent-time" aria-label="Reading time" title="Reading time">${statsDuration(r.seconds)}</strong></div>`).join(''):'<div class="stats-empty">Start OCR capture or import your reading history.</div>'}</div></section>
    <div class="stats-footer">Kanji & kana only · punctuation, symbols and numeric digits excluded</div>`;
  const reading = area.querySelector('#reading-consistency');
  area.querySelector('.stats-cards').after(reading);
  area.querySelector('.stats-sources').id = 'stats-by-source';
  area.querySelector('#stats-history').closest('section').id = 'stats-recent-reading';
  area.querySelector('#stats-recent-reading').before(area.querySelector('.stats-sources'));
  if (Object.keys(data.anime_sources||{}).length) {
    const section=document.createElement('section');
    section.className='stats-surface';
    section.id='stats-anime-time';
    section.innerHTML='<div class="stats-section-head"><h3>Anime watch time</h3><span>'+statsDuration(data.anime_seconds)+'</span></div>';
    for (const [key,item] of Object.entries(data.anime_sources)) {
      const row=document.createElement('div'), label=document.createElement('span'), time=document.createElement('strong');
      label.textContent=statsSourceLabels[key]+' · '+item.label;
      time.textContent=statsDuration(item.seconds)+(item.included?'':' · Excluded');
      row.className='stats-anime-row';
      row.append(statsServiceIcon(key), label, time);
      section.append(row);
    }
    area.querySelector('.stats-sources').before(section);
  }
  const reuseGrid = section => {
    const old = oldGrids.get(section.id);
    if (old) section.querySelector('.stats-heatmap').replaceWith(old);
  };
  area.querySelectorAll('section[id]:has(.stats-heatmap)').forEach(reuseGrid);
  let studyAnchor=area.querySelector('#reading-consistency');
  for(const [service,activity] of Object.entries(data.study_sources||{})){
    const id='study-'+service,title=service==='jpdb'?'jpdb.io':'Renshuu',subtitle=service==='jpdb'?statsNumber(activity.reviews)+' reviews':'Study-goal completion';
    studyAnchor.insertAdjacentHTML('afterend',statsHeatmapCard(id,title,subtitle,activity.days));studyAnchor=area.querySelector('#'+id);
    reuseGrid(studyAnchor);
    const select=studyAnchor.querySelector('select');select.onchange=()=>renderStudyHeatmap(Number(select.value),id,activity.days,service);renderStudyHeatmap(Number(select.value),id,activity.days,service);
  }
  area.querySelector('#stats-settings').onclick=showStatsSourceSettings;
  area.querySelector('#stats-add').onclick=showStatsEntryForm;
  area.querySelector('#stats-refresh').onclick=()=>app.stats_refresh();
  area.querySelector('#stats-history').onclick=()=>openReadingHistory();
  area.querySelectorAll('.stats-recent-row').forEach((row,index)=>{const entry=data.recent[index];row.setAttribute('role','button');row.tabIndex=0;row.onclick=()=>openReadingHistory({day:entry.day,source:entry.source});row.onkeydown=event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();row.click();}};});
  for (const [id,days,anki] of [['reading-consistency',data.consistency_days||{},false],['anki-consistency',data.anki_days||{},true]]) {
    const select=area.querySelector('#'+id+' select');if(!select)continue;
    select.value=String(anki?ankiStatsYear:statsYear);if(!select.value)select.selectedIndex=0;
    const render = () => {
      const year = Number(select.value);
      if (!anki) renderReadingPace(year, data.pace_days || {}, data.today_day);
      renderStatsHeatmap(year,id,days,anki);
    };
    select.onchange=()=>{if(anki)ankiStatsYear=Number(select.value);else statsYear=Number(select.value);render();};
    render();
  }
  mountAnkiInsights(previousAnkiInsights);
  arrangeDashboard(area);
  setupStatsBackToTop();
  document.getElementById('inline-settings').scrollTop=scroll;
  markStatsSection();
}
function statsHeatmapCard(id,title,subtitle,days) {
  const years=[...new Set([String(new Date().getFullYear()),...Object.keys(days).map(day=>day.slice(0,4))])].sort().reverse();
  return `<section class="stats-surface" id="${id}"><div class="stats-section-head"><div><h3>${title}</h3><p>${subtitle}</p></div><div class="anki-heatmap-actions">${id==='anki-consistency'?ankiInsightButtons():''}<label class="stats-year-label">Year <select aria-label="${title} heatmap year">${years.map(year=>`<option>${year}</option>`).join('')}</select></label></div></div><div class="stats-heatmap-scroll"><div class="stats-heatmap" aria-label="${title} yearly heatmap"></div></div><div class="stats-legend"><span>Less</span>${[0,1,2,3,4].map(level=>`<i class="heat-${level}"></i>`).join('')}<span>More</span></div>${id==='anki-consistency'?'<div id="anki-insights" hidden></div>':''}</section>`;
}
function renderReadingPace(year, days, today) {
  const card = document.getElementById('reading-consistency');
  const pace = card.querySelector('.stats-reading-pace') || document.createElement('div');
  pace.className = 'stats-reading-pace';
  let chars = 0, seconds = 0;
  for (const [day, value] of Object.entries(days)) {
    if (!day.startsWith(String(year))) continue;
    chars += value.characters;
    seconds += value.seconds;
  }
  const cpm = (characters, duration) => duration > 0 ? statsNumber(Math.round(characters * 60 / duration)) + ' CPM' : '—';
  pace.innerHTML = `<span>Reading speed</span><span>Today <strong>${cpm(days[today]?.characters, days[today]?.seconds)}</strong></span><span>${year} average <strong>${cpm(chars, seconds)}</strong></span>`;
  pace.title = 'Japanese characters per minute of recorded reading time';
  card.querySelector('.stats-heatmap-scroll').before(pace);
}
function showReadingStats(data) {
  closeSettings();
  const area=createAppPage('Reading statistics','stats');
  const stats=document.createElement('div');stats.id='reading-stats';stats.className='reading-stats';area.append(stats);
  updateReadingStats(data);
}

function showStatsEntryForm() {
  if(statsEntryDraft)return;
  statsEntryDraft={identifier:crypto.randomUUID(),characters:0,hours:0,minutes:0,description:'',day:readingStats.today_day||statsDate(new Date())};
  const form=document.createElement('form');form.id='stats-entry-form';form.className='stats-surface stats-entry-form';
  form.innerHTML=`<h3>Add reading entry</h3><div class="stats-entry-fields"><label>Date<input name="day" type="date" required></label><label>Characters<input name="characters" type="number" min="0" max="1000000000" step="1" value="0" required></label><label>Hours<input name="hours" type="number" min="0" max="1000000" step="1" value="0" required></label><label>Minutes<input name="minutes" type="number" min="0" max="59" step="1" value="0" required></label></div><label class="stats-entry-description">Description<textarea name="description" rows="2" maxlength="500"></textarea></label><p class="stats-entry-error" role="alert" hidden></p><div class="stats-actions"><button type="button" id="stats-entry-cancel">Cancel</button><button type="submit">Add entry</button></div>`;
  const area=document.getElementById('reading-stats');area.querySelector('.stats-toolbar').after(form);
  form.elements.day.value=statsEntryDraft.day;
  form.querySelector('#stats-entry-cancel').onclick=()=>closeStatsEntryForm(form);
  form.onsubmit=event=>{
    event.preventDefault();if(!form.reportValidity())return;
    for(const name of ['characters','hours','minutes'])statsEntryDraft[name]=Number(form.elements[name].value);
    statsEntryDraft.day=form.elements.day.value;statsEntryDraft.description=form.elements.description.value;
    const submit=form.querySelector('[type=submit]');submit.disabled=true;
    app.stats_add_entry(JSON.stringify(statsEntryDraft),response=>{
      if(!form.isConnected)return;
      const result=JSON.parse(response);
      if(result.error){const error=form.querySelector('.stats-entry-error');error.textContent=result.error;error.hidden=false;submit.disabled=false;return;}
      statsEntryDraft=null;window.statsImportNotice('Entry added');updateReadingStats(readingStats);app.reading_stats();
    });
  };
  animateStatsEntryForm(form);
  form.elements.characters.focus({preventScroll:true});form.scrollIntoView({block:'nearest'});
}

function animateStatsEntryForm(form,closing=false) {
  if(matchMedia('(prefers-reduced-motion: reduce)').matches)return null;
  const style=getComputedStyle(form);
  const collapsed={height:'0px',opacity:0,paddingTop:'0px',paddingBottom:'0px',marginBottom:'0px',overflow:'hidden'};
  const expanded={height:form.offsetHeight+'px',opacity:1,paddingTop:style.paddingTop,paddingBottom:style.paddingBottom,marginBottom:style.marginBottom,overflow:'hidden'};
  return form.animate(closing?[expanded,collapsed]:[collapsed,expanded],{duration:90,easing:'ease-out'});
}
function closeStatsEntryForm(form) {
  const draft=statsEntryDraft;
  const finish=()=>{if(statsEntryDraft!==draft)return;statsEntryDraft=null;if(form.isConnected)updateReadingStats(readingStats);};
  form.querySelectorAll('button').forEach(button=>button.disabled=true);
  const animation=animateStatsEntryForm(form,true);
  if(animation)animation.finished.then(finish).catch(finish);else finish();
}

function setupStatsBackToTop(){
  const scroll=document.getElementById('inline-settings'),area=document.getElementById('reading-stats');if(!scroll||!area)return;
  let button=document.getElementById('stats-back-to-top');
  if(!button){
    button=document.createElement('button');button.id='stats-back-to-top';button.type='button';button.title='Back to top';button.setAttribute('aria-label','Back to top');
    button.innerHTML='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m6 11 6-6 6 6M12 5v15"/></svg>';
    button.hidden=true;area.append(button);
  }
  button.onclick=()=>{button._dismissed=true;setBackToTopVisible(button,false);scroll.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});};
  const update=()=>{markStatsSection();const current=document.getElementById('stats-back-to-top');if(current){if(scroll.scrollTop<350)current._dismissed=false;setBackToTopVisible(current,scroll.scrollTop>=350&&!current._dismissed);}};
  scroll.onscroll=update;update();
}

// Only the affected cells change while a reading session is active.
function renderCalendar(grid, year, days, measure, label) {
  if (!grid) return;
  const offset = (new Date(year,0,1).getDay()+6)%7;
  const scroll = grid.parentElement;
  if (!scroll.querySelector('.stats-months')) {
    const labels = document.createElement('div');
    labels.className = 'stats-months';
    labels.setAttribute('aria-hidden','true');
    for (const name of ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec']) {
      const span = document.createElement('span');
      span.textContent = name;
      labels.append(span);
    }
    scroll.prepend(labels);
  }
  if (grid.dataset.year !== String(year)) {
    const fragment = document.createDocumentFragment();
    for (let i=0;i<offset;i++) {
      const empty = document.createElement('i');
      empty.style.visibility = 'hidden';
      fragment.append(empty);
    }
    const end = new Date(year+1,0,1);
    for (const day = new Date(year,0,1);day < end;day.setDate(day.getDate()+1)) {
      const cell = document.createElement('i');
      cell.dataset.day = statsDate(day);
      fragment.append(cell);
    }
    grid.replaceChildren(fragment);
    grid.dataset.year = String(year);
  }
  const max = Math.max(1,...Object.entries(days).filter(([day])=>day.startsWith(String(year))).map(([,v])=>v[measure]||0));
  const nodes = grid.children;
  for (let i=offset;i<nodes.length;i++) {
    const cell=nodes[i], key=cell.dataset.day, value=days[key]||{}, count=value[measure]||0;
    const activity=count||((measure==='characters'&&value.seconds)?1:0);
    const amount = measure==='completion' ? count/25 : 4*Math.sqrt(activity/max);
    const level='heat-'+(activity?Math.max(1,Math.min(4,Math.ceil(amount))):0);
    if(cell.className!==level)cell.className=level;
    const title=key+' · '+label(count,value);
    if(cell.title!==title)cell.title=title;
  }
}
function renderStudyHeatmap(year,id,days,service) {
  const goals=service==='renshuu';
  renderCalendar(document.getElementById(id)?.querySelector('.stats-heatmap'),year,days,
    goals?'completion':'reviews',amount=>goals?amount+'% study goal':statsNumber(amount)+' reviews');
}
function renderStatsHeatmap(year,id,days,anki=false) {
  const measure=anki?'reviews':'characters';
  renderCalendar(document.getElementById(id)?.querySelector('.stats-heatmap'),year,days,measure,
    (count,value)=>statsNumber(count)+' '+measure+' · '+Math.round((value.seconds||0)/60)+' min');
}

const statsFolds = new Set();
const statsLinks = {
  'stats-overview':['Overview','M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z'],
  'reading-consistency':['Reading','M2 5q5-2 10 1 5-3 10-1v14q-5-2-10 1-5-3-10-1ZM12 6v14'],
  'anki-time-summary':['Reviews','M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM12 6v6l4 2'],
  'anki-consistency':['Anki','M4 5h16v16H4ZM8 3v4M16 3v4M4 10h16M8 15l3 3 5-5'],
  'stats-anime-time':['Anime','M3 4h18v14H3zM8 21h8M10 8l5 3-5 3z'],
  'stats-by-source':['Sources','M3 4h18l-7 9v6l-4 2v-8Z'],
  'stats-recent-reading':['Recent','M3 5v5h5M3 10a9 9 0 1 1 1 7M12 7v6h4']
};
function foldStatsSection(section, folded) {
  section.classList.toggle('stats-folded',folded);
  section.querySelector('.stats-section-toggle').setAttribute('aria-expanded',String(!folded));
  section.querySelector('.stats-drawer').inert = folded;
  if (folded) statsFolds.add(section.id);
  else statsFolds.delete(section.id);
}
function arrangeDashboard(area) {
  const layout = document.createElement('div'), content=document.createElement('div');
  layout.className='stats-dashboard';
  content.className='stats-stream';
  const jump = area.querySelector('.stats-jump');
  const index = jump.parentElement;
  index.addEventListener('keydown', event => {
    if (event.key==='Escape') { index.open=false; index.querySelector('summary').focus(); }
  });
  index.addEventListener('focusout', event=>{
    if (!index.contains(event.relatedTarget)) index.open=false;
  });
  layout.onpointerdown = event=>{ if(!index.contains(event.target)) index.open=false; };
  const cards=area.querySelector('.stats-cards');
  cards.id='stats-overview';
  const sections = [...area.querySelectorAll(':scope > .stats-surface')];
  for (const target of [cards,...sections]) {
    const button=document.createElement('button');
    const [name,path]=statsLinks[target.id] || [target.querySelector('h3').textContent,'M3 19h18M5 16v-5M12 16V4M19 16V8'];
    button.type='button';
    button.dataset.jump=target.id;
    button.innerHTML='<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+path+'"/></svg>';
    button.append(name);
    jump.append(button);
    if (target!==cards) {
      const head=target.querySelector('.stats-section-head'), heading=head.querySelector('h3');
      const toggle=document.createElement('button');
      toggle.type='button';
      toggle.className='stats-section-toggle';
      toggle.textContent=heading.textContent;
      heading.replaceChildren(toggle);
      const drawer=document.createElement('div'), inner=document.createElement('div');
      drawer.id=target.id+'-content';
      drawer.className='stats-drawer';
      while (head.nextSibling) inner.append(head.nextSibling);
      drawer.append(inner);
      target.append(drawer);
      toggle.setAttribute('aria-controls',drawer.id);
      toggle.onclick=()=>foldStatsSection(target,!statsFolds.has(target.id));
      head.addEventListener('click',event=>{
        if (statsFolds.has(target.id) && event.target.closest('.anki-heatmap-actions')) {
          foldStatsSection(target,false);
        }
      },true);
      foldStatsSection(target,statsFolds.has(target.id));
    }
    button.onclick=()=>{
      index.open=false;
      if (target!==cards) foldStatsSection(target,false);
      const scroll=area.closest('#inline-settings');
      const top=target===cards?0:scroll.scrollTop+target.getBoundingClientRect().top-scroll.getBoundingClientRect().top-16;
      scroll.scrollTo({top,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});
      button.parentElement.querySelectorAll('button').forEach(item=>item.toggleAttribute('data-current',item===button));
    };
  }
  content.append(...area.childNodes);
  layout.append(content);
  area.append(layout);
}
function markStatsSection() {
  const area=document.querySelector('#reading-stats .stats-dashboard');
  if (!area) return;
  const scroll=area.closest('#inline-settings');
  const top=scroll.getBoundingClientRect().top+64;
  const links=[...area.querySelectorAll('.stats-jump button')];
  let current=links[0];
  for (const button of links) {
    const card=document.getElementById(button.dataset.jump);
    if (card?.getBoundingClientRect().top <= top) current=button;
  }
  if (scroll.scrollTop && scroll.scrollTop+scroll.clientHeight>=scroll.scrollHeight-2) current=links.at(-1);
  for (const button of links) {
    button.toggleAttribute('data-current',button===current);
    if(button===current) button.setAttribute('aria-current','location');
    else button.removeAttribute('aria-current');
  }
}
