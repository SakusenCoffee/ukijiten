// Shared by the WebEngine popup and the script-free preview in Popup settings.
function paintPopup(doc, values) {
  const root = doc.documentElement;
  const color = values.background_color || '#141414';
  const rgb = [1,3,5].map(i => parseInt(color.slice(i,i+2),16));
  const light = rgb[0]*.2126 + rgb[1]*.7152 + rgb[2]*.0722 > 150;
  const opacity = (values.opacity ?? 100) / 100;
  root.style.backgroundColor = 'transparent';
  root.style.colorScheme = light ? 'light' : 'dark';
  root.style.setProperty('--text',light ? '#15191b' : '#eee');
  root.style.setProperty('--muted',light ? '#44525c' : '#aeb5c5');
  doc.body.style.backgroundColor = 'rgba('+rgb.join(',')+','+opacity+')';
  doc.body.style.color = 'var(--text)';
  const image = doc.getElementById('popup-background');
  const visible = values.background_show_popup !== false && values.background_url;
  const strength = opacity * (values.dictionary_image_opacity ?? 100)/100 * (100-(values.image_dim ?? 82))/100;
  image.style.backgroundImage = visible && strength ? 'url('+JSON.stringify(values.background_url)+')' : 'none';
  image.style.opacity = strength;
  image.style.filter = 'blur('+(values.image_blur ?? values.dictionary_image_blur ?? 0)+'px)';
  image.style.transform = 'scale('+(values.background_mirror_x?-1:1)+','+(values.background_mirror_y?-1:1)+')';
}

// Use the same font stack in main entries, split lookups and the scan popup.
function applyEntryFonts(values) {
  document.documentElement.classList.toggle('vertical-entries',!!values.vertical_entries);
  applyEntryPosition(values);
  document.documentElement.style.setProperty('--entry-column-characters',Math.max(4,Math.min(80,Number(values.entry_column_characters??24))));
  applyEntryOrder(values);
  scheduleVerticalFit();
  const root = document.documentElement.style;
  for (const key of ['font_headword','font_reading','font_definition','font_example','font_frequency','font_pitch']) {
    if (Number.isFinite(values[key])) root.setProperty('--'+key.replaceAll('_','-'),values[key]+'px');
  }
  for(const part of ['headword','reading','definition','example','frequency','pitch']){
    const name='--entry-color-'+part;
    const value = values['entry_override_'+part] ? values['entry_color_'+part] || '#ffffff' : '';
    root.setProperty(name,value);
    root.setProperty('--personal-'+part,values.entry_override_theme ? value : '');
  }
  if (typeof values.font_family === 'string') {
    if (values.font_family) {
      // JSON quoting keeps spaces and punctuation inside a single CSS family name.
      root.setProperty('--entry-font-family', JSON.stringify(values.font_family)+', "Noto Sans CJK JP", "Noto Sans CJK SC", "Noto Sans CJK TC", sans-serif');
    } else root.removeProperty('--entry-font-family');
  }
}

const defaultEntryOrder=['headword','reading','frequency','pitch','definition','example'];
const entryOrderState=new WeakMap();
function normalizedEntryOrder(raw){return Array.isArray(raw)&&raw.length===6&&new Set(raw).size===6&&raw.every(part=>defaultEntryOrder.includes(part))?raw:defaultEntryOrder;}
function entryOrderFor(values,vertical=!!values.vertical_entries){return values[vertical?'entry_order_vertical':'entry_order_horizontal']||values.entry_order;}
const linkedEntryParts=['headword','frequency','pitch'];
function orderedEntryParts(raw,vertical){
  const order=[...normalizedEntryOrder(raw)];if(!vertical)return order;
  const start=order.findIndex(part=>linkedEntryParts.includes(part));
  return [...order.slice(0,start),...order.filter(part=>linkedEntryParts.includes(part)),...order.slice(start).filter(part=>!linkedEntryParts.includes(part))];
}
function moveEntryPart(raw,part,target,after,vertical){
  const order=orderedEntryParts(raw,vertical);
  let moving=[part],anchor=target;
  if(vertical){
    const linked=order.filter(item=>linkedEntryParts.includes(item));
    if(linked.includes(part)&&!linked.includes(target))moving=linked;
    if(!linked.includes(part)&&linked.includes(target))anchor=after?linked[linked.length-1]:linked[0];
  }
  if(moving.includes(anchor))return order;
  const remaining=order.filter(item=>!moving.includes(item)),index=remaining.indexOf(anchor)+(after?1:0);
  remaining.splice(index,0,...moving);return remaining;
}
function applyEntryOrder(values){
  const vertical=document.documentElement.classList.contains('vertical-entries');
  const order=orderedEntryParts(entryOrderFor(values,vertical),vertical),key=order.join(',')+'|'+vertical;
  for(const entry of document.querySelectorAll('.entry')){
    const old=entryOrderState.get(entry);
    if(old?.order===key)continue;
    const stack=entry.querySelector(':scope > .entry-headword-stack');
    if(stack){while(stack.firstChild)entry.insertBefore(stack.firstChild,stack);stack.remove();}
    if(old)for(const [node,slot] of old.examples){slot.replaceWith(node);}
    const detached=entry.querySelector(':scope > .entry-examples');
    if(detached){if(!old){const definition=entry.querySelector(':scope > .definition');if(definition)while(detached.firstChild)definition.append(detached.firstChild);else continue;}detached.remove();}
    const nodes={headword:entry.querySelector(':scope > h3'),reading:entry.querySelector(':scope > .reading'),frequency:entry.querySelector(':scope > .frequency-row'),pitch:entry.querySelector(':scope > .pitch-row'),definition:entry.querySelector(':scope > .definition')};
    if(nodes.headword?.dataset.headword)window.addWordButtons?.(nodes.headword);
    const examples=[];
    if(order.indexOf('example')!==order.indexOf('definition')+1&&nodes.definition){
      const wrapper=document.createElement('div');wrapper.className='entry-examples';
      for(const node of nodes.definition.querySelectorAll('blockquote,.example-sentence')){
        if(node.parentElement.closest('blockquote,.example-sentence'))continue;
        const slot=document.createComment('example');node.before(slot);wrapper.append(node);examples.push([node,slot]);
      }
      if(examples.length)nodes.example=wrapper;
    }
    let anchor=entry.firstElementChild;
    for(const part of order){
      const node=nodes[part];
      if(!node)continue;
      if(anchor===node)anchor=anchor.nextElementSibling;
      else entry.insertBefore(node,anchor);
    }
    if(vertical&&nodes.headword){
      const parts=order.filter(part=>linkedEntryParts.includes(part)&&nodes[part]);
      const column=document.createElement('div');column.className='entry-headword-stack';nodes[parts[0]].before(column);
      for(const part of parts)column.append(nodes[part]);
    }
    entryOrderState.set(entry,{order:key,examples});
  }
  scheduleVerticalFit();
}
document.addEventListener('DOMContentLoaded',()=>{
  const observer=new MutationObserver(records=>{if(records.some(record=>[...record.addedNodes].some(node=>node.nodeType===1&&(node.matches('.entry')||node.querySelector('.entry')))))applyEntryOrder(motion);});
  const panel=document.querySelector('.panel');if(panel&&typeof motion!=='undefined'){observer.observe(panel,{childList:true,subtree:true});applyEntryOrder(motion);}
});

