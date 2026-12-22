// Qt WebEngine can retain detached DOM trees for minutes after a page change.
// Request collection when a view has actually been discarded and input is idle.
// Lookup data, the active document and the Python caches remain available.
const retireView = (() => {
  if (window.parent !== window) return () => window.parent.retirePaneView?.();
  const collect = globalThis.ukijitenCollect;
  if (typeof collect !== 'function' || typeof requestIdleCallback !== 'function') return () => {};
  let dirty = false, scheduled = false, lastInput = 0, lastCollection = -Infinity;
  const noteInput = () => { lastInput = performance.now(); };
  for (const type of ['keydown', 'pointerdown', 'wheel', 'input', 'scroll']) {
    window.addEventListener(type, noteInput, {capture:true, passive:true});
  }
  const check = () => {
    if (!dirty) return;
    const now = performance.now();
    const delay = Math.max(lastInput + 1200, lastCollection + 6000) - now;
    if (delay > 0) { setTimeout(check, delay); return; }
    requestIdleCallback(deadline => {
      if (deadline.timeRemaining() < 8 || performance.now() - lastInput < 1200 ||
          navigator.scheduling?.isInputPending?.()) {
        setTimeout(check, 500);
        return;
      }
      dirty = scheduled = false;
      lastCollection = performance.now();
      collect({execution:'async', type:'major'});
    });
  };
  return () => {
    dirty = true;
    if (!scheduled) {
      scheduled = true;
      setTimeout(check, 1200);
    }
  };
})();
window.retirePaneView = retireView;
