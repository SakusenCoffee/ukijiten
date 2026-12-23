// Run in the temporary WebEngine profile used by smoke_floating.
(() => {
  const verify = (ok,label) => {if (!ok) throw new Error(label);};
  const el = id => document.getElementById(id);
  const context = id => el(id).dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true}));
  const select = selector => navbarIconMenu.querySelector(selector).click();
  const layout = () => motion.navbar_layout;
  const before = JSON.stringify(layout());
  try {
    navbarEditToggle.click();
    const icon = layout().icon_order[0];
    context('screen-ocr-button');
    verify(!navbarIconMenu.querySelector('[data-action]'),'native action locked');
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
    verify(navbarStyle('navbar-label-1').action==='settings','label action');
    closeNavbarIconMenu();
    context('navbar-divider-1');
    select('[title="Whitespace"]');
    verify(navbarStyle('navbar-divider-1').variant===5,'spacer');
    closeNavbarIconMenu();
    navbarMoreTool.click();
    context('navbar-more-1');
    const direction = navbarIconMenu.querySelector('select');
    direction.value='right';
    direction.dispatchEvent(new Event('change'));
    closeNavbarIconMenu();
    moveNavbarItem('screen-ocr-button','left');
    verify(navbarMenuOwner(layout().left,layout().left.indexOf('screen-ocr-button'),layout().positions)==='navbar-more-1','menu ownership');
    paletteToggle.click();
    for (const n of [1,2,3,4]) {
      colorStep.value=n;
      colorStep.dispatchEvent(new Event('change'));
      verify(colorTrack.querySelectorAll('[data-for="screen-ocr-button"]').length===n,'grid '+n);
    }
    const cells = colorTrack.querySelectorAll('[data-for="screen-ocr-button"]');
    const paint = (start,end,hex) => {
      const send = (target,cell,type) => {
        const box=cell.getBoundingClientRect();
        target.dispatchEvent(new PointerEvent(type,{bubbles:true,pointerId:4,button:0,
          clientX:box.left+box.width/2,clientY:box.top+5}));
      };
      send(start,start,'pointerdown');
      send(colorTrack,end,'pointerup');
      verify(colorChooser.getBoundingClientRect().top>=colorTrack.getBoundingClientRect().bottom,'picker stays below grid');
      setChooserColor(hex);
      colorControl('apply').click();
    };
    paint(cells[1],cells[0],'#ff0000');
    const rest=colorTrack.querySelectorAll('[data-for="screen-ocr-button"]');
    paint(rest[2],rest[3],'#0000ff');
    const button=el('screen-ocr-button');
    const hard=getComputedStyle(button).backgroundImage;
    verify(hard.includes('255, 0, 0') && hard.includes('0, 0, 255'),'two colors');
    colorControl('blend').click();
    verify(hard!==getComputedStyle(button).backgroundImage,'blend');
    moveNavbarItem('screen-ocr-button','left',layout().left[0]);
    colorControl('undo').click();
    verify(layout().left[0]==='screen-ocr-button' && !layout().palette.blend,'undo color only');
    navbarEditCancel.click();
    verify(before===JSON.stringify(layout()),'restore layout');
    return 'passed';
  } catch (error) {return error.message+' '+error.stack;}
})()
