const navbarPositions = ['left', 'right'];
const navbarLanes = [...navbarPositions, 'disabled'];
const navbarMoreId = 'toolbar-tools-toggle';
const navbarTitleId = 'dictionary-home';
const navbarDefaultTitle = '浮き辞典';
const navbarSearchId = 'navbar-search';
const navbarSearchIcon = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="9" cy="9" r="5.5"/><path d="m13 13 4 4m1-9 2 3 2-3"/></svg>';
const navbarImageSymbol = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="9" cy="8" r="1.5"/><path d="m3 17 5-5 4 4 4-5 5 6"/></svg>';
const navbarCommandSymbol = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="m7 9 3 3-3 3m6 0h4"/></svg>';
const navbarPencil = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5 5 5M4 20l4.5-1 12-12-3.5-3.5-12 12L4 20Z"/></svg>';
const navbarButtons = new Map(navbarLanes.flatMap(side => motion.navbar_layout[side].map(id =>
  [id, document.getElementById(id)])));
const navbarGroups = Object.fromEntries(navbarPositions.map(side => [side, navbar.querySelector('.toolbar-' + side)]));
const navbarDisabled = document.createElement('div');
navbarDisabled.className = 'navbar-disabled';
navbarDisabled.setAttribute('role', 'group');
navbarDisabled.setAttribute('aria-label', 'Disabled buttons');
navbarDisabled.hidden = true;
navbar.append(tools, navbarDisabled);
const navbarEditor = document.createElement('div');
navbarEditor.className = 'navbar-editor';
const navbarEditToggle = document.createElement('button');
navbarEditToggle.type = 'button';
navbarEditToggle.className = 'navbar-edit-toggle';
navbarEditToggle.innerHTML = navbarPencil;
navbarEditToggle.title = 'Edit navbar';
navbarEditToggle.setAttribute('aria-label', 'Edit navbar');
navbarEditToggle.setAttribute('aria-pressed', 'false');
navbarEditToggle.onclick = () => setNavbarEditing(!navbarEditing);
const navbarEditCancel = document.createElement('button');
navbarEditCancel.type = 'button';
navbarEditCancel.className = 'navbar-edit-cancel';
navbarEditCancel.title = navbarEditCancel.ariaLabel = 'Undo navbar edits';
navbarEditCancel.textContent = '×';
navbarEditCancel.hidden = true;
navbarEditCancel.onclick = cancelNavbarEditing;
navbarEditor.append(navbarEditToggle, navbarEditCancel);
const navbarDividerTool = document.createElement('button');
navbarDividerTool.type = 'button';
navbarDividerTool.className = 'navbar-divider-tool';
navbarDividerTool.title = 'Add divider';
navbarDividerTool.setAttribute('aria-label', navbarDividerTool.title);
const dividerSample = document.createElement('span');
dividerSample.className = 'toolbar-divider';
dividerSample.setAttribute('aria-hidden', 'true');
navbarDividerTool.append(dividerSample);
const navbarLabelTool = document.createElement('button');
navbarLabelTool.type = 'button';
navbarLabelTool.title = 'Add text label';
navbarLabelTool.setAttribute('aria-label', navbarLabelTool.title);
navbarLabelTool.textContent = 'Aa';
const navbarIconAdd = document.createElement('button');
navbarIconAdd.type = 'button';
navbarIconAdd.className = 'navbar-icon-add';
navbarIconAdd.title = 'Upload navbar icon';
navbarIconAdd.setAttribute('aria-label', navbarIconAdd.title);
navbarIconAdd.textContent = '+';
navbarIconAdd.onclick = () => openNavbarIconEditor('');

let navbarEditing = false;
let navbarOriginalLayout = null;
let navbarEditAttention = null;
let navbarRecentClicks = [];
let navbarModeAnimations = [];
let navbarDrag = null;
let navbarSuppressClick = false;
let navbarDropLane = null;
let navbarIconMenu = null;
const navbarNewLabel = 'new-label';
const isNavbarDivider = id => id.startsWith('navbar-divider-');
const isNavbarLabel = id => id.startsWith('navbar-label-');
const isNavbarIcon = id => id.startsWith('navbar-icon-');
const navbarMoreTool = document.createElement('button');
navbarMoreTool.type = 'button';
navbarMoreTool.title = navbarMoreTool.ariaLabel = 'Add more tools menu';
navbarMoreTool.innerHTML = toolsToggle.innerHTML;
navbarMoreTool.draggable = true;
function spareNavbarItem(prefix) {
  const used = new Set(navbarPositions.flatMap(side => motion.navbar_layout[side]));
  if (prefix==='navbar-more-' && !used.has(navbarMoreId)) return navbarMoreId;
  let n=1;
  while (used.has(prefix+n)) n++;
  return prefix+n;
}
const spareNavbarDivider = () => motion.navbar_layout.disabled.find(isNavbarDivider) || spareNavbarItem('navbar-divider-');
const spareNavbarMore = () => spareNavbarItem('navbar-more-');
navbarMoreTool.onclick = () => moveNavbarItem(spareNavbarMore(),'left');
const navbarLabelText = id => motion.navbar_layout.labels?.[id] ?? navbarDefaultTitle;

for (const [side, group] of Object.entries({...navbarGroups, disabled: navbarDisabled})) {
  group.dataset.navbarLane = side;
  if (side !== 'disabled') group.setAttribute('aria-label', side[0].toUpperCase() + side.slice(1) + ' navbar group');
}

