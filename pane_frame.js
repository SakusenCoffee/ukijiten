// The floating window and lookup popup share one set of appearance preferences.
// Frames consume border-box space, so changing their width never scales text.
let paneThemes = {};
const plainFrame = {key:'main',name:'Main',theme:'main',enabled:false,width:1,sides:'1111',color:'#858ca3'};
let lastPanelShape = '';
let frameObserver;
let panelPreviewTint = '';

function paneTheme(scope='main') {
  return paneThemes[scope] || paneThemes.main || plainFrame;
}

function drawPaneFrame(doc, owner, theme, radius, flags, popup) {
  const root = doc.documentElement;
  const enabled = theme.enabled && theme.sides.includes('1');
  const style = root.style;
  const widths = ['top','right','bottom','left'].map((side,i)=>{
    const px = theme.match===false ? theme.widths?.[i] ?? theme.width : theme.width;
    const size = Math.max(1, Math.round(px * (popup ? .6 : 1)));
    const value = enabled && theme.sides[i]==='1' ? 'min('+size+'px,15v'+(i%2 ? 'w' : 'h')+')' : '0px';
    style.setProperty('--edge-'+side,value);
    return value;
  }).join(' ');
  const corners = flags.map(on => on ? radius+'px' : '0px').join(' ');
  root.dataset.paneTheme = theme.theme;
  root.dataset.paneFrame = enabled ? theme.theme : 'none';
  root.dataset.facingPage = enabled && theme.facing || '';
  root.classList.toggle('popup-page', popup);
  style.setProperty('--frame-color', theme.color);
  style.setProperty('--frame-edges',widths);
  style.setProperty('--frame-corners',corners);
  owner.style.borderRadius = corners;
  let frame = doc.getElementById('window-frame');
  if (!frame) {
    frame = doc.createElement('div');
    frame.id = 'window-frame';
    frame.setAttribute('aria-hidden','true');
    for (const side of ['top','right','bottom','left']) {
      const edge = doc.createElement('div');
      edge.dataset.edge = side;
      frame.append(edge);
    }
    doc.body.append(frame);
  }
  frame.hidden = !enabled;
  Array.from(frame.children).forEach((edge,i)=>{
    const image = theme.images?.[edge.dataset.edge];
    const visible = enabled && theme.sides[i]==='1' && theme.match===false && image?.url && !image.hidden;
    edge.hidden = !visible;
    edge.style.backgroundImage = visible ? 'url('+JSON.stringify(image.url)+')' : '';
    edge.dataset.fit = image?.fit || 'cover';
    edge.dataset.asset = image?.asset || '';
  });
}

function reportPanelShape() {
  if (!app?.panel_shape || window.parent !== window) return;
  const r = panel.getBoundingClientRect();
  const style = getComputedStyle(panel);
  const radii = ['TopLeft','TopRight','BottomRight','BottomLeft'].map(c=>parseFloat(style['border'+c+'Radius'])||0);
  const shape = JSON.stringify([r.left,r.top,innerWidth-r.right,innerHeight-r.bottom].map(x=>Math.max(0,x)).concat(
    [1,Math.max(...radii),'corners:'+radii.map(x=>Number(x>0)).join('')]));
  if (lastPanelShape !== shape) {
    lastPanelShape = shape;
    app.panel_shape(shape);
  }
}

function paintMainFrame() {
  if (window.parent !== window) return;
  const theme = paneTheme();
  const outer = theme.enabled && theme.sides.includes('1') ? theme : {};
  drawPaneFrame(document,panel,theme,outer.radius ?? motion.dictionary_corner_radius ?? 23,
    cornerFlags(outer.mode || motion.dictionary_corner_mode || 'all'),false);
  if (!frameObserver) {
    frameObserver = new ResizeObserver(reportPanelShape);
    frameObserver.observe(panel);
  }
  reportPanelShape();
}

