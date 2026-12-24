// Keep the native symbols separate from the painted buttons. A custom skin
// must never be mistaken for an action when assigning a different shortcut.
const navbarSymbols = new Map([...navbarButtons].map(([id, button]) => [id,button?.innerHTML]));
navbarSymbols.set(navbarSearchId, navbarSearchIcon);
navbarSymbols.set(navbarMoreId, toolsToggle.innerHTML);
const navbarPath = d => '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+d+'"/></svg>';
const navbarAlternates = {
  'dictionary-home':['M3 10 12 3l9 7v11h-6v-7H9v7H3Z','M15 15l6 6M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0'],
  'navbar-search':['M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0','M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4M15 11a4 4 0 1 1-8 0 4 4 0 1 1 8 0m-1 3 3 3'],
  'reading-stats-button':['M3 4v16h18M6 14l5-5 4 3 6-7','M10 3a9 9 0 1 0 11 11H10ZM14 3v7h7a9 9 0 0 0-7-7Z'],
  'anki-button':['M12 2l3 6.5 7 1-5 5 1.2 7L12 18l-6.2 3.5L7 14.5l-5-5 7-1Z',
    'M2 7h16v13H2ZM6 4h15v13M10 9l1.3 2.7 3 .4-2.2 2.1.6 3L10 16l-2.7 1.2.6-3-2.2-2.1 3-.4Z'],
  'translation-button':['M2 5h11M7 3v2m-3 3q2 5 7 7M11 5q-1 7-8 11M14 10h7v10h-7Zm0 5h7','M2 12h20M12 2a10 10 0 1 1 0 20 10 10 0 1 1 0-20M12 2q-9 10 0 20 9-10 0-20'],
  'screen-ocr-button':['M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M8 9h8m-4 0v7','M3 6h18v12H3Zm5 15h8m-4-3v3M7 10h10M7 14h6',
    'M7 5.5h10c2.1 0 3.4 1.5 3.9 4l1.3 6.3c.6 3.2-2.1 4.5-4.2 2.4L15 15H9l-3 3.2c-2.1 2.1-4.8.8-4.2-2.4l1.3-6.3c.5-2.5 1.8-4 3.9-4ZM5.6 10.4h4m-2-2v4m7.2-.8h.3m2-2.5h.3'],
  pin:['M15 3l6 6-3 1-4 5-1 4-8-8 4-1 5-4ZM9 15l-6 6','M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 11v10'],
  'pane-stay-visible':['M2 12Q12-2 22 12 12 26 2 12Zm13 0a3 3 0 1 1-6 0 3 3 0 1 1 6 0','M2 10q10 12 20 0M5 13l-2 3m6-1-1 4m7-4 1 4m3-6 2 3'],
  'navbar-hide':['M3 5h18v5H3Zm4 13 5-5 5 5','M3 4h18v16H3ZM7 8h10M9 13l3 3 3-3'],
  'avatar-toggle':['M3 4h18v16H3ZM16 4v16M6 12h7m-3-3 3 3-3 3','M15 8a3 3 0 1 1-6 0 3 3 0 1 1 6 0M5 20a7 7 0 0 1 14 0Z'],
  'rotate-panes':['M20 10a8 8 0 1 0 0 5M20 4v6h-6','M18 8a8 8 0 0 0-14 1m0-5v5h5m-3 7a8 8 0 0 0 14-1m0 5v-5h-5'],
  swap:['M3 8h17l-4-4m5 12H4l4 4','M2 12h20m-5-5 5 5-5 5M7 7l-5 5 5 5'],
  'avatar-position':['M8 3v17l-4-4m12 5V4l4 4','M12 2v20m-5-5 5 5 5-5M7 7l5-5 5 5'],
  'toolbar-tools-toggle':['M4 6h16M4 12h16M4 18h16','M12 5h.3M12 12h.3M12 19h.3','M5 6l6 6-6 6m8-12 6 6-6 6',
    'M19 6l-6 6 6 6M11 6l-6 6 6 6','M15 6l-6 6 6 6','M9 6l6 6-6 6'],
  'lookup-split':['M3 4h8v16H3ZM14 12h8m-4-4v8','M3 4h7v16H3Zm11 0h7v16h-7Z'],
  'lookup-add-row':['M4 3h16v8H4ZM12 14v8m-4-4h8','M4 3h16v7H4Zm0 11h16v7H4Z'],
  'lookup-close-extras':['M4 4l16 16M4 20 20 4','M3 5h18v14H3Zm5 4 8 6m0-6-8 6'],
  dictionaries:['M5 3h14v18H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2m-2 16q0-2 2-2h13M9 7h6','M3 4h4v16H3ZM10 4h3v16h-3Zm5 1 3-1 4 15-3 1Z'],
  settings:['M3 6h5m4 0h9M3 12h11m4 0h3M3 18h4m4 0h10M8 4h4v4H8Zm6 6h4v4h-4Zm-7 6h4v4H7Z','M15 4a6 6 0 0 0-7 8L3 17a3 3 0 0 0 4 4l6-6a6 6 0 0 0 7-8l-4 4-4-4Z']
};
const dividerSymbols = ['M12 2v20','M9 3v18m6-18v18','M12 3v3m0 4v4m0 4v3','M12 5l5 7-5 7-5-7Z','M12 10a2 2 0 1 1 0 4 2 2 0 1 1 0-4',''];
const isNavbarMore = id => id === navbarMoreId || id.startsWith('navbar-more-');
const navbarStyle = id => motion.navbar_layout.designs?.[id] || {};
function navbarPictures(id) {
  if (isNavbarDivider(id)) return dividerSymbols.map(navbarPath);
  const key = isNavbarMore(id) ? navbarMoreId : id;
  return [navbarSymbols.get(key), ...(navbarAlternates[key] || []).map(navbarPath)];
}
function navbarImage(id) {
  const img = document.createElement('img');
  img.alt = '';
  img.draggable = false;
  img.src = new URL(motion.navbar_layout.icons[id].file,motion.navbar_icon_directory).href;
  return img;
}
function paintNavbarDesign(node,id) {
  const design = navbarStyle(id);
  const uploaded = design.image && Object.hasOwn(motion.navbar_layout.icons,design.image);
  node.classList.toggle('navbar-image-design', !!uploaded);
  node.classList.toggle('navbar-mirrored', !!design.flipped);
  if (isNavbarLabel(id)) {
    const text = document.createElement('span');
    text.textContent = navbarLabelText(id);
    node.replaceChildren(text);
    node.title = navbarActionTitle(design.action || navbarTitleId);
    node.setAttribute('aria-label',text.textContent+' · '+node.title);
  } else if (uploaded) node.replaceChildren(navbarImage(design.image));
  else if (id === navbarTitleId && !design.variant) node.textContent = navbarLabelText(id);
  else {
    const symbols = navbarPictures(id);
    node.innerHTML = symbols[design.variant] || symbols[0];
    if (id === 'avatar-toggle' && node.querySelector('.side-pane-division')) updateSidePaneButton(node);
  }
  if (design.flipped && !node.firstElementChild) {
    const glyph = document.createElement('span');
    glyph.textContent = node.textContent;
    node.replaceChildren(glyph);
  }
  node.oncontextmenu = event => {
    event.preventDefault();
    openNavbarIconMenu(id,node,{compact:isNavbarLabel(id),design:!isNavbarLabel(id)});
  };
}
function navbarActionTitle(id) {
  const b = navbarButtons.get(id);
  return id === 'command' ? 'Run command…' : id ? b?.getAttribute('aria-label') || b?.title || 'Dictionary search' : 'Image only';
}
let navbarInvoking = false;
function invokeNavbarAction(id, action, anchor) {
  if (action === 'command') return app?.run_navbar_command(id);
  if (action === 'manga-ocr-button') return openToolbarPane('manga_ocr_open');
  if (action === navbarMoreId) return toggleNavbarTools(anchor,id);
  navbarInvoking = true;
  try { navbarButtons.get(action)?.click(); } finally { navbarInvoking = false; }
}
function navbarDesignGrid(id,grid,save) {
  const current = navbarStyle(id);
  const select = (item, patch) => {
    save(patch);
    for (const other of grid.children) other.setAttribute('aria-pressed',String(other===item));
  };
  const add = (title,selected) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.title = b.ariaLabel = title;
    b.setAttribute('aria-pressed',String(!!selected));
    grid.append(b);
    return b;
  };
  navbarPictures(id).forEach((symbol,index) => {
    const title = isNavbarDivider(id) ? ['Line','Double','Dashed','Diamond','Dot','Whitespace'][index] :
      isNavbarMore(id) ? ['Original','Menu','Vertical dots','Double right','Double left','Left','Right'][index] :
      id==='screen-ocr-button' && index===3 ? 'Game controller' : index ? 'Alternate '+index : 'Original';
    const b = add(title,!current.image && index===(current.variant||0));
    b.dataset.variant = index;
    b.innerHTML = symbol;
    if (id===navbarTitleId && index===0) b.textContent='辞';
    if (title==='Whitespace') b.innerHTML=navbarPath('M5 7v10h14V7');
    b.onclick = () => select(b,{variant:index,image:null});
  });
  for (const [index,icon] of motion.navbar_layout.icon_order.entries()) {
    const b = add('Custom image '+(index+1),current.image===icon);
    b.dataset.image = icon;
    b.append(navbarImage(icon));
    b.onclick = () => select(b,{image:icon});
  }
}
