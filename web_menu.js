// Build a pasteable rule without including search strings, field values,
// filenames or the URL of a user's background image.
function elementCSSSelector(element) {
  const doc = element.ownerDocument;
  const parts = [];
  for (let el = element; el; el = el.parentElement) {
    if (el.id) {
      parts.unshift('#' + CSS.escape(el.id));
      break;
    }
    let name = el.localName;
    const data = ['data-setting','data-section','data-action','data-side','data-scope','data-view']
      .find(key=>el.getAttribute(key));
    if (data) name += '['+data+'='+CSS.escape(el.getAttribute(data))+']';
    else {
      const cls = [...el.classList].find(value=>!['active','selected','open','hover','visible','focused'].includes(value));
      if (cls) name += '.'+CSS.escape(cls);
      else if (el.localName === 'input' && el.getAttribute('type')) name += '[type='+CSS.escape(el.getAttribute('type'))+']';
    }
    const siblings = el.parentElement?.children;
    if (siblings && [...siblings].some(item=>item!==el && item.matches(name))) {
      name += ':nth-child('+([...siblings].indexOf(el)+1)+')';
    }
    parts.unshift(name);
    if (data && doc.querySelectorAll(parts.join(' > ')).length === 1) break;
  }
  return parts.join(' > ');
}

function elementCSSRule(element) {
  const selector = elementCSSSelector(element);
  const style = element.ownerDocument.defaultView.getComputedStyle(element);
  const fields = ['color','background-color','font-family','font-size','font-weight','line-height',
                  'border-color','border-radius','padding'];
  const declarations = fields.map(name=>[name,style.getPropertyValue(name)])
    .filter(([,value])=>value).map(([name,value])=>'  '+name+': '+value+';');
  return {selector,rule:selector+' {\n'+declarations.join('\n')+'\n}'};
}

function rememberMenuStyle(event) {
  const target = event.target.closest?.('button,a,input,textarea,select') || event.target;
  if (target?.nodeType === 1) window.top.ukijitenMenuStyle = elementCSSRule(target);
}
document.addEventListener('contextmenu', rememberMenuStyle, true);
