let searchHistoryPopup=null,searchHistoryAnchor=null,searchHistoryPane=0,searchHistoryOldest=false,searchHistoryRequest=0;
const searchHistoryIcon='<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="9" r="5.5"/><path d="m13 13 4 4m1-9 2 3 2-3"/></svg>';
function closeSearchHistory(){
  if(searchHistoryPopup)retireView();
  searchHistoryRequest++;
  searchHistoryPopup?.observer?.disconnect();
  searchHistoryPopup?.remove();searchHistoryPopup=null;
  searchHistoryAnchor?.setAttribute('aria-expanded','false');searchHistoryAnchor=null;
}
function openSearchHistory(pane,anchor){
  if(searchHistoryAnchor===anchor){closeSearchHistory();return;}
  closeSearchHistory();
  const cell=lookupCells.get(pane);if(!cell)return;
  showPanel();searchHistoryPane=pane;searchHistoryAnchor=anchor;
  anchor.setAttribute('aria-expanded','true');
  const popup=document.createElement('div');popup.className='search-history-popup';popup.setAttribute('role','dialog');popup.setAttribute('aria-label','Search history');
  const sort=document.createElement('button');sort.type='button';sort.className='search-history-sort';
  const header=document.createElement('div');header.className='search-history-header';
  const termLabel=document.createElement('span');termLabel.className='search-history-term-label';termLabel.textContent='Search term';header.append(sort,termLabel);
  const list=document.createElement('div');list.className='search-history-list';
  const load=()=>{
    sort.textContent=searchHistoryOldest?'↑ Oldest first':'↓ Newest first';
    const request=++searchHistoryRequest;
    const oldest=searchHistoryOldest;
    popup.observer?.disconnect();
    list.replaceChildren();
    list.scrollTop=0;
    const recycle=[];
    list.onclick=event=>{
      const item=event.target.closest('.search-history-entry');
      if(!item)return;
      const cell=lookupCells.get(searchHistoryPane);
      closeSearchHistory();
      if(!cell)return;
      cell.input.value=item.lastElementChild.textContent;
      cell.clear.hidden=false;
      submitLookup(Number(cell.root.dataset.lookupId));
      cell.input.focus();
    };
    function createRow(){
      const item=document.createElement('button');
      item.type='button';
      item.className='search-history-entry';
      for(const name of ['headword','term']){
        const field=document.createElement('span');
        field.className='search-history-'+name;
        field.append(document.createTextNode(''));
        item.append(field);
      }
      return item;
    }
    // Keep each visited page's height so back-scrolling works for wrapped text.
    // Retain the actual buttons only near the viewport.
    function addPage(offset){
      const slot=document.createElement('div');
      slot.dataset.offset=offset;
      slot.style.height='1px';
      list.append(slot);
      observer.observe(slot);
      return slot;
    }
    function hydrate(slot){
      if(slot.childElementCount||slot.pending)return;
      slot.pending=true;
      const offset=Number(slot.dataset.offset);
      app.search_history(oldest,offset,response=>{
        slot.pending=false;
        if(request!==searchHistoryRequest||searchHistoryPopup!==popup||!slot.visible)return;
        const page=JSON.parse(response);
        const content=document.createDocumentFragment();
        for(const row of page.rows){
          const item=recycle.pop()||createRow();
          item.firstElementChild.firstChild.data=row.headword;
          item.lastElementChild.firstChild.data=row.query;
          item.title=row.query+' · '+new Date(row.searched).toLocaleString();
          content.append(item);
        }
        if(!offset&&!page.rows.length){
          const empty=document.createElement('p');
          empty.textContent='No search history';
          content.append(empty);
        }
        slot.style.height='';
        slot.replaceChildren(content);
        if(page.more&&page.rows.length&&!slot.nextElementSibling)addPage(offset+page.rows.length);
      });
    }
    const observer=popup.observer=new IntersectionObserver(entries=>{
      if(request!==searchHistoryRequest)return;
      for(const {target:slot,isIntersecting} of entries){
        slot.visible=isIntersecting;
        if(isIntersecting)hydrate(slot);
        else if(slot.childElementCount&&!slot.contains(document.activeElement)){
          slot.style.height=slot.getBoundingClientRect().height+'px';
          for(const row of slot.children){
            if(recycle.length>=120)break;
            if(row.matches('.search-history-entry'))recycle.push(row);
          }
          slot.replaceChildren();
        }
      }
    },{root:list,rootMargin:'900px 0px'});
    const first=addPage(0);
    first.visible=true;
    hydrate(first);
  };
  sort.onclick=()=>{searchHistoryOldest=!searchHistoryOldest;load();};popup.append(header,list);
  cell.content.prepend(popup);searchHistoryPopup=popup;load();
}
document.addEventListener('pointerdown',event=>{if(searchHistoryPopup&&!searchHistoryPopup.contains(event.target)&&!searchHistoryAnchor.contains(event.target))closeSearchHistory();},true);
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&searchHistoryPopup){const anchor=searchHistoryAnchor;closeSearchHistory();anchor.focus();event.preventDefault();event.stopImmediatePropagation();}},true);
window.addEventListener('blur',closeSearchHistory);
window.addEventListener('ukijiten-dismiss-menus',closeSearchHistory);
