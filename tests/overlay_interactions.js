// Runs after the real helper preload in an isolated WebEngine frame.
const process = {env:{}};
function require(name) {if (name === './ocr_words.js') return ocrWordRanges; throw new Error(name);}
const frameNode = document.createElement('iframe');
frameNode.style.cssText = 'position:fixed;top:0;left:0;width:1000px;height:599px;border:0';
document.body.append(frameNode);
try {
  const d = frameNode.contentDocument;
  const callbacks = new Map(), controls = [];
  const on = (channel,fn) => callbacks.set(channel,fn);
  const send = (action,fields={}) => callbacks.get('screen-ocr-gamepad')(null,{action,...fields});
  const win = Object.assign(new EventTarget(), {
    document:d, innerWidth:1000, innerHeight:599, screen:{height:600},
    postMessage:message=>controls.push(message), requestAnimationFrame:fn=>{fn();},
  });
  const check = (ok,name) => { if (!ok) throw new Error(name); };
  // Layout edges are quantized at subpixel precision before the device
  // scale is removed, for example 223 can come back as 223.000016.
  const near = (actual,expected) => Math.abs(actual-expected) < .04;
  const cursor = () => d.querySelector('img.ukijiten-input-cursor');
  const boxes = () => [...d.querySelectorAll('.ukijiten-word-outline')];
  const rect = (x,y,w,h) => ({x1:x/1000,y1:y/600,x3:(x+w)/1000,y3:(y+h)/600});
  const options = {cursor_size:24,cursor_style:'ring',box_color:'#aa3355',show_boxes:true};
  module.exports.attachOverlayGamepad({on,prependListener:on,send:()=>{}},win);
  send('options',options);
  send('geometry',{scope:'test',region:[0,0,1,1]});
  const block = d.createElement('div');
  block.className = 'text-block-container';
  // At fractional scaling the viewport rounds to integer CSS pixels, but
  // the containing block retains a fractional width and height.
  block.style.cssText = 'position:absolute;left:0;top:0;width:1000.25px;height:599.25px';
  d.body.append(block);
  const data = ['日本語の学校','漢字を読む'].map((text,line)=>{
    const top = 470+line*60;
    const words = [...text].map((char,i)=>{
      const glyph = d.createElement('span');
      glyph.className = 'text-box';
      glyph.dataset.lineIndex = line;
      glyph.textContent = char;
      glyph.style.cssText = 'position:absolute;top:'+top+'px;left:'+(80+i*32)+'px;width:30px;height:30px;';
      block.append(glyph);
      return {text:char,bounding_rect:rect(80+i*32,top+i%2*6,30,30-i%2*4)};
    });
    return {text,words};
  });
  const publish = result => {
    callbacks.get('overlay-websocket-data')(null,{type:'ws2',data:JSON.stringify(result)});
    win.dispatchEvent(new Event('ukijiten-ocr-render'));
  };
  publish({type:'word_coordinates',data,navigation_region:[0,0,1,1]});
  check(!boxes().length && cursor().hidden,'inactive overlay is transparent');
  check(Math.abs(block.children[7].getBoundingClientRect().top-536)<.1,'lower left retains its actual y position');
  send('activate',{active:true});
  check(boxes().length===6 && Math.abs(boxes()[0].getBoundingClientRect().width-94)<.1,'one box per word');
  check(boxes()[0].style.borderColor==='rgb(170, 51, 85)' && cursor().width===24,'cursor size and outline color');
  check(d.elementFromPoint(127,486)===block.children[1],'mouse still reaches the glyph under the cursor');
  send('move',{direction:'right'});
  check(near(parseFloat(cursor().style.left),191),'D-pad right skips an entire Japanese word');
  send('move',{direction:'right'});
  send('lookup');
  check(near(controls.at(-1).x,223) && block.children[4].hasAttribute('data-gsm-yomitan-lookup-target'),
    'lookup begins at the first glyph of the selected word');
  send('touch',{x:.08,y:.92});
  check(near(parseFloat(cursor().style.left),111) && near(parseFloat(cursor().style.top),546),
    'touch selects the closest word');
  send('stick',{x:6,y:-2});
  check(near(parseFloat(cursor().style.left),117),'free stick movement');
  send('options',{...options,show_boxes:false,cursor_style:'arrow',cursor_size:48});
  check(!boxes().length && cursor().width===48 && !cursor().hidden,'change cursor without deactivating');
  send('options',options);
  send('activate',{active:false});
  check(!boxes().length && cursor().hidden,'release hides guides');
  // A vertical OCR box may be split across many spans by the helper.
  const text = '日本語の学校';
  block.replaceChildren(...Array.from(text,(char,i)=>{
    const span = d.createElement('span');
    span.className = 'text-box';
    span.dataset.lineIndex = '0';
    span.textContent = char;
    span.style.cssText = 'position:absolute;writing-mode:vertical-rl;top:'+(398+i*31)+'px;height:31px';
    return span;
  }));
  send('geometry',{scope:'vertical',region:[0,0,1,1]});
  publish({type:'word_coordinates',data:[{text,words:[{text,bounding_rect:rect(75,400,30,186)}]}],
    navigation_region:[0,0,1,1]});
  win.dispatchEvent(new Event('resize'));
  send('activate',{active:true});
  check(boxes().length===3 && Math.abs(boxes()[2].getBoundingClientRect().bottom-586)<.1,
    'vertical word edges stay anchored on resize');
  send('move',{direction:'down'});
  check(Math.abs(parseFloat(cursor().style.top)-508.5)<.1,'D-pad down skips the full vertical word');
  // Some helpers combine individually detected Latin glyphs in one span.
  send('geometry',{scope:'english',region:[0,0,1,1]});
  check(!boxes().length && cursor().hidden,'switching games immediately clears old word positions');
  const span = block.firstChild;
  block.replaceChildren(span);
  span.textContent = 'a moon';
  span.style.writingMode = '';
  const latin = [...'amoon'].map((char,i)=>({text:char,
    bounding_rect:i ? rect(110+i*26,542,24,32) : rect(80,551,15,23)}));
  publish({type:'word_coordinates',data:[{text:span.textContent,words:latin}],navigation_region:[0,0,1,1]});
  check(boxes().length===2 && near(boxes()[0].getBoundingClientRect().width,15) &&
    near(boxes()[1].getBoundingClientRect().left,136),'keep the original spacing of merged glyphs');
  send('move',{direction:'right'});
  send('lookup');
  check(!controls.at(-1).targetId && controls.at(-1).action==='lookup-point',
    'look up the second word inside a single span by position');
  block.remove();
  publish({type:'overlay_clear'});
  check(!boxes().length && cursor().hidden,'clear removes stale guides');
  send('reset');
  return 'ok';
} catch (error) {
  return String(error);
} finally {
  frameNode.remove();
}
