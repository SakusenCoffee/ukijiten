function setPaneAnimation(state) {
  motion.animation = state;
  document.querySelector('.animation-controls')?.sync();
}

function appendAnimationControls(section) {
  const group = document.createElement('div');
  group.className = 'animation-controls';
  group.setAttribute('role','group');
  group.setAttribute('aria-label','Animation');
  group.innerHTML = '<div class="frame-options settings-source-buttons">'+
    '<div class="behavior-group"><label>Animation <select aria-label="Animation">'+
      '<option value="off">Off</option><option value="snow">Falling snow</option>'+
      '<option value="sakura">Sakura petals</option><option value="rain">Rain</option>'+
      '<option value="storm">Thunderstorm</option></select></label></div></div>'+
    '<div class="frame-options">'+
      '<label class="frame-match">Include side pane <input type="checkbox" data-side></label>'+
      '<label class="frame-match" title="Hide the animation on both panes when the dictionary fades">'+
        'Except when faded <input type="checkbox" role="switch" data-faded></label>'+
      '<label class="animation-opacity">Opacity <input type="range" aria-label="Animation opacity" min="0" max="100"><output></output></label>'+
      '<label class="frame-match" data-interval hidden>Interval (s) <input type="number" min="1" max="86400" aria-label="Animation folder interval in seconds"></label>'+
    '</div>';
  section.append(group);
  const change = (action, value) => app.animation_command(action,JSON.stringify(value),raw=>{
    const reply = JSON.parse(raw);
    (lookupPaneFrame ? parent : window).updateLookupViews('setPaneAnimation',reply.state);
    if (reply.error) wordNotice(reply.error);
  });
  const select = group.querySelector('select');
  select.onchange = () => change('effect',select.value);
  const pickers = ['image','folder'].map(kind=>{
    const picker = document.createElement('div');
    picker.className = 'image-picker-control';
    picker.dataset.animation = kind;
    picker.innerHTML = '<button type="button">Choose '+kind+'…</button>'+
      '<button type="button" class="image-visibility">'+imageEyeIcon+'</button>'+
      '<button type="button" class="image-remove">×</button>';
    group.firstElementChild.append(picker);
    const [choose,eye,remove] = picker.children;
    choose.setAttribute('aria-label','Choose animation '+kind);
    choose.onclick = () => change('choose',kind);
    eye.onclick = () => change('effect',motion.animation.effect===kind ? 'off' : kind);
    remove.title = 'Remove animation '+kind;
    remove.setAttribute('aria-label',remove.title);
    remove.onclick = () => change('clear',kind);
    return state=>{
      const active = state.effect===kind;
      choose.title = state[kind] || choose.getAttribute('aria-label');
      eye.disabled = remove.disabled = !state[kind];
      eye.title = (active?'Hide':'Show')+' animation '+kind;
      eye.setAttribute('aria-label',eye.title);
      eye.setAttribute('aria-pressed',String(active));
      eye.classList.toggle('image-hidden',!active && !!state[kind]);
      const option = select.querySelector('option[value='+kind+']');
      if (!state[kind]) option?.remove();
      else if (!option) select.add(new Option('Custom '+kind,kind));
    };
  });
  const side = group.querySelector('[data-side]');
  const faded = group.querySelector('[data-faded]');
  const opacity = group.querySelector('input[type=range]');
  const output = group.querySelector('output');
  const seconds = group.querySelector('input[type=number]');
  side.onchange = () => change('side',side.checked);
  faded.onchange = () => change('except_faded',faded.checked);
  opacity.oninput = () => {
    output.textContent = opacity.value+'%';
    app.preview_animation_opacity(opacity.valueAsNumber);
  };
  opacity.onchange = () => change('opacity',opacity.valueAsNumber);
  seconds.onchange = () => {
    if (seconds.value && seconds.checkValidity()) change('seconds',seconds.valueAsNumber);
    else seconds.value = motion.animation.seconds;
  };
  group.sync = () => {
    const state = motion.animation;
    pickers.forEach(sync => sync(state));
    select.value = state.effect;
    side.checked = state.side;
    faded.checked = state.except_faded;
    faded.disabled = !state.side;
    if (!opacity.matches(':active')) {
      opacity.value = state.opacity;
      output.textContent = state.opacity+'%';
    }
    seconds.parentElement.hidden = state.effect!=='folder';
    if (document.activeElement!==seconds) seconds.value = state.seconds;
  };
  group.sync();
}