function renderNavbarIcon(id, side) {
  const icon = motion.navbar_layout.icons[id];
  const inLibrary = side === 'disabled';
  const button = document.createElement('button');
  button.type = 'button';
  if (!inLibrary) button.id = id;
  button.className = 'navbar-custom-icon';
  button.classList.toggle('navbar-ignore-color',!!icon.ignore_color);
  if (icon.action === navbarMoreId) button.setAttribute('aria-haspopup','dialog');
  button.dataset.navbarButton = id;
  // Both copies get the same accent, regardless of their position on the bar.
  const iconIndex = Object.keys(motion.navbar_layout.icons).indexOf(id);
  button.style.setProperty('--navbar-icon-hue', 100 + (84 + iconIndex * 103) % 247);
  button.draggable = navbarEditing;
  const action = navbarButtons.get(icon.action);
  const title = icon.action === 'command' ? 'Run command' : icon.action === 'manga-ocr-button' ? 'Screen tab' :
    action?.getAttribute('aria-label') || action?.title || 'Custom icon';
  button.title = inLibrary ? `${title} · Right-click to change or remove` :
    navbarEditing ? `${title} · Right-click to edit` : title;
  button.setAttribute('aria-label', title);
  const image = document.createElement('img');
  image.alt = '';
  image.draggable = false;
  image.src = new URL(icon.file, motion.navbar_icon_directory).href;
  image.classList.toggle('mirrored', icon.flipped);
  button.append(image);
  button.onclick = () => {
    if (inLibrary) {
      openNavbarIconMenu(id, button);
      return;
    }
    invokeNavbarAction(id,icon.action,button);
  };
  const item = inLibrary ? navbarOptionTile(button,id) : button;
  item.oncontextmenu = event => {
    event.preventDefault();
    if (inLibrary) openNavbarImageMenu(id, button);
    else openNavbarIconMenu(id, button, {compact:true});
  };
  return item;
}

function navbarOptionTile(button,id) {
  const tile = document.createElement('span');
  tile.className = 'navbar-icon-tile';
  tile.classList.toggle('is-placed', navbarPositions.some(lane =>
    motion.navbar_layout[lane].some(key => key === id || navbarStyle(key).image === id)));
  const gear = document.createElement('button');
  gear.type = 'button';
  gear.className = 'navbar-icon-options';
  gear.title = gear.ariaLabel = 'Icon settings';
  gear.onclick = () => openNavbarIconMenu(id, button, {design:!isNavbarIcon(id)});
  tile.append(button, gear);
  return tile;
}

function navbarIconActions() {
  return ['', navbarTitleId, ...Object.keys(navbarAlternates).filter(key => key !== navbarTitleId && key !== navbarSearchId)];
}

function navbarActionSymbol(id) {
  if (!id) return navbarImageSymbol;
  if (id === navbarTitleId) return navbarSearchIcon;
  return navbarSymbols.get(id) || '';
}

function openNavbarIconEditor(id, replaceImage = false) {
  if (navbarIconAdd.disabled || !app) return;
  navbarIconAdd.disabled = true;
  const symbols = Object.fromEntries(navbarIconActions().filter(Boolean).map(action => {
    const button = document.createElement('span');
    button.innerHTML = navbarActionSymbol(action);
    const symbol = button.querySelector('svg');
    if (symbol) symbol.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
    return [action, action === navbarTitleId ? navbarSearchIcon.replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ') :
      symbol?.outerHTML || button?.textContent.trim() || ''];
  }));
  app.edit_navbar_icon(id, JSON.stringify(symbols), replaceImage, response => {
    navbarIconAdd.disabled = false;
    const layout = JSON.parse(response);
    if (layout.icons) updateLookupViews('updateNavbarLayout', layout);
  });
}

function closeNavbarIconMenu() {
  if (!navbarIconMenu) return;
  navbarIconMenu.remove();
  navbarIconMenu = null;
  hideNavbar();
}

function positionNavbarIconMenu(menu, anchor) {
  const id = menu.dataset.icon;
  const source = anchor.isConnected ? anchor : document.getElementById(id) || navbarDisabled.querySelector('[data-navbar-button="'+id+'"]');
  if (!source) return;
  const rect = source.getBoundingClientRect();
  const bounds = panel.getBoundingClientRect();
  menu.style.left = Math.max(bounds.left + 6, Math.min(rect.left, bounds.right - menu.offsetWidth - 6)) + 'px';
  menu.style.top = (rect.bottom + menu.offsetHeight + 11 <= bounds.bottom ?
    rect.bottom + 5 : Math.max(bounds.top + 6, rect.top - menu.offsetHeight - 5)) + 'px';
}

function showNavbarIconMenu(menu, anchor, initial) {
  navbarIconMenu = menu;
  menu.className = 'navbar-icon-menu';
  menu.setAttribute('popover', 'manual');
  if (navbar.contains(anchor)) revealNavbar();
  document.body.append(menu);
  menu.showPopover();
  positionNavbarIconMenu(menu, anchor);
  initial?.focus({preventScroll:true});
}

function removeNavbarIcon(id) {
  const previous = motion.navbar_layout;
  const icons = {...previous.icons};
  const positions = {...previous.positions};
  delete icons[id];
  delete positions[id];
  if (navbarOriginalLayout?.positions) delete navbarOriginalLayout.positions[id];
  closeNavbarIconMenu();
  const designs = {...previous.designs};
  for (const [key,value] of Object.entries(designs)) {
    if (value.image === id) designs[key] = {...value,image:null};
  }
  saveNavbarLayout({...previous, icons, positions, designs, icon_order: previous.icon_order.filter(icon => icon !== id),
    left: previous.left.filter(item => item !== id), right: previous.right.filter(item => item !== id)});
  if (navbarIconAdd.isConnected) navbarIconAdd.focus();
}

function openNavbarImageMenu(id, anchor) {
  closeNavbarIconMenu();
  const menu = document.createElement('div');
  menu.dataset.icon = id;
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', 'Custom icon');
  menu.innerHTML = '<button type="button" role="menuitem" class="navbar-icon-change">' + navbarPencil + 'Change</button>' +
    '<button type="button" role="menuitem" class="navbar-icon-remove">' +
    navbarPath('M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15m-9 4v7m4-7v7') + 'Remove</button>';
  const [change, remove] = menu.children;
  change.onclick = () => {
    closeNavbarIconMenu();
    anchor.focus({preventScroll:true});
    openNavbarIconEditor(id, true);
  };
  remove.onclick = () => removeNavbarIcon(id);
  menu.onkeydown = event => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      (event.target === change ? remove : change).focus();
    } else if (event.key === 'Escape' || event.key === 'Tab') {
      event.stopPropagation();
      if (event.key === 'Escape') event.preventDefault();
      closeNavbarIconMenu();
      anchor.focus({preventScroll:true});
    }
  };
  showNavbarIconMenu(menu, anchor, change);
}

