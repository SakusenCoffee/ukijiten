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
    verify(!colorControl('save') && !colorControl('apply') && !colorText.value && !colorSelection &&
      !colorChooser.querySelector('input[type=range],input[type=color]'),'inline picker opens with no paint or confirmation step');
    const resized = resizePalette({strip_widths:[1000,200,200],blends:[[.04,.08]],
      bands:[[0,.08,'#adb5c8'],[.96,1,'#111111']]},800);
    verify(resized.bands[0][1]===.1 && resized.bands[1][0]===.95 &&
      resized.blends[0][0]===.05 && resized.blends[0][1]===.1,'resizing preserves edge colors and blends');
    const oldPaint = {bands:[[.00279642,.07701842,'#adb5c8']],blends:[]};
    const fixed = [{x:16,width:68,extra:0},{x:90,width:32,extra:0}];
    oldPaint.strip_widths = legacyStripWidths(oldPaint,fixed,[1449.6,238.5,496.5],6,1.25);
    verify(Math.abs(oldPaint.strip_widths[0]-1129.6)<.001,'recover fractional-scale legacy strip width');
    for (const width of [1449.6,983.2,1636.8,757.6,1164.8]) {
      const end = resizePalette(oldPaint,width).bands[0][1]*width;
      verify(Math.abs(end-87)<.001,'legacy title paint ends between the title and its neighbour');
    }
    const positions = {middle:.38};
    const items = ['first','middle','last'].map((id,i)=>({
      id,side:i===2?'right':'left',x:13+38*i,center:29+38*i,width:32,
    }));
    const packed = {strip_widths:[134,85,48],blends:[[48/134,86/134]],bands:[
      [10/134,48/134,'#112233'],[48/134,86/134,'#445566'],[86/134,124/134,'#778899']]};
    for (const width of [280, 1250, 165, 900]) {
      const slack = width-134;
      positionNavbarSlots(items,positions,width,slack);
      const result = resizePalette(packed,width,{items,positions,slack,gap:6});
      verify(result.bands.every(([a,b],i)=>Math.abs(a*width-(items[i].x+items[i].extra-3))<.001 &&
        Math.abs((b-a)*width-38)<.001),'resize preserves paint around a freely positioned group');
      verify(result.blends[0][0]===result.bands[1][0] && result.blends[0][1]===result.bands[1][1],
        'the blend moves with its cells when gaps open');
    }
    verify(defaultStyles.querySelector('[aria-pressed=true]').dataset.highlightStyle==='border','border by default');
    defaultStyles.querySelector('[data-highlight-style=bottom]').click();
    verify(el(icon).dataset.highlightStyle==='bottom' && el('settings').dataset.highlightStyle==='bottom','set default for all');
    colorControl('highlight').click();
    const accent = node => getComputedStyle(node).getPropertyValue('--accent').trim();
    const settingsSwitch = document.querySelector('#inline-settings input[role=switch]');
    const originalAccent = accent(settingsSwitch);
    const swatches = () => Array.from(colorSamples.children,button=>button.title);
    const baseColors = swatches();
    setChooserColor('#113355');
    verify(accent(settingsSwitch)==='#113355' && accent(colorTrack)==='#113355','app controls and cell outline follow highlight');
    verify(getComputedStyle(el('settings')).boxShadow.includes('17, 51, 85'),'highlight preview');
    verify(layout().palette.highlight_color==='#113355' && !layout().palette.bands.length,'highlight separate from cells');
    verify(swatches().join() === [...baseColors,'#113355'].join(),'highlight appended after theme swatches');
    colorText.value = '#bad';
    colorControl('highlight').click();
    verify(colorText.value==='#113355' && colorSelection.highlight,
      'repeated highlight clicks reload the saved hex field');
    defaultStyles.querySelector('[data-highlight-style=full]').click();
    verify(getComputedStyle(el('settings')).backgroundColor==='rgb(17, 51, 85)' &&
      getComputedStyle(el('settings')).color==='rgb(255, 255, 255)','contrasting full highlight');
    colorControl('undo').click();
    colorControl('erase').click();
    verify(!layout().palette.highlight_color && accent(settingsSwitch)===originalAccent && !colorText.value,'clear app highlight and restore theme');
    verify(!layout().palette.highlight_color,'empty highlight stays empty');
    verify(swatches().join()===baseColors.join(),'erasing highlight removes its swatch');
    for (let i=0;i<3;i++) colorControl('undo').click();
    verify(el(icon).dataset.highlightStyle==='border' && before===JSON.stringify(layout()),'undo global style');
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
    paletteToggle.click();
    const unchangedPalette = JSON.stringify(layout().palette);
    navbarTestDrag(el('screen-ocr-button'),colorChooser);
    document.body.click(); // Browser click following pointerup is consumed by the drag handler.
    verify(navbarDisabled.contains(el('screen-ocr-button')) && JSON.stringify(layout().palette)===unchangedPalette,
      'drop over the picker removes a toolbar button without changing colors');
    paletteToggle.click();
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
      verify(pickerVisible(),'picker stays open on autosave');
    };
    paint(cells[1],cells[0],'#ff0000');
    const rest=colorTrack.querySelectorAll('[data-for="screen-ocr-button"]');
    paint(rest[2],rest[3],'#0000ff');
    verify(swatches().slice(-2).join()==='#ff0000,#0000ff','cell colors appended in bar order');
    colorControl('highlight').click();
    setChooserColor('#fF0000');
    verify(swatches().filter(c=>c==='#ff0000').length===1 && swatches().at(-1)==='#0000ff','shared colors deduplicated');
    setChooserColor('#6870cf');
    verify(swatches().slice(-3).join()==='#ff0000,#0000ff,#6870cf','custom highlight comes after custom cells');
    colorControl('undo').click();
    verify(!swatches().includes('#6870cf') && swatches().includes('#ff0000'),'undo only removes unused colors');
    colorControl('undo').click();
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
    verify(layout().palette.bands.length===2 && layout().palette.divisions===4,'cancel layout keeps autosaved colors');
    navbarEditToggle.click();
    paletteToggle.click();
    verify(!colorControl('undo').disabled,'color undo survives leaving the editor');
    for (let i=0;i<5;i++) colorControl('undo').click();
    verify(before===JSON.stringify(layout()),'restore layout and independently undo colors and grid');
    const cell = colorTrack.querySelector('[data-for="screen-ocr-button"]');
    range(cell,cell);
    colorSamples.firstElementChild.click();
    const chosen = colorSamples.firstElementChild.title;
    verify(pickerVisible() && layout().palette.bands[0][2]===chosen,'swatch saves immediately');
    colorControl('erase').click();
    verify(!layout().palette.bands.length && pickerVisible(),'clear selected cell');
    verify(colorText.value==='' && !colorSamples.querySelector('.current') && colorChooser.classList.contains('no-color'),'clear swatch and hex');
    verify(!navbarOriginalLayout.palette.bands.length,'cleared selection survives layout cancel');
    colorControl('undo').click();
    verify(layout().palette.bands[0][2]===chosen && colorText.value===chosen,'restore cell');
    colorControl('undo').click();
    verify(!layout().palette.bands.length && pickerVisible(),'undo after swatch');
    const pick = (control,type,x,y) => {
      const rect = control.getBoundingClientRect();
      control.dispatchEvent(new PointerEvent(type,{bubbles:true,pointerId:5,button:0,
        clientX:rect.left+x*rect.width,clientY:rect.top+y*rect.height}));
    };
    const start = colorHistory.length;
    pick(colorField,'pointerdown',0,0);
    pick(colorField,'pointermove',1/3,0);
    verify(colorText.value==='#0000ff' && colorHistory.length===start,'live preview while dragging');
    pick(colorField,'pointerup',.5,0);
    verify(layout().palette.bands[0][2]==='#00ffff' && colorHistory.length===start+1,'one undo step per drag');
    pick(colorBrightness,'pointerdown',.5,.5);
    pick(colorBrightness,'pointerup',.5,.5);
    verify(colorText.value==='#008080' && layout().palette.bands[0][2]==='#008080','adjust brightness vertically');
    colorField.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,shiftKey:true}));
    verify(colorText.value==='#0d8080','keyboard adjusts saturation');
    colorText.value = 'adB5C8';
    colorText.dispatchEvent(new Event('input'));
    verify(layout().palette.bands[0][2]==='#adb5c8' && colorText.value==='#adb5c8','hex saves immediately');
    verify(getComputedStyle(button).color==='rgb(0, 0, 0)','legible symbol over light paint');
    colorText.value = '#bad';
    colorText.dispatchEvent(new Event('input'));
    verify(colorHistory.length===start+4 && layout().palette.bands[0][2]==='#adb5c8','partial hex never saved');
    navbar.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
    verify(!colorSelection && !colorText.value && layout().palette.bands.length===1,'Escape deselects without dropping saved color');
    for (let i=0;i<4;i++) colorControl('undo').click();
    navbarEditCancel.click();
    verify(before===JSON.stringify(layout()),'all color changes undone');

    // Exercise the live toolbar, including the custom-icon trigger, without
    // saving these two small test arrangements to the user's layout.
    const original = layout();
    const finishSlides = () => {
      for (const node of navbar.querySelectorAll('[data-navbar-button]')) navbarPushAnimations.get(node)?.finish();
    };
    try {
      for (const right of [false,true]) {
        const owner = right ? icon : navbarMoreId;
        const fixture = structuredClone(original);
        const members = ['translation-button','swap'];
        const outside = ['reading-stats-button','avatar-toggle'];
        fixture.left = right ? [outside[0],owner,...members,outside[1]] : [];
        fixture.right = right ? [] : [outside[0],...members,owner,outside[1]];
        fixture.menu_owners = Object.fromEntries(members.map(id => [id,owner]));
        fixture.positions = {};
        fixture.palette = {bands:[[0,.22,'#995544'],[.22,.78,'#226688'],[.78,1,'#448822']],blends:[]};
        if (right) Object.assign(fixture.icons[owner],{action:navbarMoreId,direction:'right'});
        else fixture.designs[owner] = {direction:'left'};
        updateNavbarLayout(fixture);
        const order = [...fixture.left,...fixture.right];
        const colors = () => order.map(id=>el(id).style.getPropertyValue('--navbar-paint')).join('|');
        const paint = colors();
        const neighbour = el(outside[right?1:0]);
        const x = () => neighbour.getBoundingClientRect().left;
        const closed = x();
        el(owner).click();
        finishSlides();
        positionNavbarTools();
        verify(tools.matches(':popover-open') && !tools.classList.contains('navbar-tools-below'),'group opens inline');
        const boxes = order.map(id=>el(id).getBoundingClientRect());
        verify(boxes.every((box,i)=>box.width>0 && (!i || boxes[i-1].right<box.left)),'direction and clearance');
        verify((right ? x()-closed : closed-x())>50,'neighbour pushed');
        paintNavbarColors();
        verify(colors()===paint && paint.split('|').every(Boolean),'expanded colors stay assigned');
        closeNavbarTools(true);
        finishSlides();
        verify(Math.abs(x()-closed)<1 && colors()===paint,'closing restores position and paint');
      }
    } finally { updateNavbarLayout(original); }
    return 'passed';
  } catch (error) {return error.message+' '+error.stack;}
})()
