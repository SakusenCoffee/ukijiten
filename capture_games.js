let captureGamesState;
let captureGameRequest = 0;
const captureGameReplies = new Map();
let discardLibraryEdit;
window.addEventListener('ukijiten-dismiss-menus', () => discardLibraryEdit?.());

function captureGameCommand(action, values = {}, callback) {
  const token = lookupViewRequestKey + String(++captureGameRequest);
  if (callback) captureGameReplies.set(token, callback);
  const learner = readingStats?.profiles?.active ?? captureGamesState?.learner;
  app.capture_game_action(JSON.stringify({action, token, learner, ...values}));
}

function captureGameReply(result) {
  const callback = captureGameReplies.get(result.token);
  captureGameReplies.delete(result.token);
  if (callback) callback(result);
}

function captureGameCard(openGame) {
  const card = document.createElement('section');
  card.id = 'capture-game';
  card.className = 'stats-surface capture-game';
  card.innerHTML = `
    <header class="capture-profile-heading">
      <h3>Game profile</h3>
      <button type="button" id="capture-change-game" aria-controls="capture-pane-games">Change game</button>
    </header>
    <div class="capture-profile-summary">
      <img class="capture-cover" alt="" hidden>
      <div>
        <h3 class="capture-game-title"><span></span><a href="#capture-pane-games" hidden></a></h3>
        <p class="capture-game-release"></p>
      </div>
    </div>
    <p class="capture-game-description" id="capture-profile-description" hidden></p>
    <button type="button" class="capture-description-toggle" aria-controls="capture-profile-description" aria-expanded="false" hidden>Read more</button>
    <div class="capture-profile-stats" hidden></div>
    <p class="capture-profile-status" role="status"></p>`;
  const description = card.querySelector('.capture-game-description');
  const toggle = card.querySelector('.capture-description-toggle');
  function refreshDescription() {
    const expanded = description.classList.contains('is-expanded');
    toggle.hidden = description.hidden || (!expanded && description.scrollHeight <= description.clientHeight + 1);
    toggle.setAttribute('aria-expanded', String(expanded));
    toggle.textContent = expanded ? 'Read less' : 'Read more';
  }
  card.setDescription = (id, text) => {
    if (card.dataset.activeGame !== id) {
      card.dataset.activeGame = id;
      description.classList.remove('is-expanded');
    }
    description.hidden = !text;
    if (description.textContent !== (text || '')) description.textContent = text || '';
    refreshDescription();
  };
  toggle.onclick = () => {
    description.classList.toggle('is-expanded');
    refreshDescription();
  };
  const observer = new ResizeObserver(() => {
    if (card.isConnected) refreshDescription();
    else observer.disconnect();
  });
  observer.observe(description);
  card.querySelector('.capture-game-title a').onclick = event => {
    event.preventDefault();
    if (captureGamesState.active) openGame(captureGamesState.active);
  };
  return card;
}

function resetProfileGames(state) {
  captureGameReplies.clear();
  discardLibraryEdit?.(true);
  const games = document.getElementById('capture-pane-games');
  games?.stopCovers?.();
  games?.replaceChildren();
  document.getElementById('capture-mining-history')?.showProfile(null);
  updateCaptureGames(state);
  if (!games) return;
  captureGameCommand('profile_catalog');
  if (!games.hidden) loadCaptureLibrary(games);
}

function updateCaptureGames(state) {
  state.learner ??= captureGamesState?.learner;
  captureGamesState = state;
  document.getElementById('capture-mining-history')?.showProfile(state.active);
  const card = document.getElementById('capture-game');
  if (!card) return;
  const {choice, profile, active, detected} = state;
  const status = card.querySelector('.capture-profile-status');
  const hint = choice === 'auto' ? (detected && !active ? 'Auto detect · ' + detected : 'Auto detect') : '';
  if (status.textContent !== hint) status.textContent = hint;
  document.getElementById('capture-pane-games')?.markSelection?.();
  const cover = card.querySelector('img');
  cover.hidden = !profile.image;
  if (!profile.image) cover.removeAttribute('src');
  else if (cover.getAttribute('src') !== profile.image) cover.src = profile.image;
  const title = card.querySelector('.capture-game-title a');
  title.textContent = profile.title || '';
  title.hidden = !active;
  const placeholder = card.querySelector('.capture-game-title span');
  placeholder.textContent = profile.title || (choice === '' ? 'Unassigned' : 'No game selected');
  placeholder.hidden = !!active;
  const release = card.querySelector('.capture-game-release');
  release.textContent = [profile.release?.split('T')[0], profile.provider].filter(Boolean).join(' · ');
  release.hidden = !release.textContent;
  card.setDescription(active, profile.description);
  renderCaptureProfileStats(card, state.reports || []);
}

function renderCaptureProfileStats(card, reports) {
  const stats = card.querySelector('.capture-profile-stats');
  const key = JSON.stringify(reports);
  if (stats.reportsKey === key) return;
  stats.reportsKey = key;
  const days = combinedGameDays(reports);
  stats.hidden = !days.length;
  stats.replaceChildren(...(days.length ? [gameReadingMetrics(days)] : []));
}

