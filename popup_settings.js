const settingsSectionState={};
function rememberSection(section,key){section.addEventListener('toggle',()=>{
  if(settingsSectionState[key]===section.open)return;
  settingsSectionState[key]=section.open;if(app)app.section_preference(key,section.open);
});}
function makeSettingsSection(title,key){
  const section=document.createElement('details');section.className='settings-section';section.dataset.section=key;section.open=!!settingsSectionState[key];
  const summary=document.createElement('summary');summary.textContent=title;section.append(summary);
  rememberSection(section,key);return section;
}
function folderPickerControl(choose,remove,kind,values){
  const group=imagePickerControl(choose,kind,values);group.classList.add('folder-picker-control');group.dataset.folderPicker='true';
  group.querySelector('.image-visibility').id=kind+'-folder-toggle';
  remove.hidden=false;remove.classList.add('image-remove');group.querySelector('.image-remove').replaceWith(remove);
  updateImagePicker(group,values);return group;
}
const imageEyeIcon='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/><path class="eye-slash" d="m3 3 18 18"/></svg>';
function updateImagePicker(group,values){
  const kind=group.dataset.imageKind,key=kind==='avatar'?'avatar':'background_image',hidden=!!values[kind+'_hidden'];
  const eye=group.querySelector('.image-visibility');eye.setAttribute('aria-pressed',String(!hidden));eye.classList.toggle('image-hidden',hidden);eye.title=(hidden?'Show ':'Hide ')+kind+' image';eye.setAttribute('aria-label',eye.title);
  eye.disabled=!values[key];group.querySelector('.image-remove').disabled=!(group.dataset.folderPicker?values[kind+'_folder']:values[key]);
}
function imagePickerControl(choose,kind,values){
  const group=document.createElement('div');group.className='image-picker-control';group.dataset.imageKind=kind;
  const eye=document.createElement('button');eye.type='button';eye.className='image-visibility';eye.id=kind==='avatar'?'avatar-image-toggle':'background-image-toggle';eye.innerHTML=imageEyeIcon;
  eye.onclick=()=>{const key=kind+'_hidden';motion[key]=!motion[key];values[key]=motion[key];updateImagePicker(group,values);app.preference(key,JSON.stringify(motion[key]));};
  const remove=document.createElement('button');remove.type='button';remove.className='image-remove';remove.id='remove-'+kind+'-image';remove.textContent='×';remove.title='Remove '+kind+' image';remove.setAttribute('aria-label',remove.title);remove.onclick=()=>app.remove_image(kind);
  group.append(choose,eye,remove);updateImagePicker(group,values);return group;
}
function previewSettingsSection(section){
  const summary=section.querySelector(':scope > summary'),first=summary.nextElementSibling;
  if(!first)return;
  const permanent=['main-motion-visibility','main-navbar','main-entry-text-size'].includes(section.dataset.section);
  section.open=permanent||!!settingsSectionState[section.dataset.section];
  const group=document.createElement('section');group.className='settings-preview-group'+(permanent?' settings-permanent':'');
  const heading=document.createElement(permanent?'h3':'button');if(!permanent)heading.type='button';heading.className='settings-preview-heading';
  heading.textContent=section.dataset.section==='main-entry-text-size'?'Dictionary entry':section.dataset.section==='main-motion-visibility'?'Fade & transition':summary.textContent;
  const divider=document.createElement('button');divider.type='button';divider.className='settings-section-divider';divider.setAttribute('aria-label','Toggle '+heading.textContent);
  const bottom=document.createElement('button');bottom.type='button';bottom.className='settings-collapse-space';bottom.setAttribute('aria-label','Collapse '+heading.textContent);
  const crop=section.querySelector('#edit-avatar-image,#edit-background-image');
  const corners=section.querySelector('.pane-corner-controls');
  section.before(group);group.append(divider,heading,first);
  if(corners){
    const tools=document.createElement('div');tools.className='settings-source-buttons settings-image-tools';
    if(crop)tools.append(crop);tools.append(corners);group.append(tools);
    for(const selector of ['.settings-image-rotation','.settings-image-actions']){const row=section.querySelector(selector);if(row)group.append(row);}
  }
  group.append(section,bottom);
  const sync=()=>{group.classList.toggle('expanded',section.open);if(!permanent)heading.setAttribute('aria-expanded',String(section.open));bottom.hidden=permanent||!section.open;};
  const toggle=()=>{if(!permanent)toggleDisclosure(group,section,sync);};
  heading.onclick=divider.onclick=toggle;bottom.onclick=()=>{if(section.open)toggle();};summary.onclick=event=>{event.preventDefault();toggle();};
  section.addEventListener('toggle',sync);sync();
}
function collapseSettingsSections(area,prefix){
  for(const heading of [...area.querySelectorAll(':scope > h3')]){
    if(heading.textContent==='Dictionaries')continue;
    const section=makeSettingsSection(heading.textContent,prefix+'-'+heading.textContent.toLowerCase().replaceAll(/[^a-z0-9]+/g,'-'));
    let next=heading.nextElementSibling;heading.replaceWith(section);
    while(next&&next.tagName!=='H3'&&next.tagName!=='DETAILS') {const following=next.nextElementSibling;section.append(next);next=following;}
  }
}
function isWordDictionary(dictionary){return dictionary.terms;}
function persistDictionaryOrder(list, members, dictionaries) {
  const ordered = [...list.children].map(row => Number(row.dataset.id));
  const ids = new Set(members.map(row => row.id));
  let index = 0;
  app.dictionary_action('order', JSON.stringify(dictionaries.map(row => ids.has(row.id) ? ordered[index++] : row.id)));
}
function appendDictionaryMoves(buttons, list, row, title, persist) {
  for (const direction of [-1, 1]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.innerHTML = dictionaryIcon(direction === -1 ? 'up' : 'down');
    button.title = direction === -1 ? 'Move up' : 'Move down';
    button.setAttribute('aria-label', button.title+' — '+title);
    button.onclick = () => {
      if (direction < 0 && row.previousElementSibling) list.insertBefore(row, row.previousElementSibling);
      else if (direction > 0 && row.nextElementSibling) list.insertBefore(row.nextElementSibling, row);
      else return;
      persist();
    };
    buttons.append(button);
  }
}

