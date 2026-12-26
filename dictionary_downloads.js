// The dictionary settings page refreshes during indexing. Keep this dialog
// outside that page so the user's language pair and scroll position survive.
function dictionaryTransferOpen() {
  const selector = 'dialog[data-dictionary-transfer][open]';
  if (document.querySelector(selector)) return true;
  for (const frame of document.querySelectorAll('.lookup-view-frame')) {
    if (frame.contentDocument?.querySelector(selector)) return true;
  }
  return false;
}

function showDictionaryTransfer(dialog) {
  // The desktop file chooser can temporarily deactivate the app. Keep the
  // import list and progress up until the user closes the dialog.
  dialog.dataset.dictionaryTransfer = '';
  dialog.onclose = () => {
    dialog.remove();
    window.top.scheduleFade?.();
  };
  document.body.append(dialog);
  dialog.showModal();
  window.top.showPanel?.();
}

// These come first whenever a release is available. Keep the rest in
// English alphabetical order so unfamiliar scripts are easy to find.
const commonDictionaryLanguages = ['ja','en','zh','ko','es','fr','de','it','pt','ru','ar'];
const dictionaryLanguageNames = new Map();
// ICU folds cmn into zh and can return only codes for some WTY languages.
// In this catalog they are separate archives, with different coverage.
const dictionaryLanguageAliases = {
  zh:['中文','Chinese'], cmn:['官话','Mandarin Chinese'], yue:['粵語','Cantonese'],
  ady:['адыгабзэ','Adyghe'], afb:['خليجي','Gulf Arabic'], aii:['ܣܘܪܝܬ','Assyrian Neo-Aramaic'],
  ajp:['شامي جنوبي','South Levantine Arabic'], apc:['شامي شمالي','North Levantine Arabic'],
  ang:['Ænglisc','Old English'], arz:['مصرى','Egyptian Arabic'], bcl:['Bikol Central','Central Bikol'],
  cim:['Zimbrisch','Cimbrian'], cop:['ⲙⲉⲧⲣⲉⲙⲛ̀ⲭⲏⲙⲓ','Coptic'], crh:['qırımtatarca','Crimean Tatar'],
  csb:['kaszëbsczi','Kashubian'], cu:['словѣньскъ','Old Church Slavonic'],
  dum:['Middelnederlands','Middle Dutch'], enm:['Middle English'], frm:['moyen français','Middle French'],
  fro:['ancien français','Old French'], goh:['Althochdeutsch','Old High German'],
  got:['𐌲𐌿𐍄𐌹𐍃𐌺','Gothic'], grc:['Ἀρχαία Ἑλληνική','Ancient Greek'], izh:['ižoran keel','Ingrian'],
  kix:['Khiamniungan','Khiamniungan Naga'], kmr:['Kurmancî','Northern Kurdish'],
  la:['Latina','Latin'], liv:['Līvõ kēļ','Livonian'], lld:['Ladin'], lzz:['Lazuri','Laz'],
  nah:['Nāhuatl','Classical Nahuatl'], non:['Norrœna','Old Norse'], nrf:['Normaund','Norman'],
  nv:['Diné bizaad','Navajo'], oj:['Anishinaabemowin','Ojibwe'], ota:['لسان عثمانى','Ottoman Turkish'],
  pdt:['Plautdietsch'], pi:['पालि','Pali'], rsk:['руски','Pannonian Rusyn'], rup:['armãneashti','Aromanian'],
  sga:['Goídelc','Old Irish'], sh:['srpskohrvatski / српскохрватски','Serbo-Croatian'],
  simple:['Simple English'], syc:['ܣܘܪܝܝܐ','Classical Syriac'], tl:['Tagalog'], tok:['toki pona','Toki Pona'],
  unm:['Lënapei èlixsuwakàn','Unami'], vot:['vađđa ceeli','Votic'], xcl:['Գրաբար','Classical Armenian'],
  'gem-pro':['Proto-Germanic'], 'gmw-pro':['Proto-West Germanic'], 'sla-pro':['Proto-Slavic'],
  'urj-fin-pro':['Proto-Finnic'], 'zlw-ocs':['staročeština','Old Czech'], 'zlw-opl':['staropolski','Old Polish'],
};


