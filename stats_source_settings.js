let statsSettingsDraft = null;
let statsDeckNames = [];
let statsDeckRequest = null;
const statsSourceExpanded = new Set(), statsProviderExpanded = new Set(), statsSetupCards = new Set();
const statsSourceLabels = {
  gsm:'Texthooker WebSocket', gsm_history:'GSM database', mokuro:'Mokuro', mokuro_browser:'Mokuro Browser',
  ttsu:'Ttsu Reader', files:'Reading history files', anki:'Anki', jpdb:'jpdb.io', renshuu:'Renshuu',
  myanimelist:'MyAnimeList', anilist:'AniList'
};
const statsProviders = {google_drive:'Google Drive', mega:'MEGA', onedrive:'OneDrive', webdav:'WebDAV', local_folder:'Local folder'};
const statsAnime = ['myanimelist','anilist'];
const statsAnimeDrafts = new Map();

function statsServiceIcon(key) {
  const icon=document.createElement('span');
  icon.className='stats-service-icon';
  icon.setAttribute('aria-hidden','true');
  const name=({gsm_history:'gsm',mokuro_browser:'mokuro',google_drive:'googledrive'})[key] || key;
  icon.dataset.logo=name;
  if (['gsm','mokuro','ttsu','renshuu','jpdb'].includes(name)) {
    const img=document.createElement('img');
    img.alt='';
    img.src='assets/stats/'+name+'.png';
    icon.append(img);
  } else if (['myanimelist','anilist','anki','googledrive','mega'].includes(name)) {
    const mark=document.createElement('i');
    mark.style.maskImage='url("assets/stats/'+name+'.svg")';
    icon.append(mark);
  } else {
    const path={
      onedrive:'M7 11a6 6 0 0 1 11.5-2 5 5 0 0 1-.5 10H6a4 4 0 1 1 1-8Zm0 0 5 3 6.5-5',
      webdav:'M6 17a4 4 0 0 1 0-8 6 6 0 0 1 12 0 4 4 0 0 1 0 8M12 12v9m-4-4 4 4 4-4',
      local_folder:'M3 5h7l2 3h9v12H3Z',
      files:'M6 3h8l5 5v13H6zM14 3v6h5M9 13h7m-7 4h5'
    }[name] || 'M4 20h16M6 15V9m6 6V4m6 11v-4';
    icon.innerHTML='<svg viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+path+'"/></svg>';
  }
  return icon;
}

function statsSourcePresent(key) {
  if (statsSetupCards.has(key)) return true;
  if (statsAnime.includes(key)) return !!readingStats.anime_sources?.[key];
  const config=statsSettingsDraft[key];
  if (!config) return false;
  if (config.paths?.length && key!=='anki') return true;
  if (readingStats.imported_files?.some(file=>file.kind===key)) return true;
  if (key==='files') return false;
  if (key==='gsm') return true; // Built-in live capture can always be resumed.
  if (config.enabled) return true;
  if (key==='anki') return !!(config.decks.length || config.key_saved);
  if (key==='mokuro') return Object.keys(statsProviders).some(provider=>
    config[provider]?.enabled || readingStats.cloud_connections?.[provider]?.configured) ||
    !!(config.webdav.webdav_password_saved || config.webdav.webdav_token_saved || config.local_folder.path);
  if (key==='gsm_history') return !!config.path;
  return !!(config.folder || config.key_saved || readingStats.study_sources?.[key]);
}

function showStatsSourceSettings() {
  if (!readingStats?.source_settings) return;
  statsEntryDraft = null;
  statsSettingsDraft = structuredClone(readingStats.source_settings);
  statsSourceExpanded.clear(); statsProviderExpanded.clear(); statsSetupCards.clear(); statsAnimeDrafts.clear();
  statsDeckNames = [...statsSettingsDraft.anki.decks];
  renderStatsSourceSettings();
  document.getElementById('inline-settings').scrollTop=0;
}

function statsSettingsMessage(message, source) {
  const target=document.querySelector('[data-source="'+source+'"] .stats-source-feedback') ||
               document.getElementById('stats-source-save-status');
  if (target) target.textContent=message;
}

// Submit only the edited value. An incomplete connection in another card
// must neither block this change nor leak its draft credentials into storage.
function saveStatsChange(source, patch, onSaved) {
  const draft=statsSettingsDraft;
  if (!draft) return;
  app.stats_save_sources(JSON.stringify({[source]:patch}),raw=>{
    const result=JSON.parse(raw);
    if (readingStats && result.ok) readingStats.source_settings=result.settings;
    if (statsSettingsDraft!==draft) return;
    statsSettingsMessage(result.error||'', source);
    if (result.error) {
      const card=document.querySelector('[data-source="'+source+'"]');
      if (card) card.open=true;
      return;
    }
    onSaved?.(result.settings[source]);
    updateCloudConnections();
  });
}

function setStatsSwitch(source, value) {
  statsSettingsDraft[source].enabled=value;
  const toggle=document.querySelector('[data-source="'+source+'"] > summary input');
  if (toggle) toggle.checked=value;
}
function saveStatsAnki() {
  const conf=statsSettingsDraft.anki;
  if (conf.enabled && (!conf.decks.length || (conf.backend==='collection' && !conf.paths.length))) {
    document.querySelector('[data-source=anki]').open=true;
    statsSettingsMessage(!conf.paths.length && conf.backend==='collection' ? 'Choose a collection file.' : 'Select at least one Anki deck.', 'anki');
    return;
  }
  const savedKey=conf.key;
  saveStatsChange('anki',conf,saved=>{
    if (savedKey!==conf.key) return;
    if (statsDeckRequest===JSON.stringify(conf)) statsDeckRequest=JSON.stringify(saved);
    delete conf.key;
    conf.key_saved=saved.key_saved;
    const box=document.querySelector('[data-source=anki] input[type=password]');
    if (box) { box.value=''; box.placeholder=saved.key_saved?'Saved':''; }
  });
}

