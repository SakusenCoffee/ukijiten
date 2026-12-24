// The popup occupies a gap in the current row. The extra displacement is
// transient, so opening a group never edits the saved positions or palette.
let navbarToolsAnimation = null, navbarToolsClosing = false;
let navbarToolsAnchor = toolsToggle;
const navbarPushAnimations = new WeakMap();
const reducedNavbarMotion = matchMedia('(prefers-reduced-motion: reduce)');

function pushNavbarItems(offsets = new Map(), animate = true) {
  const changes = [];
  for (const group of Object.values(navbarGroups)) {
    for (const node of group.children) {
      const before = parseFloat(node.style.getPropertyValue('--navbar-push')) || 0;
      const after = offsets.get(node) || 0;
      if (Math.abs(before-after) < .01) continue;
      const from = getComputedStyle(node).translate;
      changes.push({node,after,from});
    }
  }
  for (const {node,after,from} of changes) {
    navbarPushAnimations.get(node)?.cancel();
    if (after) node.style.setProperty('--navbar-push',after+'px');
    else node.style.removeProperty('--navbar-push');
    if (!animate || reducedNavbarMotion.matches) continue;
    const base = parseFloat(node.style.getPropertyValue('--navbar-shift')) || 0;
    const slide = node.animate([{translate:from},{translate:(base+after)+'px'}],
      {duration:145,easing:'ease-out'});
    navbarPushAnimations.set(node,slide);
  }
  return changes.length > 0;
}

function closeNavbarTools(animate = false) {
  navbarToolsAnimation?.cancel();
  navbarToolsAnimation = null;
  navbarToolsClosing = false;
  navbarToolsAnchor.setAttribute('aria-expanded','false');
  if (tools.matches(':popover-open')) tools.hidePopover();
  tools.style.removeProperty('opacity');
  pushNavbarItems(new Map(),animate);
}

function fadeNavbarTools(visible, delay = 0) {
  const opacity = Number(getComputedStyle(tools).opacity);
  navbarToolsAnimation?.cancel();
  navbarToolsAnimation = null;
  if (reducedNavbarMotion.matches) {
    if (!visible) closeNavbarTools();
    else tools.style.removeProperty('opacity');
    return;
  }
  tools.style.opacity = String(opacity);
  const animation = tools.animate([{opacity},{opacity:visible?1:0}],
    {duration:120,delay,easing:'ease-out',fill:'forwards'});
  navbarToolsAnimation = animation;
  animation.onfinish = () => {
    if (navbarToolsAnimation !== animation) return;
    if (!visible) return closeNavbarTools(true);
    tools.style.removeProperty('opacity');
    animation.cancel();
    navbarToolsAnimation = null;
  };
}

function dismissNavbarTools() {
  if (!tools.matches(':popover-open') || navbarToolsClosing) return;
  navbarToolsClosing = true;
  fadeNavbarTools(false);
}