function dictionaryIcon(key) {
  const paths = {
    add:'M3 19V5a1 1 0 0 1 1-1h5l2 3h9a1 1 0 0 1 1 1v11H3Z M9 13h6m-3-3v6',
    download:'M12 3v12m-5-5 5 5 5-5 M4 16v4h16v-4',
    import:'M3 11V5h18v14h-8M3 9h18M2 17h8m-3-3 3 3-3 3',
    popup:'M3 4h18v13H9l-5 4v-4H3Z M7 9h10m-10 4h6',
    collapse:'M4 3h16M4 21h16M9 7l3 3 3-3m-6 10 3-3 3 3',
    audio:'M3 9h4l5-5v16l-5-5H3Z M16 9q3 3 0 6m3-9q6 6 0 12',
    rename:'M4 16 16 4l4 4L8 20l-5 1zM13 7l4 4',
    up:'m6 15 6-6 6 6', down:'m6 9 6 6 6-6', remove:'M6 6l12 12M6 18 18 6',
    all:'M4 4h16v16H4Z M8 12l3 3 5-6', none:'M4 4h16v16H4Z'
  };
  return `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[key]}"/></svg>`;
}

function dictionaryBulkActions(section, kind, count, change) {
  const summary = section.querySelector('summary');
  const actions = document.createElement('span');
  actions.className = 'dictionary-bulk';
  const title = summary.textContent;
  for (const enabled of [true, false]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.disabled = !count;
    button.id = 'dictionary-' + (kind === 'terms' ? '' : kind + '-') + (enabled ? 'select-all' : 'unselect-all');
    button.title = (enabled ? 'Select all' : 'Unselect all') + ' · ' + title;
    button.setAttribute('aria-label', button.title);
    button.innerHTML = dictionaryIcon(enabled ? 'all' : 'none') + (enabled ? 'All' : 'None');
    button.onclick = event => {
      event.preventDefault();
      event.stopPropagation();
      change(enabled);
    };
    actions.append(button);
  }
  summary.append(actions);
}
function enableDictionaryDragging(list, row, persist) {
  row.draggable = true;
  row.ondragstart = event => {
    list.draggedRow = row;
    event.dataTransfer.setData('text/plain', row.dataset.id || row.dataset.path);
  };
  row.ondragover = event => { if (list.draggedRow && list.draggedRow !== row) event.preventDefault(); };
  row.ondrop = event => {
    event.preventDefault();
    if (!list.draggedRow || list.draggedRow === row) return;
    const {top, height} = row.getBoundingClientRect();
    list.insertBefore(list.draggedRow, event.clientY > top+height/2 ? row.nextSibling : row);
    persist();
  };
  row.ondragend = () => { list.draggedRow = null; };
}
function setPopupSources(area, paths, enabled) {
  const changed = new Set(paths);
  // A single archive can provide both words and characters.
  for (const input of area.closest('.dictionary-settings-dashboard').querySelectorAll('[data-popup-source]')) {
    if (changed.has(input.dataset.popupSource)) input.checked = enabled;
  }
  app.popup_preference('dictionary', JSON.stringify({paths, enabled}));
}

