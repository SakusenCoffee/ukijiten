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

function openDownloadDialog() {
  if (document.getElementById('dictionary-downloads')) return;
  const dialog = document.createElement('dialog');
  dialog.id = 'dictionary-downloads';
  dialog.setAttribute('aria-labelledby', 'download-title');
  dialog.innerHTML = `
    <div class="download-head">
      <h2 id="download-title">Download dictionaries</h2>
      <button data-refresh>Refresh</button>
      <button data-close aria-label="Close">×</button>
    </div>
    <div class="download-filters">
      <label>Word language<select data-source></select></label>
      <label>Definitions in<select data-target></select></label>
    </div>
    <div class="download-progress"><span role="status"></span><button data-cancel hidden>Cancel</button></div>
    <div class="download-list"></div>
    <small data-errors></small>`;
  const element = selector => dialog.querySelector(selector);
  const source = element('[data-source]'), target = element('[data-target]');
  const list = element('.download-list');
  const action = (verb,key='') => app.download_action(verb,key);
  const languages = new Intl.DisplayNames(['en'], {type:'language'});
  function fill(select, codes, value) {
    if (select.dataset.codes !== codes.join(',')) {
      const options = codes.map(code => {
        let name;
        try { name = languages.of(code); } catch { name = code; }
        return new Option(name, code);
      });
      select.replaceChildren(...options.sort((a,b) => a.text.localeCompare(b.text)));
      select.dataset.codes = codes.join(',');
    }
    select.value = value;
    select.disabled = !codes.length;
  }
  let sequence = 0, previousRows;
  dialog.update = () => {
    const token = ++sequence;
    app.download_catalog(source.value || 'ja', target.value || 'en', response => {
      if (!dialog.open || token !== sequence) return;
      const state = JSON.parse(response);
      fill(source, state.sources, state.source);
      fill(target, state.targets, state.target);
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
  dialog.update();
  action('refresh');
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
    <p>In your browser, open Yomitan settings → Backup → Export Dictionary Collection.</p>
    <div class="collection-actions"><button data-choose>Choose JSON…</button><button data-latest hidden>Latest export</button><small data-file></small></div>
    <div class="collection-actions" data-bulk hidden>
      <strong data-count></strong><button data-all>All</button><button data-none>None</button>
    </div>
    <div class="collection-list" hidden></div>
    <small data-duplicates hidden>Installed dictionaries will be kept. Only new titles will be added.</small>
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
      get('[data-duplicates]').hidden = !state.rows.some(row => row.installed);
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
