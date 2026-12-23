// Inline styles stay out of page markup and iframe source, including literal closing tags.
let currentThemeStyles = {base:'', main:'', popup:''};
let lastAvatarCSS = '', themeResizeTimer;
function themeCommand(action, args = {}) {
  return new Promise((resolve,reject) => {
    app.theme_command(action, JSON.stringify(args), raw => {
      const data = JSON.parse(raw);
      if (data.error) reject(new Error(data.error));
      else resolve(data);
    });
  });
}

function cssImageURL(value) {
  const match = /^url\(\s*(["']?)(.*?)\1\s*\)$/i.exec(value);
  return match ? match[2] : '';
}

function syncAvatarCSS() {
  const style = getComputedStyle(document.documentElement);
  const background = cssImageURL(style.getPropertyValue('--dictionary-image').trim());
  if (background !== cssBackground) {
    cssBackground = background;
    setPaneBackground(configuredBackground);
  }
  const values = {};
  for (const prop of ['image','x','y','blur','opacity','radius','mirror-x','mirror-y','fit','background-color','background-opacity']) {
    const css = style.getPropertyValue('--avatar-' + prop).trim();
    if (css) values[prop] = prop === 'image' ? cssImageURL(css) : css;
  }
  const payload = JSON.stringify(values);
  if (payload !== lastAvatarCSS) app.avatar_css(payload);
  lastAvatarCSS = payload;
}

// The navbar and search panes share one document. Rebase root selectors in
// the dictionary stylesheet without touching strings, URLs or declarations.
function rebaseThemeRules(rules, dictionary) {
  for (const rule of rules) {
    if (rule instanceof CSSStyleRule) {
      const roots = dictionary ? /(^|,\s*)(?:html\s+body|html|body|:root)(?=[\s.#:[>,]|$)/g : /(^|,\s*)(?:html|:root)(?=[\s.#:[>,]|$)/g;
      const selector = rule.selectorText.replace(roots,'$1:scope');
      if (selector !== rule.selectorText) rule.selectorText = selector;
    } else if (rule.cssRules) rebaseThemeRules(rule.cssRules,dictionary);
  }
}
function applyThemeStyles(styles, popup = false) {
  currentThemeStyles = styles;
  const target = '(#lookup-area, .settings-font-example, .recording-menu, .search-history-popup, #back-to-top)';
  const separate = !popup && styles.dictionary !== undefined;
  const base = popup ? styles.popupBase ?? styles.base : styles.base;
  const layers = [
    ['theme', separate && base ? '@scope (:root) to '+target+' {\n'+base+'\n}' : base],
    ['dictionary', separate && styles.dictionary ? '@scope '+target+' {\n'+styles.dictionary+'\n}' : ''],
    ['custom', popup ? styles.popup : styles.main]
  ];
  for (const [name, css] of layers) {
    let node = document.head.querySelector('[data-ukijiten-style="' + name + '"]');
    if (!css) { node?.remove(); continue; }
    if (!node) {
      node = document.createElement('style');
      node.dataset.ukijitenStyle = name;
      document.head.append(node);
    }
    if (css !== node.textContent) {
      node.textContent = css;
      if (separate && name !== 'custom') rebaseThemeRules(node.sheet.cssRules,name === 'dictionary');
    }
  }
  // Re-enabling a theme always puts its CSS before the personal overrides.
  const custom = document.head.querySelector('[data-ukijiten-style="custom"]');
  if (custom && document.head.lastElementChild !== custom) document.head.append(custom);
  if (!popup) document.querySelector('.popup-sample')?.refresh();
  if (!popup && typeof syncThemeColorControl === 'function') syncThemeColorControl();
  if (popup || window.parent !== window) return;
  syncAvatarCSS();
  if (typeof paintNavbarColors === 'function') paintNavbarColors();
  for (const frame of document.querySelectorAll('.lookup-view-frame')) frame.contentWindow.applyThemeStyles?.(styles);
}

function connectThemes(popup = false) {
  const apply = styles => applyThemeStyles(styles, popup);
  app.theme_changed.connect(raw => {
    apply(JSON.parse(raw));
    document.querySelector('.theme-quick')?._reload?.();
    for (const frame of document.querySelectorAll('.lookup-view-frame')) frame.contentDocument?.querySelector('.theme-quick')?._reload?.();
  });
  themeCommand('styles').then(apply).catch(error => wordNotice(error.message));
  if (!popup) addEventListener('resize', () => {
    const usesImageCSS = /--(avatar-|dictionary-image)/;
    if (![currentThemeStyles.base, currentThemeStyles.main].some(css => usesImageCSS.test(css))) return;
    clearTimeout(themeResizeTimer);
    themeResizeTimer = setTimeout(syncAvatarCSS, 100);
  }, {passive:true});
}

function appendThemeSettings(area) {
  const section = makeSettingsSection('Themes','main-themes');
  section.insertAdjacentHTML('beforeend', `
    <div class="controls-row theme-quick">
      <div class="theme-scope" role="group" aria-label="Edit CSS">
        <div class="theme-picker"><button data-scope="source">Main</button><select aria-label="Main theme"></select></div>
        <div class="theme-picker"><button data-scope="dictionary">Dictionary</button><select aria-label="Dictionary theme"></select></div>
        <div class="theme-picker"><button data-scope="popup">Lookup popup</button><select aria-label="Lookup popup theme"></select></div>
      </div>
      <button class="theme-reset" title="Restore Main and disable custom CSS (Ctrl+Alt+0)">Reset</button>
      <button data-do="remove" hidden>Delete theme</button>
    </div>
    <div class="theme-editor">
      <textarea class="theme-code" aria-label="Theme CSS" wrap="off" spellcheck="false" autocorrect="off" autocapitalize="off"></textarea>
      <div class="controls-row theme-actions">
        <button data-do="apply">Apply CSS</button>
        <button data-do="save">Save as theme</button>
        <div class="theme-name" hidden>
          <input type="text" aria-label="Theme name" placeholder="Theme name" maxlength="80">
          <button data-do="confirm" aria-label="Save theme" title="Save theme">✓</button>
          <button data-do="cancel" aria-label="Cancel" title="Cancel">×</button>
        </div>
        <button data-do="revert">Revert edits</button>
        <span class="theme-feedback" role="status"></span>
      </div>
      <details class="theme-layers"><summary>Extra CSS</summary>
        <div class="controls-row">
          <label><input type="checkbox" class="theme-enabled">Use extra CSS</label>
          <label><input type="checkbox" class="theme-override">Replace themes</label>
        </div>
        <label>Entire window<textarea data-extra="main" class="theme-extra" spellcheck="false"></textarea></label>
        <label>Lookup popup<textarea data-extra="popup" class="theme-extra" spellcheck="false"></textarea></label>
      </details>
      <details class="theme-help"><summary>CSS examples and shortcuts</summary>
        <p>Click a section name to edit its CSS. Match main follows the main theme until you edit that section.</p>
        <p>Ctrl+Enter applies changes. Ctrl+Alt+0 restores Main and disables extra CSS. Saved themes are kept.</p>
        <p>Use <code>#toolbar</code> and <code>#inline-settings</code> in Main, <code>.searchbar</code> and <code>.entry</code> in Dictionary, and <code>#content article</code> in Lookup popup.</p>
        <p>Use absolute local file paths in Main. Removing these rules restores the images from Settings.</p><pre>:root {
  --avatar-image: url("file:///path/to/avatar.png");
  --dictionary-image: url("file:///path/to/background.jpg");
  --avatar-opacity: 90%;
  --avatar-radius: 20px;
  --avatar-blur: 0px;
  --avatar-x: 0%;
  --avatar-y: 0%;
  --avatar-fit: contain;
  --avatar-mirror-x: false;
  --avatar-background-color: #243955;
  --avatar-background-opacity: 15%;
}</pre>
      </details>
    </div>`);
  area.append(section);
  const get = selector => section.querySelector(selector);
  // The settings page moves the quick row above the collapsible editor.
  const quick = get('.theme-quick');
  const pickers = [...quick.querySelectorAll('[data-scope]')];
  const extras = [...section.querySelectorAll('[data-extra]')];
  const remove = get('[data-do=remove]'), reset = get('.theme-reset');
  const enabled = get('.theme-enabled'), override = get('.theme-override');
  const code = get('.theme-code'), editor = get('.theme-editor');
  const save = get('[data-do=save]'), naming = get('.theme-name'), name = naming.querySelector('input');
  const editActions = [...editor.querySelectorAll('[data-do]:not([data-do=cancel])')];
  const feedback = text => get('.theme-feedback').textContent = text;
  let scope = 'source', state, draft, confirm = '', pending = false, revision = 0;
  quick.inert = editor.inert = true;

  function syncEditActions() {
    const base = state.current;
    const changed = ['source','main','popup','enabled','override'].some(key => draft[key] !== base[key]) ||
      ['dictionary','popup'].some(key => draft.views[key]?.source !== base.views?.[key]?.source);
    for (const button of editActions) button.disabled = pending || !changed;
    if (!changed && !naming.hidden) setNaming(false);
    return changed;
  }
  function showEditor() {
    const source = draft.views[scope]?.source ?? draft.source;
    if (code.value !== source) code.value = source;
    code.placeholder = scope === 'popup' ? '#content article {\n  line-height: 1.7;\n}' : '.entry h3 {\n  color: #a1decf;\n}';
    for (const el of pickers) {
      el.setAttribute('aria-pressed', String(el.dataset.scope === scope));
      if (el.dataset.scope === scope) code.setAttribute('aria-label', el.textContent);
    }
    enabled.checked = draft.enabled;
    override.checked = draft.override;
    override.disabled = !enabled.checked;
    return syncEditActions();
  }
  function setNaming(on) {
    naming.hidden = !on;
    save.hidden = on;
    confirm = '';
    if (on) {
      name.value = state.active;
      name.focus();
      name.select();
    }
  }
  function readState(next,keepDrafts=false) {
    const old = state?.current, edits = draft;
    state = next;
    draft = structuredClone(state.current);
    draft.views ||= {};
    if (keepDrafts && edits) {
      for (const key of ['source','main','popup','enabled','override']) {
        if ((key!=='source' || scope!==key) && old[key]!==edits[key]) draft[key]=edits[key];
      }
      for (const [key,view] of Object.entries(edits.views)) {
        if (key!==scope && old.views?.[key]?.source!==view.source) draft.views[key]=view;
      }
    }
    for (const input of extras) input.value = draft[input.dataset.extra];
    for (const button of pickers) {
      const key = button.dataset.scope;
      const theme = button.nextElementSibling;
      theme.replaceChildren(...Object.entries(state.themes).map(([id,title])=>new Option(title,id)));
      if (key!=='source') theme.prepend(new Option('Match main','follow'));
      if (state.presets.length) {
        const group = document.createElement('optgroup');
        group.label = 'Saved themes';
        for (const title of state.presets) group.append(new Option(title, 'user/' + title));
        theme.append(group);
      }
      const view = key==='source' ? draft : draft.views[key];
      const preset = key==='source' ? state.active : view?.preset;
      theme.value = state.presets.includes(preset) ? 'user/'+preset : view?.selected || 'follow';
    }
    remove.hidden = !state.active;
    remove.textContent = 'Delete theme';
    setNaming(false);
    showEditor();
    editor.inert = quick.inert = false;
  }
  function revealEditor() {
    if (!section.open) quick.parentElement.querySelector('.settings-preview-heading')?.click();
  }
  const report = error => feedback(error.message);
  quick._reload = async () => {
    if (pending) return;
    const request = ++revision;
    try {
      const next = await themeCommand('state');
      if (request !== revision) return;
      scope = 'source';
      readState(next);
      feedback('');
    } catch (error) { report(error); }
  };
  quick._reload();
  async function change(action, id = '') {
    const request = ++revision;
    pending = true;
    editor.inert = quick.inert = true;
    syncEditActions();
    try {
      const values = action === 'save' || action === 'apply' ? draft : undefined;
      const next = await themeCommand(action, {name:id, values, scope});
      if (request !== revision) return;
      if (action==='reset' || action==='remove') scope = 'source';
      readState(next,action==='select');
      feedback(({save:'Saved',remove:'Deleted',apply:'Applied',reset:'Main restored'})[action] || '');
    } catch (error) {
      if (action !== 'apply' && action !== 'save') readState(state,true);
      revealEditor();
      report(error);
    } finally {
      if (request === revision) {
        pending = editor.inert = quick.inert = false;
        syncEditActions();
      }
    }
  }
  function edited() {
    if (scope==='source') draft.source = code.value;
    else if (!state.current.views?.[scope] && code.value === draft.source) {
      delete draft.views[scope];
      pickers.find(el=>el.dataset.scope===scope).nextElementSibling.value = 'follow';
    }
    else {
      if (!draft.views[scope]) {
        draft.views[scope] = {selected:draft.selected};
        pickers.find(el=>el.dataset.scope===scope).nextElementSibling.value = draft.selected;
      }
      draft.views[scope].source = code.value;
    }
    confirm = '';
    feedback(showEditor() ? 'Unapplied changes' : '');
  }
  for (const button of pickers) {
    const theme = button.nextElementSibling;
    button.onclick = () => {
      scope = button.dataset.scope;
      revealEditor();
      showEditor();
    };
    theme.onchange = () => {
      const id = theme.value;
      scope = button.dataset.scope;
      revealEditor();
      if (scope==='source' && id.startsWith('user/')) change('load',id.slice(5));
      else change('select',id);
    };
  }
  for (const input of extras) input.oninput = () => {
    draft[input.dataset.extra] = input.value;
    draft.enabled = extras.some(el => el.value !== state.current[el.dataset.extra]) || state.current.enabled;
    feedback(showEditor() ? 'Unapplied changes' : '');
  };
  reset.onclick = () => change('reset');
  remove.onclick = () => {
    if (confirm !== 'delete') {
      confirm = 'delete';
      remove.textContent = 'Confirm delete';
      return;
    }
    change('remove', state.active);
  };
  remove.onblur = () => {
    if (confirm === 'delete') confirm = '';
    remove.textContent = 'Delete theme';
  };
  for (const input of [enabled,override]) input.onchange = () => {
    draft.enabled = enabled.checked;
    draft.override = override.checked;
    feedback(showEditor() ? 'Unapplied changes' : '');
  };
  code.oninput = edited;
  code.onkeydown = event => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      get('[data-do=apply]').click();
    } else if (event.key === 'Tab' && !event.shiftKey) {
      event.preventDefault();
      code.setRangeText('  ',code.selectionStart,code.selectionEnd,'end');
      edited();
    }
  };
  name.oninput = () => { confirm = ''; feedback(''); };
  name.onkeydown = event => {
    if (event.isComposing || !['Enter','Escape'].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    get(event.key === 'Enter' ? '[data-do=confirm]' : '[data-do=cancel]').click();
  };
  editor.onclick = async event => {
    const button = event.target.closest('button');
    if (!button) return;
    const action = button.dataset.do;
    if (action === 'apply') return change(action);
    if (action === 'save') { setNaming(true); feedback(''); }
    if (action === 'cancel') { setNaming(false); feedback(''); save.focus(); }
    if (action === 'confirm') {
      const title = name.value.trim();
      if (!title) { name.focus(); return feedback('Enter a name.'); }
      if (state.presets.includes(title) && confirm !== 'save/' + title) {
        confirm = 'save/' + title;
        return feedback('Click ✓ again to overwrite this theme.');
      }
      return change('save', title);
    }
    if (action === 'revert') { readState(state); feedback('Restored'); }
  };
}