const navbarHighlightOptions = [
  ['full','Full','Full button'], ['border','Border','Border only'], ['bottom','Bottom','Bottom border only']
];
function navbarHighlightStyle(style) {
  return style.highlight_style || motion.navbar_layout.palette?.highlight_style || 'border';
}
function syncNavbarHighlights() {
  const page = document.getElementById('inline-settings')?.dataset.page;
  const pages = {'reading-stats-button':'stats','screen-ocr-button':'screen-ocr',
    'translation-button':'translation','anki-button':'anki',settings:'settings',dictionaries:'dictionaries'};
  for (const node of navbar.querySelectorAll('button[id]')) {
    const id = node.id;
    const style = motion.navbar_layout.icons[id] || navbarStyle(id);
    const action = style.action || (isNavbarLabel(id) || id===navbarSearchId ? navbarTitleId : id);
    const target = navbarButtons.get(action);
    const active = target?.getAttribute('aria-pressed')==='true' || node.getAttribute('aria-expanded')==='true' ||
      (action===navbarTitleId ? !page : !!page && pages[action]===page);
    node.dataset.highlightStyle = navbarHighlightStyle(style);
    node.classList.toggle('navbar-highlighted',active && style.highlight !== false);
  }
}
const highlightObserver = new MutationObserver(syncNavbarHighlights);
highlightObserver.observe(panel,{childList:true});
highlightObserver.observe(navbar,{attributes:true,subtree:true,attributeFilter:['aria-expanded']});
for (const button of navbarButtons.values()) {
  if (button?.hasAttribute('aria-pressed')) highlightObserver.observe(button,{attributes:true,attributeFilter:['aria-pressed']});
}

function openNavbarIconMenu(id, anchor, {compact=false,design=false} = {}) {
  if (navbarIconMenu?.dataset.icon === id && navbarIconMenu.dataset.compact === String(compact)) {
    closeNavbarIconMenu();
    return;
  }
  closeNavbarIconMenu();
  const menu = document.createElement('div');
  menu.dataset.icon = id;
  menu.dataset.compact = compact;
  const key = isNavbarIcon(id) ? 'icons' : 'designs';
  const current = motion.navbar_layout[key]?.[id] || {};
  if (design) menu.setAttribute('data-design','');
  menu.setAttribute('role', 'dialog');
  menu.setAttribute('aria-label', design ? 'Button design' : 'Icon settings');
  const grid = document.createElement('div');
  grid.className = 'navbar-icon-actions';
  grid.hidden = compact;
  const save = patch => {
    const layout = motion.navbar_layout;
    saveNavbarLayout({...layout, [key]: {...layout[key], [id]: {...layout[key]?.[id], ...patch}}});
  };
  if (design) navbarDesignGrid(id,grid,save);
  else for (const action of [...navbarIconActions().filter(action=>action||!isNavbarLabel(id)), 'command']) {
    const button = document.createElement('button');
    button.type = 'button';
    button.title = button.ariaLabel = navbarActionTitle(action);
    button.dataset.action = action;
    button.innerHTML = action === 'command' ? navbarCommandSymbol : navbarActionSymbol(action);
    button.setAttribute('aria-pressed', String((current.action ?? (isNavbarLabel(id)?navbarTitleId:'')) === action));
    const select = () => {
      save({action});
      syncDirection();
      showCurrentAction(action);
      position();
      for (const item of grid.children) item.setAttribute('aria-pressed', String(item === button));
    };
    button.onclick = () => {
      if (action === 'command') app.configure_navbar_command(id, accepted => { if (accepted) select(); });
      else select();
    };
    grid.append(button);
  }
  const ignoreRow = document.createElement('label');
  ignoreRow.className = 'navbar-icon-ignore-color';
  const ignore = document.createElement('input');
  ignore.type = 'checkbox';
  ignore.checked = !!current.ignore_color;
  ignore.onchange = () => save({ignore_color:ignore.checked});
  ignoreRow.append('Ignore color',ignore);
  const mirrorRow = document.createElement('label');
  mirrorRow.className = 'navbar-icon-mirror';
  mirrorRow.title = 'Auto-mirror when swapping sides';
  const mirrorSymbol = document.createElement('span');
  mirrorSymbol.innerHTML = navbarActionSymbol('swap');
  mirrorSymbol.setAttribute('aria-hidden', 'true');
  const mirror = document.createElement('input');
  mirror.type = 'checkbox';
  mirror.ariaLabel = mirrorRow.title;
  mirror.checked = !!current.mirror;
  mirror.onchange = () => save({mirror: mirror.checked});
  mirrorRow.append(document.createTextNode('Mirror on'), mirrorSymbol, mirror);
  const highlightRow = document.createElement('label');
  highlightRow.className = 'navbar-icon-highlight';
  const highlight = document.createElement('input');
  highlight.type = 'checkbox';
  highlight.checked = current.highlight !== false;
  highlightRow.append('Highlight when active',highlight);
  const styles = document.createElement('div');
  styles.className = 'navbar-highlight-styles';
  styles.setAttribute('role','group');
  styles.setAttribute('aria-label','Highlight style');
  let selected = navbarHighlightStyle(current);
  function updateHighlightStyles() {
    for (const button of styles.children) {
      button.disabled = !highlight.checked;
      button.setAttribute('aria-pressed',String(button.dataset.highlightStyle === selected));
    }
  }
  highlight.onchange = () => {
    updateHighlightStyles();
    save({highlight:highlight.checked});
  };
  for (const [value,label,title] of navbarHighlightOptions) {
    const button = document.createElement('button');
    button.type = 'button';
    button.title = button.ariaLabel = title;
    button.dataset.highlightStyle = value;
    button.textContent = label;
    button.onclick = () => {
      selected = value;
      updateHighlightStyles();
      save({highlight_style:value});
    };
    styles.append(button);
  }
  updateHighlightStyles();
  const actionToggle = document.createElement('button');
  actionToggle.type = 'button';
  actionToggle.className = 'navbar-function-toggle';
  const actionPreview = document.createElement('span');
  actionPreview.setAttribute('aria-hidden','true');
  actionToggle.append('Function',actionPreview);
  function showCurrentAction(action) {
    actionPreview.innerHTML = action === 'command' ? navbarCommandSymbol : navbarActionSymbol(action);
    actionToggle.title = navbarActionTitle(action);
    actionToggle.ariaLabel = 'Function, ' + actionToggle.title;
  }
  if (compact) showCurrentAction(current.action ?? (isNavbarLabel(id) ? navbarTitleId : ''));
  actionToggle.setAttribute('aria-expanded', 'false');
  const position = () => positionNavbarIconMenu(menu, anchor);
  actionToggle.onclick = () => {
    grid.hidden = !grid.hidden;
    actionToggle.setAttribute('aria-expanded', String(!grid.hidden));
    position();
  };
  if (compact) menu.append(actionToggle);
  menu.append(grid);
  function syncDirection() {
    menu.querySelector('.navbar-hide-direction')?.remove();
    const direction = navbarMenuDirection(id);
    if (!direction) return;
    const choice = document.createElement('label');
    choice.className = 'navbar-hide-direction';
    choice.innerHTML = 'Hide to the <select aria-label="Direction to hide buttons"><option value="left">Left</option><option value="right">Right</option></select>';
    const select = choice.querySelector('select');
    select.value = direction;
    select.onchange = () => save({direction:select.value});
    grid.after(choice);
  }
  syncDirection();
  menu.append(ignoreRow,mirrorRow);
  if (!isNavbarDivider(id)) menu.append(highlightRow,styles);
  if (!compact && isNavbarIcon(id)) {
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'navbar-icon-remove';
    remove.textContent = 'Remove';
    remove.onclick = () => removeNavbarIcon(id);
    menu.append(remove);
  }
  showNavbarIconMenu(menu, anchor, compact ? actionToggle : grid.querySelector('[aria-pressed=true]'));
}

