"use strict";

function installReadingGroupHandles(cy){
  eventCanvas.querySelectorAll('.reading-group-handles').forEach(n=>n.remove());
  const layer=el('div',undefined,'reading-group-handles');eventCanvas.append(layer);
  const entries=new Map();let visible=new Set(),drag=null;
  function finish(){
    if(!drag)return;
    const old=drag;drag=null;eventUI.groupDragging=false;
    cy.userPanningEnabled(old.panning);cy.scratch('persistReadingLayout')?.();
    if(old.button.hasPointerCapture(old.pointer))old.button.releasePointerCapture(old.pointer);
    old.button.classList.remove('is-dragging');eventUI.paintClaimAreas?.();
  }
  return {
    begin(){visible=new Set();},
    show(key,box,nodes,title){
      visible.add(key);let entry=entries.get(key);
      if(!entry){
        const button=el('button',undefined,'reading-group-handle'),icon=el('i');icon.dataset.lucide='move';button.append(icon);
        button.type='button';button.dataset.group=key;layer.append(button);entry={button,nodes};entries.set(key,entry);
        button.onpointerdown=event=>{
          if(event.button!==0)return;event.preventDefault();event.stopPropagation();
          eventUI.previewClaim=null;eventUI.groupDragging=true;
          drag={button,pointer:event.pointerId,x:event.clientX,y:event.clientY,zoom:cy.zoom(),panning:cy.userPanningEnabled(),
            positions:entry.nodes.map(n=>({node:n,x:n.position('x'),y:n.position('y')}))};
          cy.userPanningEnabled(false);button.setPointerCapture(event.pointerId);button.classList.add('is-dragging');
        };
        button.onpointermove=event=>{
          if(!drag||drag.button!==button||drag.pointer!==event.pointerId)return;
          event.preventDefault();event.stopPropagation();
          const dx=(event.clientX-drag.x)/drag.zoom,dy=(event.clientY-drag.y)/drag.zoom;
          cy.batch(()=>{for(const p of drag.positions)p.node.position({x:p.x+dx,y:p.y+dy});});
        };
        button.onpointerup=finish;button.onpointercancel=finish;button.onlostpointercapture=finish;
        button.onclick=event=>{event.preventDefault();event.stopPropagation();};
        button.onkeydown=event=>{
          const deltas={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]},delta=deltas[event.key];
          if(!delta)return;event.preventDefault();event.stopPropagation();const step=(event.shiftKey?24:8)/cy.zoom();
          cy.batch(()=>entry.nodes.forEach(n=>n.position({x:n.position('x')+delta[0]*step,y:n.position('y')+delta[1]*step})));
          cy.scratch('persistReadingLayout')?.();
        };
        icons();
      }
      entry.nodes=nodes;entry.button.title=title;entry.button.setAttribute('aria-label',title);
      entry.button.dataset.source=key.startsWith('core:')?'paper':eventUI.result.events.find(e=>e.proposition_id===key.slice('background:'.length))?.source||'paper';
      const role=key.startsWith('core:')?'core':entry.button.dataset.source,palette=readingGroupColors[role];
      entry.button.dataset.groupRole=role;entry.button.style.color=palette.ink;entry.button.style.backgroundColor=palette.surface;
      entry.button.hidden=box.x2<0||box.y2<0||box.x1>cy.width()||box.y1>cy.height();
      entry.button.style.left=Math.max(2,Math.min(cy.width()-26,box.x2-27))+'px';
      entry.button.style.top=Math.max(2,Math.min(cy.height()-26,box.y1+2))+'px';
    },
    end(){for(const [key,entry] of entries)if(!visible.has(key)&&drag?.button!==entry.button){entry.button.remove();entries.delete(key);}}
  };
}

const readingDivider=el('div',undefined,'reading-panel-divider'),dividerIcon=el('i');dividerIcon.dataset.lucide='grip-vertical';
readingDivider.append(dividerIcon);readingDivider.tabIndex=0;readingDivider.setAttribute('role','separator');
readingDivider.setAttribute('aria-label','그래프와 정보 패널 크기 조절');readingDivider.setAttribute('aria-orientation','vertical');
readingDivider.title='드래그하여 패널 크기 조절';eventBody.insertBefore(readingDivider,eventDetails);
let preferredSidebar=null,dividerDrag=null;
try{const saved=Number(localStorage.getItem('reading-sidebar-width'));if(Number.isFinite(saved)&&saved>=240)preferredSidebar=saved;}catch(error){}
function readingSidebarWidth(width){
  const maximum=Math.max(240,Math.min(700,eventBody.clientWidth-314));
  const value=Math.round(Math.max(240,Math.min(maximum,width)));
  eventBody.style.setProperty('--reading-sidebar-width',value+'px');
  readingDivider.setAttribute('aria-valuemin','240');readingDivider.setAttribute('aria-valuemax',String(maximum));readingDivider.setAttribute('aria-valuenow',String(value));
  return value;
}
function finishReadingResize(){
  eventUI.cy?.resize();eventUI.layoutWidth=eventUI.cy?.width();eventUI.layoutHeight=eventUI.cy?.height();
  if(eventUI.cy&&eventUI.result&&eventUI.localLayout)eventUI.localLayout.key=readingLayoutKey(eventUI.cy,eventUI.result);
  eventUI.resizingPanels=false;eventUI.paintClaimAreas?.();
}
readingDivider.onpointerdown=event=>{
  if(event.button!==0)return;event.preventDefault();
  clearTimeout(conceptResizeTimer);eventUI.resizingPanels=true;
  dividerDrag={pointer:event.pointerId,x:event.clientX,width:eventDetails.getBoundingClientRect().width};readingDivider.setPointerCapture(event.pointerId);
};
readingDivider.onpointermove=event=>{
  if(!dividerDrag||dividerDrag.pointer!==event.pointerId)return;event.preventDefault();
  preferredSidebar=readingSidebarWidth(dividerDrag.width+dividerDrag.x-event.clientX);
};
function releaseReadingDivider(){
  if(!dividerDrag)return;dividerDrag=null;
  try{localStorage.setItem('reading-sidebar-width',String(preferredSidebar));}catch(error){}
  finishReadingResize();
}
readingDivider.onpointerup=releaseReadingDivider;readingDivider.onpointercancel=releaseReadingDivider;readingDivider.onlostpointercapture=releaseReadingDivider;
readingDivider.onkeydown=event=>{
  if(!['ArrowLeft','ArrowRight'].includes(event.key))return;event.preventDefault();eventUI.resizingPanels=true;
  preferredSidebar=readingSidebarWidth(eventDetails.getBoundingClientRect().width+(event.key==='ArrowLeft'?24:-24));
  try{localStorage.setItem('reading-sidebar-width',String(preferredSidebar));}catch(error){}
  requestAnimationFrame(finishReadingResize);
};
window.addEventListener('resize',()=>{if(innerWidth>650&&preferredSidebar!==null)readingSidebarWidth(preferredSidebar);});
let previousBodyWidth=0;
new ResizeObserver(()=>{
  const width=eventBody.clientWidth;
  if(width===previousBodyWidth)return;previousBodyWidth=width;
  if(width&&innerWidth>650&&preferredSidebar!==null)readingSidebarWidth(preferredSidebar);
}).observe(eventBody);
readingDivider.setAttribute('aria-valuemin','240');readingDivider.setAttribute('aria-valuemax','700');
readingDivider.setAttribute('aria-valuenow',String(preferredSidebar||(innerWidth<=1050?310:360)));
icons();