function combinedGameDays(reports) {
  const days = new Map();
  for (const report of reports) {
    for (const {day, characters, seconds} of report.days) {
      const total = days.get(day) || {day, characters: 0, seconds: null};
      total.characters += characters;
      if (seconds !== null) total.seconds = (total.seconds || 0) + seconds;
      days.set(day, total);
    }
  }
  return [...days.values()].sort((a, b) => b.day.localeCompare(a.day));
}

function setLibraryThumbnail(tile, game, image) {
  if (!image || tile.querySelector('img')) return;
  const cover = document.createElement('img');
  cover.alt = '';
  cover.loading = 'lazy';
  cover.decoding = 'async';
  cover.onerror = () => { cover.remove(); game.image = ''; };
  cover.src = image;
  game.image = image;
  tile.querySelector('.game-library-art').append(cover);
}

function loadCaptureLibrary(pane, openGameId = '') {
  pane.stopCovers?.();
  const gallery = document.createElement('div');
  gallery.className = 'game-library';
  gallery.innerHTML = [
    '<header class="game-library-actions"><h3>Games <span></span></h3>',
    '<button type="button" data-choice="auto" title="Match the current window or OBS source">Auto detect</button>',
    '<button type="button" data-choice="" title="Keep reading without associating a game">Unassigned</button>',
    '<button type="button" class="game-library-add">+ Add game</button></header>',
    '<div class="game-library-filters"><input type="search" placeholder="Search games" aria-label="Search games">',
    '<select aria-label="Sort games"><option value="recent">Recently played</option>',
    '<option value="title">Title A–Z</option><option value="characters">Characters read</option>',
    '<option value="time">Reading time</option></select></div>',
    '<p class="stats-setting-note" role="status">Loading games…</p>',
    '<div class="capture-library-grid"></div>'
  ].join('');
  pane.replaceChildren(gallery);
  const grid = gallery.querySelector('.capture-library-grid');
  const search = gallery.querySelector('input');
  const sort = gallery.querySelector('select');
  const status = gallery.querySelector('[role=status]');
  const count = gallery.querySelector('h3 span');
  const modes = gallery.querySelectorAll('[data-choice]');
  let switching = false;
  const choose = id => {
    if (switching) return;
    switching = true;
    captureGameCommand('select', {id}, result => {
      if (!gallery.isConnected) return;
      switching = false;
      if (result.error) {
        status.hidden = false;
        status.textContent = result.error;
        status.scrollIntoView({block:'nearest'});
      } else pane.returnToControls();
    });
  };
  for (const button of modes) button.onclick = () => choose(button.dataset.choice);
  gallery.querySelector('.game-library-add').onclick = () => captureGameSearch('', null, null, pane.returnToControls);
  pane.markSelection = () => {
    for (const button of modes) button.setAttribute('aria-pressed', String(button.dataset.choice === captureGamesState.choice));
    for (const tile of grid.querySelectorAll('[data-game-id]')) {
      tile.setAttribute('aria-current', String(tile.dataset.gameId === captureGamesState.active));
    }
  };
  pane.markSelection();
  captureGameCommand('library', {}, result => {
    if (!gallery.isConnected) return;
    const games = result.games || [];
    const missing = new Map();
    const visible = new Set();
    let loadingCover = false;
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!missing.has(entry.target)) continue;
        if (entry.isIntersecting) visible.add(entry.target);
        else visible.delete(entry.target);
      }
      loadCover();
    }, {root: pane.closest('#inline-settings')});
    pane.stopCovers = () => {
      observer.disconnect();
      visible.clear();
      missing.clear();
      pane.stopCovers = pane.markSelection = null;
    };
    function loadCover() {
      if (!grid.isConnected || gallery.hidden || loadingCover) return;
      const tile = visible.values().next().value;
      if (!tile) return;
      const game = missing.get(tile);
      visible.delete(tile);
      missing.delete(tile);
      observer.unobserve(tile);
      if (game.image) { loadCover(); return; }
      loadingCover = true;
      captureGameCommand('details', {id: game.id, needs_cover: true}, result => {
        loadingCover = false;
        if (tile.isConnected) setLibraryThumbnail(tile, game, result.info?.image);
        loadCover();
      });
    }
    const normalize = title => title.normalize('NFKC').toLocaleLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
    const collator = new Intl.Collator(undefined, {numeric: true, sensitivity:'base'});
    const entries = games.map(game => {
      const days = combinedGameDays(game.reports);
      const characters = days.reduce((sum, row) => sum + row.characters, 0);
      const time = days.reduce((sum, row) => sum + (row.seconds || 0), 0);
      const recent = days[0]?.day || '';
      const names = [game.title, ...(game.aliases || [])].filter(Boolean).map(normalize);
      const item = document.createElement('article');
      item.className = 'game-library-item';
      item.innerHTML = [
        '<button type="button" class="game-library-choose">',
        '<span class="game-library-art"><span aria-hidden="true"></span></span>',
        '<span class="capture-library-title"></span><small></small></button>',
        '<button type="button" class="game-library-details">',
        '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">',
        '<circle cx="12" cy="12" r="9"/><path d="M12 16v-5m0-3v-.2"/></svg></button>'
      ].join('');
      const tile = item.querySelector('.game-library-choose');
      const details = item.querySelector('.game-library-details');
      tile.dataset.gameId = game.id;
      tile.title = game.title + (recent ? ' · Last played ' + recent : '');
      tile.querySelector('.capture-library-title').textContent = game.title;
      tile.querySelector('.game-library-art > span').textContent = Array.from(game.title.trim())[0] || '•';
      tile.querySelector('small').textContent = days.length
        ? [statsNumber(characters) + ' chars', time ? statsDuration(time) : ''].filter(Boolean).join(' · ')
        : 'Not played yet';
      tile.onclick = () => choose(game.id);
      details.title = 'Stats and details · ' + game.title;
      details.setAttribute('aria-label', details.title);
      details.onclick = () => showCaptureGameStats(pane, gallery, tile, game);
      if (game.image) setLibraryThumbnail(tile, game, game.image);
      else {
        missing.set(tile, game);
        observer.observe(tile);
      }
      return {game, names, item, details, recent, characters, time};
    });
    const render = () => {
      const q = normalize(search.value);
      const matches = entries.filter(entry => entry.names.some(name => name.includes(q)));
      const by = sort.value;
      matches.sort((a,b) => {
        const rank = by === 'recent' ? b.recent.localeCompare(a.recent) : by === 'title' ? 0 : b[by] - a[by];
        return rank || collator.compare(a.game.title,b.game.title);
      });
      grid.replaceChildren(...matches.map(entry => entry.item));
      count.textContent = q ? matches.length + ' / ' + games.length : String(games.length);
      status.textContent = result.error || (!games.length ? 'No games yet. Add a game to start tracking it.' :
        matches.length ? '' : 'No games match your search.');
      status.hidden = !status.textContent;
      pane.markSelection();
    };
    search.oninput = sort.onchange = render;
    render();
    if (openGameId) entries.find(entry => entry.game.id === openGameId)?.details.click();
  });
}