function renderNavbarItem(id, side) {
  if (isNavbarIcon(id)) return renderNavbarIcon(id, side);
  let node = navbarButtons.get(id);
  if (!node) {
    node = document.createElement(isNavbarDivider(id) ? 'span' : 'button');
    node.id = id;
    if (isNavbarDivider(id)) node.className = 'toolbar-divider';
    else {
      node.type = 'button';
      if (isNavbarMore(id)) {
        node.onclick = () => toggleNavbarTools(node,id);
        node.title = node.ariaLabel = 'More tools';
        node.setAttribute('aria-haspopup','dialog');
      } else if (isNavbarLabel(id)) {
        node.onclick = () => invokeNavbarAction(id,navbarStyle(id).action || navbarTitleId,node);
      } else node.onclick = returnToLookup;
      if (id === navbarSearchId) {
        node.innerHTML = navbarSearchIcon;
        node.title = 'Dictionary search';
        node.setAttribute('aria-label', node.title);
      } else if (isNavbarLabel(id)) node.className = 'brand navbar-text-label';
    }
    navbarButtons.set(id, node);
  }
  node.classList.remove('has-navbar-paint');
  paintNavbarDesign(node,id);
  node.classList.toggle('navbar-ignore-color',!!navbarStyle(id).ignore_color);
  node.draggable = navbarEditing && !isNavbarLabel(id);
  if (isNavbarDivider(id)) {
    node.setAttribute('role','separator');
    node.setAttribute('aria-label', 'Divider');
  }
  if (node.tagName !== 'BUTTON') node.tabIndex = navbarEditing ? 0 : -1;
  if (!navbarEditing || !isNavbarLabel(id)) {
    node.dataset.navbarButton = id;
    return node;
  }
  delete node.dataset.navbarButton;
  const label = document.createElement('span');
  label.className = 'navbar-label-item';
  label.dataset.navbarButton = id;
  label.draggable = true;
  label.tabIndex = 0;
  const edit = document.createElement('button');
  edit.type = 'button';
  edit.className = 'navbar-label-edit';
  edit.title = 'Edit label';
  edit.setAttribute('aria-label', 'Edit label: ' + node.textContent);
  edit.innerHTML = navbarPencil;
  edit.onclick = () => editNavbarLabel(label, id);
  label.append(node, edit);
  return label;
}

// Store button centres in toolbar coordinates. The packed widths are a lower
// bound, never a saved layout. Growing the window restores the exact anchors.
function navbarSlots(bar, expanded = false) {
  const style = getComputedStyle(navbar);
  const spacing = parseFloat(style.columnGap) || 0;
  const entries = navbarPositions.flatMap(side => {
    const nodes = expanded ? motion.navbar_layout[side].map(id => document.getElementById(id)) : [...navbarGroups[side].children];
    return nodes.map(node => ({node,side}));
  });
  const items = [];
  let x = parseFloat(style.paddingLeft);
  for (const {node,side} of entries) {
    if (!node) continue;
    const box = node.getBoundingClientRect();
    if (!box.width) continue;
    const css = getComputedStyle(node);
    const offset = parseFloat(css.translate) || 0;
    const left = box.left + navbar.scrollLeft - bar.left - offset;
    x += parseFloat(css.marginLeft);
    const id = node.dataset.navbarButton;
    items.push({node,side,id,x,left,width:box.width,center:x + box.width / 2});
    x += box.width + parseFloat(css.marginRight) + spacing;
  }
  const width = x - spacing + parseFloat(style.paddingRight);
  const slack = Math.max(0,bar.width - width);
  positionNavbarSlots(items, motion.navbar_layout.positions, bar.width, slack);
  return {items, width:Math.max(bar.width,width), slack};
}

// The color strip also needs the slot positions at its saved width. Calculate
// those from the same packed measurements without resizing or reflowing the DOM.
function positionNavbarSlots(items, positions = {}, width, slack) {
  let pivot = 0;
  const priority = Object.keys(positions);
  for (const [i,item] of items.entries()) {
    const fraction = positions[item.id];
    item.extra = Number.isFinite(fraction) ?
      Math.min(slack,Math.max(0,width * fraction - item.center)) :
      item.side === 'right' ? slack : 0;
    if (priority.indexOf(item.id) > priority.indexOf(items[pivot].id)) pivot = i;
  }
  // An item with no independent position is packed against the previous
  // left-hand item (or the next right-hand item), including floating groups.
  for (let i=1;i<items.length;i++) {
    if (items[i].side==='left' && !Number.isFinite(positions[items[i].id])) items[i].extra=items[i-1].extra;
  }
  for (let i=items.length-2;i>=0;i--) {
    if (items[i].side==='right' && !Number.isFinite(positions[items[i].id])) items[i].extra=items[i+1].extra;
  }
  // Move neighbours just enough to fit. The last dragged item takes priority.
  for (let i=pivot-1;i>=0;i--) items[i].extra = Math.min(items[i].extra,items[i+1].extra);
  for (let i=pivot+1;i<items.length;i++) items[i].extra = Math.max(items[i].extra,items[i-1].extra);
}