function appendCharacterSelectors(area,values,dictionaries,main){
  for(const [kind,title] of [['kanji','Kanji / Hanzi dictionaries'],['kanji_frequency','Kanji / Hanzi frequency']]){
    const candidates=dictionaries.filter(dictionary=>dictionary[kind]);if(!candidates.length&&!main)continue;
    const group=makeSettingsSection(main&&kind==='kanji'?'Kanji / Hanzi':title,(main?'dictionary-':'popup-')+kind);
    group.className='metadata-selector';group.dataset.kind=kind;
    dictionaryBulkActions(group, main ? kind : 'popup-'+kind, candidates.length,
      enabled => main ? app.dictionary_action('all', JSON.stringify({kind, enabled}))
        : setPopupSources(area, candidates.map(item => item.path), enabled));
    const list=document.createElement('div');list.className='metadata-source-list';group.append(list);
    if (!candidates.length) {
      const empty = document.createElement('p');empty.className='settings-intro';empty.textContent='No sources installed.';list.append(empty);
    }
    const persist = () => persistDictionaryOrder(list, candidates, dictionaries);
    for(const dictionary of candidates){
      const row=document.createElement('div');row.className='settings-row metadata-source-row';row.dataset.characterSource=dictionary.path;
      const label=document.createElement('label');label.className='popup-dictionary-label';
      const name=document.createElement('span');name.textContent=dictionary.title;
      const input=document.createElement('input');input.type='checkbox';input.checked=main?dictionary.enabled:!values.disabled_paths.includes(dictionary.path);
      input.setAttribute('aria-label','Enable '+dictionary.title);
      if (!main) input.dataset.popupSource=dictionary.path;
      input.onchange=()=>main?app.dictionary_action('toggle',JSON.stringify({id:dictionary.id,enabled:input.checked})):setPopupSources(area,[dictionary.path],input.checked);
      label.append(name,input);row.append(label);
      if(main){
        row.dataset.id = dictionary.id;
        const buttons=document.createElement('div');buttons.className='popup-order-buttons';
        appendDictionaryMoves(buttons,list,row,dictionary.title,persist);
        const remove=document.createElement('button');remove.innerHTML=dictionaryIcon('remove');remove.title='Remove dictionary';remove.setAttribute('aria-label','Remove '+dictionary.title);
        remove.onclick=()=>app.dictionary_action('remove',JSON.stringify(dictionary.id));buttons.append(remove);row.append(buttons);
        enableDictionaryDragging(list,row,persist);
      }
      list.append(row);
    }
    area.append(group);
  }
}
function appendMetadataSelectors(area,values,dictionaries,prefix,save) {
  for(const [key,label,capability] of [[prefix+'frequency_paths','Frequency dictionaries','frequency'],[prefix+'pitch_paths','Pitch accent dictionaries','pitch']]) {
    const orderKey=prefix+capability+'_order';
    const rank=new Map((values[orderKey]?.length?values[orderKey]:values[key]||[]).map((path,index)=>[path,index]));
    const group=makeSettingsSection(label,'metadata-'+prefix+capability);
    group.className='metadata-selector';group.dataset.kind=capability;
    const list=document.createElement('div');list.className='metadata-source-list';group.append(list);
    const candidates=dictionaries.filter(dictionary=>dictionary[capability]).sort((a,b)=>(rank.get(a.path)??-1)-(rank.get(b.path)??-1));
    dictionaryBulkActions(group, prefix ? capability : 'popup-'+capability, candidates.length, enabled => {
      const inputs = [...list.querySelectorAll('input[data-metadata-key]')];
      inputs.forEach(input => input.checked = enabled);
      values[key] = enabled ? inputs.map(input => input.dataset.path) : [];
      save(key, values[key]);
    });
    if(!candidates.length){const empty=document.createElement('p');empty.className='settings-intro';empty.textContent='Add a '+(capability==='pitch'?'pitch accent':'frequency')+' dictionary in Dictionaries.';list.append(empty);}
    const persist=()=>{values[orderKey]=[...list.children].map(row=>row.dataset.path);save(orderKey,values[orderKey]);};
    for(const dictionary of candidates){
      const row=document.createElement('div');row.className='settings-row metadata-source-row';row.dataset.path=dictionary.path;
      const label=document.createElement('label');label.className='popup-dictionary-label';
      const name=document.createElement('span');name.textContent=dictionary.title;
      const input=document.createElement('input');input.type='checkbox';input.checked=(values[key]||[]).includes(dictionary.path);input.dataset.metadataKey=key;input.dataset.path=dictionary.path;
      input.onchange=()=>{
        values[key] = [...list.querySelectorAll('input[data-metadata-key]:checked')].map(item=>item.dataset.path);
        save(key,values[key]);
      };
      label.append(name,input);row.append(label);
      const moves=document.createElement('div');moves.className='popup-order-buttons';
      appendDictionaryMoves(moves,list,row,dictionary.title,persist);
      row.append(moves);list.append(row);
      enableDictionaryDragging(list,row,persist);
    }
    area.append(group);
  }
}
let scannerConfig = {};
let scanHotkeyListening=false;
let cancelScanHotkeyCapture=()=>{};
function setPopupPreferences(values) { Object.assign(settingsSectionState,values.section_states||{});scannerConfig = values; configureEntryContent(values); window.dispatchEvent(new Event('popup-preferences')); }
function setupPopupAppearance(area, values, save) {
  const section = area.querySelector('[data-section=popup-popup]');
  const grid = document.createElement('div');
  grid.className = 'popup-appearance';
  const controls = document.createElement('div');
  const theme = document.createElement('select');
  theme.id = 'popup-theme';
  const label = document.createElement('label');
  label.className = 'settings-row';
  label.append('Lookup theme', theme);
  controls.append(label,...section.querySelectorAll('.settings-row'));
  const sample = document.createElement('div');
  sample.className = 'popup-sample';
  grid.append(controls,sample);
  section.append(grid);
  const field = key => controls.querySelector('#popup-'+key);
  const blur = field('image_blur');
  const match = field('match_pane');
  const follow = field('follow_blur');
  const syncBlur = () => {
    for (const key of ['opacity','image_dim','background_color','follow_blur']) field(key).disabled=match.checked;
    blur.disabled = match.checked || follow.checked;
    if (follow.checked) {
      blur.value = motion.dictionary_image_blur || 0;
      blur.nextElementSibling.textContent = blur.value+'px';
    }
  };
  match.onchange = () => {
    syncBlur();
    save('match_pane',match.checked);
  };
  follow.checked = values.image_blur == null;
  follow.onchange = () => {
    syncBlur();
    save('image_blur', follow.checked ? null : Number(blur.value));
  };
  syncBlur();
  let frame, style;
  function preview() {
    const doc = frame?.contentDocument;
    if (!doc?.getElementById('popup-background')) return;
    const css = (currentThemeStyles.popupBase ?? currentThemeStyles.base)+'\n'+currentThemeStyles.popup;
    if (style.textContent !== css) style.textContent = css;
    doc.documentElement.style.cssText = document.documentElement.style.cssText;
    paintPopup(doc,{...motion,...scannerConfig,background_url:lookupPaneFrame ? parent.document.querySelector('.pane-background-layer')?.src : configuredBackground});
  }
  sample.refresh = preview;
  function togglePreview() {
    if (!section.open) {
      frame?.remove();
      frame = style = null;
      return;
    }
    if (frame) return;
    app.popup_sample(html => {
      if (!section.isConnected || !section.open || frame) return;
      const pane = document.createElement('iframe');
      pane.setAttribute('sandbox','allow-same-origin');
      pane.title = 'Popup preview';
      pane.tabIndex = -1;
      pane.onload = () => {
        if (pane !== frame) return;
        style = pane.contentDocument.createElement('style');
        pane.contentDocument.head.append(style);
        preview();
      };
      pane.srcdoc = html;
      frame = pane;
      sample.append(pane);
    });
  }
  section.addEventListener('toggle',togglePreview);
  if (section.open) togglePreview();
  theme.disabled = true;
  themeCommand('state').then(state => {
    const view = state.current.views?.popup;
    theme.add(new Option('Match dictionary','follow'));
    for (const [id,title] of Object.entries(state.themes)) theme.add(new Option(title,id));
    for (const title of state.presets) theme.add(new Option(title,'user/'+title));
    theme.value = view?.preset ? 'user/'+view.preset : view?.selected || 'follow';
    theme.disabled = false;
    theme.onchange = async () => {
      theme.disabled = true;
      try { await themeCommand('select',{scope:'popup',name:theme.value}); }
      catch (error) { wordNotice(error.message); }
      finally { theme.disabled = false; }
    };
  }).catch(error => wordNotice(error.message));
}