function showCaptureGameStats(pane, gallery, tile, game) {
  const scroll = document.getElementById('inline-settings');
  const previousTop = scroll.scrollTop;
  const detail = document.createElement('section');
  detail.className = 'capture-library-detail';
  detail.dataset.gameId = game.id;
  detail.innerHTML = `
    <div class="game-detail-navigation"><button type="button">← All games</button><div class="game-detail-actions"></div></div>
    <div class="stats-surface game-hero">
      <img class="game-hero-cover" alt="" hidden>
      <div class="game-hero-copy">
        <h2></h2><div class="game-metadata"></div>
        <p class="game-description" hidden></p><div class="game-metadata-actions">
          <button type="button" class="game-database-link" hidden></button>
        </div>
      </div>
    </div>
    <section class="stats-surface game-activity">
      <div class="stats-section-head"><h3>Reading activity</h3><div class="game-activity-actions"></div></div>
      <div class="game-activity-content"></div>
    </section>`;
  const back = detail.querySelector('.game-detail-navigation button');
  const detailActions = detail.querySelector('.game-detail-actions');
  const edit = document.createElement('button');
  edit.type = 'button';
  edit.textContent = 'Edit details';
  edit.disabled = true;
  back.onclick = () => {
    discardLibraryEdit?.(true);
    detail.remove();
    gallery.hidden = false;
    tile.closest('.game-library-item').querySelector('.game-library-details').focus({preventScroll: true});
    scroll.scrollTop = previousTop;
  };
  detail.querySelector('.game-hero h2').textContent = game.title;
  const hero = detail.querySelector('.game-hero');
  const cover = hero.querySelector('img');
  const coverButton = document.createElement('button');
  coverButton.type = 'button';
  coverButton.className = 'game-hero-cover-button';
  coverButton.setAttribute('aria-label', 'Change cover image');
  coverButton.title = 'Change cover image';
  coverButton.hidden = true;
  cover.before(coverButton);
  coverButton.append(cover);
  coverButton.onclick = () => changeLibraryCover(game, pane);
  const reference = hero.querySelector('.game-database-link');
  const search = document.createElement('button');
  search.type = 'button';
  search.textContent = 'Find metadata…';
  search.onclick = () => captureGameSearch('', {game, pane});
  reference.after(search);
  search.after(edit);
  const showCover = image => {
    if (!image) return;
    cover.src = image;
    cover.hidden = false;
    coverButton.hidden = false;
    hero.classList.add('has-cover');
  };
  showCover(game.image);
  gallery.hidden = true;
  pane.append(detail);
  scroll.scrollTop = 0;
  if (tile.closest('.game-library-item').matches(':focus-within')) back.focus({preventScroll: true});

  captureGameCommand('details', {id: game.id, needs_cover: !game.image}, result => {
    const info = result.info || {};
    const {description, release, developer, provider, url, image} = info;
    if (tile.isConnected) setLibraryThumbnail(tile, game, image);
    if (!detail.isConnected) return;
    showCover(game.image);
    const metadata = hero.querySelector('.game-metadata');
    for (const piece of [developer, release?.split('T')[0]].filter(Boolean)) {
      const label = document.createElement('span');
      label.textContent = piece;
      metadata.append(label);
    }
    const about = hero.querySelector('.game-description');
    about.textContent = description || '';
    about.hidden = !description;
    reference.hidden = !(provider && url);
    reference.textContent = provider ? `View on ${provider} ↗` : '';
    reference.onclick = () => captureGameCommand('metadata_link', {url});
    edit.disabled = false;
    edit.onclick = () => editLibraryGame(detail, pane, game, info, remove);
  });

  const reports = (game.reports || []).filter(report => report.days.length);
  const combined = reports.length ? {days: combinedGameDays(reports)} : undefined;
  const activity = detail.querySelector('.game-activity-content');
  const actions = detail.querySelector('.game-activity-actions');
  if (game.local_id && reports.some(report => report.name === 'Ukijiten')) {
    const history = document.createElement('button');
    history.type = 'button';
    history.textContent = 'Reading history…';
    history.onclick = () => app.capture_game_history(game.local_id);
    actions.append(history);
  }
  renderGameActivity(activity, combined);
  if (game.local_id) showGameWords(detail, game.id);
  const remove = document.createElement('button');
  remove.type = 'button';
  remove.textContent = 'Delete…';
  remove.onclick = () => {
    const dialog = openCaptureDialog('Delete from library');
    const message = document.createElement('p');
    message.textContent = `Remove ${game.title} from the library?`;
    const actions = document.createElement('div');
    actions.className = 'capture-actions';
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    for (const [label, deleteStats] of [['Delete and keep stats', false], ['Delete with stats', true]]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = label;
      button.onclick = () => {
        for (const choice of actions.children) choice.disabled = true;
        captureGameCommand('delete_library', {id: game.id, delete_stats: deleteStats}, result => {
          if (result.error) {
            status.textContent = result.error;
            for (const choice of actions.children) choice.disabled = false;
          } else {
            dialog.close();
            if (detail.isConnected) loadCaptureLibrary(pane);
          }
        });
      };
      actions.append(button);
    }
    if (reports.some(report => report.name === 'GSM')) {
      const note = document.createElement('p');
      note.textContent = 'The stats option removes Ukijiten’s copy of the reading history. The original GSM history stays in GSM.';
      dialog.append(message, note, actions, status);
    } else {
      dialog.append(message, actions, status);
    }
    dialog.showModal();
  };
  detailActions.append(remove);
}

