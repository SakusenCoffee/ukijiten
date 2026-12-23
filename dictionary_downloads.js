// The dictionary settings page refreshes during indexing. Keep this dialog
// outside that page so the user's language pair and scroll position survive.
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
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
  dialog.update();
  action('refresh');
}

function updateDownloadDialog() {
  document.getElementById('dictionary-downloads')?.update();
}