function placeNavbarItems() {
  if (lookupPaneFrame || !navbar.classList.contains('navbar-positioned')) return;
  const bar = navbar.getBoundingClientRect();
  if (!bar.width) return;
  const {items} = navbarSlots(bar);
  for (const item of items) {
    item.node.style.setProperty('--navbar-shift',(item.x+item.extra-item.left).toFixed(2)+'px');
  }
  paintNavbarColors();
  positionNavbarTools();
}

const navbarPositionObserver = new ResizeObserver(placeNavbarItems);
function navbarMenuDirection(id, layout = motion.navbar_layout) {
  const style = layout.icons[id] || layout.designs[id] || {};
  if (!isNavbarMore(id) && style.action !== navbarMoreId) return null;
  return style.direction || 'left';
}

// Membership is explicit. Moving the menu or flipping its direction carries
// its members along, without claiming any of its new neighbours.
function packNavbarMenus(layout) {
  const mounted = navbarPositions.flatMap(side => layout[side]);
  const owners = {};
  const children = new Map();
  for (const id of mounted) {
    const owner = layout.menu_owners?.[id];
    if (!owner || !mounted.includes(owner) || !navbarMenuDirection(owner,layout) ||
        navbarMenuDirection(id,layout) || isNavbarDivider(id)) continue;
    owners[id] = owner;
    if (!children.has(owner)) children.set(owner,[]);
    children.get(owner).push(id);
  }
  const packed = {...layout, menu_owners:owners};
  for (const side of navbarPositions) {
    packed[side] = layout[side].filter(id => !owners[id]).flatMap(id => {
      const items = children.get(id);
      if (!items) return [id];
      return navbarMenuDirection(id,layout)==='right' ? [id,...items] : [...items,id];
    });
  }
  return packed;
}

function renderNavbarLayout() {
  if (tools.matches(':popover-open')) closeNavbarTools();
  const layout = motion.navbar_layout;
  navbarPositionObserver.disconnect();
  const free = navbarEditing || !!Object.keys(layout.positions || {}).length || !!layout.palette?.bands.length || !!layout.palette?.blends.length;
  navbar.classList.toggle('navbar-positioned', free);
  const hiddenButtons = [];
  for (const side of navbarPositions) {
    const visible = [];
    for (const id of layout[side]) {
      const item = renderNavbarItem(id, side);
      navbarPushAnimations.get(item)?.cancel();
      item.style.removeProperty('--navbar-push');
      item.style.removeProperty('--navbar-shift');
      const owner = layout.menu_owners?.[id];
      if (owner) item.dataset.menuOwner = owner;
      else delete item.dataset.menuOwner;
      if (owner && !navbarEditing) hiddenButtons.push(item);
      else visible.push(item);
    }
    navbarGroups[side].replaceChildren(...visible);
  }
  toolItems.replaceChildren(...hiddenButtons);
  const disabled = [...layout.disabled.filter(id => !isNavbarDivider(id) && !isNavbarMore(id)), ...layout.icon_order];
  if (layout.disabled.includes(navbarMoreId)) toolsToggle.remove();
  navbarDisabled.classList.toggle('is-empty', disabled.length === 0);
  // Keep inactive controls in the document for their normal event bindings.
  const items = disabled.map(id => isNavbarIcon(id) ? renderNavbarIcon(id,'disabled') :
    navbarOptionTile(renderNavbarItem(id,'disabled'),id));
  items.unshift(navbarDividerTool, navbarMoreTool, navbarLabelTool);
  for (const item of items) item.inert = !navbarEditing && !item.classList.contains('navbar-icon-tile');
  navbarDisabled.replaceChildren(...items, navbarIconAdd);
  syncNavbarHighlights();
  if (!free || lookupPaneFrame) paintNavbarColors();
  if (free && !lookupPaneFrame) {
    navbarPositionObserver.observe(navbar);
    for (const group of Object.values(navbarGroups)) for (const node of group.children) navbarPositionObserver.observe(node);
    placeNavbarItems();
  }
}

const navbarOpenFullSettings = document.createElement('button');
navbarOpenFullSettings.type = 'button';
navbarOpenFullSettings.textContent = 'Modify navbar';
navbarOpenFullSettings.onclick = () => parent.openToolbarPane('settings');

function syncNavbarEditor() {
  const tabs = document.getElementById('appearance-settings-tabs');
  if (lookupPaneFrame && tabs && !navbarOpenFullSettings.isConnected) {
    tabs.before(navbarOpenFullSettings);
  }
  if (lookupPaneFrame || !tabs) {
    setNavbarEditing(false);
    closeNavbarIconMenu();
    navbarDisabled.hidden = true;
    if (navbarDisabled.parentElement !== navbar) navbar.append(navbarDisabled);
    navbarEditor.remove();
    return;
  }
  if (!navbarEditor.isConnected) tabs.before(navbarEditor);
  if (navbarDisabled.parentElement !== navbarEditor) navbarEditor.append(navbarDisabled);
  navbarDisabled.hidden = false;
}