function editLibraryGame(detail, pane, game, info, remove) {
  const hero = detail.querySelector('.game-hero');
  const form = document.createElement('form');
  form.className = 'capture-profile-editor game-inline-editor';
  form.innerHTML = `
    <label>Game title<input name="title" maxlength="150" required></label>
    <label>Developer<input name="developer" maxlength="150"></label>
    <label>Release date<input name="release" maxlength="20"></label>
    <label>Database<input name="provider" maxlength="40"></label>
    <label>Database URL<input name="url" type="url" maxlength="500"></label>
    <label>Cover image URL<input name="cover" type="url" placeholder="https://" maxlength="1000"></label>
    <label>Description<textarea name="description" rows="6" maxlength="6000"></textarea></label>
    <div class="capture-actions"><button type="submit">Save</button><button type="button" data-local-cover>Choose image…</button><button type="button" data-cancel-edit>Cancel</button></div>
    <p role="status"></p>`;
  const status = form.querySelector('[role=status]');
  const submit = form.querySelector('button[type=submit]');
  const values = {...info, title: game.title};
  for (const field of Object.keys(Object.fromEntries(new FormData(form)))) {
    form.elements[field].value = values[field] || '';
  }
  hero.append(form);
  hero.classList.add('is-editing');
  const cover = mountCoverPreview(form, form.elements.cover, {existing: game.image, fallback: info.fallback_cover});
  let choosing = false;
  let saving = false;
  function endEdit() {
    form.remove();
    hero.classList.remove('is-editing');
    remove.disabled = false;
    discardLibraryEdit = undefined;
  }
  discardLibraryEdit = (force = false) => {
    if (force || !choosing) endEdit();
  };
  const choose = form.querySelector('[data-local-cover]');
  choose.onclick = () => {
    choosing = true;
    cover.chooseFile(() => { choosing = false; });
  };
  form.querySelector('[data-cancel-edit]').onclick = endEdit;
  form.onkeydown = event => {
    if (event.key === 'Escape') endEdit();
  };
  remove.disabled = true;
  form.onsubmit = event => {
    event.preventDefault();
    if (saving) return;
    const profile = Object.fromEntries(new FormData(form));
    if (profile.cover && profile.cover !== (info.cover || '') && !cover.image) {
      status.textContent = 'Wait for the cover preview or choose an image.';
      return;
    }
    saving = submit.disabled = true;
    profile.manual_metadata = true;
    profile.cover_image = cover.image || (!game.local_id && game.image?.startsWith('data:image/jpeg;base64,') ? game.image : '');
    captureGameCommand('update_library', {id: game.id, profile}, result => {
      if (!form.isConnected) return;
      if (result.error) {
        saving = submit.disabled = false;
        status.textContent = result.error;
        return;
      }
      endEdit();
      loadCaptureLibrary(pane, result.id);
    });
  };
  form.elements.title.focus();
}