function effectivePaneColor() {
  // An embedded settings view shares the dictionary's background, including
  // when the dictionary and the rest of the app use different themes.
  if (window.parent !== window && window.parent.effectivePaneColor) return window.parent.effectivePaneColor();
  const scope = panel.dataset.backgroundPane === 'dictionary' && !document.getElementById('inline-settings') ? 'dictionary' : 'main';
  return panelPreviewTint || paneTheme(scope).tint || motion.panel_color || '#000000';
}

function syncPaneTint() {
  applyPanelColor(effectivePaneColor());
  const swatch = document.querySelector('[data-setting=panel_color] input');
  if (swatch) swatch.value = effectivePaneColor();
}

function applyThemeAppearance(appearance, popup) {
  paneThemes = appearance || {};
  if (popup) {
    if (lastPopupAppearance) paintPopup(document, lastPopupAppearance);
    return;
  }
  paintMainFrame();
  syncPaneTint();
  document.querySelector('.border-controls')?.sync();
  document.querySelector('.popup-sample')?.refresh();
  for (const frame of document.querySelectorAll('.lookup-view-frame')) frame.contentWindow.applyThemeAppearance?.(appearance, false);
}

function appendBorderControls(section, cornerControls) {
  const group = document.createElement('div');
  group.className = 'border-controls';
  group.innerHTML = '<div class="frame-options"><div class="behavior-group"><label>Border <input data-show type="checkbox" role="switch" aria-label="Show border"></label></div>'+
    '<div class="corner-split corner-icons frame-sides" role="group" aria-label="Border sides"></div>'+
    '<div class="behavior-group"><label>Width <input type="number" min="1" max="128" aria-label="Border width in pixels">px</label></div></div>'+
    '<div class="frame-options"><label class="frame-color">Color <input type="color" aria-label="Border color"></label>'+
    '<button type="button" data-default>Reset border</button></div>';
  section.append(group);
  const on = group.querySelector('input[role=switch]');
  const width = group.querySelector('input[type=number]');
  const color = group.querySelector('input[type=color]');
  const sides = group.querySelector('.frame-sides');
  const save = changes => {
    const current = paneTheme();
    themeCommand('frame',{key:current.key,...changes}).catch(error => {
      group.sync();
      wordNotice(error.message);
    });
  };
  on.onchange = () => save({enabled:on.checked});
  width.oninput = () => { if (width.value && width.checkValidity()) save({width:Number(width.value)}); };
  width.onblur = () => group.sync();
  color.oninput = () => document.documentElement.style.setProperty('--frame-color',color.value);
  color.onchange = () => save({color:color.value});
  group.querySelector('[data-default]').onclick = () => save({reset:true});
  cornerControls(group.lastElementChild,'border',save);
  group.lastElementChild.prepend(group.querySelector('.pane-corner-controls'));
  const linked = document.createElement('label');
  linked.className='frame-match';
  linked.innerHTML='Match sides <input type="checkbox" role="switch">';
  group.firstElementChild.append(linked);
  const match = linked.querySelector('input');
  match.onchange=()=>save({match:match.checked});
  const images = document.createElement('div');
  images.className='frame-images';
  group.append(images);
  for (const [index, title] of ['Top','Right','Bottom','Left'].entries()) {
    const button = document.createElement('button');
    button.type = 'button';
    button.title = title + ' border';
    button.setAttribute('aria-label',button.title);
    button.innerHTML = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" aria-hidden="true">'+
      '<rect x="4" y="4" width="16" height="16" rx="2" opacity=".35"/><path stroke-linecap="round" stroke-width="2.8" transform="rotate('+index*90+' 12 12)" d="M5 4h14"/></svg>';
    button.onclick = () => {
      const parts = [...paneTheme().sides];
      parts[index] = parts[index]==='1' ? '0' : '1';
      save({sides:parts.join('')});
    };
    sides.append(button);
    const side = title.toLowerCase();
    const row = document.createElement('div');
    row.className = 'frame-options';
    row.dataset.side = side;
    const update = fields => {
      const images = {...paneTheme().images};
      if (fields) images[side] = {...images[side],...fields};
      else delete images[side];
      save({images});
    };
    row.innerHTML = '<div class="behavior-group"><label>'+title+' <input type="number" min="1" max="128" aria-label="'+title+' border width">px</label></div>'+
      '<div class="image-picker-control"><button data-choose>Choose image…</button>'+
      '<button class="image-visibility">'+imageEyeIcon+'</button><button class="image-remove">×</button></div>'+
      '<button data-edit>Crop / resize…</button><select aria-label="'+title+' image fit">'+
      '<option value="cover">Fill</option><option value="stretch">Stretch</option><option value="tile">Tile</option></select>';
    const choose = row.querySelector('[data-choose]');
    const edgeWidth = row.querySelector('input');
    edgeWidth.onchange = () => {
      if (!edgeWidth.checkValidity() || !edgeWidth.value) { group.sync(); return; }
      const frame = paneTheme();
      const widths = frame.widths?.slice() || new Array(4).fill(frame.width);
      widths[index] = edgeWidth.valueAsNumber;
      save({widths});
    };
    choose.setAttribute('aria-label','Choose '+side+' border image');
    choose.onclick = () => app.edit_border_image(side,true);
    row.querySelector('[data-edit]').onclick = () => app.edit_border_image(side,false);
    row.querySelector('.image-visibility').onclick = () => update({hidden:!paneTheme().images[side]?.hidden});
    row.querySelector('.image-remove').setAttribute('aria-label','Remove '+side+' border image');
    row.querySelector('.image-remove').onclick = () => update(null);
    row.querySelector('select').onchange = event => update({fit:event.target.value});
    images.append(row);
  }
  group.sync = () => {
    const frame = paneTheme();
    on.checked = frame.enabled;
    if (document.activeElement !== width) width.value = frame.width;
    color.value = frame.color;
    const radius = group.querySelector('.pane-corner-controls input');
    if (document.activeElement !== radius) radius.value = frame.radius ?? motion.dictionary_corner_radius ?? 23;
    const flags = cornerFlags(frame.mode || motion.dictionary_corner_mode || 'all');
    group.querySelectorAll('.pane-corner-controls button').forEach((b,i)=>b.setAttribute('aria-pressed',String(flags[i])));
    Array.from(sides.children).forEach((b,i)=>b.setAttribute('aria-pressed',String(frame.sides[i]==='1')));
    match.checked = frame.match !== false;
    width.closest('.behavior-group').hidden = !match.checked;
    images.hidden = match.checked;
    group.querySelectorAll('input:not([data-show]),button:not([data-default])').forEach(el=>el.disabled=!frame.enabled);
    Array.from(images.children).forEach((row,i)=>{
      const item = frame.images?.[row.dataset.side];
      const active = frame.enabled && frame.sides[i]==='1';
      const edgeWidth = row.querySelector('input');
      edgeWidth.disabled = !active;
      edgeWidth.value = frame.widths?.[i] ?? frame.width;
      const choose = row.querySelector('[data-choose]');
      choose.disabled = !active;
      choose.title = item?.path || '';
      choose.textContent = item ? 'Change image…' : 'Choose image…';
      row.querySelectorAll('button:not([data-choose]),select').forEach(control=>control.disabled=!item||!active);
      const eye = row.querySelector('.image-visibility');
      eye.setAttribute('aria-pressed',String(!!item && !item.hidden));
      eye.classList.toggle('image-hidden',!!item?.hidden);
      eye.title = (item?.hidden ? 'Show' : 'Hide')+' '+row.dataset.side+' border image';
      eye.setAttribute('aria-label',eye.title);
      row.querySelector('select').value=item?.fit||'cover';
    });
    syncPaneTint();
  };
  group.sync();
}
