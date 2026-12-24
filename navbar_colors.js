// Color bands belong to horizontal positions. Never store a reference to a button
// in a band, so an unoccupied area can be painted before anything is placed there.
const paletteToggle = document.createElement('button');
paletteToggle.type = 'button';
paletteToggle.className = 'navbar-palette-toggle';
paletteToggle.title = paletteToggle.ariaLabel = 'Navbar colors';
paletteToggle.innerHTML = navbarPath('M12 3a9 9 0 1 0 0 18q3 0 2-2.5T16 15h2c6 0 3-12-6-12ZM7 12h.4M10 8h.4M15 8h.4M18 11h.4');
paletteToggle.setAttribute('aria-pressed','false');
paletteToggle.onclick = () => {
  if (!navbarEditing) setNavbarEditing(true);
  if (navbarEditing) setPaletteEditing(navbarColors.hidden);
};
navbarEditToggle.before(paletteToggle);
const navbarColors = document.createElement('section');
navbarColors.className = 'navbar-colors';
navbarColors.hidden = true;
navbarColors.ariaLabel = 'Navbar colors';
navbarColors.innerHTML = `
  <div class="navbar-color-window"><div class="navbar-color-track" role="group" aria-label="Choose a color range"></div></div>
  <div class="navbar-color-controls">
    <button data-do="save">Apply</button>
    <button data-do="undo">Undo</button>
    <label><input type="checkbox" data-do="blend">Blend</label>
    <label>Grid <input type="range" min="1" max="4" step="1" aria-label="Divisions per unit"><output></output></label>
    <button data-do="highlight" aria-pressed="false" title="Change the highlight color throughout the app"><i></i>Highlight color</button>
    <div class="navbar-highlight-default">Set default highlight
      <div class="navbar-highlight-styles" role="group" aria-label="Set default highlight"></div>
    </div>
    <button data-do="clear" hidden>Reset all cells</button>
  </div>
  <div class="navbar-color-chooser">
    <div class="navbar-color-samples"></div>
    <label class="navbar-color-value"><i></i><input type="text" maxlength="7" aria-label="Hex color" spellcheck="false"></label>
    <div class="navbar-color-sliders">
      <input type="range" aria-label="Hue" max="360">
      <input type="range" aria-label="Saturation" max="100">
      <input type="range" aria-label="Lightness" max="100">
    </div>
    <button data-do="erase" title="Restore the theme color for the selection">Clear color</button>
    <button data-do="apply" aria-label="Apply color">✓</button>
    <button data-do="cancel" aria-label="Cancel color">×</button>
  </div>`;