function gameReadingMetrics(days) {
  const characters = days.reduce((sum, day) => sum + day.characters, 0);
  const timed = days.filter(day => day.seconds !== null);
  const seconds = timed.reduce((sum, day) => sum + day.seconds, 0);
  const metrics = document.createElement('div');
  metrics.className = 'capture-library-metrics';
  for (const [label, value] of [
    ['Characters read', statsNumber(characters)],
    [timed.length === days.length ? 'Reading time' : 'Recorded reading time', timed.length ? statsDuration(seconds) : '—'],
    ['Days active', statsNumber(days.length)],
  ]) {
    const stat = document.createElement('div');
    const caption = document.createElement('span');
    caption.textContent = label;
    const total = document.createElement('strong');
    total.textContent = value;
    stat.append(caption, total);
    metrics.append(stat);
  }
  return metrics;
}

function renderGameActivity(container, report) {
  container.replaceChildren();
  if (!report) {
    const empty = document.createElement('p');
    empty.className = 'game-empty';
    empty.textContent = 'No reading activity yet.';
    container.append(empty);
    return;
  }
  const days = [...report.days].reverse();
  const timed = days.filter(day => day.seconds !== null);
  const metrics = gameReadingMetrics(days);
  const charts = document.createElement('div');
  charts.className = 'game-charts';
  charts.append(gameChart('Characters by day', days.map(day => [day.day, day.characters]), statsNumber, 'characters'));
  if (timed.length) charts.append(gameChart('Reading time by day', days.map(day => [day.day, day.seconds]), statsDuration, 'time'));
  const breakdown = document.createElement('details');
  breakdown.className = 'game-breakdown';
  breakdown.open = true;
  breakdown.innerHTML = '<summary>Daily breakdown</summary><table class="capture-library-days"><thead><tr><th scope="col">Date</th><th scope="col">Characters</th><th scope="col">Reading time</th></tr></thead><tbody></tbody></table>';
  const body = breakdown.querySelector('tbody');
  for (const day of report.days) {
    const row = body.insertRow();
    row.insertCell().textContent = day.day;
    row.insertCell().textContent = statsNumber(day.characters);
    const duration = row.insertCell();
    duration.textContent = day.seconds === null ? '—' : statsDuration(day.seconds);
    if (day.seconds === null) duration.title = 'No reading time recorded';
  }
  container.append(metrics, charts, breakdown);
}

function gameChart(title, points, format, series) {
  const figure = document.createElement('figure');
  figure.className = `game-chart game-chart-${series}`;
  const caption = document.createElement('figcaption');
  const label = document.createElement('strong');
  label.textContent = title;
  const readout = document.createElement('span');
  const recent = points.slice(-24);
  readout.textContent = recent.length < points.length ? 'Last 24 active days' : '';
  caption.append(label, readout);
  const axis = document.createElement('div');
  axis.className = 'game-chart-axis';
  const maximum = Math.max(1, ...recent.map(([, value]) => value || 0));
  axis.innerHTML = '<span></span><span>0</span>';
  axis.firstElementChild.textContent = format(maximum);
  const bars = document.createElement('div');
  bars.className = 'game-chart-bars';
  bars.style.setProperty('--columns', recent.length);
  for (const [day, value] of recent) {
    const bar = document.createElement('button');
    bar.type = 'button';
    const range = value === null ? 'No time recorded' : format(value);
    bar.title = `${day} · ${range}`;
    bar.setAttribute('aria-label', bar.title);
    const fill = document.createElement('i');
    fill.style.setProperty('--value', `${100 * (value || 0) / maximum}%`);
    bar.append(fill);
    bar.onmouseenter = bar.onfocus = bar.onclick = () => { readout.textContent = bar.title; };
    bars.append(bar);
  }
  const dates = document.createElement('div');
  dates.className = 'game-chart-dates';
  for (const day of new Set([recent[0][0], recent.at(-1)[0]])) {
    const date = document.createElement('time');
    date.dateTime = day;
    date.textContent = new Date(day + 'T12:00').toLocaleDateString([], {month: 'short', day: 'numeric'});
    dates.append(date);
  }
  const plot = document.createElement('div');
  plot.className = 'game-chart-plot';
  plot.append(axis, bars, dates);
  figure.append(caption, plot);
  return figure;
}

