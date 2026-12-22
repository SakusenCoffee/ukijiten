function createFontPresetControls(values){
  const bar=document.createElement('div');bar.className='font-presets';bar.setAttribute('aria-label','Appearance presets');
  const status=document.createElement('span');status.className='font-preset-status';status.setAttribute('role','status');
  let presets=values.font_presets||[],menu=null,events=null,trigger=null,busy=false;
  function closeMenu(){events?.abort();events=null;menu?.remove();menu=null;trigger?.setAttribute('aria-expanded','false');}
  function animate(button,adding){
    if(matchMedia('(prefers-reduced-motion: reduce)').matches)return Promise.resolve();
    return button.animate(adding?[{opacity:0,transform:'scale(.35)'},{opacity:1,transform:'scale(1.08)',offset:.75},{opacity:1,transform:'scale(1)'}]:[{opacity:1,transform:'scale(1)'},{opacity:0,transform:'scale(.15)'}],{duration:adding?190:150,easing:'ease-out',fill:'forwards'}).finished.catch(()=>{});
  }
  async function run(action,id='',groups=['color']){
    if(busy)return;busy=true;closeMenu();
    const deleted=action==='delete'?bar.querySelector('[data-font-preset="'+id+'"]'):null;
    const shrinking=deleted?animate(deleted,false):Promise.resolve();
    for(const button of bar.querySelectorAll('button'))button.disabled=true;
    app.font_preset(action,id,JSON.stringify(groups),async response=>{
      const data=JSON.parse(response);await shrinking;busy=false;if(!bar.isConnected)return;
      if(data.error){status.textContent=data.error;render();return;}
      const previous=new Set(presets.map(preset=>preset.id));presets=data.presets;motion.font_presets=presets;status.textContent='';
      if(data.values){
        const scroll=document.getElementById('inline-settings').scrollTop;
        Object.assign(motion,data.values);applyPreferences(motion);closeSettings();showSettings(motion);
        document.getElementById('inline-settings').scrollTop=scroll;return;
      }
      render();for(const button of bar.querySelectorAll('[data-font-preset]'))if(!previous.has(button.dataset.fontPreset))animate(button,true);
    });
  }
  function mountMenu(button,role){
    closeMenu();trigger=button;button.setAttribute('aria-expanded','true');
    menu=document.createElement('div');menu.className='font-preset-menu';menu.setAttribute('role',role);return menu;
  }
  function showMenu(button){
    document.body.append(menu);
    const rect=button.getBoundingClientRect(),size=menu.getBoundingClientRect();
    menu.style.left=Math.max(8,Math.min(rect.left,innerWidth-size.width-8))+'px';
    menu.style.top=Math.max(8,rect.bottom+size.height+8<=innerHeight?rect.bottom+4:rect.top-size.height-4)+'px';
    events=new AbortController();const options={signal:events.signal};
    document.addEventListener('pointerdown',event=>{if(!menu?.contains(event.target)&&!button.contains(event.target))closeMenu();},options);
    document.addEventListener('keydown',event=>{
      if(event.key==='Escape'){event.stopPropagation();closeMenu();button.focus();}
      else if(['ArrowDown','ArrowUp'].includes(event.key)&&menu){event.preventDefault();const items=[...menu.querySelectorAll('button,input')],index=items.indexOf(document.activeElement);items[(index+(event.key==='ArrowDown'?1:items.length-1))%items.length].focus();}
    },options);
    document.getElementById('inline-settings').addEventListener('scroll',closeMenu,options);
    for(const event of ['resize','blur','ukijiten-dismiss-menus'])window.addEventListener(event,closeMenu,options);
    document.addEventListener('visibilitychange',()=>{if(document.hidden)closeMenu();},options);
    menu.querySelector('button,input').focus();
  }
  function openMenu(button,preset){
    const popup=mountMenu(button,'menu');
    for(const [action,label] of [['apply','Apply'],['delete','Delete']]){
      const item=document.createElement('button');item.type='button';item.textContent=label;item.setAttribute('role','menuitem');item.onclick=()=>run(action,preset.id);popup.append(item);
    }
    showMenu(button);
  }
  function openSave(button){
    const popup=mountMenu(button,'dialog');popup.setAttribute('aria-label','Save preset');
    const save=document.createElement('button');save.type='button';save.textContent='Save';save.className='font-preset-create-save';
    for(const [group,title] of [['color','Color'],['avatar','Avatar'],['background','Background']]){
      const row=document.createElement('label'),check=document.createElement('input');row.className='font-preset-option';check.type='checkbox';check.checked=true;check.value=group;
      check.onchange=()=>{save.disabled=!popup.querySelector('input:checked');};row.append(check,document.createTextNode(title));popup.append(row);
    }
    save.onclick=()=>run('save','',[...popup.querySelectorAll('input:checked')].map(check=>check.value));popup.append(save);showMenu(button);
  }
  function render(){
    bar.replaceChildren();const add=document.createElement('button');add.type='button';add.textContent='+';add.className='font-preset-add';add.disabled=busy||presets.length>=10;add.title=presets.length>=10?'Ten presets saved':'Save preset';add.setAttribute('aria-label',add.title);add.setAttribute('aria-haspopup','dialog');add.onclick=()=>openSave(add);bar.append(add);
    for(const preset of presets){const button=document.createElement('button');button.type='button';button.title=preset.label;button.setAttribute('aria-label',preset.label);
      const colors=['headword','reading','definition','example','frequency','pitch'].map(part=>preset.values['entry_color_'+part]).map(color=>/^#[0-9a-f]{6}$/i.test(color||'')?color:'#ffffff');
      button.style.setProperty('--preset-gradient','linear-gradient(120deg,'+colors.join(',')+')');button.dataset.fontPreset=preset.id;button.disabled=busy;button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false');button.onclick=()=>openMenu(button,preset);button.oncontextmenu=event=>{event.preventDefault();openMenu(button,preset);};
      if(preset.groups?.includes('avatar')&&preset.values.avatar){
        button.classList.add('has-avatar');const image=document.createElement('img');image.alt='';const url=new URL('file:///');url.pathname=preset.values.avatar;image.src=url.href;
        image.onerror=()=>{button.classList.remove('has-avatar');button.replaceChildren();};button.append(image);
        if(preset.groups.includes('color')){const stripes=document.createElement('span');stripes.className='font-preset-stripes';for(const color of colors){const stripe=document.createElement('i');stripe.style.background=color;stripes.append(stripe);}button.append(stripes);}
      }
      bar.append(button);
    }
    bar.append(status);
  }
  render();return bar;
}
