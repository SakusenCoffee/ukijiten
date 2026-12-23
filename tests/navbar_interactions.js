// Run in the temporary WebEngine profile used by smoke_floating.
(() => {
  const verify = (ok,label) => {if (!ok) throw new Error(label);};
  const el = id => document.getElementById(id);
  const context = id => el(id).dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true}));
  const select = selector => navbarIconMenu.querySelector(selector).click();
  const layout = () => motion.navbar_layout;
  try {
    const icon = layout().icon_order[0];
    context(icon);
    const initialAction = layout().icons[icon].action;
    select('[data-action="toolbar-tools-toggle"]');
    verify(navbarIconMenu.querySelector('.navbar-function-toggle span').innerHTML===navbarActionSymbol('toolbar-tools-toggle'),'function preview');
    const iconDirection = navbarIconMenu.querySelector('.navbar-hide-direction select');
    iconDirection.value = 'right';
    iconDirection.dispatchEvent(new Event('change'));
    verify(navbarMenuDirection(icon)==='right' && !Object.values(layout().menu_owners).includes(icon),'icon starts empty');
    select('.navbar-icon-ignore-color input');
    verify(getComputedStyle(el(icon)).backgroundImage==='none' && el(icon).classList.contains('navbar-ignore-color'),'transparent icon');
    select('.navbar-icon-ignore-color input');
    select('[data-action="'+initialAction+'"]');
    verify(!navbarIconMenu.querySelector('.navbar-hide-direction'),'unassigned direction hidden');
    if (!navbarIconMenu.querySelector('.navbar-icon-highlight input').checked) select('.navbar-icon-highlight input');
    select('[data-highlight-style=border]');
    verify(el(icon).dataset.highlightStyle==='border','image style');
    closeNavbarIconMenu();
    const before = JSON.stringify(layout());
    verify(paletteToggle.nextElementSibling===navbarEditToggle && !paletteToggle.hidden,'palette before pencil');
    paletteToggle.click();
    verify(navbarEditing && !navbarColors.hidden,'palette starts editing with colors');
    navbarEditCancel.click();
    verify(!navbarEditing && navbarColors.hidden && !paletteToggle.hidden,'palette remains accessible');
    navbarEditToggle.click();
    verify(navbarEditing && navbarColors.hidden,'pencil starts editing without colors');
    context('pane-stay-visible');
    const toggle = el('pane-stay-visible');
    const pressed = toggle.getAttribute('aria-pressed');
    const highlight = navbarIconMenu.querySelector('.navbar-icon-highlight input');
    verify(highlight.checked,'toggle highlights by default');
    for (const style of ['border','full','bottom']) {
      select('[data-highlight-style="'+style+'"]');
      verify(toggle.dataset.highlightStyle===style && navbarStyle(toggle.id).highlight_style===style,'style '+style);
    }
    highlight.click();
    verify(navbarIconMenu.querySelector('[data-highlight-style=bottom]:disabled[aria-pressed=true]'),'remember disabled style');
    verify(!toggle.classList.contains('navbar-highlighted') && toggle.getAttribute('aria-pressed')===pressed,
      'disabling highlight leaves the action unchanged');
    closeNavbarIconMenu();
    context('screen-ocr-button');
    verify(!navbarIconMenu.querySelector('[data-action]'),'native action locked');
    select('[title="Game controller"]');
    verify(navbarStyle('screen-ocr-button').variant===3,'controller symbol');
    select('[data-variant="2"]');
    select('[data-image="'+icon+'"]');
    verify(el('screen-ocr-button').querySelector('img'),'uploaded skin');
    closeNavbarIconMenu();
    moveNavbarItem('screen-ocr-button','disabled');
    verify(!navbarStyle('screen-ocr-button').image && navbarStyle('screen-ocr-button').variant===2,'restore alternate');
    el('screen-ocr-button').click();
    verify(navbarIconMenu.querySelector('[data-variant="2"][aria-pressed=true]'),'inactive settings');
    closeNavbarIconMenu();
    context('navbar-label-1');
    verify(navbarIconMenu.querySelector('.navbar-icon-actions').hidden,'label compact');
    select('[aria-expanded]');
    select('[data-action="settings"]');
    verify(navbarIconMenu.querySelector('.navbar-icon-highlight input').checked,'label highlights by default');
    verify(el('navbar-label-1').classList.contains('navbar-highlighted'),'label uses assigned page state');
    select('[data-highlight-style=bottom]');
    verify(el('navbar-label-1').dataset.highlightStyle==='bottom','text style');
    verify(navbarStyle('navbar-label-1').action==='settings','label action');
    closeNavbarIconMenu();
    context('navbar-divider-1');
    select('[title="Whitespace"]');
    verify(navbarStyle('navbar-divider-1').variant===5,'spacer');
    closeNavbarIconMenu();
    navbarMoreTool.click();
    context('navbar-more-1');
    for (const title of ['Double left','Left','Right']) {
      select('[title="'+title+'"]');
      const selected = navbarIconMenu.querySelector('[data-variant][aria-pressed=true]');
      verify(selected.title===title && el('navbar-more-1').innerHTML===selected.innerHTML,'more design '+title);
    }
    const direction = navbarIconMenu.querySelector('select');
    direction.value='right';
    direction.dispatchEvent(new Event('change'));
    closeNavbarIconMenu();
    moveNavbarItem('screen-ocr-button','left');
    verify(!el('screen-ocr-button').dataset.menuOwner,'ordinary neighbour stays visible');
    moveNavbarItem('screen-ocr-button','left','',false,'left',null,'navbar-more-1');
    verify(el('screen-ocr-button').dataset.menuOwner==='navbar-more-1','marked as hidden in editor');
    verify(!el('translation-button').dataset.menuOwner,'other buttons stay visible');
    paletteToggle.click();
    const pickerVisible = () => colorChooser.getBoundingClientRect().height > 0;
    verify(pickerVisible(),'picker opens with palette');
    colorSamples.children[1].click();
    verify(colorText.value===colorSamples.children[1].title,'sample updates hex without a selection');
    for (const n of [1,2,3,4]) {
      colorStep.value=n;
      colorStep.dispatchEvent(new Event('input'));
      colorStep.dispatchEvent(new Event('change'));
      verify(pickerVisible(),'grid keeps picker open');
      verify(colorTrack.querySelectorAll('[data-for="screen-ocr-button"]').length===n,'grid '+n);
    }
    const cells = colorTrack.querySelectorAll('[data-for="screen-ocr-button"]');
    const range = (start,end) => {
      const send = (target,cell,type) => {
        const box=cell.getBoundingClientRect();
        target.dispatchEvent(new PointerEvent(type,{bubbles:true,pointerId:4,button:0,
          clientX:box.left+box.width/2,clientY:box.top+5}));
      };
      send(start,start,'pointerdown');
      send(colorTrack,end,'pointerup');
      verify(colorChooser.getBoundingClientRect().top>=colorTrack.getBoundingClientRect().bottom,'picker stays below grid');
    };
    const paint = (start,end,hex) => {
      range(start,end);
      setChooserColor(hex);
      colorControl('apply').click();
      verify(pickerVisible(),'picker stays open on confirmation');
    };
    paint(cells[1],cells[0],'#ff0000');
    const rest=colorTrack.querySelectorAll('[data-for="screen-ocr-button"]');
    paint(rest[2],rest[3],'#0000ff');
    const button=el('screen-ocr-button');
    const hard=getComputedStyle(button).backgroundImage;
    verify(hard.includes('255, 0, 0') && hard.includes('0, 0, 255'),'two colors');
    const parts = colorTrack.querySelectorAll('[data-for="screen-ocr-button"]');
    range(parts[0],parts[3]);
    const {a,b} = colorSelection;
    colorControl('blend').click();
    verify(hard!==getComputedStyle(button).backgroundImage,'blend');
    verify(JSON.stringify(layout().palette.blends)===JSON.stringify([[a,b]]),'blend only selected section');
    const adjacent = colorTrack.querySelector('[data-for="translation-button"]');
    range(adjacent,adjacent);
    verify(!colorControl('blend').checked && pickerVisible(),'neighbor unaffected');
    moveNavbarItem('screen-ocr-button','left',layout().left[0]);
    colorControl('undo').click();
    verify(layout().left[0]==='screen-ocr-button' && !layout().palette.blends.length,'undo color only');
    navbarEditCancel.click();
    verify(before===JSON.stringify(layout()),'restore layout');
    navbarEditToggle.click();
    paletteToggle.click();
    const cell = colorTrack.querySelector('[data-for="screen-ocr-button"]');
    range(cell,cell);
    colorSamples.firstElementChild.click();
    const chosen = colorSamples.firstElementChild.title;
    colorControl('save').click();
    verify(pickerVisible() && layout().palette.bands[0][2]===chosen,'apply preview without closing');
    colorControl('undo').click();
    verify(!layout().palette.bands.length && pickerVisible(),'undo after apply');
    colorControl('save').click();
    navbarEditCancel.click();
    verify(before===JSON.stringify(layout()),'applied colors retained on layout cancel');
    return 'passed';
  } catch (error) {return error.message+' '+error.stack;}
})()