function captureMiningHistory() {
  const section = document.createElement('details');
  section.id = 'capture-mining-history';
  section.className = 'stats-surface';
  section.innerHTML = '<summary>Words added to Anki</summary><div></div>';
  const content = section.lastElementChild;
  let active;
  function render() {
    if (!section.open || content.firstChild) return;
    if (active) showGameWords(content, active, true);
    else {
      const empty = document.createElement('p');
      empty.className = 'game-empty';
      empty.textContent = 'Select a game to see its mining history.';
      content.append(empty);
    }
  }
  section.showProfile = identifier => {
    if (active === identifier) return;
    active = identifier;
    content.replaceChildren();
    render();
  };
  section.addEventListener('toggle', render);
  return section;
}

function refreshGameWords(source) {
  for (const panel of document.querySelectorAll('.game-words[data-source]')) {
    if (panel.dataset.source === source) panel.reloadWords();
  }
}

function showGameWords(detail, identifier, inline = false) {
  const panel = document.createElement('section');
  panel.className = inline ? 'game-words' : 'stats-surface game-words';
  panel.dataset.source = `Screen OCR · ${identifier}`;
  panel.innerHTML = `
    <div class="stats-section-head">${inline ? '' : '<h3>Words added to Anki</h3>'}<span class="game-word-total"></span></div>
    <p class="game-word-feedback" role="status"></p>
    <p class="game-empty" hidden></p><div class="game-word-list"></div>
    <button type="button" class="game-word-more" hidden>Show more</button>`;
  const list = panel.querySelector('.game-word-list');
  list.classList.toggle('game-word-grid', inline);
  const totalLabel = panel.querySelector('.game-word-total');
  const more = panel.querySelector('.game-word-more');
  const empty = panel.querySelector('.game-empty');
  const feedback = panel.querySelector('.game-word-feedback');
  const formatter = new Intl.DateTimeFormat([], {dateStyle: 'medium', timeStyle: 'short'});
  let offset = 0;
  let request = 0;
  let chart;
  const load = () => {
    const version = ++request;
    more.disabled = true;
    captureGameCommand('words', {id: identifier, offset}, result => {
      if (!panel.isConnected || version !== request) return;
      more.disabled = false;
      if (result.error) {
        empty.textContent = 'Could not load the word history.';
        empty.hidden = false;
        return;
      }
      const days = Object.entries(result.word_days);
      const total = days.reduce((sum, [, count]) => sum + count, 0);
      totalLabel.textContent = statsNumber(total);
      if (!offset && total) {
        chart = gameChart('Words added by day', days, statsNumber, 'words');
        list.before(chart);
      }
      empty.textContent = 'Words saved from this game’s Screen OCR will appear here.';
      empty.hidden = total > 0;
      for (const word of result.words) {
        const term = document.createElement('button');
        term.type = 'button';
        term.className = 'game-word-edit';
        term.lang = 'ja';
        term.textContent = word.term;
        term.title = 'Open in Anki Browse';
        term.setAttribute('aria-label', `Open ${word.term} in Anki Browse`);
        term.onclick = () => {
          term.disabled = true;
          feedback.textContent = '';
          captureGameCommand('browse_mined_word', {note: word.note}, result => {
            term.disabled = false;
            if (panel.isConnected) feedback.textContent = result.error || '';
          });
        };
        if (inline) {
          list.append(term);
          continue;
        }
        const row = document.createElement('article');
        const reading = document.createElement('span');
        reading.className = 'game-word-reading';
        reading.lang = 'ja';
        reading.textContent = word.reading === word.term ? '' : word.reading;
        const when = document.createElement('time');
        const date = new Date(word.at * 1000);
        when.dateTime = date.toISOString();
        when.textContent = formatter.format(date);
        const sentence = document.createElement('p');
        sentence.lang = 'ja';
        sentence.textContent = word.sentence;
        row.append(term, reading, when, sentence);
        list.append(row);
      }
      offset += result.words.length;
      more.hidden = offset >= total || !result.words.length;
    });
  };
  more.onclick = load;
  panel.reloadWords = () => {
    offset = 0;
    chart?.remove();
    list.replaceChildren();
    load();
  };
  detail.append(panel);
  load();
}

function openCaptureDialog(title) {
  const page = document.querySelector('.capture-page');
  document.getElementById('capture-panel-dialog')?.remove();
  const dialog = document.createElement('dialog');
  dialog.id = 'capture-panel-dialog';
  dialog.className = 'capture-preview capture-panel-dialog stats-surface';
  const header = document.createElement('div');
  header.className = 'stats-section-head';
  const heading = document.createElement('h3');
  heading.id = 'capture-dialog-title';
  heading.textContent = title;
  const close = document.createElement('button');
  close.type = 'button';
  close.textContent = '×';
  close.setAttribute('aria-label', 'Close');
  close.onclick = () => dialog.close();
  header.append(heading, close);
  dialog.append(header);
  dialog.setAttribute('aria-labelledby', heading.id);
  dialog.onclose = () => dialog.remove();
  page.append(dialog);
  return dialog;
}

