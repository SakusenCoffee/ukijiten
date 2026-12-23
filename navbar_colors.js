// Color bands belong to horizontal positions. Never store a reference to a button
// in a band, so an unoccupied area can be painted before anything is placed there.
const paletteToggle = document.createElement('button');
paletteToggle.type = 'button';
paletteToggle.className = 'navbar-palette-toggle';
paletteToggle.title = paletteToggle.ariaLabel = 'Navbar colors';
paletteToggle.innerHTML = navbarPath('M12 3a9 9 0 1 0 0 18q3 0 2-2.5T16 15h2c6 0 3-12-6-12ZM7 12h.4M10 8h.4M15 8h.4M18 11h.4');
paletteToggle.hidden = true;
paletteToggle.onclick = () => setPaletteEditing(navbarColors.hidden);
navbarEditCancel.after(paletteToggle);
const navbarColors = document.createElement('section');
navbarColors.className = 'navbar-colors';
navbarColors.hidden = true;
navbarColors.ariaLabel = 'Navbar colors';
navbarColors.innerHTML = `
  <div class="navbar-color-window"><div class="navbar-color-track" role="group" aria-label="Choose a color range"></div></div>
  <div class="navbar-color-controls">
    <button data-do="undo" hidden>Undo</button>
    <label><input type="checkbox" data-do="blend">Blend</label>
    <label>Grid <input type="range" min="1" max="4" step="1" aria-label="Divisions per unit"><output></output></label>
    <button data-do="clear" hidden>Reset colors</button>
  </div>
  <div class="navbar-color-chooser" hidden>
    <div class="navbar-color-samples"></div>
    <label class="navbar-color-value"><i></i><input type="text" maxlength="7" aria-label="Hex color" spellcheck="false"></label>
    <div class="navbar-color-sliders">
      <input type="range" aria-label="Hue" max="360">
      <input type="range" aria-label="Saturation" max="100">
      <input type="range" aria-label="Lightness" max="100">
    </div>
    <button data-do="erase">Use theme</button>
    <button data-do="apply" aria-label="Apply color">✓</button>
    <button data-do="cancel" aria-label="Cancel color">×</button>
  </div>`;
