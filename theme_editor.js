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
    if (!/--(avatar-|dictionary-image)/.test(currentThemeStyles.main)) return;
    clearTimeout(themeResizeTimer);
    themeResizeTimer = setTimeout(syncAvatarCSS, 100);
  }, {passive:true});
}

function appendThemeSettings(area) {
  const section = makeSettingsSection('Themes','main-themes');
  section.insertAdjacentHTML('beforeend',
    '<div class="controls-row theme-quick"><label class="theme-picker">Theme<select aria-label="Theme"></select></label>' +
    '<label><input type="checkbox" class="theme-enabled">Custom CSS</label>' +
    '<label><input type="checkbox" class="theme-override">Replace theme</label>' +
    '<button class="theme-reset" title="Restore Main and disable custom CSS (Ctrl+Alt+0)">Reset</button></div>' +
    '<div class="theme-editor">' +
    '<div class="controls-row theme-presets"><select aria-label="CSS presets"></select>' +
    '<button data-do="load">Load</button><button data-do="remove">Delete</button>' +
    '<input type="text" aria-label="Preset name" placeholder="Preset name" maxlength="80">' +
    '<button data-do="save">Save preset</button></div>' +
    '<div class="controls-row theme-scope"><button data-scope="main" aria-pressed="true">Dictionary</button>' +
    '<button data-scope="popup" aria-pressed="false">Lookup popup</button>' +
    '<button data-do="copy">Edit theme CSS</button><button data-do="background">Background image…</button>' +
    '<button data-do="avatar">Avatar image…</button></div>' +
    '<textarea class="theme-code" aria-label="Custom CSS" wrap="off" spellcheck="false" autocorrect="off" autocapitalize="off"></textarea>' +
    '<div class="controls-row"><button data-do="apply">Apply CSS</button><button data-do="revert">Revert edits</button>' +
    '<button data-do="clear">Clear editor</button><span class="theme-feedback" role="status"></span></div>' +
    '<details class="theme-help"><summary>Selectors and shortcuts</summary>' +
    '<p>Use <code>#toolbar</code>, <code>.entry</code>, <code>#inline-settings</code> and <code>#pane-background</code> for the main view. ' +
    'Use <code>#content article</code> and <code>#popup-background</code> for dictionary lookups.</p>' +
    '<p>The side pane reads these properties from <code>:root</code>.</p>' +
    '<pre>:root {\n  --avatar-opacity: 90%;\n  --avatar-radius: 20px;\n  --avatar-blur: 0px;\n  --avatar-x: 0%;\n  --avatar-y: 0%;\n  --avatar-fit: contain;\n  --avatar-mirror-x: false;\n  --avatar-background-color: #243955;\n  --avatar-background-opacity: 15%;\n}</pre>' +
    '<p>Ctrl+Enter applies CSS. Ctrl+Alt+0 restores Main and disables custom CSS. Your presets are kept.</p></details></div>');
  area.append(section);
  const get = selector => section.querySelector(selector);
  const quick = get('.theme-quick'), theme = get('.theme-picker select');
  const enabled = get('.theme-enabled'), override = get('.theme-override'), reset = get('.theme-reset');
  const presets = get('.theme-presets select'), name = get('.theme-presets input');
  const remove = get('[data-do=remove]'), code = get('.theme-code'), editor = get('.theme-editor');
  const feedback = text => get('.theme-feedback').textContent = text;
  let scope = 'main', state, draft = {main:'',popup:''}, dirty = false, confirm = '';
  quick.inert = editor.inert = true;

  function showEditor() {
    code.value = draft[scope];
    code.placeholder = scope === 'main' ? '.entry h3 {\n  color: #a1decf;\n}' : '#content article {\n  line-height: 1.7;\n}';
    for (const el of editor.querySelectorAll('[data-scope]')) el.setAttribute('aria-pressed', String(el.dataset.scope === scope));
    get('[data-do=avatar]').hidden = scope !== 'main';
  }
  function readState(next, preserve = false) {
    state = next;
    const current = state.current;
    if (!preserve) {
      dirty = false;
      draft = {main:current.main, popup:current.popup};
      showEditor();
    }
    theme.replaceChildren(...Object.entries(state.themes).map(([key, title]) => new Option(title, key)));
    theme.value = current.selected;
    enabled.checked = current.enabled;
    override.checked = current.override;
    override.disabled = !enabled.checked;
    const selected = presets.value;
    presets.replaceChildren();
    for (const [group, entries] of [['My presets', state.presets.map(n => ['user/' + n,n])],
                                    ['Examples', Object.entries(state.samples)]]) {
      if (!entries.length) continue;
      const list = document.createElement('optgroup');
      list.label = group;
      for (const [id, title] of entries) list.append(new Option(title, id));
      presets.append(list);
    }
    if ([...presets.options].some(o => o.value === selected)) presets.value = selected;
    remove.disabled = !presets.value.startsWith('user/');
    editor.inert = quick.inert = false;
  }
  const report = error => feedback(error.message);
  const reload = () => themeCommand('state').then(next => readState(next, dirty)).catch(report);
  // Tie the refresh callback to the editor itself. Detached split panes stay collectible.
  quick._reload = reload;
  reload();
  function values(useDraft) {
    return {...state.current, ...(useDraft ? draft : {}), selected:theme.value,
            enabled:enabled.checked, override:override.checked};
  }
  async function change(action, useDraft = false, id = '') {
    try {
      const next = await themeCommand(action, {name:id, values:values(useDraft)});
      readState(next, !useDraft && action !== 'load');
      if (action === 'save') presets.value = 'user/' + id;
      remove.disabled = !presets.value.startsWith('user/');
      feedback(({load:'Loaded',save:'Saved',remove:'Deleted',apply:'Applied',reset:'Main restored'})[action] || '');
    } catch (error) { report(error); }
  }
  function edited() {
    draft[scope] = code.value;
    dirty = true;
    confirm = '';
    feedback('Unsaved changes');
  }
  function confirmSecond(key, hint) {
    if (confirm === key) { confirm = ''; return true; }
    confirm = key;
    feedback(hint);
    return false;
  }
  for (const input of [theme,enabled,override]) input.onchange = () => change('apply');
  reset.onclick = () => change('reset');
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
  presets.onchange = () => {
    confirm = '';
    name.value = presets.value.startsWith('user/') ? presets.value.slice(5) : '';
    remove.disabled = !presets.value.startsWith('user/');
    feedback('');
  };
  editor.onclick = async event => {
    const button = event.target.closest('button');
    if (!button) return;
    const action = button.dataset.do, id = presets.value;
    if (button.dataset.scope) { scope = button.dataset.scope; showEditor(); return; }
    try {
      if (action === 'apply' || action === 'save') {
        const title = name.value.trim();
        if (action === 'save' && !title) { name.focus(); return feedback('Enter a name.'); }
        if (action === 'save' && state.presets.includes(title) && !confirmSecond('save/' + title, 'Click Save preset again to overwrite.')) return;
        enabled.checked = true;
        await change(action, true, title);
      } else if (action === 'remove' && id.startsWith('user/')) {
        if (confirmSecond('remove/' + id, 'Click Delete again to remove this preset.')) await change('remove', false, id.slice(5));
      } else if (action === 'revert') {
        readState(state);
        feedback('Restored');
      } else if (action === 'clear') {
        code.value = '';
        edited();
      } else if (action === 'load' && id.startsWith('user/')) {
        if (dirty && !confirmSecond(id, 'Click Load again to discard unsaved edits.')) return;
        await change('load', true, id.slice(5));
        name.value = id.slice(5);
      } else if (action === 'load' || action === 'copy') {
        const source = action === 'copy';
        if (source && theme.value === 'main') return feedback('Main uses the default styles.');
        const result = await themeCommand(source ? 'source' : 'sample', {name:source ? theme.value : id});
        if (source) {
          if (dirty && code.value && !confirmSecond('copy', 'Click again to replace the current draft.')) return;
          code.value = result.css;
          override.checked = true;
        } else code.value = [code.value,result.css].filter(Boolean).join('\n\n');
        enabled.checked = true;
        override.disabled = false;
        edited();
        code.focus({preventScroll:true});
      } else if (action === 'background' || action === 'avatar') {
        const target = scope;
        app.choose_css_image(url => {
          if (!url) return;
          const image = 'url(' + JSON.stringify(url) + ')';
          const rule = action === 'avatar' ? ':root { --avatar-image: ' + image + '; }' :
            target === 'popup' ? '#popup-background { background-image: ' + image + ' !important; }' :
            ':root { --dictionary-image: ' + image + '; }';
          draft[target] = [draft[target],rule].filter(Boolean).join('\n\n');
          showEditor();
          edited();
        });
      }
    } catch (error) { report(error); }
  };
}