function showPopupSettings(values, dictionaries) {
  closeSettings();
  setPopupPreferences(values);
  const area=createAppPage('UkiYomi','popup');
  const page = document.createElement('div');
  page.className = 'reading-stats dictionary-settings-dashboard';
  area.append(page);
  const heading = document.createElement('header');
  heading.className = 'stats-section-head popup-heading';
  const back = document.createElement('button');
  back.type = 'button';
  back.title = 'Back to Dictionaries';
  back.setAttribute('aria-label',back.title);
  back.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 12H4m7-7-7 7 7 7"/></svg>';
  back.onclick = () => app.dictionaries();
  const title = document.createElement('h2');
  title.textContent = 'UkiYomi';
  heading.append(back, title);
  const card = parent => {
    const surface = document.createElement('section');
    surface.className = 'stats-surface';
    parent.append(surface);
    return surface;
  };
  const section = (parent, title, key) => {
    const group = makeSettingsSection(title,key);
    group.className='metadata-selector';
    if (!Object.hasOwn(settingsSectionState,key)) group.open=true;
    parent.append(group);
    return group;
  };
  page.append(heading);
  const scanning = section(card(page),'Scanning','popup-scanning');
  const scanGrid = document.createElement('div');
  scanGrid.className = 'popup-scan-grid';
  scanning.append(scanGrid);
  const columns = document.createElement('div');
  columns.className = 'dictionary-settings-columns';
  page.append(columns);
  const terms = section(card(columns),'Dictionaries','popup-terms');
  const sources = card(columns);
  sources.classList.add('dictionary-source-settings');
  let group = scanGrid;
  function save(key,value){
    scannerConfig[key]=value;
    area.querySelector('.popup-sample')?.refresh();
    app.popup_preference(key,JSON.stringify(value));
  }
  function row(title,key,type,min,max){
    const label=document.createElement('label');label.className='settings-row settings-'+type;
    const caption=document.createElement('span');caption.textContent=title;label.append(caption);
    const input=document.createElement('input');input.type=type;input.value=values[key]??'';input.checked=!!values[key];input.id='popup-'+key;
    if(type==='color')connectColorPicker(input,'popup');
    if(min!==undefined){input.min=min;input.max=max;}
    input.onchange=()=>{if(!input.checkValidity())return;save(key,type==='checkbox'?input.checked:['number','range'].includes(type)?Number(input.value):input.value);};
    label.append(input);
    if(type==='range'){
      const output=document.createElement('span');
      const unit=key==='image_blur'?'px':'%';
      output.textContent=input.value+unit;
      input.oninput=()=>{output.textContent=input.value+unit;save(key,Number(input.value));};
      input.onchange=null;
      label.append(output);
    }
    group.append(label);
    return input;
  }
  row('Enable hover scanning','enabled','checkbox');
  const hotkeyRow=document.createElement('div');hotkeyRow.className='settings-row';
  const hotkeyLabel=document.createElement('span');hotkeyLabel.textContent='Scan input';
  const hotkeyButtons=document.createElement('div');hotkeyButtons.className='settings-source-buttons';
  const record=document.createElement('button');record.id='popup-hotkey-record';
  const clear=document.createElement('button');clear.textContent='Clear';
  const display=()=>{record.textContent=scannerConfig.scan_hotkey?.length?scannerConfig.scan_hotkey.map(key=>key.replace('Control','Ctrl').replace(/^Key/,'').replace(/^Digit/,'').replace('Mouse0','Left mouse').replace('Mouse1','Middle mouse').replace('Mouse2','Right mouse').replace('Mouse3','Mouse back').replace('Mouse4','Mouse forward')).join(' + '):'Hover';};
  display();
  record.onclick=()=>{
    cancelScanHotkeyCapture();scanHotkeyListening=true;record.textContent='Press a key or mouse button…';
    let captured=[];
    const normalized=event=>['Shift','Control','Alt','Meta'].includes(event.key)?event.key:event.code;
    const cleanup=()=>{document.removeEventListener('keydown',down,true);document.removeEventListener('keyup',up,true);document.removeEventListener('mousedown',mouse,true);document.removeEventListener('contextmenu',block,true);window.removeEventListener('blur',cancel);scanHotkeyListening=false;display();};
    const cancel=()=>cleanup();
    const commit=()=>{save('scan_hotkey',captured);cleanup();};
    const down=event=>{
      event.preventDefault();event.stopImmediatePropagation();
      if(event.key==='Escape'){cleanup();return;}
      captured=['Control','Alt','Shift','Meta'].filter(key=>event.getModifierState(key));
      const key=normalized(event);if(!captured.includes(key))captured.push(key);
      if(!['Shift','Control','Alt','Meta'].includes(key))commit();
    };
    const block=event=>{event.preventDefault();event.stopImmediatePropagation();};
    const mouse=event=>{block(event);captured=['Control','Alt','Shift','Meta'].filter(key=>event.getModifierState(key));captured.push('Mouse'+event.button);const button=event.button;const followup=next=>{if(next.button===button)block(next);};for(const type of ['click','auxclick','mouseup','contextmenu'])document.addEventListener(type,followup,true);setTimeout(()=>{for(const type of ['click','auxclick','mouseup','contextmenu'])document.removeEventListener(type,followup,true);},500);commit();};
    const up=event=>{event.preventDefault();event.stopImmediatePropagation();if(captured.length)commit();};
    cancelScanHotkeyCapture=cleanup;
    document.addEventListener('keydown',down,true);document.addEventListener('keyup',up,true);document.addEventListener('mousedown',mouse,true);document.addEventListener('contextmenu',block,true);window.addEventListener('blur',cancel);
  };
  clear.onclick=()=>{cancelScanHotkeyCapture();save('scan_hotkey',[]);display();};
  hotkeyButtons.append(record,clear);hotkeyRow.append(hotkeyLabel,hotkeyButtons);group.append(hotkeyRow);
  row('Scan delay (ms)','scan_delay','number',0,2000);row('Scan length (characters)','scan_length','number',1,48);
  appendMetadataSelectors(sources,values,dictionaries,'',save);
  appendCharacterSelectors(sources,values,dictionaries,false);
  group=section(sources,'Appearance','popup-popup');
  row('Match dictionary background','match_pane','checkbox');
  row('Background color','background_color','color');
  row('Background opacity','opacity','range',0,100);
  row('Image dimming','image_dim','range',0,100);
  row('Match main blur','follow_blur','checkbox');
  row('Image blur','image_blur','range',0,40);
  row('Width (px)','popup_width','number',280,1200);
  row('Height (px)','popup_height','number',180,1000);
  const list=document.createElement('div');
  list.id='popup-dictionary-list';
  terms.append(list);
  const order=new Map((values.dictionary_order||[]).map((path,index)=>[path,index]));
  const words=dictionaries.filter(isWordDictionary).sort((a,b)=>(order.get(a.path)??order.size)-(order.get(b.path)??order.size));
  dictionaryBulkActions(terms,'popup-terms',words.length,enabled=>setPopupSources(terms,words.map(item=>item.path),enabled));
  if (!words.length) {
    const empty=document.createElement('p');
    empty.className='settings-intro';
    empty.textContent='Add a dictionary in Dictionaries to use it here.';
    list.append(empty);
  }
  const persistOrder=()=>save('dictionary_order',[...list.children].map(row=>row.dataset.path)
    .concat(dictionaries.filter(item=>!isWordDictionary(item)).map(item=>item.path)));
  for(const dictionary of words){
    const row=document.createElement('div');row.className='settings-row popup-dictionary-row';row.dataset.path=dictionary.path;
    const label=document.createElement('label');label.className='popup-dictionary-label';
    const name=document.createElement('span');name.textContent=dictionary.title;
    const input=document.createElement('input');input.type='checkbox';input.checked=!values.disabled_paths.includes(dictionary.path);
    input.dataset.popupSource=dictionary.path;
    input.onchange=()=>setPopupSources(terms,[dictionary.path],input.checked);
    label.append(name,input);row.append(label);
    const moves=document.createElement('div');moves.className='popup-order-buttons';
    appendDictionaryMoves(moves,list,row,dictionary.title,persistOrder);
    row.append(moves);list.append(row);
    enableDictionaryDragging(list,row,persistOrder);
  }
  setupPopupAppearance(area,values,save);
}