function openStatsSource(key) {
  const provider=Object.hasOwn(statsProviders,key);
  const source=provider?'mokuro':key;
  statsSetupCards.add(source);
  statsSourceExpanded.add(source);
  if (provider) statsProviderExpanded.add(key);
  renderStatsSourceSettings();
  const target=document.querySelector(provider?'[data-provider="'+key+'"]':'[data-source="'+source+'"]');
  target.querySelector('summary').focus({preventScroll:true});
  const area=document.getElementById('inline-settings');
  const top=target.getBoundingClientRect().top-area.getBoundingClientRect().top;
  if (top<0 || top>area.clientHeight-170) {
    area.scrollTo({top:area.scrollTop+top-16,behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'});
  }
}

function statsSourceToolbar() {
  const row=document.createElement('div');
  row.className='stats-source-toolbar';
  const menu=document.createElement('details');
  menu.id='stats-source-picker';
  menu.innerHTML='<summary aria-haspopup="menu"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="1.8" aria-hidden="true"><path d="M12 4v16M4 12h16"/></svg>Add source</summary><div role="menu" aria-label="Add source"></div>';
  const trigger=menu.querySelector('summary'), list=menu.querySelector('[role=menu]');
  function item(key,title,group) {
    const button=document.createElement('button');
    button.type='button';
    button.dataset.addSource=key;
    button.setAttribute('role','menuitem');
    button.tabIndex=-1;
    if (group) button.dataset.group=group;
    button.append(statsServiceIcon(key),title);
    button.onclick=()=>openStatsSource(key);
    list.append(button);
  }
  for (const [key,title] of Object.entries(statsSourceLabels)) {
    item(key,title,({anki:'study',myanimelist:'anime'})[key]);
  }
  for (const [key,title] of Object.entries(statsProviders)) item(key,'Mokuro · '+title,key==='google_drive'?'cloud':'');
  menu.addEventListener('focusout',event=>{ if (!menu.contains(event.relatedTarget)) menu.open=false; });
  menu.addEventListener('toggle',()=>{
    if (!menu.open) return;
    const area=document.getElementById('inline-settings').getBoundingClientRect();
    if (!list.contains(document.activeElement)) list.scrollTop=0;
    if (area.bottom-trigger.getBoundingClientRect().bottom<145) trigger.scrollIntoView({block:'start'});
    list.style.maxHeight=Math.max(80,Math.min(490,area.bottom-trigger.getBoundingClientRect().bottom-14))+'px';
    if (list.contains(document.activeElement)) document.activeElement.scrollIntoView({block:'nearest'});
  });
  menu.onkeydown=event=>{
    if (event.key==='Escape') {menu.open=false;trigger.focus();event.stopPropagation();return;}
    if (event.key==='Tab') {menu.open=false;return;}
    const buttons=[...list.children], index=buttons.indexOf(document.activeElement);
    const targets={ArrowDown:(index+1)%buttons.length, ArrowUp:index<=0?buttons.length-1:index-1,Home:0,End:buttons.length-1};
    let next=targets[event.key];
    if (next===undefined && menu.open && /^[a-z]$/i.test(event.key)) {
      for (let i=1;i<=buttons.length;++i) {
        const j=(index+i)%buttons.length;
        if (buttons[j].textContent.toLowerCase().startsWith(event.key.toLowerCase())) {next=j;break;}
      }
    }
    if (next===undefined) return;
    event.preventDefault();event.stopPropagation();
    menu.open=true;buttons[next].focus();
  };
  const day=document.createElement('label');
  day.id='stats-day-boundary';
  day.title='Activity before this time counts toward the previous day. Imported daily totals keep their dates.';
  const select=document.createElement('select');
  select.id='stats-day-cutoff';
  for(let hour=0;hour<24;++hour) select.add(new Option(String(hour).padStart(2,'0')+':00',String(hour)));
  select.value=String(statsSettingsDraft.day.cutoff_hour);
  select.onchange=()=>{
    statsSettingsDraft.day.cutoff_hour=Number(select.value);
    saveStatsChange('day',{cutoff_hour:Number(select.value)});
  };
  day.append('Day starts at',select);
  row.append(menu,day);
  return row;
}

function statsAnimeSetup(source, parent) {
  const current=readingStats.anime_sources?.[source];
  const draft=statsAnimeDrafts.get(source)||{profile:current?.profile||'',message:''};
  statsAnimeDrafts.set(source,draft);
  const profile=document.createElement('input');
  profile.type='text';
  profile.placeholder='Username or profile URL';
  profile.setAttribute('aria-label',statsSourceLabels[source]+' username or profile URL');
  profile.autocomplete='off';profile.spellcheck=false;
  profile.value=draft.profile;
  const actions=document.createElement('div');
  actions.className='stats-profile-actions';
  const fetch=document.createElement('button'), file=document.createElement('button');
  fetch.type=file.type='button';
  fetch.textContent=current?.profile?'Update':'Import';
  file.textContent='Choose file…';
  file.title=source==='myanimelist'?'Statistics JSON or exported anime list XML':'AniList statistics JSON';
  const note=document.createElement('p');
  note.className='stats-setting-note';
  note.textContent='Import anime watch time from a public profile or statistics file.';
  const notice=document.createElement('p');
  notice.className='stats-anime-notice';
  notice.setAttribute('role','status');
  notice.textContent=draft.message;
  profile.oninput=()=>{
    draft.profile=profile.value;
    fetch.disabled=!profile.value.trim();
    fetch.textContent=current?.profile===profile.value.trim()?'Update':'Import';
  };
  profile.onkeydown=e=>{if(e.key==='Enter' && !e.isComposing) {e.preventDefault();fetch.click();}};
  fetch.disabled=!profile.value.trim();
  const run=handle=>{
    file.disabled=fetch.disabled=true;
    app.stats_import_anime(source,handle,raw=>{
      const result=JSON.parse(raw);
      if (!parent.isConnected) return;
      if (result.started) notice.textContent='Importing…';
      else {
        file.disabled=false;fetch.disabled=!profile.value.trim();
        notice.textContent=result.error||'';
      }
    });
  };
  fetch.onclick=()=>run(profile.value.trim());
  file.onclick=()=>run('');
  actions.append(profile,fetch,file);
  parent.append(actions,note,notice);
  if (current) {
    const remove=document.createElement('button');
    remove.type='button';remove.textContent='Remove import';
    remove.onclick=()=>{
      remove.disabled=true;
      app.stats_remove_anime(source,raw=>{
        const result=JSON.parse(raw);
        if (!parent.isConnected) return;
        if (result.error) {notice.textContent=result.error;remove.disabled=false;return;}
        statsSetupCards.delete(source);statsSourceExpanded.delete(source);statsAnimeDrafts.delete(source);
        delete readingStats.anime_sources[source];
        renderStatsSourceSettings();
      });
    };
    parent.append(remove);
  }
}
function statsAnimeResult(source,result) {
  if (!statsSettingsDraft) {
    if (readingStats) window.statsImportNotice(result.error||('suggestion' in result?
      'Open Stats settings to import watch time from a public profile.':statsSourceLabels[source]+' updated'));
    return;
  }
  const draft=statsAnimeDrafts.get(source)||{profile:''};
  if (result.error) draft.message=result.error;
  else if (result.suggestion) {
    draft.profile=result.suggestion;
    draft.message='The list contains episode counts only. Click Import to read watch time from the public profile.';
  } else {
    statsAnimeDrafts.delete(source);
    // The refreshed statistics packet has the authoritative snapshot.
    const form=document.getElementById('stats-connections');
    if (form) delete form.dataset.anime;
    statsSourceExpanded.delete(source);
    statsSetupCards.delete(source);
    return;
  }
  statsAnimeDrafts.set(source,draft);
  statsSetupCards.add(source);statsSourceExpanded.add(source);
  renderStatsSourceSettings();
}

function statsSourceSubtitle(source) {
  const conf=statsSettingsDraft[source];
  if (statsAnime.includes(source)) {
    const item=readingStats.anime_sources?.[source];
    if (!item) return 'Anime watch time';
    return item.label+' · '+statsDuration(item.seconds)+(conf.include_time?'':' · Excluded from total');
  }
  if (!conf.enabled) return 'Disabled';
  if (source==='anki') return conf.decks.length?conf.decks.length+(conf.decks.length===1?' deck':' decks')+' · '+(conf.backend==='connect'?'AnkiConnect':'Collections'):'Choose decks';
  if (source==='gsm') return readingStats.texthooker_status || 'Live text';
  if (source==='mokuro_browser') return readingStats.browser_status || 'Browser history';
  const files=readingStats.imported_files?.filter(item=>item.kind===source) || [];
  if (source==='mokuro') {
    const names=Object.keys(statsProviders).filter(p=>conf[p].enabled).map(p=>statsProviders[p]);
    if (names.length) return names.join(' · ');
  }
  if (files.length) return files.length+(files.length===1?' import':' imports');
  return ({renshuu:'Study goals',jpdb:'Vocabulary reviews',ttsu:'Reading statistics',files:'CSV, JSON, TXT or ZIP',mokuro:'Progress and history',gsm_history:'Reading history'})[source] || '';
}
function statsProfileSignature() {
  return JSON.stringify(Object.entries(readingStats.anime_sources||{}).map(([key,value])=>[key,value.label,value.profile]));
}
function updateStatsSourceCards() {
  const form=document.getElementById('stats-connections');
  if (!form || !statsSettingsDraft) return;
  const signature=statsProfileSignature();
  if (signature!==form.dataset.anime && !readingStats.anime_importing) {
    renderStatsSourceSettings();
    return;
  }
  for (const card of form.querySelectorAll('.stats-source-setting')) {
    const text=statsSourceSubtitle(card.dataset.source), sub=card.querySelector('.stats-source-caption');
    if (sub.textContent!==text) {sub.textContent=text;sub.title=text;}
  }
  for (const btn of form.querySelectorAll('.stats-profile-actions button, .stats-select-files, #stats-source-import')) {
    const input=btn.parentElement.querySelector('input');
    btn.disabled=!!(readingStats.importing || readingStats.refreshing || (btn.id==='stats-source-import' && !statsSettingsDraft.files.enabled) ||
      (btn.closest('.stats-profile-actions') && btn===input.nextElementSibling && !input.value.trim()));
  }
  const progress=form.querySelector('.stats-import-progress');
  progress.textContent=readingStats.importing?'Importing…':readingStats.refreshing?'Refreshing…':'';
  refreshUploadedFiles();
  updateCloudConnections();
}
function renderStatsSourceSettings() {
  const area=document.getElementById('reading-stats');
  if(!area || !statsSettingsDraft)return;
  area.replaceChildren();
  const heading=document.createElement('div');
  heading.className='stats-top stats-options-heading';
  heading.innerHTML=`
    <div class="settings-navigation">
      <button type="button" class="dictionary-back-icon" title="Back to Statistics" aria-label="Back to Statistics">
        <svg width="19" height="19" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="M20 12H4m7-7-7 7 7 7"/></svg>
      </button>
    </div>
    <h2>Stats settings</h2>
    `;
  heading.querySelector('.dictionary-back-icon').onclick=()=>{statsSettingsDraft=null;updateReadingStats(readingStats);};
  const form=document.createElement('div');
  form.id='stats-connections';
  form.className='stats-source-settings';
  form.dataset.anime=statsProfileSignature();
  area.append(heading,form);
  const toolbar=statsSourceToolbar(), progress=document.createElement('span');
  progress.className='stats-import-progress';
  progress.setAttribute('role','status');
  toolbar.append(progress);
  form.append(toolbar);
  form.onpointerdown=event=>{
    if (!event.target.closest('#stats-source-picker')) toolbar.querySelector('details').open=false;
  };
  const status = document.createElement('p');
  status.id='stats-source-save-status';
  status.setAttribute('role','status');
  form.append(status);
  function rememberExpanded(details,key,expanded){
    details.open=expanded.has(key);
    details.addEventListener('toggle',()=>{if(!details.isConnected)return;if(details.open)expanded.add(key);else expanded.delete(key);});
  }
  function sourceHeading(key,title,conf,nested=false){
    const head=document.createElement('summary');head.className='stats-source-heading';
    const name=document.createElement('strong');name.className='stats-source-name';name.textContent=title;
    const block=document.createElement('span');block.className='stats-source-info';
    block.append(name);
    if (!nested) {
      const caption=document.createElement('small');
      caption.className='stats-source-caption';
      block.append(caption);
    }
    head.append(statsServiceIcon(key),block);
    const isAnime=statsAnime.includes(key);
    if (isAnime && !readingStats.anime_sources?.[key]?.profile) return head;
    const toggleLabel=document.createElement('label');toggleLabel.className='stats-source-toggle stats-source-switch';
    const toggle=document.createElement('input');toggle.type='checkbox';toggle.checked=conf.enabled;toggle.setAttribute('role','switch');
    toggle.setAttribute('aria-label',isAnime?'Refresh '+title:title);
    toggleLabel.title=isAnime?'Update this profile when refreshing stats':'Enable '+title;
    toggle.onclick=event=>event.stopPropagation();toggleLabel.onclick=event=>event.stopPropagation();
    toggle.onchange=()=>{
      conf.enabled=toggle.checked;
      if (nested) {
        const parent=statsSettingsDraft.mokuro;
        if (conf.enabled && !parent.enabled) setStatsSwitch('mokuro',true);
        if (key==='webdav' && conf.enabled && !conf.webdav_password_saved && !conf.webdav_token_saved) {
          head.parentElement.open=true;
          document.getElementById('stats-webdav-status').textContent='Enter the login and click Connect.';
        } else if (key==='local_folder' && conf.enabled && !conf.path) {
          head.parentElement.open=true;
          head.parentElement.querySelector('input[type=text]').focus();
        } else saveStatsChange('mokuro',{enabled:parent.enabled,[key]:{enabled:conf.enabled}});
      } else if (key==='anki') saveStatsAnki();
      else if (key==='gsm_history' && conf.enabled && !conf.path) {
        head.parentElement.open=true;statsSettingsMessage('Choose a GSM database.',key);
      } else saveStatsChange(key,{enabled:conf.enabled});
      updateStatsSourceCards();
    };
    if (isAnime) toggleLabel.append('Refresh');
    toggleLabel.append(toggle);head.append(toggleLabel);return head;
  }
  function field(parent,label,value,changed,type='text',hint='') {
    const row=document.createElement('label');row.className='stats-source-field';
    const caption=document.createElement('span');caption.textContent=label;
    const input=document.createElement(type==='textarea'?'textarea':'input');if(type!=='textarea')input.type=type;
    input.value=value??'';if(type==='textarea')input.rows=3;
    input.oninput=()=>changed(input.value);row.append(caption,input);
    if(hint){const note=document.createElement('small');note.textContent=hint;row.append(note);}
    parent.append(row);return input;
  }
  function paths(parent,source) {
    const conf=statsSettingsDraft[source], gsm=source==='gsm_history';
    const choose=document.createElement('button');
    choose.type='button';
    choose.className='stats-select-files';
    choose.textContent=gsm?'Choose database…':source==='anki'?'Choose collections…':'Import files…';
    let track;
    if (source==='files') {
      choose.id='stats-source-import';
      const row=document.createElement('label');
      row.className='stats-track-files';
      track=document.createElement('input');track.type='checkbox';
      row.append(track,'Read again on Refresh');
      parent.append(row);
    }
    const choosePaths=()=>app.stats_pick_files(source,response=>{
      if (!parent.isConnected) return;
      const selected=JSON.parse(response);
      if (selected.error) { statsSettingsMessage(selected.error, source); return; }
      if (!selected.length) return;
      if(gsm)conf.path=selected[0];
      else conf.paths=[...new Set([...conf.paths,...selected])];
      if (source==='anki') saveStatsAnki();
      else {
        conf.enabled=true;
        saveStatsChange(source, gsm?{enabled:true,path:conf.path}:{enabled:true,paths:conf.paths});
      }
      statsSourceExpanded.add(source);
      renderStatsSourceSettings();
    });
    choose.onclick=()=>track && !track.checked ? app.stats_import() : choosePaths();
    parent.append(choose);
    const list=document.createElement('div');list.className='stats-selected-files';
    const files=gsm?(conf.path?[conf.path]:[]):conf.paths;
    for(const path of files) {
      if(source!=='anki' && (readingStats.imported_files||[]).some(file=>file.path===path))continue;
      const row=document.createElement('div');row.className='stats-file-row';row.dataset.path=path;
      const name=document.createElement('span');name.textContent=path.split(/[\\/]/).pop();name.title=path;
      const remove=document.createElement('button');remove.type='button';remove.textContent='Remove';
      remove.onclick=()=>{
        if(gsm) {
          conf.path='';conf.enabled=false;
          saveStatsChange(source,{enabled:false,path:''});
        } else {
          conf.paths=conf.paths.filter(p=>p!==path);
          if (source==='anki') {
            if(!conf.paths.length)conf.enabled=false;
            saveStatsAnki();
          } else saveStatsChange(source,{paths:conf.paths});
        }
        renderStatsSourceSettings();
      };
      row.append(name,remove);list.append(row);
    }
    parent.append(list);
  }
  function provider(parent,key,title) {
    const conf=statsSettingsDraft.mokuro[key],details=document.createElement('details');details.className='mokuro-provider';details.dataset.provider=key;
    rememberExpanded(details,key,statsProviderExpanded);
    const summary=sourceHeading(key,title,conf,true);if(['google_drive','mega','onedrive'].includes(key)){const status=document.createElement('span');status.className='cloud-status';status.dataset.cloudStatus=key;summary.insertBefore(status,summary.lastElementChild);}details.append(summary);
    const body=document.createElement('div');body.className='mokuro-provider-body';details.append(body);
    parent.append(details);return body;
  }
  const grid=document.createElement('div');
  grid.className='stats-source-columns';
  form.append(grid);
  const visible=Object.keys(statsSourceLabels).filter(statsSourcePresent);
  for(const source of visible) {
    const label=statsSourceLabels[source];
    const conf=statsSettingsDraft[source],card=document.createElement('details');
    card.className='stats-surface stats-source-setting';card.dataset.source=source;
    rememberExpanded(card,source,statsSourceExpanded);card.append(sourceHeading(source,label,conf));
    const content=document.createElement('div');content.className='stats-source-body';card.append(content);
    const feedback=document.createElement('p');feedback.className='stats-source-feedback';feedback.setAttribute('role','status');content.append(feedback);
    const setup=document.createElement('div');setup.className='stats-source-setup';content.append(setup);
    const metricSource=source==='gsm_history'?'gsm':source,metricConfig=statsSettingsDraft[metricSource];
    const metrics=document.createElement('div');metrics.className='stats-metric-options';
    const choices=['gsm','gsm_history','mokuro','mokuro_browser','ttsu','files'].includes(source)?
      [['include_characters','Include characters'],['include_time','Include time']]:
      source==='anki'?[['include_time','Include review time']]:
      statsAnime.includes(source)?[['include_time','Include watch time in total']]:
      [['include_activity','Include study activity'],...(source==='jpdb'?[['include_anki_reviews','Include reviews imported from Anki']]:[])];
    for (const [key,title] of choices) {
      const label=document.createElement('label'),input=document.createElement('input');
      input.type='checkbox';input.checked=metricConfig[key]!==false;
      input.dataset.metricSource=metricSource;input.dataset.metric=key;
      input.onchange=()=>{
        metricConfig[key]=input.checked;
        for(const other of form.querySelectorAll('[data-metric-source="'+metricSource+'"][data-metric="'+key+'"]')) other.checked=input.checked;
        saveStatsChange(metricSource,{[key]:input.checked});
      };
      label.append(input,title);metrics.append(label);
    }
    setup.append(metrics);
    if (statsAnime.includes(source)) statsAnimeSetup(source,setup);
    if (source==='gsm_history') {
      const note=document.createElement('p');note.className='stats-setting-note';
      note.textContent='These options also apply to the live Texthooker feed.';setup.append(note);
    }
    if (source==='anki') {
      const state=document.createElement('p');
      state.className='stats-setting-note';state.dataset.sourceStatus=source;setup.append(state);
    }
    if(source==='gsm') field(setup,'WebSocket URL',conf.url,value=>conf.url=value,'text','Default: ws://127.0.0.1:55000/ws/texthooker').onchange=()=>saveStatsChange(source,{url:conf.url});
    if(source==='mokuro_browser') field(setup,'History database',conf.path,value=>conf.path=value,'text','Updates automatically while reading.').onchange=()=>saveStatsChange(source,{path:conf.path});
    if(['gsm_history','mokuro','files','ttsu','jpdb','renshuu'].includes(source)) paths(setup,source);
    if(['ttsu','jpdb','renshuu'].includes(source)){
      const note=document.createElement('p');note.className='stats-setting-note';note.textContent={ttsu:'Manage → select books → Export → ZIP, with Statistics selected. Statistics JSON and export folders also work.',jpdb:'Settings → Export vocabulary reviews (.json). This contains review activity, without recorded time or character totals.',renshuu:'Use an API key from Renshuu Settings to import study-goal completion. This data is a percentage, without recorded time or character totals.'}[source];setup.prepend(note);
      const site=document.createElement('button');site.type='button';site.textContent='Open '+label;site.onclick=()=>app.stats_open_site(source);setup.append(site);
    }
    if(source==='ttsu'){
      const input=field(setup,'Export folder',conf.folder,value=>conf.folder=value,'text','Refresh reads statistics_*.json files inside this folder.');
      input.onchange=()=>{if(conf.folder)setStatsSwitch(source,true);saveStatsChange(source,{folder:conf.folder,enabled:conf.enabled});};
      const choose=document.createElement('button');choose.type='button';choose.textContent='Choose export folder…';choose.onclick=()=>app.stats_pick_import_folder('ttsu',path=>{if(path){conf.folder=path;input.value=path;input.onchange();}});setup.append(choose);
    }
    if(source==='renshuu'){
      field(setup,'API key',conf.key||'',value=>{if(value)conf.key=value;else delete conf.key;},'password',conf.key_saved?'Saved. Leave blank to keep.':'');
      const connect=document.createElement('button');
      connect.type='button';connect.textContent=conf.key_saved?'Update connection':'Connect';
      connect.onclick=()=>{
        if (!conf.key && !conf.key_saved) {statsSettingsMessage('Enter a Renshuu API key.',source);return;}
        saveStatsChange(source,{key:conf.key,enabled:true},saved=>{
          statsSettingsDraft.renshuu=saved;
          renderStatsSourceSettings();
          statsSettingsMessage('Connected. Refresh to update activity.',source);
        });
      };
      setup.append(connect);
    }
    if(source==='mokuro') {
      for(const [key,label] of [['google_drive','Google Drive'],['mega','MEGA'],['onedrive','OneDrive']]) {
        const body=provider(setup,key,label),connection=conf[key];
        const account=document.createElement('p');account.className='cloud-account';account.dataset.cloudAccount=key;body.append(account);
        const actions=document.createElement('div');actions.className='cloud-actions';
        const connect=document.createElement('button');connect.type='button';connect.dataset.cloudConnect=key;connect.textContent='Connect';
        connect.onclick=()=>{
          connect.disabled=true;
          app.stats_cloud_connect(key);
        };
        const disconnect=document.createElement('button');disconnect.type='button';disconnect.textContent='Disconnect';disconnect.dataset.cloudDisconnect=key;
        disconnect.onclick=()=>{disconnect.disabled=true;app.stats_cloud_disconnect(key,response=>{
          if(!form.isConnected)return;
          const result=JSON.parse(response);disconnect.disabled=false;
          if(result.error){document.getElementById('stats-source-save-status').textContent=result.error;return;}
          readingStats.cloud_connections=result.connections;
          statsSettingsDraft.mokuro[key].enabled=false;
          renderStatsSourceSettings();
        });};actions.append(connect,disconnect);body.append(actions);
        field(body,'History file path',connection.path,value=>connection.path=value,'text','Within the same cloud account used by Mokuro.').onchange=()=>saveStatsChange('mokuro',{[key]:{path:connection.path}});
      }
      const webdav=conf.webdav,body=provider(setup,'webdav','WebDAV');
      field(body,'WebDAV URL',webdav.webdav_server_url,v=>webdav.webdav_server_url=v,'url','The folder containing mokuro-reader/volume-data.json.');
      field(body,'Username',webdav.webdav_username,v=>webdav.webdav_username=v);
      field(body,'Password',webdav.webdav_password||'',v=>{if(v)webdav.webdav_password=v;else delete webdav.webdav_password;},'password',webdav.webdav_password_saved?'Saved. Leave blank to keep.':'');
      field(body,'Bearer token',webdav.webdav_token||'',v=>{if(v)webdav.webdav_token=v;else delete webdav.webdav_token;},'password','Optional alternative to a password.');
      const webdavActions=document.createElement('div');webdavActions.className='cloud-actions';
      const connectWebdav=document.createElement('button');connectWebdav.type='button';connectWebdav.id='stats-webdav-save';
      connectWebdav.textContent=webdav.webdav_password_saved||webdav.webdav_token_saved?'Update connection':'Connect';webdavActions.append(connectWebdav);body.append(webdavActions);
      const webdavStatus=document.createElement('p');webdavStatus.id='stats-webdav-status';webdavStatus.className='stats-setting-note';webdavStatus.setAttribute('role','status');body.append(webdavStatus);
      const check=document.createElement('button');
      check.type='button';
      check.id='stats-webdav-check';
      check.textContent='Test connection';
      webdavActions.prepend(check);
      check.onclick=()=>{
        if(![...body.querySelectorAll('input')].every(input=>input.reportValidity()))return;
        check.disabled=true;
        const id=crypto.randomUUID();
        check.dataset.request=id;
        webdavStatus.textContent='Checking connection…';
        app.check_webdav(id,JSON.stringify(webdav));
      };
      body.addEventListener('input',()=>{
        delete check.dataset.request;
        check.disabled=false;
        webdavStatus.textContent='';
      });
      connectWebdav.onclick=()=>{
        if(![...body.querySelectorAll('input')].every(input=>input.reportValidity()))return;
        connectWebdav.disabled=true;webdavStatus.textContent='Saving…';
        app.stats_save_sources(JSON.stringify({mokuro:{enabled:true,webdav:{...webdav,enabled:true}}}),response=>{
          if(!form.isConnected)return;
          const result=JSON.parse(response);connectWebdav.disabled=false;
          if(result.error){webdavStatus.textContent=result.error;return;}
          readingStats.source_settings=result.settings;statsSettingsDraft.mokuro.enabled=true;statsSettingsDraft.mokuro.webdav=result.settings.mokuro.webdav;
          statsSourceExpanded.add('mokuro');statsProviderExpanded.add('webdav');renderStatsSourceSettings();
          document.getElementById('stats-webdav-status').textContent='Connection saved. Use Refresh to import history.';
        });
      };
      if(webdav.webdav_password_saved || webdav.webdav_token_saved){const account=document.createElement('p');account.className='cloud-account';account.textContent='Saved login: '+(webdav.webdav_username||'Bearer token');body.prepend(account);const clear=document.createElement('button');clear.type='button';clear.textContent='Disconnect';clear.onclick=()=>{clear.disabled=true;app.stats_cloud_disconnect('webdav',response=>{const result=JSON.parse(response);if(result.error){clear.disabled=false;document.getElementById('stats-source-save-status').textContent=result.error;return;}statsSettingsDraft.mokuro.webdav=result.settings.mokuro.webdav;renderStatsSourceSettings();});};body.append(clear);}
      const local=provider(setup,'local_folder','Local Folder');
      const input=field(local,'Folder',conf.local_folder.path,v=>conf.local_folder.path=v,'text','Choose the folder containing volume-data.json or mokuro-reader.');
      input.onchange=()=>{
        conf.local_folder.enabled=!!input.value.trim();
        if(conf.local_folder.enabled)setStatsSwitch('mokuro',true);
        local.parentElement.querySelector('summary input').checked=conf.local_folder.enabled;
        saveStatsChange('mokuro',{enabled:conf.enabled,local_folder:conf.local_folder});
      };
      const choose=document.createElement('button');choose.type='button';choose.textContent='Choose folder…';choose.onclick=()=>app.stats_pick_folder(path=>{if(path){conf.local_folder.path=path;input.value=path;input.onchange();}});local.append(choose);
    }
    if(source==='anki') {
      const row=document.createElement('label');row.className='stats-source-field';const caption=document.createElement('span');caption.textContent='Connection';
      const backend=document.createElement('select');backend.id='stats-anki-backend';
      for(const [value,label] of [['connect','AnkiConnect'],['collection','Collection files (desktop or sync server)']]){const option=document.createElement('option');option.value=value;option.textContent=label;backend.append(option);}
      backend.value=conf.backend;backend.onchange=()=>{conf.backend=backend.value;saveStatsAnki();renderStatsSourceSettings();};row.append(caption,backend);setup.append(row);
      if(conf.backend==='connect') {
        field(setup,'AnkiConnect URL',conf.url,value=>conf.url=value,'url','Open Anki with the AnkiConnect add-on. Default port: 8765.').onchange=saveStatsAnki;
        field(setup,'API key',conf.key||'',value=>{if(value)conf.key=value;else delete conf.key;},'password',conf.key_saved?'Saved. Leave blank to keep.':'Optional.').onchange=saveStatsAnki;
        if(conf.key_saved){const clear=document.createElement('button');clear.type='button';clear.textContent='Clear saved API key';clear.onclick=()=>{conf.key='';conf.key_saved=false;saveStatsAnki();renderStatsSourceSettings();};setup.append(clear);}
      } else paths(setup,'anki');
      const load=document.createElement('button');load.type='button';load.id='stats-load-decks';load.textContent='Load decks';
      load.onclick=()=>{load.disabled=true;load.textContent='Loading…';statsDeckRequest=JSON.stringify(conf);app.stats_load_decks(statsDeckRequest);};setup.append(load);
      const notice=document.createElement('p');notice.id='stats-decks-notice';notice.className='stats-setting-note';notice.textContent='Includes subdecks. Select the decks whose review time you want to count.';setup.append(notice);
      const decks=document.createElement('div');decks.id='stats-deck-list';decks.className='stats-deck-list';setup.append(decks);
    }
    grid.append(card);
    if (source==='anki') renderStatsDeckChoices();
  }
  const imported=document.createElement('section');
  imported.id='stats-imported-files';
  form.append(imported);
  renderManualEntries(form);
  updateStatsSourceCards();
  setupStatsBackToTop();
}
function renderStatsDeckChoices() {
  const list=document.getElementById('stats-deck-list');if(!list || !statsSettingsDraft)return;
  list.replaceChildren();const selected=statsSettingsDraft.anki.decks;
  for(const name of [...new Set([...statsDeckNames,...selected])].sort()) {
    const row=document.createElement('label'),input=document.createElement('input'),label=document.createElement('span');input.type='checkbox';input.checked=selected.includes(name);label.textContent=name;
    input.onchange=()=>{statsSettingsDraft.anki.decks=input.checked?[...new Set([...statsSettingsDraft.anki.decks,name])]:statsSettingsDraft.anki.decks.filter(d=>d!==name);setStatsSwitch('anki',statsSettingsDraft.anki.decks.length>0);saveStatsAnki();};row.append(input,label);list.append(row);
  }
}
function statsDecksLoaded(result) {
  if(!statsSettingsDraft)return;
  const button=document.getElementById('stats-load-decks');if(button){button.disabled=false;button.textContent='Load decks';}
  const notice=document.getElementById('stats-decks-notice');
  if(statsDeckRequest!==JSON.stringify(statsSettingsDraft.anki)){if(notice)notice.textContent='Connection changed. Load decks again.';return;}
  if(result.error){if(notice)notice.textContent=result.error;return;}
  statsDeckNames=result.decks;renderStatsDeckChoices();if(notice)notice.textContent=result.decks.length?'Includes subdecks.':'No decks found.';
}

function refreshUploadedFiles() {
  const section=document.getElementById('stats-imported-files');
  if (!section || !statsSettingsDraft) return;
  const files=readingStats.imported_files||[];
  const signature=JSON.stringify(files);
  if(section.filesSignature===signature)return;
  section.filesSignature=signature;
  section.hidden=!files.length;
  section.replaceChildren();
  if (!files.length) return;
  const title=document.createElement('h3');title.textContent='Imported history';
  const grid=document.createElement('div');grid.className='stats-source-columns';
  section.append(title,grid);
  const importedPaths=new Set(files.map(file=>file.path).filter(Boolean));
  for(const item of document.querySelectorAll('.stats-selected-files [data-path]')) {
    if (importedPaths.has(item.dataset.path)) item.remove();
  }
  for(const file of files) {
    const source=file.kind;
    const row=document.createElement('article');
    row.className='stats-surface stats-import-card';row.dataset.assetId=file.id;row.dataset.assetSource=source;
    const provider=file.id.startsWith('cloud:')?file.id.split(':')[1]:source;
    const detail=document.createElement('div'), name=document.createElement('strong'), info=document.createElement('small');
    name.textContent=file.name;name.title=file.path||file.name;
    info.textContent=file.kind==='jpdb'?statsNumber(file.reviews)+' reviews':file.kind==='renshuu'?statsNumber(file.activity_days)+' days of study-goal activity':statsNumber(file.characters)+' characters · '+statsDuration(file.seconds);
    detail.append(name,info);
    const remove=document.createElement('button');remove.type='button';
    remove.title='Remove '+file.name+' from totals';remove.setAttribute('aria-label',remove.title);
    remove.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="M3 6h18m-15 0 1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7"/></svg>';
    remove.onclick=()=>{remove.disabled=true;app.stats_remove_file(file.id,response=>{
      if (!section.isConnected)return;
      const result=JSON.parse(response);
      if (result.error) {remove.disabled=false;statsSettingsMessage(result.error);return;}
      readingStats.imported_files=result.files;
      readingStats.source_settings=result.settings;
      if (file.path && statsSettingsDraft[source]?.paths) statsSettingsDraft[source].paths=statsSettingsDraft[source].paths.filter(path=>path!==file.path);
      if (source==='gsm_history') statsSettingsDraft.gsm_history=result.settings.gsm_history;
      if (source==='mokuro' && !result.settings.mokuro.local_folder.enabled) statsSettingsDraft.mokuro.local_folder.enabled=false;
      if (file.id.startsWith('cloud:') && statsSettingsDraft.mokuro[provider]) statsSettingsDraft.mokuro[provider].enabled=false;
      renderStatsSourceSettings();
    });};
    row.append(statsServiceIcon(provider),detail,remove);grid.append(row);
  }
}

function renderManualEntries(parent) {
  document.getElementById('stats-manual-entries')?.remove();
  const entries=readingStats.manual_entries||[];if(!entries.length)return;
  const card=document.createElement('section');card.id='stats-manual-entries';card.className='stats-surface';
  const title=document.createElement('h3');title.textContent='Manual entries';card.append(title);
  for(const entry of entries) {
    const row=document.createElement('div');row.className='stats-file-row';
    const text=document.createElement('div'),name=document.createElement('strong'),info=document.createElement('small');name.textContent=entry.description;
    info.textContent=entry.day+' · '+statsNumber(entry.characters)+' characters · '+Math.floor(entry.seconds/3600)+'h '+Math.floor(entry.seconds%3600/60)+'m';text.append(name,info);
    const remove=document.createElement('button');remove.type='button';remove.textContent='Remove';
    remove.onclick=()=>app.stats_remove_manual(entry.id,response=>{if(parent.isConnected&&JSON.parse(response).ok){readingStats.manual_entries=readingStats.manual_entries.filter(item=>item.id!==entry.id);renderManualEntries(parent);}});
    row.append(text,remove);card.append(row);
  }
  parent.append(card);
}

function webdavChecked(id, message) {
  const check = document.getElementById('stats-webdav-check');
  if (!check || check.dataset.request !== id) return;
  delete check.dataset.request;
  check.disabled=false;
  document.getElementById('stats-webdav-status').textContent=message;
}

function updateCloudConnections() {
  for (const [source,key] of [['gsm','texthooker_status'],['anki','anki_status'],['mokuro_browser','browser_status']]) {
    const state=document.querySelector('[data-source-status="'+source+'"]');
    if (!state) continue;
    const configured=readingStats?.source_settings?.[source];
    state.textContent=configured?.enabled ? readingStats[key] || '' : '';
    state.hidden=!state.textContent;
  }
  const labels={connected:'Connected',saved:'Saved connection',disconnected:'Not connected',needs_auth:'Sign-in required',connecting:'Signing in…',error:'Could not refresh'};
  for(const key of ['google_drive','mega','onedrive']) {
    const connection=readingStats?.cloud_connections?.[key]||{state:'disconnected'};
    const mokuro=statsSettingsDraft?.mokuro||readingStats?.source_settings?.mokuro;
    const enabled=!!(mokuro?.enabled&&mokuro[key]?.enabled);
    const hideFailure=!enabled&&['needs_auth','error'].includes(connection.state);
    const status=document.querySelector('[data-cloud-status='+key+']');if(status){status.hidden=hideFailure;status.textContent=hideFailure?'':labels[connection.state]||'Not connected';status.dataset.state=hideFailure?'disabled':connection.state;}
    const account=document.querySelector('[data-cloud-account='+key+']');
    if(account)account.textContent=connection.account?'Account: '+connection.account:(connection.configured?'Account details unavailable. Refresh or reconnect.':'');
    const connect=document.querySelector('[data-cloud-connect='+key+']');if(connect){connect.disabled=connection.state==='connecting'||!!readingStats.refreshing;connect.textContent=enabled&&connection.state==='needs_auth'?'Sign in again':connection.configured?'Reconnect':'Connect';}
    const disconnect=document.querySelector('[data-cloud-disconnect='+key+']');if(disconnect){disconnect.hidden=!connection.configured && connection.state!=='connecting';disconnect.disabled=!!readingStats.refreshing;}
  }
}