function setNavbarEditing(enabled) {
  if (enabled && (lookupPaneFrame || !navbarEditor.isConnected)) return;
  if (navbarEditing === enabled) return;
  if (!enabled) finishColorDrag();
  navbarEditing = enabled;
  navbarOriginalLayout = enabled ? structuredClone(motion.navbar_layout) : null;
  navbarRecentClicks = [];
  navbarEditAttention?.cancel();
  navbarEditCancel.hidden = !enabled;
  setPaletteEditing(false);
  navbar.classList.toggle('navbar-editing', enabled);
  navbarEditToggle.setAttribute('aria-pressed', String(enabled));
  navbarEditToggle.innerHTML = enabled
    ? '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>'
    : navbarPencil;
  navbarEditToggle.title = enabled ? 'Finish editing navbar' : 'Edit navbar';
  navbarEditToggle.setAttribute('aria-label', navbarEditToggle.title);
  navbarDisabled.classList.toggle('is-editing', enabled);
  if (enabled) {
    revealNavbar();
  } else {
    clearNavbarDrag();
    closeNavbarIconMenu();
  }
  updateNavbarLayout(motion.navbar_layout);
  for (const animation of navbarModeAnimations) animation.cancel();
  navbarModeAnimations = matchMedia('(prefers-reduced-motion: reduce)').matches ? [] :
    [...Object.values(navbarGroups), navbarDisabled].map(region => region.animate(
      [{opacity:.74,translate:enabled ? '0 -2px' : '0 2px'}, {opacity:1,translate:'0 0'}],
      {duration:160,easing:'ease-out'}));
  if (!enabled) hideNavbar();
}

function cancelNavbarEditing() {
  if (!navbarOriginalLayout) return;
  const original = navbarOriginalLayout;
  clearColorSelection();
  const {icons,icon_order} = motion.navbar_layout;
  const stillExists = id => !isNavbarIcon(id) || Object.hasOwn(icons, id);
  const order = original.icon_order.filter(stillExists);
  for (const [key,design] of Object.entries(original.designs)) {
    if (design.image && !icons[design.image]) delete original.designs[key].image;
  }
  const reverted = {...original, icons, icon_order:[...order, ...icon_order.filter(id => !order.includes(id))]};
  for (const lane of navbarLanes) reverted[lane] = original[lane].filter(stillExists);
  setNavbarEditing(false);
  saveNavbarLayout(copyHighlightStyles(reverted,highlightOverrides(original)));
  navbarEditToggle.focus({preventScroll:true});
}

function highlightNavbarCheck() {
  if (navbarEditAttention?.playState === 'running') return;
  const pulse = [{outline:'2px solid transparent',outlineOffset:'1px'},
    {outline:'2px solid var(--accent)',outlineOffset:'4px'},
    {outline:'2px solid transparent',outlineOffset:'1px'}];
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {
    pulse[0].translate = '-2px 0';
    pulse[1].translate = '2px 0';
    pulse[2].translate = '0 0';
  }
  navbarEditAttention = navbarEditToggle.animate(pulse, {duration:350,easing:'ease-out'});
}

function updateNavbarLayout(layout) {
  motion.navbar_layout = layout;
  if (lookupPaneFrame) {
    applyAppHighlight(document,layout.palette?.highlight_color);
    document.querySelector('.popup-sample')?.refresh();
  } else {
    renderNavbarLayout();
  }
}

function saveNavbarLayout(layout, undoSteps) {
  layout = packNavbarMenus(layout);
  updateLookupViews('updateNavbarLayout', layout);
  // Persist a color edit and its undo step together. Moving buttons leaves history alone.
  app?.preference('navbar_layout', JSON.stringify({...layout,color_history:undoSteps}));
}

function editNavbarLabel(item, id) {
  if (item.querySelector('input')) return;
  const input = document.createElement('input');
  input.type = 'text';
  input.setAttribute('aria-label', 'Navbar label');
  input.value = navbarLabelText(id);
  item.classList.add('is-renaming');
  item.draggable = false;
  item.append(input);
  const finish = save => {
    if (!input.isConnected) return;
    const label = input.value.trim();
    // Removing a focused input can dispatch blur synchronously in Chromium.
    input.onblur = null;
    input.remove();
    item.classList.remove('is-renaming');
    item.draggable = true;
    if (save && label && label !== navbarLabelText(id)) {
      const layout = motion.navbar_layout;
      saveNavbarLayout({...layout, labels: {...layout.labels, [id]: label}});
    }
  };
  input.onblur = () => finish(true);
  input.onkeydown = event => {
    event.stopPropagation();
    if (event.key === 'Enter' || event.key === 'Escape') {
      event.preventDefault();
      finish(event.key === 'Enter');
      document.getElementById(id)?.closest('.navbar-label-item')?.focus();
    }
  };
  input.focus();
  input.select();
}

function moveNavbarItem(id, side, before = '', restoreFocus = false, source = '', fraction = null, owner = '') {
  if (id === before || (id === navbarNewLabel && side === 'disabled')) return;
  const previous = motion.navbar_layout;
  const layout = {...previous, ...Object.fromEntries(navbarLanes.map(lane => [lane, previous[lane].filter(item => item !== id)])),
    labels: {...previous.labels}, designs:{...previous.designs}};
  const addingLabel = id === navbarNewLabel;
  if (addingLabel) {
    let number = 1;
    while (Object.hasOwn(layout.labels, 'navbar-label-' + number)) number++;
    id = 'navbar-label-' + number;
    layout.labels[id] = 'Text';
  }
  if (side === 'disabled' && isNavbarLabel(id)) {
    delete layout.labels[id];
    delete layout.designs[id];
    navbarButtons.delete(id);
  } else if (side === 'disabled' && (isNavbarDivider(id) || isNavbarMore(id))) {
    if (id === navbarMoreId || /^navbar-divider-[1-5]$/.test(id)) layout.disabled.push(id);
    delete layout.designs[id];
    if (id !== navbarMoreId) navbarButtons.delete(id);
  } else if (side === 'disabled' && isNavbarIcon(id)) {
    if (source === 'disabled') {
      for (const lane of navbarPositions) layout[lane] = previous[lane];
      layout.icon_order = previous.icon_order.filter(item => item !== id);
      const index = layout.icon_order.indexOf(before);
      const destination = index >= 0 ? index : before ? 0 : layout.icon_order.length;
      layout.icon_order.splice(destination, 0, id);
    }
  } else {
    const index = layout[side].indexOf(before);
    layout[side].splice(index < 0 ? layout[side].length : index, 0, id);
  }
  if (side === 'disabled' && source !== 'disabled' && layout.designs[id]?.image) {
    layout.designs[id] = {...layout.designs[id], image:null};
  }
  if (source !== 'disabled' || side !== 'disabled') {
    layout.menu_owners = {...previous.menu_owners};
    if (owner) layout.menu_owners[id] = owner;
    else delete layout.menu_owners[id];
    const positions = {...previous.positions};
    delete positions[id];
    if (side !== 'disabled' && Number.isFinite(fraction)) positions[id] = Math.round(Math.max(0, Math.min(1, fraction)) * 1e6) / 1e6;
    if (Object.keys(positions).length) layout.positions = positions;
    else delete layout.positions;
  }
  saveNavbarLayout(layout);
  const item = document.querySelector(`[data-navbar-lane="${side}"] [data-navbar-button="${id}"]`);
  if (addingLabel) editNavbarLabel(item, id);
  else if (restoreFocus) item?.focus();
}

