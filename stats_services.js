const statsSourceLabels = {
  gsm:'Texthooker WebSocket', gsm_history:'GSM database', mokuro:'Mokuro', mokuro_browser:'Mokuro Browser',
  ttsu:'Ttsu Reader', files:'Reading history files', anki:'Anki', jpdb:'jpdb.io', renshuu:'Renshuu',
  myanimelist:'MyAnimeList', anilist:'AniList'
};
const statsProviders = {google_drive:'Google Drive', mega:'MEGA', onedrive:'OneDrive', webdav:'WebDAV', local_folder:'Local folder'};
const statsAnime = ['myanimelist','anilist'];

function statsServiceIcon(key) {
  const icon=document.createElement('span');
  icon.className='stats-service-icon';
  icon.setAttribute('aria-hidden','true');
  const name=({gsm_history:'gsm',mokuro_browser:'mokuro',google_drive:'googledrive'})[key] || key;
  icon.dataset.logo=name;
  if (['gsm','mokuro','ttsu','renshuu','jpdb'].includes(name)) {
    const img=document.createElement('img');
    img.alt='';
    img.src='assets/stats/'+name+'.png';
    icon.append(img);
  } else if (['myanimelist','anilist','anki','googledrive','mega'].includes(name)) {
    const mark=document.createElement('i');
    mark.style.maskImage='url("assets/stats/'+name+'.svg")';
    icon.append(mark);
  } else {
    const path={
      onedrive:'M7 11a6 6 0 0 1 11.5-2 5 5 0 0 1-.5 10H6a4 4 0 1 1 1-8Zm0 0 5 3 6.5-5',
      webdav:'M6 17a4 4 0 0 1 0-8 6 6 0 0 1 12 0 4 4 0 0 1 0 8M12 12v9m-4-4 4 4 4-4',
      local_folder:'M3 5h7l2 3h9v12H3Z',
      files:'M6 3h8l5 5v13H6zM14 3v6h5M9 13h7m-7 4h5'
    }[name] || 'M4 20h16M6 15V9m6 6V4m6 11v-4';
    icon.innerHTML='<svg viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+path+'"/></svg>';
  }
  return icon;
}