function updateDictionaryGroupControls(groups, error='') {
  document.getElementById('dictionary-group-controls')?.updateGroups(groups,error);
}

function dictionaryGroupControls() {
  const card = document.createElement('section');
  card.id = 'dictionary-group-controls';
  card.className = 'stats-surface';
  card.innerHTML = `<div class="dictionary-group-bar"><label for="dictionary-group">Dictionary preset</label>
    <button type="button" id="dictionary-group" aria-controls="dictionary-presets" aria-expanded="false"
      aria-haspopup="dialog"><span></span>${dictionaryIcon('down')}</button>
    <div id="dictionary-presets" popover="auto" role="dialog" aria-label="Dictionary presets"></div>
    <div class="dictionary-group-actions">
      <button type="button" data-save>Save</button><button type="button" data-revert hidden>Revert</button>
      <button type="button" data-new>New preset…</button>
    </div>
    <span role="status"></span></div>
    <form class="dictionary-group-form" hidden><span></span>
    <input aria-label="Preset name" placeholder="Preset name" maxlength="80" autocomplete="off" required>
    <button type="submit">Create preset</button><button type="button" data-cancel>Cancel</button></form>`;
  const picker = card.querySelector('#dictionary-group');
  const menu = card.querySelector('#dictionary-presets');
  const form = card.querySelector('form');
  const input = form.querySelector('input');
  const submit = form.querySelector('[type=submit]');
  const status = card.querySelector('[role=status]');
  const save = card.querySelector('[data-save]');
  const revert = card.querySelector('[data-revert]');
  const send = (action, value) => app.dictionary_action(action, JSON.stringify(value));
  let mode, editing;
  function closeForm() {
    mode = editing = null;
    form.hidden = true;
    input.value = '';
    picker.focus({preventScroll:true});
  }
  function edit(action,name='') {
    menu.hidePopover();
    editing = name;
    mode = action;
    const remove = action==='remove';
    status.textContent = '';
    form.hidden = false;
    form.querySelector('span').textContent = remove ? 'Remove “'+name+'”?' : '';
    input.hidden = input.disabled = remove;
    input.value = name;
    submit.textContent = remove ? 'Remove preset' : action==='rename' ? 'Rename' : 'Create preset';
    if (remove) form.querySelector('[data-cancel]').focus();
    else { input.focus(); input.select(); }
  }
  function presetRow(name,groups) {
    const row = document.createElement('div');
    const option = document.createElement('button');
    option.type = 'button';
    option.value = name;
    option.dataset.preset = name;
    option.textContent = dictionaryPresetLabel(name,groups);
    option.setAttribute('aria-pressed',String(name===groups.selected));
    option.onclick = () => {
      menu.hidePopover();
      closeForm();
      if (name!==groups.selected) send('group_select',name);
    };
    row.append(option);
    for (const [action,label] of [['rename','Rename'],['remove','Remove']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset[action] = name;
      button.title = button.ariaLabel = label+' '+name;
      button.innerHTML = dictionaryIcon(action);
      if (action==='remove' && groups.names.length===1) {
        button.disabled = true;
        button.title = 'Keep at least one preset';
      }
      button.onclick = () => edit(action,name);
      row.append(button);
    }
    return row;
  }
  card.updateGroups = (groups,error) => {
    picker.value = groups.selected;
    picker.querySelector('span').textContent = dictionaryPresetLabel(groups.selected,groups);
    picker.title = picker.textContent;
    menu.replaceChildren(...groups.names.map(name=>presetRow(name,groups)));
    save.disabled = !groups.dirty;
    revert.hidden = !groups.dirty;
    status.textContent = error;
    if (!error && submit.disabled) closeForm();
    submit.disabled = false;
  };
  menu.ontoggle = () => picker.setAttribute('aria-expanded',String(menu.matches(':popover-open')));
  picker.onclick = () => {
    if (menu.matches(':popover-open')) { menu.hidePopover(); return; }
    const box = picker.getBoundingClientRect();
    menu.style.minWidth = box.width+'px';
    menu.showPopover();
    menu.style.left = Math.max(5,Math.min(box.left,innerWidth-menu.offsetWidth-5))+'px';
    menu.style.top = Math.max(5,box.bottom+menu.offsetHeight+10<=innerHeight ? box.bottom+4 : box.top-menu.offsetHeight-4)+'px';
    menu.querySelector('[aria-pressed=true]')?.focus({preventScroll:true});
  };
  picker.onkeydown = event=>{
    if (['ArrowUp','ArrowDown'].includes(event.key)) { event.preventDefault(); picker.click(); }
  };
  menu.onkeydown = event=>{
    if (!['ArrowUp','ArrowDown','Home','End'].includes(event.key)) return;
    const options = [...menu.querySelectorAll('[data-preset]')];
    const index = options.indexOf(event.target.closest('div').firstElementChild);
    const next = event.key==='Home' ? 0 : event.key==='End' ? options.length-1 :
      (index+(event.key==='ArrowUp'?-1:1)+options.length)%options.length;
    event.preventDefault();
    options[next].focus();
  };
  save.onclick = () => { save.disabled = true; send('group_overwrite',picker.value); };
  revert.onclick = () => send('group_select',picker.value);
  card.querySelector('[data-new]').onclick = () => edit('create');
  form.querySelector('[data-cancel]').onclick = closeForm;
  form.onkeydown = event => {
    if (event.key==='Escape') { event.preventDefault();event.stopPropagation();closeForm(); }
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (!mode || submit.disabled || (mode!=='remove' && !input.value.trim())) return;
    submit.disabled = true;
    const name = input.value.trim();
    if (mode==='rename') send('group_rename',{previous:editing,name});
    else if (mode==='remove') send('group_remove',editing);
    else send('group_save',name);
  };
  return card;
}

function showDictionarySettings(values,dictionaries,notice='',groups={names:['Main'],selected:'Main'}) {
  closeSettings();
  const area=createAppPage('Dictionaries','dictionaries');
  const page = document.createElement('div');page.className = 'reading-stats dictionary-settings-dashboard';area.append(page);
  const heading = document.createElement('header');heading.className = 'stats-section-head';
  const title=document.createElement('h2');title.textContent='Dictionaries';heading.append(title);
  const card = dictionaryGroupControls();
  const tools = document.createElement('div');
  tools.className = 'dictionary-tools';
  const toolGroup = label => {
    const group = document.createElement('div');
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', label);
    tools.append(group);
    return group;
  };
  const imports = toolGroup('Add dictionaries');
  const navigation = toolGroup('Dictionary settings');
  function tool(parent, id, icon, label, action) {
    const button = document.createElement('button');
    button.type = 'button';
    button.id = 'dictionary-' + id;
    button.innerHTML = dictionaryIcon(icon);
    button.append(label);
    button.onclick = action;
    parent.append(button);
  }
  tool(imports, 'add', 'add', 'Add ZIPs', () => app.dictionary_action('add','null'));
  tool(imports, 'download', 'download', 'Download', openDownloadDialog);
  tool(imports, 'import', 'import', 'Import from Yomitan', () => openCollectionDialog());
  tool(navigation, 'popup-settings', 'popup', 'UkiYomi', () => app.popup_settings());
  tool(navigation, 'collapse-settings', 'collapse', 'Collapse defaults', () => app.collapse_settings());
  card.prepend(tools);
  page.append(heading, card);
  const status=document.createElement('p');status.className='settings-intro';status.id='dictionary-import-status';status.textContent=notice;status.hidden=!notice||notice==='Ready';status.setAttribute('role','status');page.append(status);
  updateDictionaryGroupControls(groups);
  const columns = document.createElement('div');columns.className='dictionary-settings-columns';page.append(columns);
  const terms = document.createElement('section');terms.className='stats-surface';columns.append(terms);
  const termGroup = makeSettingsSection('Dictionaries','dictionary-main-terms');
  termGroup.className='metadata-selector';terms.append(termGroup);
  const sources = document.createElement('section');sources.className='stats-surface dictionary-source-settings';columns.append(sources);
  const content = makeSettingsSection('Entry content','dictionary-entry-content');
  content.className = 'metadata-selector';
  for (const [key,title] of [['entry_images','Images'],['entry_links','Links to entries'],['web_links','Web links']]) {
    const row=document.createElement('label');
    row.className='settings-row';
    const input=document.createElement('input');
    input.type='checkbox';
    input.id='dictionary-'+key;
    input.checked=values[key]!==false;
    input.onchange=()=>app.popup_preference(key,JSON.stringify(input.checked));
    row.append(title,input);
    content.append(row);
  }
  sources.append(content);
  appendMetadataSelectors(sources,values,dictionaries,'main_', (key,value)=>app.popup_preference(key,JSON.stringify(value)));
  appendCharacterSelectors(sources,values,dictionaries,true);
  const list=document.createElement('div');list.id='main-dictionary-list';termGroup.append(list);
  const members = dictionaries.filter(isWordDictionary);
  dictionaryBulkActions(termGroup, 'terms', members.length,
    enabled => app.dictionary_action('all',JSON.stringify(enabled)));
  const persist = () => persistDictionaryOrder(list, members, dictionaries);
  for(const dictionary of members){
    const row=document.createElement('div');row.className='settings-row popup-dictionary-row';row.dataset.id=dictionary.id;row.draggable=true;
    const label=document.createElement('label');label.className='popup-dictionary-label';
    const name=document.createElement('span');name.textContent=dictionary.title;name.title=dictionary.path;
    const input=document.createElement('input');input.type='checkbox';input.checked=dictionary.enabled;input.setAttribute('aria-label','Enable '+dictionary.title);
    input.onchange=()=>app.dictionary_action('toggle',JSON.stringify({id:dictionary.id,enabled:input.checked}));label.append(name,input);row.append(label);
    const buttons=document.createElement('div');buttons.className='popup-order-buttons';
    appendDictionaryMoves(buttons,list,row,dictionary.title,persist);
    const remove=document.createElement('button');remove.innerHTML=dictionaryIcon('remove');remove.title='Remove dictionary';remove.setAttribute('aria-label','Remove '+dictionary.title);remove.onclick=()=>app.dictionary_action('remove',JSON.stringify(dictionary.id));buttons.append(remove);
    row.append(buttons);list.append(row);
    enableDictionaryDragging(list,row,persist);
  }
  appendAudioSettings(page,navigation,area);
}

function showCollapseSettings(values,dictionaries) {
  closeSettings();
  const area=createAppPage('Collapsed by default','collapse-defaults');
  const back=document.createElement('button');back.textContent='← Dictionaries';back.onclick=()=>app.dictionaries();
  const navigation=document.createElement('div');navigation.className='settings-navigation';navigation.append(back);area.append(navigation);
  const heading=document.createElement('h2');heading.textContent='Collapsed by default';area.append(heading);
  const selected=new Set(values.main_collapsed_paths||[]);
  const candidates=dictionaries.filter(isWordDictionary);
  for(const [key,title,enabled] of [['in-use','In use',true],['other','Other dictionaries',false]]){
    const members=candidates.filter(dictionary=>!!dictionary.enabled===enabled);
    if(!enabled&&!members.length)continue;
    const section=document.createElement('section');section.dataset.collapseGroup=key;
    const label=document.createElement('h3');label.textContent=title;section.append(label);
    for(const dictionary of members){
      const row=document.createElement('label');row.className='settings-row';row.dataset.collapsePath=dictionary.path;
      const name=document.createElement('span');name.textContent=dictionary.title;
      const input=document.createElement('input');input.type='checkbox';input.checked=selected.has(dictionary.path);input.setAttribute('aria-label','Collapse '+dictionary.title+' by default');
      input.onchange=()=>{if(input.checked)selected.add(dictionary.path);else selected.delete(dictionary.path);app.popup_preference('main_collapsed_paths',JSON.stringify([...selected]));};
      row.append(name,input);section.append(row);
    }
    area.append(section);
  }
}
function updateDictionarySettings(values,dictionaries,notice,groups) {
  const collapseArea=document.querySelector('#inline-settings[data-page=collapse-defaults]');
  if(collapseArea){const scroll=collapseArea.scrollTop;showCollapseSettings(values,dictionaries);document.getElementById('inline-settings').scrollTop=scroll;return;}
  const area=document.querySelector('#inline-settings[data-page=dictionaries]');if(!area)return;
  const scroll=area.scrollTop;const expanded=[...area.querySelectorAll('details')].map(group=>group.open);
  showDictionarySettings(values,dictionaries,notice,groups);
  const next=document.getElementById('inline-settings');next.querySelectorAll('details').forEach((group,index)=>group.open=expanded[index]??true);next.scrollTop=scroll;
}