function dictionaryLanguage(code) {
  if (dictionaryLanguageNames.has(code)) return dictionaryLanguageNames.get(code);
  const special = Object.hasOwn(dictionaryLanguageAliases,code) ? dictionaryLanguageAliases[code] : null;
  let [native, english] = special || [];
  if (!special) {
    try {
      const options = {type:'language', fallback:'none'};
      english = new Intl.DisplayNames(['en'],options).of(code);
      if (Intl.DisplayNames.supportedLocalesOf([code]).length) {
        native = new Intl.DisplayNames([code],options).of(code);
      }
    } catch { /* Some historical and reconstructed language codes are not BCP 47. */ }
  }
  const order = commonDictionaryLanguages.indexOf(code);
  const result = {name:native || english || code, english:english || native || code,
                  rank:order < 0 ? commonDictionaryLanguages.length : order};
  dictionaryLanguageNames.set(code, result);
  return result;
}

function fillDictionaryLanguages(select, codes, value) {
  if (select.dataset.codes !== codes.join(',')) {
    const sorted = codes.map(code => ({code,...dictionaryLanguage(code)}))
      .sort((a,b) => a.rank-b.rank || a.english.localeCompare(b.english,'en'));
    select.replaceChildren(...sorted.map(({code,name,english}) => {
      const different = name.toLowerCase() !== english.toLowerCase();
      const option = new Option(different ? name+' ('+english+')' : name, code);
      option.dir = 'auto';
      return option;
    }));
    select.dataset.codes = codes.join(',');
  }
  if (select.value !== value) select.value = value;
  select.disabled = !codes.length;
}

function openDownloadDialog() {
  if (document.getElementById('dictionary-downloads')) return;
  const dialog = document.createElement('dialog');
  dialog.id = 'dictionary-downloads';
  dialog.setAttribute('aria-labelledby', 'download-title');
  dialog.innerHTML = `
    <div class="download-head">
      <h2 id="download-title">Download dictionaries</h2>
      <button data-refresh disabled>Refresh</button>
      <button data-close aria-label="Close">×</button>
    </div>
    <div class="download-filters">
      <label>Word language<select data-source disabled></select></label>
      <label>Definitions in<select data-target disabled></select></label>
    </div>
    <div class="download-progress"><span role="status">Loading…</span><button data-cancel hidden>Cancel</button></div>
    <div class="download-list"></div>
    <small data-errors></small>`;
  const element = selector => dialog.querySelector(selector);
  const source = element('[data-source]'), target = element('[data-target]');
  const list = element('.download-list');
  const action = (verb,key='') => app.download_action(verb,key);
  let sequence = 0, previousRows;
  dialog.update = () => {
    const token = ++sequence;
    app.download_catalog(source.value || 'ja', target.value || 'en', response => {
      if (!dialog.open || token !== sequence) return;
      const state = JSON.parse(response);
      fillDictionaryLanguages(source, state.sources, state.source);
      fillDictionaryLanguages(target, state.targets, state.target);
      element('[role=status]').textContent = state.message;
      element('[data-refresh]').disabled = !!state.phase;
      element('[data-cancel]').hidden = state.phase !== 'downloading';
      element('[data-errors]').textContent = state.unavailable.length ? 'Unavailable · ' + state.unavailable.join(', ') : '';
      const signature = JSON.stringify(state.rows);
      if (signature !== previousRows) {
        previousRows = signature;
        list.replaceChildren();
        for (const item of state.rows) {
          const row = document.createElement('div');
          const title = document.createElement('strong');
          title.textContent = item.name;
          const meta = document.createElement('small');
          meta.textContent = item.version+' · '+item.size;
          const credit = document.createElement('button');
          credit.className = 'download-license';
          credit.textContent = item.credit+' · CC BY-SA 4.0 ↗';
          credit.onclick = () => action('credits', item.key);
          const install = document.createElement('button');
          install.textContent = item.latest ? 'Installed' : item.installed ? 'Update' : 'Download';
          install.dataset.install = item.key;
          install.dataset.latest = item.latest;
          install.onclick = () => action('install', item.key);
          row.append(title, meta, credit, install);
          list.append(row);
        }
      }
      for (const button of list.querySelectorAll('[data-install]')) {
        button.disabled = !!state.phase || button.dataset.latest === 'true';
      }
    });
  };
  source.onchange = target.onchange = dialog.update;
  element('[data-refresh]').onclick = () => action('refresh');
  element('[data-cancel]').onclick = () => action('cancel');
  element('[data-close]').onclick = () => dialog.close();
  showDictionaryTransfer(dialog);
  // Paint the dialog before starting the first catalog request and building
  // the language lists. Reopening during a download still needs its state.
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (!dialog.open) return;
    action('refresh');
    dialog.update();
  }));
}

