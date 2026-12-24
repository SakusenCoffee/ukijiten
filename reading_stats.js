let readingStats = null;
let statsYear = new Date().getFullYear();
let ankiStatsYear = new Date().getFullYear();
let statsNotice = '';
let statsNoticeTimer = null;
let statsEntryDraft = null;
let lastStatsPacket = null;
function releaseReadingStats() {
  releaseStatsWidgets();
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
  const area = document.getElementById('reading-stats');
  if (!area) return;
  if (readingStats && data.profiles?.active !== readingStats.profiles?.active) {
    releaseReadingStats();
    statsFolds.clear();
    statsYear = ankiStatsYear = new Date().getFullYear();
    kanjiGridPreferences = null;
    ankiGraphsOpen = ankiKanjiOpen = false;
    ankiGraphDeck = 'combined';
    area.replaceChildren();
    area.parentElement.scrollTop = 0;
  }
  readingStats = data;
  if (typeof readingHistoryState !== 'undefined' && readingHistoryState && area.querySelector('#reading-history')) return;
  if (typeof statsSettingsDraft !== 'undefined' && statsSettingsDraft) { updateStatsSourceCards(); return; }
  if (statsEntryDraft && area.querySelector('#stats-entry-form')) return;
  if (area.querySelector('#profile-game-detail')) return;
  area.querySelector('#stats-entry-form')?.remove();
  const scroll = area.parentElement.scrollTop;
  updateStatsDashboard(area, data);
  setupStatsBackToTop();
  area.parentElement.scrollTop = scroll;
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
  pace.title = 'Characters per minute of recorded reading time';
  card.querySelector('.stats-heatmap-scroll').before(pace);
}
function showReadingStats(data) {
  closeSettings();
  const area=createAppPage('Profile','stats');
  const stats=document.createElement('div');stats.id='reading-stats';stats.className='reading-stats';area.append(stats);
  updateReadingStats(data);
}

function showStatsEntryForm() {
  if(statsEntryDraft)return;
  statsEntryDraft={learner:readingStats.profiles?.active,identifier:crypto.randomUUID(),characters:0,hours:0,minutes:0,description:'',day:readingStats.today_day||statsDate(new Date())};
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
  const update=()=>{const current=document.getElementById('stats-back-to-top');if(current){if(scroll.scrollTop<350)current._dismissed=false;setBackToTopVisible(current,scroll.scrollTop>=350&&!current._dismissed);}};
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
function foldStatsSection(section, folded) {
  section.classList.toggle('stats-folded',folded);
  section.querySelector('.stats-section-toggle').setAttribute('aria-expanded',String(!folded));
  section.querySelector('.stats-drawer').inert = folded;
  if (folded) statsFolds.add(section.id);
  else statsFolds.delete(section.id);
}
function makeStatsSectionCollapsible(target) {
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
