// General preferences are an app page, independent of the per-deck preset editor.
// Anki supplies the translated labels, platform choices and saved values.
function ankiSettingsPage(root, send) {
  const tabs = ['appearance','review','editing','syncing','backups','services','experiments'];
  const byId = id => root.querySelector('#anki-pref-'+id);
  let page, language, current = 'appearance', showHelp = false;
  const fields = new Map(), panels = new Map(), buttons = new Map();
  const create = (parent, tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    parent.append(node);
    return node;
  };
  function button(parent, key, label, click) {
    const b = create(parent,'button','',label);
    b.type = 'button';
    b.id = 'anki-pref-'+key;
    b.onclick = click;
    return b;
  }
  function note(parent, text, key) {
    const node = create(parent,'p','anki-pref-note',text);
    if (key) node.id = 'anki-pref-'+key;
    return node;
  }
  function group(parent, title) {
    const section = create(parent,'section','anki-pref-group');
    create(section,'h3','',page.labels[title] || title);
    return section;
  }
  function tab(name, focus=false) {
    current = name;
    for (const [key, panel] of panels) {
      const b = buttons.get(key);
      b.setAttribute('aria-selected',String(key === name));
      b.tabIndex = key === name ? 0 : -1;
      panel.hidden = key !== name;
    }
    if (focus) buttons.get(name).focus({preventScroll:true});
    byId('body').scrollTop = 0;
    byId('help').textContent = helpText[name];
  }
  const helpText = {
    appearance:'Language and video driver changes take effect when UkiAnki restarts. Light and dark modes control card templates. Your dictionary theme supplies the colors.',
    review:'Scheduling follows the collection when you sync. With two answer buttons, Fail is Again and Pass is Good. A timebox of zero lets you study without a time limit.',
    editing:'The default search runs within the deck you browse. Pasting preferences apply in Anki’s editor. Dictionary mining uses the deck and fields selected in Dictionaries.',
    syncing:'The UkiAnki collection in this profile is separate from Anki Desktop. Sync your other devices before switching between them. Sign out before changing servers.',
    backups:'Anki backs up this profile locally. Keep a separate copy of your collection media. Syncing alone cannot recover a deleted collection.',
    services:'AnkiHub is a separate service. The account you connect here belongs to this Ukijiten profile.',
    experiments:'Experimental features may change or disappear with an Anki update. Restart UkiAnki to use a new editor setting.'
  };
  function field(parent, key, options={}) {
    const value = page.values[key];
    const choices = page.choices[key];
    const toggle = !choices && typeof value === 'boolean';
    const type = choices ? 'select' : toggle ? 'checkbox' : typeof value === 'number' ? 'number' : 'text';
    const label = create(parent, 'label', 'anki-pref-row anki-pref-'+type);
    const caption = page.labels[key] || options.label || key;
    const title = create(label, 'span','anki-pref-caption',caption);
    if (options.compact) {
      title.hidden = true;
      label.classList.add('anki-pref-compact');
    }
    const control = create(label, choices ? 'select' : 'input');
    control.dataset.pref = key;
    control.setAttribute('aria-label',caption);
    fields.set(key, control);
    if (choices) {
      for (const [v, text] of choices) control.add(new Option(text, String(v)));
    } else {
      control.type = type;
      if (toggle) control.setAttribute('role','switch');
      if (type === 'number') {
        [control.min,control.max] = page.limits[key];
        control.required = true;
      }
      if (type === 'text') {
        control.autocomplete = 'off';
        control.spellcheck = false;
        control.maxLength = key.startsWith('answer') ? 64 : 4096;
      }
    }
    if (options.placeholder) control.placeholder = options.placeholder;
    if (options.unit) create(label, 'span', 'anki-pref-unit', options.unit);
    if (options.stacked) label.classList.add('anki-pref-stacked');
    if (options.hint) label.title = options.hint;
    control.onchange = () => {
      if (!control.checkValidity()) {
        control.value = page.values[key];
        return;
      }
      const input = toggle ? control.checked : choices ? choices[control.selectedIndex][0] :
                    type === 'number' ? control.valueAsNumber : control.value;
      if (input === page.values[key]) return;
      page.values[key] = input;
      if (['language','videoDriver','svelteEditor','programUpdates','addonUpdates'].includes(key)) {
        byId('restart').hidden = false;
      }
      if (key === 'fullSync') byId('direction').hidden = !input;
      if (key === 'hideTop' || key === 'hideBottom') setVisibility();
      send('preference', {name:key, value:input});
    };
    control.onkeydown = event => {
      if ((type === 'number' || type === 'text') && event.key === 'Enter' && !event.isComposing) {
        event.preventDefault();
        control.blur();
      }
    };
    return control;
  }
  function appear(left, right) {
    let g = group(left,'general');
    field(g,'language');
    field(g,'videoDriver');
    g = group(left,'updates');
    field(g,'programUpdates');
    field(g,'addonUpdates');
    note(g,'','updates');
    g = group(right,'interface');
    field(g,'theme');
    if (page.choices.style) field(g,'style');
    field(g,'uiScale',{unit:'%'});
    button(g,'resetWindows',page.labels.resetWindows,()=>send('resetWindows'));
    g = group(right,'distractions');
    for (const key of ['hideTop','hideBottom']) {
      const row = create(g, 'div','anki-pref-hide');
      field(row,key);
      field(row,key+'Mode',{compact:true,label:page.labels[key]+' · When'});
    }
    field(g,'reduceMotion');
    field(g,'minimalist');
  }
  function review(left,right) {
    let g = group(left,'scheduler');
    page.choices.rollover = Array.from({length:24},(_,hour)=>[hour,String(hour).padStart(2,'0')+':00']);
    field(g,'rollover',{hint:'The start of your study day syncs with the collection.'});
    field(g,'learnAhead',{unit:'min'});
    field(g,'timeLimit',{unit:'min',hint:'Zero turns off time limits.'});
    g = group(left,'answerKeys');
    field(g,'fourButtons',{label:'Four answer buttons'});
    const keys = create(g,'div','anki-pref-keys');
    for (let i=1; i<=4; i++) field(keys,'answer'+i,{placeholder:'Off'});
    note(g,'Fail uses Again. Pass uses Good.','binary');
    note(g,ankiCommandKey+'+Z undoes the last review. '+ankiCommandKey+'+Shift+Z redoes it.');
    g = group(right,'review');
    for (const key of ['playButtons','interrupt','remaining','intervals','spaceRates','latex']) field(g,key);
    const details = create(g, 'details', 'anki-pref-schemes');
    create(details,'summary','',page.labels.urlSchemes);
    field(details,'urlSchemes',{compact:true,placeholder:'mailto tel'});
    note(details,'Separate schemes with spaces. This updates Anki’s list of trusted links. The review pane keeps external navigation blocked.');
  }
  function editing(left,right) {
    let g = group(left,'editing');
    field(g,'pastePng');
    field(g,'pastePlain');
    field(g,'currentDeck',{stacked:true});
    g = group(right,'browsing');
    field(g,'defaultSearch',{stacked:true,placeholder:'deck:current'});
    field(g,'ignoreAccents');
  }
  function account(parent, kind) {
    const box = create(parent,'div','anki-pref-account');
    create(box,'span').id = 'anki-pref-'+kind+'-name';
    button(box,kind,'',()=> {
      const connected = kind === 'hub' ? page.hubConnected : root.dataset.connected === 'true';
      if (!connected) send(kind === 'hub' ? 'ankihub' : 'sync');
      else byId(kind+'-confirm').hidden = false;
    });
    const confirmation = create(parent,'div','anki-pref-confirm');
    confirmation.hidden = true;
    confirmation.id = 'anki-pref-'+kind+'-confirm';
    note(confirmation,kind === 'hub' ? 'Sign out of AnkiHub?' : 'Sign out of AnkiWeb? Your decks stay on this device.');
    const actions = create(confirmation,'div','anki-pref-actions');
    button(actions,kind+'-cancel','Cancel',()=>{confirmation.hidden=true;});
    button(actions,kind+'-logout',page.labels.logout,()=>{
      confirmation.hidden=true;
      send(kind === 'hub' ? 'ankihub' : 'logout');
    });
  }
  function syncing(left,right) {
    let g = group(left,'syncOptions');
    for (const key of ['syncMedia','autoSync','periodicMedia','fullSync']) field(g,key);
    note(g,'A full sync replaces one copy of your collection. Anki will ask which copy to keep.','direction');
    field(g,'timeout',{unit:'s'});
    const log = create(g,'details','anki-pref-log');
    create(log,'summary','',page.labels.mediaLog);
    note(log,'','progress');
    button(log,'abort','Stop media sync',()=>send('abortMedia'));
    g = group(right,'account');
    account(g,'web');
    note(g,'Sync decks, reviews and scheduling with your other devices.');
    field(g,'syncUrl',{stacked:true,placeholder:'https://',hint:'Leave empty for AnkiWeb.'});
    note(g,'Leave blank to use AnkiWeb. Sign out before changing servers.','server-note');
  }
  function backups(left,right) {
    const g = group(left,'backups');
    field(g,'backupMinutes');
    for (const key of ['dailyBackups','weeklyBackups','monthlyBackups']) field(g,key);
    const info = group(right,'Collection backups');
    note(info,'Anki keeps recent backups, then uses the daily, weekly and monthly limits for older copies.');
    note(info,page.labels.backupNote);
  }
  function services(left) {
    const g = group(left,'AnkiHub');
    account(g,'hub');
    note(g,'Connect your AnkiHub account for collaborative decks. Some features require an AnkiHub subscription or add-on.');
    note(g,'AnkiHub is an independent service.');
  }
  function experiments(left) {
    const g = group(left,'experiments');
    field(g,'svelteEditor',{label:'Svelte note editor'});
    note(g,'Use the experimental note editor in Anki. Hold Shift when opening the editor to switch for one session.');
    note(g,'Experimental features can change or stop working and may affect add-ons.');
  }
  function build() {
    const restart = byId('restart')?.hidden ?? true;
    fields.clear();
    buttons.clear();
    panels.clear();
    root.replaceChildren();
    const nav = create(root,'div','anki-pref-tabs');
    nav.setAttribute('role','tablist');
    nav.setAttribute('aria-label','UkiAnki settings');
    const body = create(root,'div','anki-pref-body');
    body.id = 'anki-pref-body';
    note(body,'','help').hidden = !showHelp;
    note(body,'Some changes take effect the next time UkiAnki starts.','restart').hidden = restart;
    const builders = {appearance:appear,review,editing,syncing,backups,services,experiments};
    for (const name of tabs) {
      const b = button(nav,'tab-'+name,page.labels[name],()=>tab(name));
      b.dataset.tab = name;
      b.setAttribute('role','tab');
      b.setAttribute('aria-controls','anki-pref-panel-'+name);
      b.onkeydown = event=>{
        const index = tabs.indexOf(name);
        const target = {Home:0,End:tabs.length-1,ArrowLeft:(index+tabs.length-1)%tabs.length,
                        ArrowRight:(index+1)%tabs.length}[event.key];
        if (target === undefined) return;
        event.preventDefault();
        tab(tabs[target],true);
      };
      buttons.set(name,b);
      const panel = create(body,'div','anki-pref-panel');
      panel.setAttribute('role','tabpanel');
      panel.id = 'anki-pref-panel-'+name;
      panel.setAttribute('aria-labelledby',b.id);
      panels.set(name,panel);
      const left = create(panel,'div','anki-pref-column');
      const right = create(panel,'div','anki-pref-column');
      builders[name](left,right);
      if (!right.childElementCount) {
        right.remove();
        panel.classList.add('anki-pref-single');
      }
    }
    tab(current);
  }
  function setVisibility() {
    for (const key of ['hideTop','hideBottom']) {
      fields.get(key+'Mode').closest('label').hidden = !fields.get(key).checked;
    }
    byId('binary').hidden = fields.get('fourButtons').checked;
    byId('direction').hidden = !fields.get('fullSync').checked;
  }
  function media(state) {
    if (!page) return;
    byId('progress').textContent = state.media || page.mediaLog || 'No media sync activity yet.';
    byId('abort').hidden = !state.media;
    byId('web').disabled = !!state.media || (state.busy && !state.saving);
    fields.get('syncUrl').disabled = !!state.media || state.connected || (state.busy && !state.saving);
  }
  function display(state) {
    const data = state.settingsPage;
    root.hidden = !data || state.prompt;
    if (!data) {
      if (state.mode !== 'settings' && page) {
        root.replaceChildren();
        fields.clear();
        buttons.clear();
        panels.clear();
        language = page = null;
      }
      return;
    }
    page = data;
    // Wait for translated strings from the private Anki process. The
    // optimistic state already has the new language and the old labels.
    if (!language || (!state.saving && language !== page.values.language)) {
      language = page.values.language;
      build();
    }
    root.dataset.connected = String(state.connected);
    byId('updates').textContent = page.updateNotices.join(' ');
    byId('updates').hidden = !page.updateNotices.length;
    const disabled = state.busy && !state.saving;
    for (const [key, control] of fields) {
      const val = page.values[key];
      if (control.type === 'checkbox') control.checked = val;
      else if (control !== document.activeElement && control.value !== String(val)) control.value = val;
      control.disabled = disabled;
    }
    for (const kind of ['web','hub']) {
      const connected = kind === 'hub' ? page.hubConnected : state.connected;
      const user = kind === 'hub' ? page.hubUser : page.user;
      byId(kind+'-name').textContent = connected ? user || 'Signed in' : 'Signed out';
      byId(kind).textContent = connected ? page.labels.logout : page.labels.login;
      if (!connected) byId(kind+'-confirm').hidden = true;
    }
    setVisibility();
    media(state);
  }
  function help() {
    showHelp = !showHelp;
    byId('help').hidden = !showHelp;
    byId('body').scrollTop = 0;
    return showHelp;
  }
  return {display,media,help};
}