function captureGameSearch(editing = '', library = null, previous = null, onSaved = null) {
  const dialog = openCaptureDialog(library ? 'Change game' : 'Find a game');
  const form = document.createElement('form');
  form.className = 'capture-game-search';
  form.innerHTML = '<input type="search" aria-label="Game title" placeholder="Game title" required maxlength="200"><button>Search</button>';
  const query = form.querySelector('input');
  const submit = form.querySelector('button');
  query.value = previous?.query ?? (library?.game.title || (editing ? captureGamesState.profile.title : captureGamesState.detected || ''));
  const sources = document.createElement('fieldset');
  sources.className = 'capture-game-search-sources';
  const legend = document.createElement('legend');
  legend.textContent = 'Search sources';
  sources.append(legend);
  const enabled = new Set(captureGamesState.enabled_game_search_sources);
  const choices = [];
  for (const [key, name] of Object.entries(captureGamesState.game_search_sources)) {
    if (key === 'library' && !library) continue;
    const label = document.createElement('label');
    const input = document.createElement('input');
    input.type = 'checkbox';
    input.value = key;
    input.checked = enabled.has(key);
    label.append(input, name);
    choices.push(input);
    sources.append(label);
  }
  const selected = () => choices.filter(input => input.checked).map(input => input.value);
  submit.disabled = !selected().length;
  sources.onchange = event => {
    const {value, checked} = event.target;
    if (checked) enabled.add(value);
    else enabled.delete(value);
    submit.disabled = !selected().length;
    list.replaceChildren();
    status.textContent = '';
    captureGameCommand('search_sources', {sources: [...enabled]});
  };
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const list = document.createElement('div');
  list.className = 'capture-game-results';
  const manual = document.createElement('button');
  manual.type = 'button';
  manual.textContent = 'Create manually…';
  manual.hidden = !!library;
  manual.onclick = () => captureGameEdit({title: query.value}, '', null, null, onSaved);
  dialog.append(form, sources, status, list, manual);
  const showResults = result => {
    list.replaceChildren();
    status.textContent = result.error || (result.results?.length ? '' : 'No games found.');
    const back = () => captureGameSearch(editing, library, {query: query.value, result}, onSaved);
    for (const game of result.results || []) {
      const row = document.createElement('button');
      row.type = 'button';
      const title = document.createElement('span');
      title.textContent = game.title;
      const details = document.createElement('small');
      details.textContent = [game.release, game.provider, game.merge_id ? 'Merge with '+(game.merge_title || game.title) : ''].filter(Boolean).join(' · ');
      row.append(title, details);
      row.onclick = () => {
        if (game.provider !== 'Steam' || !game.url) {
          captureGameEdit(game, editing, library, back, onSaved);
          return;
        }
        status.textContent = 'Loading Steam details…';
        row.disabled = true;
        captureGameCommand('steam_details', {url: game.url}, result => {
          if (dialog.isConnected) captureGameEdit({...game, ...result.info}, editing, library, back, onSaved);
        });
      };
      list.append(row);
    }
  };
  if (previous) showResults(previous.result);
  form.onsubmit = event => {
    event.preventDefault();
    const searchSources = selected();
    if (!searchSources.length) return;
    submit.disabled = sources.disabled = true;
    status.textContent = 'Searching game databases…';
    list.replaceChildren();
    captureGameCommand('search', {query: query.value, editing: library?.game.id, sources: searchSources}, result => {
      if (!dialog.isConnected) return;
      submit.disabled = sources.disabled = false;
      showResults(result);
    });
  };
  dialog.showModal();
  query.focus();
}

function mountCoverPreview(form, input, {fallback = '', existing = ''} = {}) {
  const figure = document.createElement('figure');
  figure.className = 'game-cover-preview';
  const preview = document.createElement('img');
  preview.alt = 'Cover preview';
  preview.hidden = true;
  const status = document.createElement('figcaption');
  status.setAttribute('role', 'status');
  figure.append(preview, status);
  form.prepend(figure);
  let image = '';
  let request = 0;
  let timer;
  function show(value, message) {
    preview.hidden = !value;
    if (value) preview.src = value;
    else preview.removeAttribute('src');
    status.textContent = message;
  }
  const initialUrl = input.value;
  function load() {
    clearTimeout(timer);
    const revision = ++request;
    image = '';
    if (!input.value) { show('', 'No cover selected'); return; }
    show('', 'Loading cover…');
    const url = input.value;
    captureGameCommand('preview_cover', {url, fallback: url === initialUrl ? fallback : ''}, result => {
      if (!form.isConnected || revision !== request) return;
      image = result.image || '';
      show(image, image ? '' : 'Cover preview unavailable');
    });
  }
  input.addEventListener('input', () => {
    request++;
    image = '';
    show('', '');
    clearTimeout(timer);
    timer = setTimeout(load, 250);
  });
  if (initialUrl && !existing) load();
  else show(existing, existing ? '' : 'No cover selected');
  return {
    get image() { return image; },
    chooseFile(done) {
      captureGameCommand('preview_cover_file', {}, result => {
        done?.();
        if (!form.isConnected || (!result.image && !result.error)) return;
        if (result.error) { status.textContent = result.error; return; }
        clearTimeout(timer);
        request++;
        input.value = '';
        image = result.image;
        show(image, '');
      });
    },
  };
}

