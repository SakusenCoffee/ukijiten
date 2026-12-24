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
  applyThemeAppearance(styles.appearance, popup);
  if (!popup && typeof syncThemeColorControl === 'function') syncThemeColorControl();
  if (popup || window.parent !== window) return;
  syncAvatarCSS();
  if (typeof paintNavbarColors === 'function') paintNavbarColors();
  for (const frame of document.querySelectorAll('.lookup-view-frame')) frame.contentWindow.applyThemeStyles?.(styles);
}

function connectThemes(popup = false) {
  const apply = styles => applyThemeStyles(styles, popup);
  app.frame_changed.connect(raw => applyThemeAppearance(JSON.parse(raw), popup));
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

function appendThemeSettings(before) {
  const section = makeSettingsSection('Themes','main-themes');
  section.insertAdjacentHTML('beforeend', `
    <div class="controls-row theme-quick" role="group" aria-label="Themes">
      <label class="theme-picker"><span>Main</span><select data-scope="source" aria-label="Main theme"></select></label>
      <label class="theme-picker"><span>Dictionary</span><select data-scope="dictionary" aria-label="Dictionary theme"></select></label>
      <label class="theme-picker"><span>Lookup popup</span><select data-scope="popup" aria-label="Lookup popup theme"></select></label>
      <button type="button" class="theme-reset" title="Restore Main">Reset</button>
      <button type="button" data-do="remove" hidden>Delete theme</button>
    </div>`);
  before.before(section);
  const quick = section.querySelector('.theme-quick');
  const remove = quick.querySelector('[data-do=remove]');
  const pickers = [...quick.querySelectorAll('select')];
  let active = '', pending = false, revision = 0, confirming = false;
  function cancelDelete() {
    confirming = false;
    remove.textContent = 'Delete theme';
  }
  function sync(state) {
    active = state.active;
    for (const select of pickers) {
      const scope = select.dataset.scope, main = scope === 'source';
      const view = main ? state.current : state.current.views?.[scope];
      const preset = main ? active : view?.preset;
      select.replaceChildren(...Object.entries(state.themes).map(([id,title])=>new Option(title,id)));
      if (!main) select.prepend(new Option(scope === 'popup' ? 'Match dictionary' : 'Match main','follow'));
      if (state.presets.length) {
        const group = document.createElement('optgroup');
        group.label = 'Saved themes';
        for (const title of state.presets) group.append(new Option(title, 'user/' + title));
        select.append(group);
      }
      select.value = state.presets.includes(preset) ? 'user/'+preset : view?.selected || 'follow';
    }
    remove.hidden = !active;
    cancelDelete();
  }
  async function request(action, args) {
    if (pending) return;
    const id = ++revision;
    pending = action !== 'state';
    quick.inert = true;
    try {
      const state = await themeCommand(action, args);
      if (id === revision) sync(state);
    } catch (error) {
      wordNotice(error.message);
      if (pending && id === revision) {
        pending = false;
        return request('state');
      }
    } finally {
      if (id === revision) pending = quick.inert = false;
    }
  }
  quick._reload = () => request('state');
  for (const select of pickers) select.onchange = () => {
    const scope = select.dataset.scope, name = select.value;
    if (scope === 'source' && name.startsWith('user/')) request('load', {name:name.slice(5)});
    else request('select', {scope,name});
  };
  quick.querySelector('.theme-reset').onclick = () => request('reset');
  remove.onclick = () => {
    if (confirming) return request('remove',{name:active});
    confirming = true;
    remove.textContent = 'Confirm delete';
  };
  remove.onblur = cancelDelete;
  quick._reload();
  appendAnimationControls(section);
  appendBorderControls(section);
}