navbarDividerTool.draggable = navbarLabelTool.draggable = true;
navbarDividerTool.onclick = () => {
  const id = spareNavbarDivider();
  if (id) moveNavbarItem(id, 'left');
};
navbarLabelTool.onclick = () => moveNavbarItem(navbarNewLabel, 'left');

function clearNavbarDrag() {
  const drag = navbarDrag;
  navbarDrag = null;
  if (drag?.anchor.hasPointerCapture(drag.pointer)) drag.anchor.releasePointerCapture(drag.pointer);
  drag?.preview?.remove();
  document.body.classList.remove('navbar-dragging');
  setNavbarDropLane(null);
}

function setNavbarDropLane(lane) {
  if (navbarDropLane === lane) return;
  navbarDropLane?.classList.remove('drop-target');
  navbarDropLane = lane;
  lane?.classList.add('drop-target');
}

function navbarDropTarget(event) {
  const target = document.elementFromPoint(event.clientX, event.clientY);
  let lane = target?.closest('[data-navbar-lane]');
  if (!lane && target?.closest('#toolbar')) {
    const box = navbar.getBoundingClientRect();
    lane = navbarGroups[event.clientX < box.left + box.width / 2 ? 'left' : 'right'];
  }
  // The palette separates the toolbar from the extra buttons. The whole
  // space beneath the strip is a drop target, including the picker itself.
  if (!lane && target && navbarDrag.source !== 'disabled') {
    const edge = navbarColors.hidden ? navbar : colorTrack;
    if (event.clientY >= edge.getBoundingClientRect().bottom) return {lane:navbarDisabled};
  }
  if (lane === navbarDisabled && (navbarDrag.id === navbarNewLabel || navbarDrag.anchor === navbarMoreTool || navbarDrag.anchor === navbarDividerTool)) return {};
  return {lane, item: target?.closest('[data-navbar-button]')};
}

document.addEventListener('click', event => {
  if (navbarInvoking) return;
  const inactive = event.target.closest('.navbar-disabled [data-navbar-button]');
  if (!navbarSuppressClick && inactive && !isNavbarIcon(inactive.dataset.navbarButton) && !navbarDisabled.hidden) {
    event.preventDefault();
    event.stopImmediatePropagation();
    openNavbarIconMenu(inactive.dataset.navbarButton,inactive,{design:true});
    return;
  }
  if (navbarSuppressClick || (navbarEditing && event.target.closest('[data-navbar-button]') &&
      !event.target.closest('.navbar-label-edit,input,.navbar-disabled .navbar-custom-icon'))) {
    navbarSuppressClick = false;
    event.preventDefault();
    event.stopPropagation();
  }
}, true);

document.addEventListener('dragstart', event => {
  if (navbarEditing && event.target.closest('[data-navbar-lane]')) event.preventDefault();
});

document.addEventListener('pointerdown', event => {
  navbarSuppressClick = false;
  if (navbarEditing && event.button === 0 &&
      !event.target.closest('.navbar-editor,.navbar-colors,.navbar-icon-menu')) {
    const now = performance.now();
    navbarRecentClicks = navbarRecentClicks.filter(time => now - time < 700);
    navbarRecentClicks.push(now);
    if (navbarRecentClicks.length >= 3) highlightNavbarCheck();
  }
  if (navbarIconMenu && !navbarIconMenu.contains(event.target) &&
      (navbarIconMenu.matches('[role=menu]') || !event.target.closest('.navbar-icon-options,.navbar-custom-icon'))) closeNavbarIconMenu();
  if (!navbarEditing || event.button !== 0 || event.target.closest('input,.navbar-label-edit')) return;
  const anchor = event.target.closest('[draggable=true]');
  const lane = anchor?.closest('[data-navbar-lane]');
  if (!lane) return;
  const id = anchor === navbarDividerTool ? spareNavbarDivider() : anchor === navbarMoreTool ? spareNavbarMore() :
    anchor === navbarLabelTool ? navbarNewLabel : anchor.dataset.navbarButton;
  if (!id) return;
  navbarDrag = {id, anchor, source: lane.dataset.navbarLane, pointer: event.pointerId,
    x: event.clientX, y: event.clientY, active:false};
});

document.addEventListener('pointermove', event => {
  const drag = navbarDrag;
  if (!drag || drag.pointer !== event.pointerId) return;
  if (!drag.active) {
    if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) < 4) return;
    drag.active = true;
    if (event.isTrusted) drag.anchor.setPointerCapture(event.pointerId);
    document.body.classList.add('navbar-dragging');
    const rect = drag.anchor.getBoundingClientRect();
    const copy = drag.anchor.cloneNode(true);
    copy.removeAttribute('id');
    copy.querySelectorAll('[id]').forEach(node => node.removeAttribute('id'));
    const preview = document.createElement('div');
    preview.className = 'navbar-drag-preview';
    preview.setAttribute('aria-hidden', 'true');
    preview.style.width = rect.width + 'px';
    preview.style.height = rect.height + 'px';
    preview.append(copy);
    document.body.append(preview);
    Object.assign(drag, {preview, offsetX: drag.x - rect.left, offsetY: drag.y - rect.top});
  }
  drag.preview.style.transform = `translate(${event.clientX - drag.offsetX}px,${event.clientY - drag.offsetY}px)`;
  setNavbarDropLane(navbarDropTarget(event).lane || null);
});

