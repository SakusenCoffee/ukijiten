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

function applyThemeStyles(styles, popup = false) {
  currentThemeStyles = styles;
  for (const [name, css] of [['theme', styles.base], ['custom', popup ? styles.popup : styles.main]]) {
    let node = document.head.querySelector('[data-ukijiten-style="' + name + '"]');
    if (!css) { node?.remove(); continue; }
    if (!node) {
      node = document.createElement('style');
      node.dataset.ukijitenStyle = name;
      document.head.append(node);
    }
    if (css !== node.textContent) node.textContent = css;
  }
  // Re-enabling a theme always puts its CSS before the personal overrides.
  const custom = document.head.querySelector('[data-ukijiten-style="custom"]');
  if (custom && document.head.lastElementChild !== custom) document.head.append(custom);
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
      <label class="theme-picker">Theme<select aria-label="Theme"></select></label>
      <button class="theme-reset" title="Restore Main and disable custom CSS (Ctrl+Alt+0)">Reset</button>
      <button data-do="remove" hidden>Delete theme</button>
    </div>
    <div class="theme-editor">
      <div class="controls-row theme-tools">
        <div class="theme-scope" role="group" aria-label="Edit CSS">
          <button data-scope="source" aria-pressed="true">Theme CSS</button>
          <button data-scope="main" aria-pressed="false">Dictionary</button>
          <button data-scope="popup" aria-pressed="false">Lookup popup</button>
        </div>
        <div class="theme-images">
          <button data-do="background">Background image…</button>
          <button data-do="avatar">Avatar image…</button>
        </div>
      </div>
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
      <div class="controls-row theme-layers">
        <label title="Apply the Dictionary and Lookup popup tabs after the theme CSS"><input type="checkbox" class="theme-enabled">Use extra CSS</label>
        <label title="Use only the Dictionary and Lookup popup tabs"><input type="checkbox" class="theme-override">Replace theme</label>
      </div>
      <details class="theme-help"><summary>CSS examples and shortcuts</summary>
        <div class="controls-row theme-examples"></div>
        <p>Theme CSS applies to both views. Dictionary and Lookup popup each add rules for one view. Replace theme skips the Theme CSS tab.</p>
        <p>Ctrl+Enter applies changes. Ctrl+Alt+0 restores Main and disables extra CSS. Saved themes are kept.</p>
        <p>Use <code>#toolbar</code>, <code>.entry</code>, <code>#inline-settings</code> and <code>#pane-background</code> for the main view. Use <code>#content article</code> and <code>#popup-background</code> for dictionary lookups.</p><p>The side pane reads these properties from <code>:root</code>.</p><pre>:root {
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
  const quick = get('.theme-quick'), theme = get('.theme-picker select');
  const remove = get('[data-do=remove]'), reset = get('.theme-reset');
  const enabled = get('.theme-enabled'), override = get('.theme-override');
  const code = get('.theme-code'), editor = get('.theme-editor');
  const save = get('[data-do=save]'), naming = get('.theme-name'), name = naming.querySelector('input');
  const feedback = text => get('.theme-feedback').textContent = text;
  let scope = 'source', state, draft, confirm = '', pending = false, revision = 0;
  quick.inert = editor.inert = true;

  function showEditor() {
    if (code.value !== draft[scope]) code.value = draft[scope];
    code.placeholder = scope === 'popup' ? '#content article {\n  line-height: 1.7;\n}' : '.entry h3 {\n  color: #a1decf;\n}';
    for (const el of editor.querySelectorAll('[data-scope]')) {
      el.setAttribute('aria-pressed', String(el.dataset.scope === scope));
      if (el.dataset.scope === scope) code.setAttribute('aria-label', el.textContent);
    }
    get('[data-do=avatar]').hidden = scope === 'popup';
    get('.theme-layers').hidden = scope === 'source' && !draft.main && !draft.popup && !draft.override;
    enabled.checked = draft.enabled;
    override.checked = draft.override;
    override.disabled = !enabled.checked;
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
  function readState(next) {
    state = next;
    draft = {...state.current};
    theme.replaceChildren(...Object.entries(state.themes).map(([key, title]) => new Option(title, key)));
    if (state.presets.length) {
      const group = document.createElement('optgroup');
      group.label = 'Saved themes';
      for (const title of state.presets) group.append(new Option(title, 'user/' + title));
      theme.append(group);
    }
    theme.value = state.active ? 'user/' + state.active : draft.selected;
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
    try {
      const values = action === 'save' || action === 'apply' ? draft : undefined;
      const next = await themeCommand(action, {name:id, values});
      if (request !== revision) return;
      if (!values) scope = 'source';
      readState(next);
      feedback(({save:'Saved',remove:'Deleted',apply:'Applied',reset:'Main restored'})[action] || '');
    } catch (error) {
      theme.value = state.active ? 'user/' + state.active : state.current.selected;
      revealEditor();
      report(error);
    } finally {
      if (request === revision) pending = false;
    }
  }
  function edited() {
    draft[scope] = code.value;
    if (scope !== 'source') draft.enabled = true;
    showEditor();
    confirm = '';
    feedback('Unapplied changes');
  }
  function appendCSS(css) {
    code.value = [code.value.trimEnd(),css].filter(Boolean).join('\n\n');
    edited();
    code.focus({preventScroll:true});
    code.setSelectionRange(code.value.length,code.value.length);
    code.scrollTop = code.scrollHeight;
  }
  theme.onchange = () => {
    const id = theme.value;
    revealEditor();
    if (id.startsWith('user/')) change('load', id.slice(5));
    else change('select', id);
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
    showEditor();
    feedback('Unapplied changes');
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
  get('.theme-help').ontoggle = event => {
    const examples = get('.theme-examples');
    if (!event.target.open || examples.childElementCount) return;
    for (const [key, title] of Object.entries(state.samples)) {
      const button = document.createElement('button');
      button.dataset.sample = key;
      button.textContent = title;
      examples.append(button);
    }
  };
  editor.onclick = async event => {
    const button = event.target.closest('button');
    if (!button) return;
    const action = button.dataset.do;
    if (button.dataset.scope) { scope = button.dataset.scope; showEditor(); return; }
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
    if (button.dataset.sample) {
      try { appendCSS((await themeCommand('sample', {name:button.dataset.sample})).css); }
      catch (error) { report(error); }
    }
    if (action === 'background' || action === 'avatar') {
      app.choose_css_image(url => {
        if (!url) return;
        const image = 'url(' + JSON.stringify(url) + ')';
        appendCSS(action === 'avatar' ? ':root { --avatar-image: ' + image + '; }' :
          scope === 'popup' ? '#popup-background { background-image: ' + image + ' !important; }' :
          ':root { --dictionary-image: ' + image + '; }');
      });
    }
  };
}