function positionNavbarTools() {
  if (!tools.matches(':popover-open') || navbarToolsClosing) return;
  const bar = navbar.getBoundingClientRect();
  const css = getComputedStyle(navbar);
  const gap = parseFloat(css.columnGap) || 0;
  const left = bar.left + parseFloat(css.paddingLeft);
  const right = bar.right - parseFloat(css.paddingRight);
  const items = [];
  for (const group of Object.values(navbarGroups)) {
    for (const node of group.children) {
      const rect = node.getBoundingClientRect();
      if (!rect.width) continue;
      // Remove the current animation's translation before computing a new
      // target. Repeated resize events must never compound a push.
      const shift = parseFloat(node.style.getPropertyValue('--navbar-shift')) || 0;
      const x = rect.left - (parseFloat(getComputedStyle(node).translate) || 0) + shift;
      items.push({node,rect,x,width:rect.width});
    }
  }
  const index = items.findIndex(item => item.node === navbarToolsAnchor);
  if (index < 0) return closeNavbarTools();
  const trigger = items[index];
  const toRight = navbarMenuDirection(trigger.node.dataset.navbarButton)==='right';
  const buttons = [...toolItems.children].filter(button => !button.hidden && !button.classList.contains('other-menu'));
  const width = buttons.reduce((total, button) => total+button.getBoundingClientRect().width+gap,0)-gap;
  if (width <= 0) return closeNavbarTools();
  const packed = nodes => nodes.reduce((total,item) => total+item.width+gap,0);
  const before = items.slice(0,index), after = items.slice(index+1);
  const min = left + packed(before) + (toRight ? 0 : width+gap);
  const max = right - packed(after) - trigger.width - (toRight ? width+gap : 0);
  const below = max < min || items.some(item => item.rect.bottom <= trigger.rect.top || item.rect.top >= trigger.rect.bottom);
  tools.classList.toggle('navbar-tools-below',below);
  tools.style.setProperty('--menu-gap',gap+'px');
  tools.style.maxWidth = (below ? Math.max(1,right-left) : width+1)+'px';
  if (below) {
    // A window too narrow for the entire row gets a wrapping tray below it.
    const start = toRight ? trigger.x : trigger.x+trigger.width-tools.offsetWidth;
    tools.style.left = Math.max(left,Math.min(start,right-tools.offsetWidth))+'px';
    tools.style.top = bar.bottom+4+'px';
    return pushNavbarItems();
  }
  const x = Math.min(max,Math.max(min,trigger.x));
  const menuX = toRight ? x+trigger.width+gap : x-width-gap;
  const offsets = new Map([[trigger.node,x-trigger.x]]);
  let edge = toRight ? x : menuX;
  for (const item of before.reverse()) {
    edge = Math.min(item.x,edge-gap-item.width);
    offsets.set(item.node,edge-item.x);
  }
  edge = toRight ? menuX+width : x+trigger.width;
  for (const item of after) {
    const next = Math.max(item.x,edge+gap);
    offsets.set(item.node,next-item.x);
    edge = next+item.width;
  }
  tools.style.left = menuX+'px';
  tools.style.top = (trigger.rect.top+(trigger.rect.height-tools.offsetHeight)/2)+'px';
  return pushNavbarItems(offsets);
}

function toggleNavbarTools(anchor,owner=navbarMoreId) {
  const open = tools.matches(':popover-open');
  if (open && !navbarToolsClosing && navbarToolsAnchor===anchor) return dismissNavbarTools();
  for (const button of toolItems.children) button.classList.toggle('other-menu',button.dataset.menuOwner!==owner);
  if (![...toolItems.children].some(button => !button.hidden && button.dataset.menuOwner===owner)) {
    return closeNavbarTools(true);
  }
  navbarToolsAnchor.setAttribute('aria-expanded','false');
  navbarToolsAnchor = anchor;
  anchor.setAttribute('aria-expanded','true');
  navbarToolsClosing = false;
  revealNavbar();
  if (!open) tools.showPopover();
  tools.style.opacity = '0';
  const pushed = positionNavbarTools();
  if (tools.matches(':popover-open')) fadeNavbarTools(true,pushed ? 105 : 0);
}

toolsToggle.onclick = () => toggleNavbarTools(toolsToggle);
const navbarToolsObserver = new ResizeObserver(positionNavbarTools);
for (const node of [tools,navbar,...Object.values(navbarGroups)]) navbarToolsObserver.observe(node);
document.addEventListener('pointerdown',event=>{
  if (tools.matches(':popover-open') && !tools.contains(event.target) && !navbarToolsAnchor.contains(event.target)) dismissNavbarTools();
},true);
document.addEventListener('keydown',event=>{
  if (event.key==='Escape' && tools.matches(':popover-open')) {
    event.preventDefault();
    dismissNavbarTools();
    navbarToolsAnchor.focus();
  }
});
tools.addEventListener('toggle',()=>{
  if (tools.matches(':popover-open')) revealNavbar();
  else hideNavbar();
});
window.addEventListener('blur',dismissNavbarTools);
window.addEventListener('resize',positionNavbarTools);
window.addEventListener('ukijiten-dismiss-menus',dismissNavbarTools);
navbar.addEventListener('scroll',positionNavbarTools);