document.addEventListener('pointerup', event => {
  const drag = navbarDrag;
  if (!drag || drag.pointer !== event.pointerId) return;
  const {lane, item} = navbarDropTarget(event);
  clearNavbarDrag();
  if (!drag.active) return;
  navbarSuppressClick = true;
  setTimeout(() => { navbarSuppressClick = false; }, 0);
  if (!lane) {
    const outside = event.clientX < 0 || event.clientY < 0 ||
      event.clientX >= innerWidth || event.clientY >= innerHeight;
    if (outside && drag.source!=='disabled' && (isNavbarDivider(drag.id) || isNavbarLabel(drag.id) || isNavbarMore(drag.id))) moveNavbarItem(drag.id, 'disabled');
    return;
  }
  const side = lane.dataset.navbarLane;
  let before = '';
  if (item && item.dataset.navbarButton !== drag.id) {
    const targetId = item.dataset.navbarButton;
    const rect = item.getBoundingClientRect();
    const layout = motion.navbar_layout;
    const ids = (side === 'disabled' ? [...layout.disabled, ...layout.icon_order] : layout[side]).filter(id => id !== drag.id);
    before = event.clientX < rect.left + rect.width / 2 ? targetId : ids[ids.indexOf(targetId) + 1] || '';
  } else if (lane !== navbarDisabled) {
    const next = [...lane.children].find(node => {
      if (node.dataset.navbarButton === drag.id) return false;
      const rect = node.getBoundingClientRect();
      return event.clientX < rect.left + rect.width / 2;
    });
    before = next?.dataset.navbarButton || '';
  }
  const bar = navbar.getBoundingClientRect();
  const targetId = item?.dataset.navbarButton;
  const canJoin = side !== 'disabled' && targetId && !navbarMenuDirection(drag.id) && !isNavbarDivider(drag.id);
  const owner = canJoin ? (navbarMenuDirection(targetId) ? targetId : item.dataset.menuOwner) : '';
  let fraction = (event.clientX - bar.left + navbar.scrollLeft) / bar.width;
  if (owner) {
    // A marked member keeps the pointer's before/after insertion point.
    // Only a drop on the trigger itself goes next to the trigger.
    if (owner === targetId) {
      const ids = motion.navbar_layout[side].filter(id=>id!==drag.id);
      before = navbarMenuDirection(owner)==='right' ? ids[ids.indexOf(owner)+1] || '' : owner;
    }
    fraction = null;
  } else if (side !== 'disabled') {
    const neighbors = [...lane.children].filter(node => node.dataset.navbarButton !== drag.id);
    const snapDistance = drag.anchor.getBoundingClientRect().width/2 + 12;
    const near = neighbors.find(node => {
      const r=node.getBoundingClientRect();
      return event.clientX >= r.left-snapDistance && event.clientX <= r.right+snapDistance;
    });
    // Dropping back on a packed group removes the old absolute anchor.
    // The item then follows its neighbours on every subsequent layout pass.
    const painted = snapNavbarColorDrop(event.clientX,true);
    if (painted != null) fraction=painted;
    else if (near) fraction = null;
    else fraction = snapNavbarColorDrop(event.clientX) ?? fraction;
  }
  moveNavbarItem(drag.id, side, before, false, drag.source, fraction, owner);
});

document.addEventListener('pointercancel', event => {
  if (navbarDrag?.pointer === event.pointerId) clearNavbarDrag();
});
window.addEventListener('blur', () => { clearNavbarDrag(); closeNavbarIconMenu(); finishColorDrag(); });
window.addEventListener('ukijiten-dismiss-menus', closeNavbarIconMenu);
for (const type of ['wheel','touchmove']) document.addEventListener(type, event => {
  if (!navbarEditing || event.target.closest?.('.navbar-icon-menu,.navbar-colors')) return;
  event.preventDefault();
  highlightNavbarCheck();
}, {capture:true,passive:false});

document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && colorSelection && !navbarIconMenu) {
    event.preventDefault();
    clearColorSelection();
    showChooserColor('',false);
    paintNavbarColors();
    return;
  }
  if (event.key === 'Escape' && navbarIconMenu) {
    event.preventDefault();
    closeNavbarIconMenu();
    return;
  }
  if (!navbarEditing || event.target.closest('input,select,.navbar-icon-menu,.navbar-colors')) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    if (navbarDrag?.active) clearNavbarDrag();
    else cancelNavbarEditing();
    return;
  }
  if (['PageUp','PageDown','Home','End'].includes(event.key) ||
      ([' ','ArrowUp','ArrowDown'].includes(event.key) && !event.target.closest('button,[data-navbar-button]'))) {
    event.preventDefault();
    highlightNavbarCheck();
    return;
  }
  if (!['ArrowLeft','ArrowRight','ArrowDown','ArrowUp'].includes(event.key) ||
      event.target.closest('.navbar-label-edit')) return;
  const item = event.target.closest('[data-navbar-button]');
  if (!item) {
    if (['ArrowUp','ArrowDown'].includes(event.key)) {
      event.preventDefault();
      highlightNavbarCheck();
    }
    return;
  }
  const id = item.dataset.navbarButton;
  const side = item.closest('[data-navbar-lane]').dataset.navbarLane;
  const laneIndex = navbarPositions.indexOf(side);
  const layout = motion.navbar_layout;
  const ids = side === 'disabled' ? (isNavbarIcon(id) ? layout.icon_order : layout.disabled.filter(item => !isNavbarDivider(item) && !isNavbarMore(item))) : layout[side];
  const index = ids.indexOf(id);
  event.preventDefault();
  if (event.key === 'ArrowDown' && side !== 'disabled') moveNavbarItem(id, 'disabled', '', true);
  if (event.key === 'ArrowUp' && side === 'disabled') moveNavbarItem(id, 'right', '', true);
  if (event.key === 'ArrowLeft') {
    if (index > 0) moveNavbarItem(id, side, ids[index - 1], true, side);
    else if (laneIndex > 0) moveNavbarItem(id, navbarPositions[laneIndex - 1], '', true);
  }
  if (event.key === 'ArrowRight') {
    if (index < ids.length - 1) moveNavbarItem(id, side, ids[index + 2] || '', true, side);
    else if (laneIndex >= 0 && laneIndex < navbarPositions.length - 1) {
      const next = navbarPositions[laneIndex + 1];
      moveNavbarItem(id, next, motion.navbar_layout[next][0] || '', true);
    }
  }
});
