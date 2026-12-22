// Keep content rendered while its container closes, so layout follows the animation.
const disclosureAnimations=new WeakMap();
function animateDisclosure(container,details,next,refresh=()=>{}){
  const previous=disclosureAnimations.get(container);
  const from=container.getBoundingClientRect().height;
  const opacity=getComputedStyle(container).opacity;
  previous?.animation?.cancel();
  const saved=previous?.saved||{height:container.style.height,overflow:container.style.overflow};
  container.style.height=saved.height;container.style.overflow=saved.overflow;
  details.open=next;refresh();
  if(next&&details.classList.contains('dictionary')&&typeof fitVerticalEntries==='function')fitVerticalEntries();
  const to=container.getBoundingClientRect().height;
  const state={target:next,saved,animation:null};disclosureAnimations.set(container,state);
  const finish=()=>{
    if(disclosureAnimations.get(container)!==state)return;
    details.open=next;refresh();container.style.height=saved.height;container.style.overflow=saved.overflow;
    state.animation?.cancel();disclosureAnimations.delete(container);
  };
  if(matchMedia('(prefers-reduced-motion: reduce)').matches||Math.abs(from-to)<1){finish();return;}
  // A closing <details> must stay open until the last frame.
  details.open=true;refresh();container.style.overflow='hidden';
  container.style.height=from+'px';
  const dictionaryOpening=next&&details.classList.contains('dictionary');
  const frames=[{height:from+'px'},{height:to+'px'}];
  if(dictionaryOpening){frames[0].opacity=previous?opacity:.35;frames[1].opacity=1;}
  state.animation=container.animate(frames,{duration:dictionaryOpening?320:240,easing:dictionaryOpening?'cubic-bezier(.4,0,.2,1)':'cubic-bezier(.2,.7,.2,1)',fill:'forwards'});
  state.animation.finished.then(finish).catch(()=>{});
}
function toggleDisclosure(container,details,refresh){
  const state=disclosureAnimations.get(container);
  animateDisclosure(container,details,!(state?state.target:details.open),refresh);
}
document.addEventListener('click',event=>{
  const rail=event.target.closest?.('.dictionary-collapse-rail');
  if(rail){event.preventDefault();event.stopPropagation();const dictionary=rail.closest('details.dictionary');if(dictionary?.open)animateDisclosure(dictionary,dictionary,false);return;}
  const summary=event.target.closest?.('summary');
  if(!summary||summary.onclick||event.defaultPrevented||event.target.closest('button,input,select,textarea,a,label'))return;
  const details=summary.parentElement;
  if(details?.tagName!=='DETAILS')return;
  event.preventDefault();toggleDisclosure(details,details);
},true);