const colorTrack = navbarColors.querySelector('.navbar-color-track');
const colorChooser = navbarColors.querySelector('.navbar-color-chooser');
const colorStep = navbarColors.querySelector('input[type=range]');
const colorSliders = [...colorChooser.querySelectorAll('input[type=range]')];
const colorText = colorChooser.querySelector('input[type=text]');
const colorControl = action => navbarColors.querySelector('[data-do="'+action+'"]');
const colorHistory = [];
let colorUnits = [], colorSelection = null, colorPointer = null, previewPalette = null;
function setPaletteEditing(open) {
  paletteToggle.hidden = !navbarEditing;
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
  colorControl('undo').hidden = !colorHistory.length;
  colorControl('clear').hidden = !palette.bands.length;
  colorControl('blend').checked = palette.blend;
}
function clearColorSelection() {
  colorSelection = colorPointer = previewPalette = null;
  colorChooser.hidden = true;
}
function savePalette(next, undo=false) {
  const layout = motion.navbar_layout;
  clearColorSelection();
  if (!undo && JSON.stringify(next)!==JSON.stringify(layout.palette)) {
    colorHistory.push(layout.palette);
    if (colorHistory.length>60) colorHistory.shift();
  }
  saveNavbarLayout({...layout,palette:next});
  syncPaletteControls();
}
colorControl('undo').onclick = () => { if (colorHistory.length) savePalette(colorHistory.pop(),true); };
colorControl('clear').onclick = () => savePalette({...motion.navbar_layout.palette,bands:[]});
colorControl('blend').onchange = event => savePalette({...previewPalette || motion.navbar_layout.palette,blend:event.target.checked});
colorStep.oninput = () => {
  const divisions = Number(colorStep.value);
  navbarColors.querySelector('output').textContent = divisions===1?'1u':'1/'+divisions+'u';
  clearColorSelection();
  paintNavbarColors();
};
colorStep.onchange = () => savePalette({...motion.navbar_layout.palette,divisions:Number(colorStep.value)});
function recolorBands(bands, a, b, color) {
  const next = [];
  for (const [start,end,value] of bands) {
    if (end<=a || start>=b) next.push([start,end,value]);
    else {
      if (start<a) next.push([start,a,value]);
      if (end>b) next.push([b,end,value]);
    }
  }
  if (color) next.push([a,b,color]);
  const merged = [];
  for (const band of next.sort((x,y)=>x[0]-y[0])) {
    const last = merged.at(-1);
    if (last && last[1]===band[0] && last[2]===band[2]) last[1]=band[1];
    else merged.push(band);
  }
  return merged;
}
// Project the same continuous gradient onto each button and the strip below it.
function navbarGradient(palette, left, right) {
  if (!palette.bands.length || right<=left) return '';
  const stops = [];
  const pct = x => ((x-left)*100/(right-left)).toFixed(3)+'%';
  const stop = (color,x) => stops.push(color+' '+pct(x));
  let overlaps = false;
  for (const [i,band] of palette.bands.entries()) {
    const [a,b,color] = band;
    if (a>=right) break;
    if (b<=left) continue;
    overlaps = true;
    const hasLeft = palette.bands[i-1]?.[1]===a, hasRight = palette.bands[i+1]?.[0]===b;
    if (palette.blend && hasLeft && a<=left) {
      const [x,y,c] = palette.bands[i-1];
      stop(c,(x+y)/2);
    }
    if (!hasLeft) stop('transparent',a);
    if (!palette.blend || !hasLeft) stop(color,a);
    if (palette.blend) stop(color,(a+b)/2);
    if (!palette.blend || !hasRight) stop(color,b);
    if (!hasRight) stop('transparent',b);
    if (palette.blend && hasRight && b>=right) {
      const [x,y,c] = palette.bands[i+1];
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
function paintNavbarColors() {
  if (lookupPaneFrame) return;
  const palette = previewPalette || motion.navbar_layout.palette;
  const show = !navbarColors.hidden;
  if (!show && !palette.bands.length && !navbar.querySelector('.has-navbar-paint')) return;
  const bar = navbar.getBoundingClientRect();
  if (!bar.width) return;
  const boxes = [];
  for (const group of Object.values(navbarGroups)) {
    for (const item of group.children) {
      const button = item.querySelector('button.brand') || item;
      const rect = button.getBoundingClientRect();
      if (!rect.width) continue;
      boxes.push({button,left:rect.left-bar.left+navbar.scrollLeft,width:rect.width});
    }
  }
  const width = Math.max(bar.width,navbar.scrollWidth);
  for (const {button,left,width:w} of boxes) {
    const gradient = navbarGradient(palette,left/width,(left+w)/width);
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
  const gap = parseFloat(getComputedStyle(navbar).columnGap)||0;
  const standard = boxes.find(box=>box.button.matches('button:not(.brand)'))?.width || 32;
  colorUnits = navbarUnitGrid(boxes,width,standard+gap,gap);
  const parts = Number(colorStep.value);
  const cells = document.createDocumentFragment();
  for (const unit of colorUnits) {
    const style = unit.button && getComputedStyle(unit.button);
    const base = style?.getPropertyValue('--ui-control') || 'transparent';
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
      const gradient = navbarGradient(palette,a,b);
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
  for (const cell of colorTrack.children) cell.classList.toggle('selected',!!colorSelection &&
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
  openColorChooser();
};
function openColorChooser() {
  const middle = (colorSelection.a+colorSelection.b)/2;
  const existing = motion.navbar_layout.palette.bands.find(([a,b])=>middle>=a && middle<b);
  colorChooser.hidden = false;
  setChooserColor(existing?.[2] || '#5d809e',false);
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
    colorSelection={a:Number(cell.dataset.start),b:Number(cell.dataset.end)};
    highlightColorSelection();
    openColorChooser();
    colorText.focus({preventScroll:true});
    colorText.select();
  }
};
function previewNavbarColor(value) {
  if (!colorSelection) return;
  const palette = motion.navbar_layout.palette;
  previewPalette = {...palette,bands:recolorBands(palette.bands,colorSelection.a,colorSelection.b,value)};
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
  colorChooser.style.setProperty('--sample',hex);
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
};
for (const color of ['#933b35','#af653d','#d8ad65','#3e785e','#2a7587','#395d96','#725393','#9b4469','#222631','#eae1d6']) {
  const swatch = document.createElement('button');
  swatch.style.setProperty('--swatch',color);
  swatch.title=swatch.ariaLabel=color;
  swatch.onclick=()=>setChooserColor(color);
  colorChooser.querySelector('.navbar-color-samples').append(swatch);
}
colorControl('apply').onclick = () => {
  if (!/^#[a-f0-9]{6}$/i.test(colorText.value)) { colorText.focus(); return; }
  previewNavbarColor(colorText.value);
  savePalette(previewPalette);
};
colorControl('cancel').onclick = () => { clearColorSelection();paintNavbarColors(); };
colorControl('erase').onclick = () => { previewNavbarColor(null); savePalette(previewPalette); };
colorChooser.onkeydown = event => {
  if (event.key==='Escape') { event.stopPropagation();colorControl('cancel').click(); }
  if (event.key==='Enter' && event.target===colorText) colorControl('apply').click();
};