function changeLibraryCover(game, pane) {
  const dialog = openCaptureDialog('Change cover image');
  const form = document.createElement('form');
  form.className = 'capture-profile-editor';
  form.innerHTML = `<label>Cover image URL<input name="cover" type="url" placeholder="https://" maxlength="1000"></label>
    <div class="capture-actions"><button type="submit">Save cover</button><button type="button" data-choose>Choose image…</button></div>
    <p role="status"></p>`;
  dialog.append(form);
  const cover = mountCoverPreview(form, form.elements.cover, {existing: game.image});
  const save = form.querySelector('button');
  const status = form.querySelector('p');
  form.querySelector('[data-choose]').onclick = () => cover.chooseFile();
  form.onsubmit = event => {
    event.preventDefault();
    if (!cover.image) { status.textContent = 'Choose an image or wait for the preview.'; return; }
    save.disabled = true;
    captureGameCommand('update_library_cover', {id: game.id, cover: form.elements.cover.value, cover_image: cover.image}, result => {
      if (!dialog.isConnected) return;
      save.disabled = false;
      if (result.error) status.textContent = result.error;
      else { dialog.close(); loadCaptureLibrary(pane, result.id); }
    });
  };
  dialog.showModal();
}

function captureGameEdit(profile, identifier = '', library = null, goBack = null, onSaved = null) {
  const dialog = openCaptureDialog(library ? 'Review game details' : identifier ? 'Edit game details' : 'Add game');
  const form = document.createElement('form');
  form.className = 'capture-profile-editor';
  form.innerHTML = `
    <label>Game title<input name="title" maxlength="150" required></label>
    <label>Cover image URL<input name="cover" type="url" placeholder="https://" maxlength="1000"></label>
    <label>Release date<input name="release" maxlength="20"></label>
    <label>Description<textarea name="description" rows="6" maxlength="6000"></textarea></label>
    <div class="capture-actions">
      <button>Save</button>
      <button type="button" data-local-cover>Choose image…</button>
      <button type="button" data-clear-cover>Remove cover</button>
      <button type="button" data-search-cover>Search databases…</button>
      <button type="button" data-delete-profile>Delete profile…</button>
    </div><p role="status"></p>`;
  for (const name of ['title', 'cover', 'release', 'description']) {
    form.elements[name].value = profile[name] || '';
  }
  const local = form.querySelector('[data-local-cover]');
  const clear = form.querySelector('[data-clear-cover]');
  const status = form.querySelector('[role=status]');
  const remove = form.querySelector('[data-delete-profile]');
  local.hidden = !identifier && !library;
  clear.hidden = remove.hidden = !identifier;
  const report = result => {
    if (dialog.isConnected) status.textContent = result.error || 'Saved';
  };
  let cover;
  local.onclick = () => library ? cover.chooseFile() : captureGameCommand('cover', {id: identifier}, result => {
    if (!result.error) form.elements.cover.value = '';
    report(result);
  });
  clear.onclick = () => captureGameCommand('remove_cover', {id: identifier}, result => {
    if (!result.error) form.elements.cover.value = '';
    report(result);
  });
  const search = form.querySelector('[data-search-cover]');
  search.textContent = goBack ? '← Back' : 'Search databases…';
  search.onclick = goBack || (() => captureGameSearch(identifier, library, null, onSaved));
  if (library && profile.merge_id) {
    form.querySelector('button').textContent = 'Save and merge stats';
    status.textContent = 'Merge reading history and mined-word records with '+(profile.merge_title || profile.title)+'?';
  }
  remove.onclick = () => {
    if (remove.dataset.confirm !== 'true') {
      remove.dataset.confirm = 'true';
      remove.textContent = 'Confirm delete';
      status.textContent = 'Delete this game profile? Its reading history will still be available in Profile.';
      return;
    }
    remove.disabled = true;
    captureGameCommand('delete', {id: identifier}, result => {
      if (!dialog.isConnected) return;
      if (result.error) { remove.disabled = false; report(result); }
      else dialog.close();
    });
  };
  form.onsubmit = event => {
    event.preventDefault();
    const submit = form.querySelector('button');
    submit.disabled = true;
    const edited = Object.fromEntries(new FormData(form));
    captureGameCommand(library ? 'update_library' : 'save', {id: library?.game.id || identifier, merge_id: profile.merge_id, profile: {
      provider: profile.provider || '', url: profile.url || '', developer: profile.developer || '',
      cover_image: library ? cover.image : undefined,
      fallback_cover: edited.cover === profile.cover ? profile.fallback_cover : undefined, ...edited,
    }}, result => {
      if (!dialog.isConnected) return;
      submit.disabled = false;
      if (result.error) report(result);
      else {
        dialog.close();
        if (library) loadCaptureLibrary(library.pane, result.id);
        else onSaved?.();
      }
    });
  };
  dialog.append(form);
  cover = mountCoverPreview(form, form.elements.cover, {fallback: profile.fallback_cover, existing: profile.image});
  dialog.showModal();
}