let verticalFitFrame=null,entryLayoutResizing=false;
function setEntryLayoutResizing(resizing){
  entryLayoutResizing=!!resizing;
  if(entryLayoutResizing&&verticalFitFrame!==null){cancelAnimationFrame(verticalFitFrame);verticalFitFrame=null;}
  if(!entryLayoutResizing)scheduleVerticalFit();
}
function scheduleVerticalFit(){
  if(entryLayoutResizing||verticalFitFrame!==null)return;
  verticalFitFrame=requestAnimationFrame(()=>{
    verticalFitFrame=null;
    fitVerticalEntries();
  });
}
function fitVerticalEntries(){
  if(entryLayoutResizing)return;
  const enabled=document.documentElement.classList.contains('vertical-entries');
  for(const svg of document.querySelectorAll('.entry .pitch-graph')){
    let group=svg.querySelector(':scope > g[data-vertical-pitch]');
    if(group){
      while(group.firstChild)svg.insertBefore(group.firstChild,group);group.remove();
      svg.setAttribute('viewBox',svg.dataset.horizontalViewBox);delete svg.dataset.horizontalViewBox;svg.style.removeProperty('--vertical-pitch-ratio');
    }
  }

  for(const column of document.querySelectorAll('.entry-headword-stack')){
    const headword=column.querySelector(':scope > h3');
    if(!headword)continue;
    const width=Math.ceil(headword.getBoundingClientRect().width);
    if(width){column.style.width=width+'px';column.style.flexBasis=width+'px';}
  }
  for(const label of document.querySelectorAll('[data-fit-metadata]')){label.style.removeProperty('font-size');label.style.removeProperty('white-space');delete label.dataset.fitMetadata;}
  for(const block of document.querySelectorAll('.entry > .definition,.entry > .entry-examples')){
    if(!enabled){block.style.removeProperty('height');continue;}
    if(!block.clientWidth)continue;
    const size=parseFloat(getComputedStyle(block).fontSize);
    const characters=parseInt(getComputedStyle(document.documentElement).getPropertyValue('--entry-column-characters'))||24;
    const contentHeight=Math.max(32,block.textContent.trim().length*size*1.6);
    let height=Math.ceil(Math.min(characters*size,contentHeight));block.style.height=height+'px';
    for(let attempt=0;attempt<10&&block.scrollWidth>block.clientWidth+2;attempt++){
      height=Math.ceil(height*Math.max(1.2,block.scrollWidth/block.clientWidth)+12);block.style.height=height+'px';
    }
  }
}
window.addEventListener('resize',scheduleVerticalFit);
document.addEventListener('DOMContentLoaded',()=>{
  const panel=document.querySelector('.panel');if(panel)new ResizeObserver(scheduleVerticalFit).observe(panel);
});

function applyEntryPosition(values){
  const vertical=!!values.vertical_entries;
  const position=values[vertical?'entry_position_vertical':'entry_position_horizontal']??(vertical?100:0);
  const percent=Math.max(0,Math.min(100,Number(position)));
  document.documentElement.style.setProperty('--entry-position',percent+'%');
  document.documentElement.style.setProperty('--entry-offset',percent/100);
}
