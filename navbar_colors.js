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
  <div class="navbar-color-options">
    <div class="navbar-color-controls">
      <button data-do="undo" title="Undo the last color change">Undo</button>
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
      <div class="navbar-color-picker">
        <div class="navbar-color-field" tabindex="0" role="slider" aria-label="Hue and saturation"
          aria-valuemin="0" aria-valuemax="360" title="Left and right change hue. Up and down change saturation."></div>
        <div class="navbar-color-brightness" tabindex="0" role="slider" aria-label="Brightness"
          aria-orientation="vertical" aria-valuemin="0" aria-valuemax="100" title="Brightness"></div>
      </div>
      <div class="navbar-color-tools">
        <label class="navbar-color-value"><i></i><input type="text" maxlength="7" aria-label="Hex color" spellcheck="false"></label>
        <button data-do="erase" title="Restore the theme color for the selection">Clear color</button>
      </div>
    </div>
  </div>`;
const colorTrack = navbarColors.querySelector('.navbar-color-track');
const colorChooser = navbarColors.querySelector('.navbar-color-chooser');
const colorStep = navbarColors.querySelector('input[type=range]');
const colorField = colorChooser.querySelector('.navbar-color-field');
const colorBrightness = colorChooser.querySelector('.navbar-color-brightness');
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
    savePalette({...motion.navbar_layout.palette,highlight_style:value}, {});
  };
  defaultStyles.append(button);
}
let colorHistory = [], colorStrip = null;
let colorUnits = [], colorSelection = null, colorPointer = null, previewPalette = null;
// Stored edges use eight decimal places. Ignore rounding noise after resizing.
const colorEdgeTolerance = 1e-7;
function setPaletteEditing(open) {
  paletteToggle.setAttribute('aria-pressed',String(open));
  navbarColors.hidden = !open;
  if (!open) {
    finishColorDrag();
    navbarColors.remove();
    colorUnits = [];
    colorStrip = null;
    colorTrack.replaceChildren();
    clearColorSelection();
    paintNavbarColors();
    return;
  }
  const top = navbarEditor.getBoundingClientRect().top;
  navbarEditor.before(navbarColors);
  syncPaletteControls();
  paintNavbarColors();
  showChooserColor('',false);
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
  colorControl('erase').disabled = !colorSelection;
  blend.disabled = !colorSelection || highlight;
  const ranges = colorStrip?.palette.blends || motion.navbar_layout.palette.blends;
  blend.checked = !blend.disabled && ranges.some(([a,b])=>
    a<=colorSelection.a+colorEdgeTolerance && b>=colorSelection.b-colorEdgeTolerance);
  blend.indeterminate = !blend.disabled && !blend.checked &&
    ranges.some(([a,b])=>a<colorSelection.b-colorEdgeTolerance && b>colorSelection.a+colorEdgeTolerance);
}
function clearColorSelection() {
  colorSelection = colorPointer = pickerPointer = previewPalette = null;
  syncColorSelection();
}
// Bulk style changes reset per-button overrides. Undo restores only those
// overrides, never the user's buttons, assignments, positions or images.
function highlightOverrides(layout) {
  const styles = {};
  for (const [id,item] of Object.entries({...layout.designs,...layout.icons})) {
    if (item.highlight_style) styles[id] = item.highlight_style;
  }
  return styles;
}
function copyHighlightStyles(layout, styles, restoreOnly=false) {
  const result = {...layout,icons:{...layout.icons},designs:{...layout.designs}};
  // A native button with no overrides has no design record after restarting.
  for (const id of new Set([...layout.left,...layout.right,...layout.disabled,...layout.icon_order])) {
    if (restoreOnly && !styles[id]) continue;
    const entries = isNavbarIcon(id) ? result.icons : result.designs;
    const item = entries[id];
    if (styles[id] === item?.highlight_style) continue;
    const updated = {...item};
    if (styles[id]) updated.highlight_style = styles[id];
    else delete updated.highlight_style;
    entries[id] = updated;
  }
  return result;
}
function savePalette(next, styles=null, undo=false) {
  const layout = motion.navbar_layout;
  previewPalette = null;
  if (!next.bands.length && !next.blends.length) delete next.strip_widths;
  const updated = styles ? copyHighlightStyles(layout,styles,undo) : layout;
  const changed = JSON.stringify(next)!==JSON.stringify(layout.palette) ||
    (styles && JSON.stringify(updated)!==JSON.stringify(layout));
  if (!undo && changed) {
    const step = {palette:layout.palette};
    if (styles) step.styles = highlightOverrides(layout);
    colorHistory.push(step);
    if (colorHistory.length>60) colorHistory.shift();
  }
  if (changed || undo) {
    // The layout editor's cancel button must not roll back autosaved colors.
    if (navbarOriginalLayout) {
      navbarOriginalLayout.palette = next;
      if (styles) navbarOriginalLayout = copyHighlightStyles(navbarOriginalLayout,styles,undo);
    }
    // The strip is rebuilt synchronously by saveNavbarLayout, including on Undo.
    colorStep.value = next.divisions;
    saveNavbarLayout({...updated,palette:next},colorHistory);
  }
  syncColorSamples(next);
  syncPaletteControls();
  if (colorSelection && undo) {
    colorSelection.cleared = false;
    readSelectedColor();
  }
}
colorControl('highlight').onclick = () => {
  colorSelection = {highlight:true};
  highlightColorSelection();
  readSelectedColor();
};
colorControl('undo').onclick = () => {
  const previous = colorHistory.pop();
  if (previous) savePalette(previous.palette,previous.styles,true);
};
colorControl('clear').onclick = () => {
  savePalette({...motion.navbar_layout.palette,bands:[],blends:[]});
  if (!colorSelection?.highlight) showChooserColor('',false);
};
colorControl('blend').onchange = event => {
  if (!colorSelection) return;
  const enabled = event.target.checked;
  const palette = colorStrip.palette;
  const {a,b} = colorSelection;
  const blends = cutRanges(palette.blends,a,b);
  if (enabled) blends.push([a,b]);
  savePalette({...palette,strip_widths:colorStrip.widths,blends:blends.sort((x,y)=>x[0]-y[0])});
};
colorStep.oninput = () => {
  const divisions = Number(colorStep.value);
  navbarColors.querySelector('output').textContent = divisions===1?'1u':'1/'+divisions+'u';
  paintNavbarColors();
};
colorStep.onchange = () => {
  const divisions = Number(colorStep.value);
  savePalette({...motion.navbar_layout.palette,divisions});
};
function cutRanges(bands, a, b) {
  const next = [];
  for (const band of bands) {
    const [start,end,...value] = band;
    if (end<=a || start>=b) next.push([...band]);
    else {
      if (start<a-colorEdgeTolerance) next.push([start,a,...value]);
      if (end>b+colorEdgeTolerance) next.push([b,end,...value]);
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
// Keep paint on the same physical cells at each end when the window resizes.
// Only the space between the packed groups stretches. No button IDs are saved.
function stripWidths(items,width,slack,gap) {
  let left=0, right=0;
  for (const item of items) {
    if (item.side==='left' && !item.extra) left=item.x+item.width;
    if (item.side==='right' && item.extra===slack && !right) right=width-item.x-item.extra;
  }
  // Leave a positive middle span even when the two groups are touching.
  const margin = Math.max(0,(gap-1)/2);
  if (left+right+2*margin>=width) return [width,0,0];
  return [width,left+margin,right+margin];
}

// Old strips saved only fractions. Recover the width at which a fixed cell
// edge produced that exact fraction, even if the app reopened maximized.
// When no edge matches, anchor the current appearance once.
function legacyStripWidths(palette,items,widths,gap,scale=devicePixelRatio) {
  const [width,left,right] = widths;
  const distances = new Set();
  for (const band of [...palette.bands,...palette.blends]) for (const edge of band.slice(0,2)) {
    if (edge>0 && edge<1) distances.add(Math.min(edge,1-edge));
  }
  let best, error = Infinity;
  for (const item of items) {
    const start = item.x + item.extra;
    const end = start + item.width;
    const edge = end <= left ? end + gap/2 : start >= width-right ? width-start + gap/2 : 0;
    if (!edge) continue;
    for (const distance of distances) {
      for (const pixels of [edge,Math.round(edge)]) {
        // WebEngine reports a float-rounded CSS width on fractional displays.
        const candidate = Math.fround(Math.round(pixels/distance*scale)/scale);
        if (candidate<=left+right || candidate>100000 ||
            Math.abs(pixels/candidate-distance)>1e-8) continue;
        if (Math.abs(candidate-width)<error) {
          best = candidate;
          error = Math.abs(candidate-width);
        }
      }
    }
  }
  return best ? [best,left,right] : widths;
}
function resizeColorPosition(x, widths, width) {
  if (!widths || width===widths[0]) return x;
  const [previous,left,right] = widths;
  const oldX = previous*x;
  const middle = previous-left-right;
  // A narrower layout may now have fewer controls and no free space.
  const size = Math.max(width,left+right+1);
  const factor = Math.max(0,Math.min(1,(oldX-left)/middle));
  return Number(((oldX+factor*(size-previous))/size).toFixed(8));
}
// A manually placed group can have elastic gaps on both sides. Reconstruct
// their edges at the saved width and only stretch the gaps between groups.
function colorProjection(widths,width,slots) {
  if (!widths || widths[0]===width) return x => x;
  if (!slots?.items.length || widths[0] < width-slots.slack) {
    return x => resizeColorPosition(x,widths,width);
  }
  const {items,positions,slack,gap} = slots;
  const previous = widths[0];
  const original = items.map(item => ({...item}));
  positionNavbarSlots(original,positions,previous,previous-width+slack);
  const edges = [[0,0]];
  const margin = gap/2;
  for (const [index,item] of items.entries()) {
    for (const x of [item.x-margin, item.x+item.width+margin]) {
      edges.push([x+original[index].extra, x+item.extra]);
    }
  }
  edges.push([previous,width]);
  return (fraction, isEnd = false) => {
    // When two cells shared an edge before a gap opened, their starts and
    // ends belong to opposite sides of the new gap.
    const x = fraction*previous;
    const tolerance = previous*colorEdgeTolerance;
    let [start,left] = edges[0];
    for (let i=1;i<edges.length;i++) {
      const [end,right] = edges[i];
      if (end > start && (x < end-tolerance || isEnd && x <= end+tolerance)) {
        const offset = Math.max(0, Math.min(1,(x-start)/(end-start)));
        return Number(((left + (right-left)*offset)/width).toFixed(8));
      }
      start = end;
      left = right;
    }
    return 1;
  };
}
function resizePalette(palette,width,slots) {
  const widths = palette.strip_widths;
  if (!widths || widths[0]===width) return palette;
  const fit = colorProjection(widths,width,slots);
  const project = ranges => ranges.map(([a,b,...rest])=>[fit(a),fit(b,true),...rest]).filter(([a,b])=>b>a);
  return {...palette,bands:project(palette.bands),blends:project(palette.blends)};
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
  const palette = colorStrip.palette;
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
  // Keep existing buttons in place to retain focus and scroll position.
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
  const {items,width,slack} = navbarSlots(bar,expanded);
  if (expanded) tools.classList.remove('navbar-measuring');
  const boxes = items.map(item => ({
    button:item.node.querySelector('button.brand') || item.node,
    left:item.x+item.extra, width:item.width,
  }));
  const gap = parseFloat(getComputedStyle(navbar).columnGap)||0;
  const widths = stripWidths(items,width,slack,gap);
  if (app && !previewPalette && !palette.strip_widths && (palette.bands.length || palette.blends.length)) {
    palette.strip_widths = legacyStripWidths(palette,items,widths,gap);
    // This is a format upgrade, not a user edit. Keep the color undo stack.
    app.preference('navbar_layout',JSON.stringify(motion.navbar_layout));
  }
  if (show || palette.blends.length) {
    const standard = boxes.find(box=>box.button.matches('button:not(.brand)'))?.width || 32;
    colorUnits = navbarUnitGrid(boxes,width,standard+gap,gap);
    resolveNavbarColors(colorUnits,show);
  }
  const slots = {items,slack,gap,positions:motion.navbar_layout.positions};
  const visible = resizePalette(palette,width,slots);
  if (!show) return paintColorBands(visible,boxes,width);
  if (colorStrip && colorSelection && !colorSelection.highlight) {
    const fit = colorProjection(colorStrip.widths,width,slots);
    colorSelection.a = fit(colorSelection.a);
    colorSelection.b = fit(colorSelection.b,true);
  }
  const viewport=colorTrack.parentElement;
  const panel = navbarColors.getBoundingClientRect();
  viewport.style.marginLeft = (bar.left-panel.left)+'px';
  viewport.style.width = bar.width+'px';
  colorTrack.style.width = width+'px';
  colorTrack.style.transform = 'translateX('+(-navbar.scrollLeft)+'px)';
  const parts = Number(colorStep.value);
  const cells = document.createDocumentFragment();
  const targets = [];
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
      targets.push({node,a,b,base});
      cells.append(node);
    }
  }
  colorTrack.replaceChildren(cells);
  // A picker drag only changes paint. Reuse the measured buttons and cells
  // until the next layout instead of rebuilding the whole strip on each move.
  colorStrip = {palette:visible, widths,
    repaint:colors=>paintColorBands(colors,boxes,width,targets)};
  colorStrip.repaint(visible);
  highlightColorSelection();
}
function paintColorBands(palette,boxes,width,targets=[]) {
  const bands = navbarPaintSegments(palette,colorUnits,width);
  for (const {button,left,width:w} of boxes) {
    const gradient = navbarGradient(bands,left/width,(left+w)/width);
    button.classList.toggle('has-navbar-paint',!!gradient);
    button.style.setProperty('--navbar-paint',gradient);
    // A band grazing a button's edge must not turn its symbol white.
    const center = (left+w/2)/width;
    const paint = gradient && bands.find(([a,b])=>a<=center && center<b);
    const ink = paint && (contrastLuminance(contrastRGB(paint[2]))>.179 ? '#000' : '#fff');
    button.style.setProperty('--navbar-paint-ink',ink || '');
  }
  for (const {node,a,b,base} of targets) {
    const gradient = navbarGradient(bands,a,b);
    node.style.background = gradient ? gradient+','+base : base;
  }
}
navbar.addEventListener('scroll',()=> {
  if (!navbarColors.hidden) colorTrack.style.transform = 'translateX('+(-navbar.scrollLeft)+'px)';
},{passive:true});
function highlightColorSelection() {
  syncColorSelection();
  for (const cell of colorTrack.children) cell.classList.toggle('selected',!!colorSelection && !colorSelection.highlight &&
    Number(cell.dataset.start)<colorSelection.b-colorEdgeTolerance && Number(cell.dataset.end)>colorSelection.a+colorEdgeTolerance);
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
  const existing = colorStrip.palette.bands.find(([a,b])=>middle>=a && middle<b);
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
    colorSelection={a:Number(cell.dataset.start),b:Number(cell.dataset.end)};
    highlightColorSelection();
    readSelectedColor();
    colorText.focus({preventScroll:true});
    colorText.select();
  }
};
function editSelectedColor(value) {
  colorSelection.cleared = !value;
  const next = colorSelection.highlight ? {...motion.navbar_layout.palette}
    : {...colorStrip.palette,strip_widths:colorStrip.widths};
  if (colorSelection.highlight) {
    if (value) next.highlight_color = value;
    else delete next.highlight_color;
  } else {
    const {a,b} = colorSelection;
    next.bands = recolorBands(next.bands,a,b,value);
    if (!value) next.blends = cutRanges(next.blends,a,b);
  }
  if (!pickerPointer) return savePalette(next);
  previewPalette = next;
  if (colorSelection.highlight) paintHighlightColor(value);
  else colorStrip.repaint(next);
}
// Like the desktop picker, the field shows every hue at full brightness.
// Keep the cursor in HSV while dragging, even at black where RGB loses hue.
let hue = 0, saturation = 0, brightness = 1, pickerPointer = null;
function pickerHex(value) {
  const component = n => {
    const k = (n+hue/60)%6;
    const channel = value * (1-saturation*Math.max(0,Math.min(k,4-k,1)));
    return Math.round(channel*255).toString(16).padStart(2,'0');
  };
  return '#'+component(5)+component(3)+component(1);
}
function setChooserColor(hex,apply=true) {
  const [r,g,b] = contrastRGB(hex).map(x=>x/255);
  brightness = Math.max(r,g,b);
  const delta = brightness-Math.min(r,g,b);
  saturation = brightness ? delta/brightness : 0;
  if (delta) {
    const h = brightness===r ? (g-b)/delta : brightness===g ? (b-r)/delta+2 : (r-g)/delta+4;
    hue = (h*60+360)%360;
  }
  showChooserColor(hex.toLowerCase(),apply);
}
function showChooserColor(hex,apply) {
  if (!hex) {
    hue = saturation = 0;
    brightness = 1;
  }
  colorText.value = hex;
  for (const swatch of colorSamples.children) swatch.classList.toggle('current',swatch.title===hex);
  colorChooser.classList.toggle('no-color',!hex);
  colorChooser.style.setProperty('--sample',hex || 'transparent');
  colorField.style.setProperty('--hue-x',(1-hue/360)*100+'%');
  colorField.style.setProperty('--sat-y',(1-saturation)*100+'%');
  colorBrightness.style.setProperty('--bright-color',pickerHex(1));
  colorBrightness.style.setProperty('--value-y',(1-brightness)*100+'%');
  colorField.setAttribute('aria-valuenow',Math.round(hue));
  colorField.setAttribute('aria-valuetext',hex ? Math.round(hue)+'° hue, '+Math.round(saturation*100)+'% saturation' : 'No color');
  colorBrightness.setAttribute('aria-valuenow',Math.round(brightness*100));
  if (apply && colorSelection) editSelectedColor(hex);
}
const pickerLimit = x => Math.min(1,Math.max(0,x));
function moveColorPicker(event) {
  if (event.pointerId!==pickerPointer?.id) return;
  const control = pickerPointer.control;
  const rect = control.getBoundingClientRect();
  const level = 1-pickerLimit((event.clientY-rect.top)/rect.height);
  if (control===colorField) {
    hue = 360*(1-pickerLimit((event.clientX-rect.left)/rect.width));
    saturation = level;
    if (!brightness) brightness = 1;
  } else {
    brightness = level;
  }
  showChooserColor(pickerHex(brightness),true);
}
function finishColorDrag(event) {
  if (!pickerPointer || (event && event.pointerId!==pickerPointer.id)) return;
  pickerPointer = null;
  if (previewPalette) savePalette(previewPalette);
}
for (const control of [colorField,colorBrightness]) {
  control.onpointerdown = event => {
    if (event.button!==0 || pickerPointer) return;
    event.preventDefault();
    control.focus({preventScroll:true});
    if (event.isTrusted) control.setPointerCapture(event.pointerId);
    pickerPointer = {id:event.pointerId,control};
    moveColorPicker(event);
  };
  control.onpointermove = moveColorPicker;
  control.onpointerup = event => {
    moveColorPicker(event);
    finishColorDrag(event);
  };
  control.onlostpointercapture = control.onpointercancel = finishColorDrag;
  control.onkeydown = event => {
    const step = event.shiftKey ? 10 : 1;
    const delta = {ArrowUp:step,ArrowRight:step,ArrowDown:-step,ArrowLeft:-step}[event.key];
    if (!delta) return;
    event.preventDefault();
    if (control===colorBrightness) brightness = pickerLimit(brightness+delta/100);
    else {
      if (event.key==='ArrowUp' || event.key==='ArrowDown') saturation = pickerLimit(saturation+delta/100);
      else hue = Math.min(360,Math.max(0,hue-delta));
      if (!brightness) brightness = 1;
    }
    showChooserColor(pickerHex(brightness),true);
  };
}
colorText.oninput = () => {
  if (/^#?[a-f0-9]{6}$/i.test(colorText.value)) setChooserColor('#'+colorText.value.slice(-6));
};
colorText.onblur = () => {
  if (!/^#[a-f0-9]{6}$/i.test(colorText.value)) {
    if (colorSelection) readSelectedColor();
    else showChooserColor('',false);
  }
};
colorControl('erase').onclick = () => showChooserColor('',true);
colorText.onkeydown = event => {
  if (event.key==='Enter') colorText.blur();
};