function updateDownloadDialog() {
  document.getElementById('dictionary-downloads')?.update();
}

function openCollectionDialog() {
  if (document.getElementById('dictionary-collection')) return;
  const dialog = document.createElement('dialog');
  dialog.id = 'dictionary-collection';
  dialog.setAttribute('aria-labelledby','collection-title');
  dialog.innerHTML = `
    <div class="download-head">
      <h2 id="collection-title">Import from Yomitan</h2>
      <button data-close aria-label="Close">×</button>
    </div>
    <div class="collection-actions"><button data-choose>Choose JSON…</button><button data-latest hidden>Latest export</button><small data-file></small></div>
    <div class="collection-actions" data-bulk hidden>
      <strong data-count></strong><button data-all>All</button><button data-none>None</button>
    </div>
    <div class="collection-list" hidden></div>
    <div class="collection-actions"><span role="status"></span><button data-cancel hidden>Cancel</button>
      <button data-import hidden>Import selected</button></div>`;
  const get = selector => dialog.querySelector(selector);
  const list = get('.collection-list');
  const action = (verb, selected=[]) => app.collection_action(verb,JSON.stringify(selected));
  const inputs = () => [...list.querySelectorAll('input')];
  const selected = () => inputs().filter(input => input.checked && !input.disabled);
  const counts = () => {
    const count = selected().length;
    get('[data-count]').textContent = count+' of '+list.querySelectorAll('input:enabled').length+' selected';
    get('[data-import]').disabled = !count;
  };
  let sequence = 0, previous;
  dialog.update = () => {
    const token = ++sequence;
    app.collection_state(response => {
      if (!dialog.open || token !== sequence) return;
      const state = JSON.parse(response);
      const busy = !!state.phase;
      for (const key of ['choose','latest','all','none']) get('[data-'+key+']').disabled = busy;
      get('[data-cancel]').hidden = !busy;
      get('[data-latest]').hidden = !state.latest || state.latest===state.file;
      get('[data-latest]').title = state.latest;
      get('[data-file]').textContent = state.file;
      get('[role=status]').textContent = state.message;
      get('[data-bulk]').hidden = list.hidden = !state.rows.length;
      get('[data-import]').hidden = busy || !state.rows.length;
      const signature = JSON.stringify([state.file,state.rows]);
      if (signature !== previous) {
        previous = signature;
        const rows = document.createDocumentFragment();
        for (const item of state.rows) {
          const row = document.createElement('label'), input = document.createElement('input');
          input.type = 'checkbox';
          input.checked = true;
          input.value = item.title;
          input.dataset.installed = String(item.installed);
          const name = document.createElement('span'), version = document.createElement('small');
          name.textContent = item.title;
          version.textContent = item.installed ? 'Installed' : item.version;
          row.append(input,name,version);
          rows.append(row);
        }
        list.replaceChildren(rows);
      }
      for (const input of inputs()) input.disabled = busy || input.dataset.installed === 'true';
      counts();
      get('[data-bulk]').hidden ||= busy;
    });
  };
  list.onchange = counts;
  for (const key of ['choose','latest','cancel']) get('[data-'+key+']').onclick = () => action(key);
  for (const key of ['all','none']) get('[data-'+key+']').onclick = () => {
    for (const input of inputs()) if (!input.disabled) input.checked = key === 'all';
    counts();
  };
  get('[data-import]').onclick = () => {
    get('[data-import]').disabled = true;
    action('import',selected().map(input => input.value));
  };
  get('[data-close]').onclick = () => dialog.close();
  showDictionaryTransfer(dialog);
  action('open');
  dialog.update();
}

function updateCollectionDialog() {
  document.getElementById('dictionary-collection')?.update();
}
