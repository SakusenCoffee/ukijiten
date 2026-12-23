// Shared by the full dictionary, split panes and the lookup popup.
const entryOptions = {entry_images:true, entry_links:true, web_links:true};
const entryRequests = new Map();
const entryQueue = new Set();
let entryConnected = false;
const visibleMedia = new IntersectionObserver(records => {
  for (const {target,isIntersecting} of records) {
    if (isIntersecting && target.isConnected) entryQueue.add(target);
    else entryQueue.delete(target);
  }
  pumpEntryImages();
}, {rootMargin:'240px'});

function pumpEntryImages() {
  if (!entryConnected || !entryOptions.entry_images) return;
  for (const image of entryQueue) {
    if (entryRequests.size >= 3) break;
    entryQueue.delete(image);
    if (!image.isConnected || image.closest('[data-folded]') || image.hasAttribute('src')) continue;
    const dictionary = image.closest('[data-dictionary-id]');
    if (!dictionary) continue;
    visibleMedia.unobserve(image);
    const ticket = crypto.randomUUID();
    entryRequests.set(ticket, image);
    app.entry_image(ticket, Number(dictionary.dataset.dictionaryId), image.dataset.member);
  }
}

function releaseEntryImages(root) {
  for (const image of root.querySelectorAll('img.dict-image[data-member]')) {
    visibleMedia.unobserve(image);
    entryQueue.delete(image);
  }
}

function connectEntryImages() {
  entryConnected = true;
  app.entry_image_ready.connect((ticket, data) => {
    const image = entryRequests.get(ticket);
    if (!image) return;
    entryRequests.delete(ticket);
    if (image.isConnected && entryOptions.entry_images) {
      if (data) image.src = data;
      else image.onerror();
    }
    pumpEntryImages();
  });
  pumpEntryImages();
}

function configureEntryContent(values) {
  let changed = false;
  for (const key of Object.keys(entryOptions)) {
    const enabled = values[key] !== false;
    if (enabled !== entryOptions[key]) changed = true;
    entryOptions[key] = enabled;
    const toggle = document.getElementById('dictionary-'+key);
    if (toggle) toggle.checked = enabled;
  }
  if (!changed) return;
  if (!entryOptions.entry_images) {
    document.querySelector('.dict-zoom')?.close();
    visibleMedia.disconnect();
    entryQueue.clear();
  }
  prepareEntryContent(document);
  scheduleVerticalFit();
}

function prepareEntryContent(root) {
  for (const link of root.querySelectorAll('a[data-entry-query],a[data-entry-url]')) {
    const active = link.dataset.entryUrl ? entryOptions.web_links : entryOptions.entry_links;
    if (active) {
      link.setAttribute('role','link');
      link.tabIndex = 0;
      link.title = link.dataset.entryUrl || link.dataset.entryQuery;
    } else {
      for (const name of ['role','tabindex','title']) link.removeAttribute(name);
    }
  }
  for (const media of root.querySelectorAll('.dict-media')) {
    const image = media.querySelector('img');
    media.hidden = !entryOptions.entry_images;
    if (media.hidden) {
      image.onload = image.onerror = null;
      image.removeAttribute('src');
      image.removeAttribute('role');
      image.removeAttribute('tabindex');
      image.style.removeProperty('--glyph');
      image.classList.remove('loaded','unavailable');
      continue;
    }
    const insideLink = !!media.closest('a[role=link]');
    if (media.hasAttribute('data-collapsible') && !media.querySelector('button') && !insideLink) {
      const fold = document.createElement('button');
      fold.type = 'button';
      fold.className = 'dict-image-fold';
      const sync = () => {
        const closed = media.hasAttribute('data-folded');
        fold.setAttribute('aria-expanded',String(!closed));
        fold.title = closed ? 'Show image' : 'Collapse image';
        fold.setAttribute('aria-label',fold.title);
        fold.textContent = closed ? '▸ '+image.alt : '▾';
        scheduleVerticalFit();
      };
      fold.onclick = () => {media.toggleAttribute('data-folded');sync();};
      media.prepend(fold);
      sync();
    }
    if (insideLink) {
      media.removeAttribute('data-folded');
      media.querySelector('.dict-image-fold')?.remove();
    }
    if (image.hasAttribute('src')) {
      if (insideLink) {
        image.removeAttribute('role');
        image.removeAttribute('tabindex');
      } else if (image.classList.contains('loaded') && !image.classList.contains('dict-glyph')) {
        image.setAttribute('role','button');
        image.tabIndex = 0;
      }
      continue;
    }
    image.onload = () => {
      image.classList.remove('unavailable');
      image.classList.add('loaded');
      if (image.classList.contains('dict-glyph')) image.style.setProperty('--glyph','url("'+image.src+'")');
      else if (!image.closest('a[role=link]')) {
        image.setAttribute('role','button');
        image.tabIndex = 0;
        image.title = 'Enlarge image';
      }
      scheduleVerticalFit();
    };
    image.onerror = () => {
      image.classList.add('unavailable');
      image.alt = 'Image unavailable';
      image.title = 'Check the original dictionary ZIP.';
      scheduleVerticalFit();
    };
    visibleMedia.observe(image);
  }
}

function enlargeEntryImage(image) {
  const dialog = document.createElement('dialog');
  dialog.className = 'dict-zoom';
  dialog.setAttribute('aria-label',image.alt);
  const full = new Image();
  full.alt = image.alt;
  full.src = image.src;
  const close = document.createElement('button');
  close.type = 'button';
  close.textContent = '×';
  close.setAttribute('aria-label','Close image');
  dialog.append(full,close);
  dialog.onclick = () => dialog.close();
  dialog.onclose = () => dialog.remove();
  document.body.append(dialog);
  dialog.showModal();
}

document.addEventListener('keydown',event => {
  if (event.key === 'Enter' && event.target.matches?.('a[role=link][data-entry-query],a[role=link][data-entry-url],img.dict-image[role=button]')) {
    event.preventDefault();
    event.stopImmediatePropagation();
    event.target.click();
  }
},true);
document.addEventListener('click',event => {
  const link = event.target.closest('a[role=link][data-entry-query],a[role=link][data-entry-url]');
  if (link) {
    event.preventDefault();
    if (link.dataset.entryUrl) app.entry_website(link.dataset.entryUrl);
    else {
      const pane = link.closest('[data-lookup-id]');
      if (pane) followEntryLink(link.dataset.entryQuery,Number(pane.dataset.lookupId));
      else app.popup_entry_link(link.dataset.entryQuery);
    }
  } else if (event.target.matches('img.dict-image.loaded[role=button]')) {
    enlargeEntryImage(event.target);
  }
});