const colorTrack = navbarColors.querySelector('.navbar-color-track');
const colorChooser = navbarColors.querySelector('.navbar-color-chooser');
const colorStep = navbarColors.querySelector('input[type=range]');
const colorSliders = [...colorChooser.querySelectorAll('input[type=range]')];
const colorText = colorChooser.querySelector('input[type=text]');
const colorSamples = colorChooser.querySelector('.navbar-color-samples');
let baseSwatches = [];
const colorControl = action => navbarColors.querySelector('[data-do="'+action+'"]');
const defaultStyles = navbarColors.querySelector('.navbar-highlight-styles');
for (const [value,label,title] of navbarHighlightOptions) {
  const button = document.createElement('button');
  button.type = 'button';
  button.dataset.highlightStyle = value;
  button.textContent = label;
  button.title = 'Set all buttons to '+title.toLowerCase();
  button.onclick = () => {
    if (previewPalette) savePalette(previewPalette);
    savePalette({...motion.navbar_layout.palette,highlight_style:value}, {});
  };
  defaultStyles.append(button);
}
const colorHistory = [];
let colorUnits = [], colorSelection = null, colorPointer = null, previewPalette = null;
function setPaletteEditing(open) {
  paletteToggle.setAttribute('aria-pressed',String(open));
  navbarColors.hidden = !open;
  if (!navbarEditing) colorHistory.length = 0;
  if (!open) {
    navbarColors.remove();
    colorUnits = [];
    colorTrack.replaceChildren();
    clearColorSelection();
    paintNavbarColors();
    return;
  }
  const top = navbarEditor.getBoundingClientRect().top;
  navbarEditor.before(navbarColors);
  syncPaletteControls();
  paintNavbarColors();
  if (colorSamples.firstElementChild) setChooserColor(colorSamples.firstElementChild.title,false);
  if (!matchMedia('(prefers-reduced-motion:reduce)').matches) {
    navbarEditor.animate([{translate:'0 '+(top-navbarEditor.getBoundingClientRect().top)+'px'},{translate:'0 0'}],
      {duration:170,easing:'ease-out'});
    navbarColors.animate([{opacity:0},{opacity:1}],{duration:160});
  }
}
function syncPaletteControls() {
  const palette = motion.navbar_layout.palette;
  colorStep.value = palette.divisions;
  navbarColors.querySelector('output').textContent = palette.divisions===1?'1u':'1/'+palette.divisions+'u';
  colorControl('undo').disabled = !colorHistory.length;
  colorControl('clear').hidden = !palette.bands.length && !palette.blends.length;
  for (const button of defaultStyles.children) {
    button.setAttribute('aria-pressed',String(button.dataset.highlightStyle === navbarHighlightStyle({})));
  }
  syncColorSelection();
}
function syncColorSelection() {
  const blend = colorControl('blend');
  const highlight = !!colorSelection?.highlight;
  colorControl('highlight').setAttribute('aria-pressed',String(highlight));
  colorControl('erase').disabled = colorControl('cancel').disabled = !colorSelection;
  colorControl('apply').disabled = !colorSelection || !colorText.value;
  blend.disabled = !colorSelection || highlight;
  const ranges = motion.navbar_layout.palette.blends;
  blend.checked = !blend.disabled && ranges.some(([a,b])=>a<=colorSelection.a && b>=colorSelection.b);
  blend.indeterminate = !blend.disabled && !blend.checked &&
    ranges.some(([a,b])=>a<colorSelection.b && b>colorSelection.a);
}
function clearColorSelection() {
  colorSelection = colorPointer = previewPalette = null;
  syncColorSelection();
}
// Bulk style changes reset per-button overrides. Undo restores only those
// overrides, never the user's buttons, assignments, positions or images.
function copyHighlightStyles(layout, from) {
  const result = {...layout};
  for (const key of ['icons','designs']) {
    result[key] = {...layout[key]};
    for (const [id, item] of Object.entries(layout[key])) {
      const value = from[key]?.[id]?.highlight_style;
      if (value === item.highlight_style) continue;
      const updated = {...item};
      if (value) updated.highlight_style = value;
      else delete updated.highlight_style;
      result[key][id] = updated;
    }
  }
  return result;
}
function savePalette(next, styles=null, undo=false) {
  const layout = motion.navbar_layout;
  previewPalette = null;
  const updated = styles ? copyHighlightStyles(layout,styles) : layout;
  if (!undo && (JSON.stringify(next)!==JSON.stringify(layout.palette) ||
      (styles && JSON.stringify(updated)!==JSON.stringify(layout)))) {
    colorHistory.push({palette:layout.palette,styles:styles ? layout : null});
    if (colorHistory.length>60) colorHistory.shift();
  }
  saveNavbarLayout({...updated,palette:next});
  syncColorSamples(next);
  syncPaletteControls();
  if (colorSelection) {
    if (undo) colorSelection.cleared = false;
    readSelectedColor();
  }
}
colorControl('save').onclick = () => {
  if (colorSelection && colorText.value && !validChooserColor()) return;
  if (previewPalette) savePalette(previewPalette);
  // Keep the color checkpoint independent of pending layout edits and Undo.
  navbarOriginalLayout.palette = motion.navbar_layout.palette;
  navbarOriginalLayout = copyHighlightStyles(navbarOriginalLayout,motion.navbar_layout);
};
colorControl('highlight').onclick = () => {
  if (previewPalette) savePalette(previewPalette);
  colorSelection = {highlight:true};
  highlightColorSelection();
  readSelectedColor();
};
colorControl('undo').onclick = () => {
  const previous = colorHistory.pop();
  if (previous) savePalette(previous.palette,previous.styles,true);
};
colorControl('clear').onclick = () => savePalette({...motion.navbar_layout.palette,bands:[],blends:[]});
colorControl('blend').onchange = event => {
  if (!colorSelection) return;
  const enabled = event.target.checked;
  if (previewPalette) savePalette(previewPalette);
  const palette = motion.navbar_layout.palette;
  const {a,b} = colorSelection;
  const blends = cutRanges(palette.blends,a,b);
  if (enabled) blends.push([a,b]);
  savePalette({...palette,blends:blends.sort((x,y)=>x[0]-y[0])});
};
colorStep.oninput = () => {
  const divisions = Number(colorStep.value);
  navbarColors.querySelector('output').textContent = divisions===1?'1u':'1/'+divisions+'u';
  paintNavbarColors();
};
colorStep.onchange = () => {
  const divisions = Number(colorStep.value);
  if (previewPalette) savePalette(previewPalette);
  savePalette({...motion.navbar_layout.palette,divisions});
};
function cutRanges(bands, a, b) {
  const next = [];
  for (const band of bands) {
    const [start,end,...value] = band;
    if (end<=a || start>=b) next.push([...band]);
    else {
      if (start<a) next.push([start,a,...value]);
      if (end>b) next.push([b,end,...value]);
    }
  }
  return next;
}
function recolorBands(bands, a, b, color) {
  const next = cutRanges(bands,a,b);
  if (color) next.push([a,b,color]);
  const merged = [];
  for (const band of next.sort((x,y)=>x[0]-y[0])) {
    const last = merged.at(-1);
    if (last && last[1]===band[0] && last[2]===band[2]) last[1]=band[1];
    else merged.push(band);
  }
  return merged;
}
// Split even a solid band at the edges of a blend. Adjacent selections
// remain independent, including when both have Blend switched on.
function navbarPaintSegments(palette, units, width) {
  if (!palette.blends.length) return palette.bands;
  let outside = palette.bands;
  const inside = [];
  for (const range of palette.blends) {
    const [a,b] = range;
    outside = cutRanges(outside,a,b);
    let colors = [];
    for (const unit of units) {
      const x = Math.max(a,unit.left/width), y = Math.min(b,unit.right/width);
      if (unit.hex && y-x>1e-8) colors.push([x,y,unit.hex]);
    }
    for (const [start,end,color] of palette.bands) {
      if (start<b && end>a) colors = recolorBands(colors,Math.max(start,a),Math.min(end,b),color);
    }
    for (const [start,end,color] of colors) inside.push([start,end,color,range]);
  }
  return outside.concat(inside).sort((x,y)=>x[0]-y[0]);
}
// Project the same continuous gradient onto each button and the strip below it.
function navbarGradient(bands, left, right) {
  if (!bands.length || right<=left) return '';
  const stops = [];
  const pct = x => ((x-left)*100/(right-left)).toFixed(3)+'%';
  const stop = (color,x) => stops.push(color+' '+pct(x));
  let overlaps = false;
  for (const [i,band] of bands.entries()) {
    const [a,b,color,range] = band;
    if (a>=right) break;
    if (b<=left) continue;
    overlaps = true;
    const hasLeft = bands[i-1]?.[1]===a, hasRight = bands[i+1]?.[0]===b;
    const mixLeft = range && hasLeft && bands[i-1][3]===range;
    const mixRight = range && hasRight && bands[i+1][3]===range;
    if (mixLeft && a<=left) {
      const [x,y,c] = bands[i-1];
      stop(c,(x+y)/2);
    }
    if (!hasLeft) stop('transparent',a);
    if (!mixLeft) stop(color,a);
    if (mixLeft || mixRight) stop(color,(a+b)/2);
    if (!mixRight) stop(color,b);
    if (!hasRight) stop('transparent',b);
    if (mixRight && b>=right) {
      const [x,y,c] = bands[i+1];
      stop(c,(x+y)/2);
    }
  }
  return overlaps?'linear-gradient(90deg,'+stops.join(',')+')':'';
}
function navbarUnitGrid(boxes,width,step,gap) {
  const units = [];
  const fill = (left,right,n,button=null) => {
    for (let i=0;i<n;i++) units.push({left:left+(right-left)*i/n,right:left+(right-left)*(i+1)/n,button});
  };
  let x=0;
  for (const box of boxes) {
    const left = Math.max(x,box.left-gap/2);
    if (left-x>step*.58) fill(x,left,Math.max(1,Math.round((left-x)/step)));
    else if (units.length) units.at(-1).right=left;
    else if (left>0) fill(0,left,1);
    const right = Math.min(width,box.left+box.width+gap/2);
    fill(left,right,Math.max(1,Math.round((box.width+gap)/step)),box.button);
    x=right;
  }
  if (x<width) fill(x,width,Math.max(1,Math.round((width-x)/step)));
  return units;
}
function snapNavbarColorDrop(clientX,paintedOnly=false) {
  if (navbarColors.hidden) return null;
  const bar = navbar.getBoundingClientRect();
  const x = clientX-bar.left+navbar.scrollLeft;
  const unit = colorUnits.find(u=>!u.button && x>=u.left && x<u.right);
  if (!unit) return null;
  const palette = previewPalette || motion.navbar_layout.palette;
  if (paintedOnly && !palette.bands.some(([a,b])=>a*bar.width < unit.right-.5 && b*bar.width > unit.left+.5)) return null;
  return (unit.left+unit.right)/2/bar.width;
}
// Let WebEngine normalize shorthand hex and HSL (including custom icon
// hues). Transparent texture overlays are not solid button colors.
const sampleStyle = document.createElement('span').style;
function themeStops(background) {
  sampleStyle.background = '';
  sampleStyle.background = background;
  return Array.from(sampleStyle.background.matchAll(/rgb\((\d+), (\d+), (\d+)\)/g),
    match => '#'+match.slice(1).map(c=>Number(c).toString(16).padStart(2,'0')).join(''));
}
function resolveNavbarColors(units,show) {
  const backgrounds = new Map();
  function stops(value) {
    if (!backgrounds.has(value)) backgrounds.set(value,themeStops(value));
    return backgrounds.get(value);
  }
  const root = getComputedStyle(navbar);
  if (show) stops(root.getPropertyValue('--ui-control'));
  for (const unit of units) {
    unit.base = (unit.button && getComputedStyle(unit.button).getPropertyValue('--ui-control')) || 'transparent';
    const colors = stops(unit.base);
    unit.hex = colors[Math.floor((colors.length-1)/2)];
  }
  if (!show) return;
  for (const button of navbarDisabled.querySelectorAll('[data-navbar-button]')) {
    stops(getComputedStyle(button).getPropertyValue('--ui-control'));
  }
  // Read the theme above the app-wide highlight override on body. Keep its
  // original highlight available even while previewing a different color.
  const theme = getComputedStyle(document.documentElement);
  stops(theme.getPropertyValue('--ui-selected'));
  stops(theme.getPropertyValue('--ui-active') || theme.getPropertyValue('--accent'));
  for (const key of ['--muted','--text']) stops(root.getPropertyValue(key));
  const colors = new Set([...backgrounds.values()].flat());
  for (const color of ['#933b35','#af653d','#d8ad65','#3e785e','#2a7587','#395d96','#725393','#9b4469','#222631','#eae1d6']) colors.add(color);
  baseSwatches = [...colors];
  syncColorSamples(previewPalette || motion.navbar_layout.palette);
}
function syncColorSamples(palette) {
  const colors = new Set(baseSwatches);
  for (const [, , color] of palette.bands) colors.add(color.toLowerCase());
  if (palette.highlight_color) colors.add(palette.highlight_color.toLowerCase());
  const key = [...colors].join();
  if (colorSamples.dataset.colors === key) return;
  colorSamples.dataset.colors = key;
  // A slider can change the last swatch every frame. Keep the other
  // buttons in place so the list keeps its focus and scroll position.
  let index = 0;
  for (const color of colors) {
    let swatch = colorSamples.children[index++];
    if (!swatch) {
      swatch = document.createElement('button');
      swatch.type = 'button';
      swatch.onclick = () => setChooserColor(swatch.title);
      colorSamples.append(swatch);
    }
    if (swatch.title === color) continue;
    swatch.style.setProperty('--swatch',color);
    swatch.title = swatch.ariaLabel = color;
    swatch.classList.toggle('current',colorText.value.toLowerCase()===color);
  }
  while (colorSamples.childElementCount > index) colorSamples.lastElementChild.remove();
}
function paintHighlightColor(color) {
  const ink = applyAppHighlight(document,color);
  navbar.style.setProperty('--navbar-highlight-color',color || '');
  navbar.style.setProperty('--navbar-highlight-ink',ink);
  colorControl('highlight').style.setProperty('--navbar-highlight-color',color || '');
}
function paintNavbarColors() {
  const palette = previewPalette || motion.navbar_layout.palette;
  paintHighlightColor(palette.highlight_color);
  if (lookupPaneFrame) return;
  const show = !navbarColors.hidden;
  if (!show && !palette.bands.length && !palette.blends.length && !navbar.querySelector('.has-navbar-paint')) return;
  const bar = navbar.getBoundingClientRect();
  if (!bar.width) return;
  // Sample the editor's full layout, even if one or several menus are
  // collapsed. Opening a menu moves controls without repainting them.
  const expanded = !navbarEditing && !!toolItems.childElementCount;
  if (expanded) tools.classList.add('navbar-measuring');
  const {items,width} = navbarSlots(bar,expanded);
  if (expanded) tools.classList.remove('navbar-measuring');
  const boxes = items.map(item => ({
    button:item.node.querySelector('button.brand') || item.node,
    left:item.x+item.extra, width:item.width,
  }));
  if (show || palette.blends.length) {
    const gap = parseFloat(getComputedStyle(navbar).columnGap)||0;
    const standard = boxes.find(box=>box.button.matches('button:not(.brand)'))?.width || 32;
    colorUnits = navbarUnitGrid(boxes,width,standard+gap,gap);
    resolveNavbarColors(colorUnits,show);
  }
  const bands = navbarPaintSegments(palette,colorUnits,width);
  for (const {button,left,width:w} of boxes) {
    const gradient = navbarGradient(bands,left/width,(left+w)/width);
    button.classList.toggle('has-navbar-paint',!!gradient);
    button.style.setProperty('--navbar-paint',gradient);
  }
  if (!show) return;
  const viewport=colorTrack.parentElement;
  const panel = navbarColors.getBoundingClientRect();
  viewport.style.marginLeft = (bar.left-panel.left)+'px';
  viewport.style.width = bar.width+'px';
  colorTrack.style.width = width+'px';
  colorTrack.style.transform = 'translateX('+(-navbar.scrollLeft)+'px)';
  const parts = Number(colorStep.value);
  const cells = document.createDocumentFragment();
  for (const unit of colorUnits) {
    const base = unit.base;
    for (let i=0;i<parts;i++) {
      const node = document.createElement('span');
      const a = (unit.left+(unit.right-unit.left)*i/parts)/width;
      const b = (unit.left+(unit.right-unit.left)*(i+1)/parts)/width;
      node.className = 'navbar-color-cell';
      node.setAttribute('role','button');
      node.tabIndex = cells.childElementCount ? -1 : 0;
      const item = unit.button?.ariaLabel || unit.button?.title || 'Empty space';
      node.setAttribute('aria-label',item+' · Color cell '+(cells.childElementCount+1));
      node.dataset.start = a.toFixed(8);
      node.dataset.end = b.toFixed(8);
      node.dataset.unitStart = i===0;
      node.dataset.for = unit.button?.id || '';
      node.style.left = (100*a)+'%';
      node.style.width = (100*(b-a))+'%';
      const gradient = navbarGradient(bands,a,b);
      node.style.background = gradient ? gradient+','+base : base;
      cells.append(node);
    }
  }
  colorTrack.replaceChildren(cells);
  highlightColorSelection();
}
navbar.addEventListener('scroll',()=> {
  if (!navbarColors.hidden) colorTrack.style.transform = 'translateX('+(-navbar.scrollLeft)+'px)';
},{passive:true});
function highlightColorSelection() {
  syncColorSelection();
  for (const cell of colorTrack.children) cell.classList.toggle('selected',!!colorSelection && !colorSelection.highlight &&
    Number(cell.dataset.start)<colorSelection.b && Number(cell.dataset.end)>colorSelection.a);
}
function dragColorRange(x) {
  const local = x-colorTrack.getBoundingClientRect().left;
  const target = [...colorTrack.children].find(cell=>cell.offsetLeft+cell.offsetWidth>local) || colorTrack.lastElementChild;
  if (!target || !colorPointer) return;
  colorSelection = {a:Math.min(colorPointer.a,Number(target.dataset.start)), b:Math.max(colorPointer.b,Number(target.dataset.end))};
  highlightColorSelection();
}
colorTrack.onpointerdown = event => {
  if (event.button!==0 || !event.target.matches('.navbar-color-cell')) return;
  event.preventDefault();
  if (previewPalette) savePalette(previewPalette);
  if (event.isTrusted) colorTrack.setPointerCapture(event.pointerId);
  const {start,end} = event.target.dataset;
  colorPointer = {id:event.pointerId,a:Number(start),b:Number(end)};
  dragColorRange(event.clientX);
};
colorTrack.onpointermove = e => { if (e.pointerId===colorPointer?.id) dragColorRange(e.clientX); };
colorTrack.onpointercancel = () => { clearColorSelection();paintNavbarColors(); };
colorTrack.onpointerup = event => {
  if (event.pointerId!==colorPointer?.id) return;
  dragColorRange(event.clientX);
  colorPointer = null;
  readSelectedColor();
};
function readSelectedColor() {
  if (colorSelection.cleared) return showChooserColor('',false);
  if (colorSelection.highlight) {
    const style = getComputedStyle(navbar);
    const color = motion.navbar_layout.palette.highlight_color ||
      themeStops(style.getPropertyValue('--ui-active') || style.getPropertyValue('--accent'))[0];
    setChooserColor(color || colorSamples.firstElementChild.title,false);
    return;
  }
  const middle = (colorSelection.a+colorSelection.b)/2;
  const existing = motion.navbar_layout.palette.bands.find(([a,b])=>middle>=a && middle<b);
  const x = middle * parseFloat(colorTrack.style.width);
  const unit = colorUnits.find(u=>x>=u.left && x<u.right);
  const color = existing?.[2] || unit?.hex;
  if (color) setChooserColor(color,false);
  else showChooserColor('',false);
}
colorTrack.onkeydown = event => {
  const cell = event.target;
  if (!cell.matches('.navbar-color-cell')) return;
  if (event.key==='ArrowLeft' || event.key==='ArrowRight') {
    event.preventDefault();
    const next = event.key==='ArrowLeft' ? cell.previousElementSibling : cell.nextElementSibling;
    if (!next) return;
    cell.tabIndex = -1;
    next.tabIndex = 0;
    next.focus({preventScroll:true});
  } else if (event.key==='Enter' || event.key===' ') {
    event.preventDefault();
    if (previewPalette) savePalette(previewPalette);
    colorSelection={a:Number(cell.dataset.start),b:Number(cell.dataset.end)};
    highlightColorSelection();
    readSelectedColor();
    colorText.focus({preventScroll:true});
    colorText.select();
  }
};
function previewNavbarColor(value) {
  if (!colorSelection) return;
  colorSelection.cleared = !value;
  const palette = motion.navbar_layout.palette;
  if (colorSelection.highlight) {
    previewPalette = {...palette};
    if (value) previewPalette.highlight_color = value;
    else delete previewPalette.highlight_color;
    paintHighlightColor(value);
    syncColorSamples(previewPalette);
    return;
  }
  const {a,b} = colorSelection;
  previewPalette = {...palette,bands:recolorBands(palette.bands,a,b,value)};
  if (!value) previewPalette.blends = cutRanges(palette.blends,a,b);
  paintNavbarColors();
}
function setChooserColor(hex,apply=true) {
  const [r,g,b] = hex.slice(1).match(/../g).map(x=>parseInt(x,16)/255);
  const max=Math.max(r,g,b), min=Math.min(r,g,b), delta=max-min, l=(max+min)/2;
  let h=0;
  if (delta) h=max===r?(g-b)/delta:max===g?(b-r)/delta+2:(r-g)/delta+4;
  const values=[(h*60+360)%360,delta?100*delta/(1-Math.abs(2*l-1)):0,l*100];
  colorSliders.forEach((slider,i)=>slider.value=Math.round(values[i]));
  showChooserColor(hex,apply);
}
function showChooserColor(hex,apply) {
  colorText.value=hex;
  for (const swatch of colorSamples.children) swatch.classList.toggle('current',swatch.title===hex.toLowerCase());
  colorChooser.classList.toggle('no-color',!hex);
  colorControl('apply').disabled = !colorSelection || !hex;
  colorChooser.style.setProperty('--sample',hex || 'transparent');
  colorChooser.style.setProperty('--hue',colorSliders[0].value);
  if (apply) previewNavbarColor(hex);
}
for (const slider of colorSliders) slider.oninput = () => {
  const [h,s,l] = colorSliders.map(x=>Number(x.value));
  const rgb = [0,8,4].map(n=>{
    const k=(n+h/30)%12;
    const c=l/100-s/100*Math.min(l/100,1-l/100)*Math.max(-1,Math.min(k-3,9-k,1));
    return Math.round(c*255).toString(16).padStart(2,'0');
  });
  showChooserColor('#'+rgb.join(''),true);
};
colorText.oninput = () => {
  if (/^#?[a-f0-9]{6}$/i.test(colorText.value)) setChooserColor('#'+colorText.value.slice(-6));
  else {
    colorControl('apply').disabled = true;
    previewPalette = null;
    if (colorSelection) {
      colorSelection.cleared = false;
      paintNavbarColors();
    }
  }
};
function validChooserColor() {
  if (/^#[a-f0-9]{6}$/i.test(colorText.value)) return true;
  colorText.focus();
  return false;
}
colorControl('apply').onclick = () => {
  if (!colorSelection || !validChooserColor()) return;
  previewNavbarColor(colorText.value);
  savePalette(previewPalette);
};
colorControl('cancel').onclick = () => {
  if (colorSelection) readSelectedColor();
  clearColorSelection();
  paintNavbarColors();
};
colorControl('erase').onclick = () => { previewNavbarColor(null); savePalette(previewPalette); };
colorChooser.onkeydown = event => {
  if (event.key==='Escape') { event.stopPropagation();colorControl('cancel').click(); }
  if (event.key==='Enter' && event.target===colorText) colorControl('apply').click();
};
