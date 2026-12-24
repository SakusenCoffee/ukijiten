'use strict';

// The shared Electron runtime opens <resources>/app.asar/main.js. Use an
// unpacked entry point, then let the installed helper load its own resources.
const {app, BrowserWindow, session, webContents} = require('electron');
const fs = require('fs');
const path = require('path');
const resources = process.env.UKIJITEN_OVERLAY_RESOURCES;
const pending = process.env.UKIJITEN_YOMITAN_IMPORT;
process.env.GSM_OVERLAY_RESOURCES_PATH = resources;

// Only the modified scanner needs synthetic line boundaries. A stock
// Yomitan installation already applies the profile's full sentence rules.
function forcesNewlines() {
  try {
    const scanner = path.join(resources, 'yomitan', 'js', 'language', 'text-scanner.js');
    return /\bterminationCharacterMode\s*=\s*['"]newlines['"]\s*;/.test(fs.readFileSync(scanner, 'utf8'));
  } catch {
    return false;
  }
}
const addBoundaries = forcesNewlines();
if (!addBoundaries) delete process.env.UKIJITEN_SENTENCE_STOPS;

// Run in Yomitan's own extension page so that it validates, saves and notifies
// other windows. A second writer on Chromium's LevelDB would be unsafe.
async function importAnki(update) {
  async function call(action, params) {
    const response = await chrome.runtime.sendMessage({action, params});
    if (!response || response.error) throw new Error('Yomitan is not ready.');
    return response.result;
  }
  const {profiles, profileCurrent: index} = await call('optionsGetFull');
  const options = profiles[index].options;
  const incoming = update.anki.cardFormats;
  // Keep kanji and additional formats that don't occur in the export.
  const names = new Set(incoming.map(format => format.name));
  const other = options.anki.cardFormats.filter(f => f.type !== 'term' || !names.has(f.name));
  const targets = [];
  function set(path, value) {
    targets.push({scope: 'profile', optionsContext: {index}, action: 'set', path, value});
  }
  set('anki.cardFormats', [...incoming, ...other]);
  for (const key of ['enable', 'tags', 'checkForDuplicates', 'duplicateScope', 'duplicateScopeCheckAllModels', 'suspendNewCards']) {
    if (key in update.anki) set('anki.' + key, update.anki[key]);
  }
  if (update.sentenceParsing) set('sentenceParsing', {...options.sentenceParsing, ...update.sentenceParsing});
  const result = await call('modifySettings', {targets, source: 'ukijiten'});
  if (result.some(item => item.error)) throw new Error('Yomitan rejected the imported settings.');
}

function watchImports() {
  const owner = session.defaultSession;
  let extension, busy = false, changed = false;
  async function apply() {
    if (busy) { changed = true; return; }
    if (!extension || !fs.existsSync(pending)) return;
    busy = true;
    let reader;
    try {
      const file = fs.readFileSync(pending, 'utf8');
      const update = JSON.parse(file);
      reader = new BrowserWindow({show: false, webPreferences: {session: owner}});
      await reader.loadURL('chrome-extension://' + extension.id + '/templates-settings.html');
      await reader.webContents.executeJavaScript('(' + importAnki.toString() + ')(' + JSON.stringify(update) + ')');
      if (addBoundaries && update.sentenceParsing) {
        const {terminationCharacterMode: mode, terminationCharacters: chars} = update.sentenceParsing;
        const stops = mode.startsWith('custom') ?
          chars.filter(c => c.enabled && !c.character2 && [...c.character1].length===1)
            .map(c => c.character1).slice(0,512).join('') : '';
        process.env.UKIJITEN_SENTENCE_STOPS = stops;
        for (const page of webContents.getAllWebContents()) {
          if (page.getURL().startsWith('file:')) page.send('ukijiten-sentence-stops', stops);
        }
      }
      if (fs.readFileSync(pending, 'utf8') === file) fs.unlinkSync(pending);
    } catch {
      console.error('Could not import Anki settings. The next Yomitan launch will retry.');
    } finally {
      if (reader && !reader.isDestroyed()) reader.destroy();
      busy = false;
      if (changed) { changed = false; void apply(); }
    }
  }
  (owner.extensions || owner).on('extension-ready', (_event, ext) => {
    if (path.basename(ext.path) !== 'yomitan') return;
    extension = ext;
    void apply();
  });
  const watcher = fs.watch(path.dirname(pending), {persistent: false}, (_event, name) => {
    if (name === path.basename(pending)) void apply();
  });
  watcher.on('error', () => watcher.close());
  app.once('will-quit', () => watcher.close());
}

app.whenReady().then(watchImports);
require(path.join(resources, 'app.asar', 'main.js'));
