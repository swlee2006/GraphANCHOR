"use strict";

// Retired presentation bookmarks now open the normal reading workspace.
document.body.classList.remove('reading-presentation');
const normalReadingURL=new URL(location.href);if(normalReadingURL.searchParams.has('presentation')){normalReadingURL.searchParams.delete('presentation');history.replaceState(null,'',normalReadingURL);}
const readingCaption=el('p','교재별 색은 확인된 배경 설명의 위치이며, 면적은 준비도 점수가 아닙니다. 같은 개념을 공유하는 문장 영역은 서로 겹칩니다.','reading-map-caption');eventBody.after(readingCaption);

// Semantic zoom changes text only; the shared graph keeps its node identities and positions.
function readingMapDetailsVisible(cy){
  if(eventUI.focusClaim)return true;
  const overview=cy.scratch('readingOverviewZoom')||Math.min(cy.width()/Math.max(1,cy.nodes().boundingBox().w),cy.height()/Math.max(1,cy.nodes().boundingBox().h));
  return cy.zoom()>overview*1.35;
}
function readingWorldRegions(cy){
  return (eventUI.result?.claims||[]).map(c=>({claim:c,points:GraphAnchorReadingOverlay.region(readingEventGroup(cy,c.member_event_ids).nodes().map(n=>{const b=n.boundingBox({includeLabels:true});return [{x:b.x1,y:b.y1},{x:b.x2,y:b.y1},{x:b.x2,y:b.y2},{x:b.x1,y:b.y2}];}).flat(),28)})).filter(r=>r.points.length);
}
function installReadingNavigation(cy){
  if(cy.scratch('readingNavigation'))return;
  cy.scratch('readingNavigation',true);cy.scratch('preserveReadingPositions',true);
  cy.style().selector('.reading-detail-hidden').style({'text-opacity':0}).update();
  eventCanvas.querySelector('.reading-minimap')?.remove();
  const mini=el('section',undefined,'reading-minimap');mini.hidden=true;mini.setAttribute('aria-label','전체 지도에서 현재 위치');
  const caption=el('span','현재 위치'),map=el('canvas');map.tabIndex=0;map.setAttribute('role','button');map.setAttribute('aria-label','전체 지도에서 이동. 방향키로 이동하고 Enter로 전체 보기');mini.append(caption,map);eventCanvas.append(mini);
  let mapping=null,scheduled=null;
  function draw(){
    if(cy.destroyed())return;
    const details=readingMapDetailsVisible(cy),old=cy.scratch('readingDetailsVisible');
    const changed=cy.elements().filter(n=>n.hasClass('reading-detail-hidden')===details);
    if(old!==details||changed.length){cy.scratch('readingDetailsVisible',details);changed.toggleClass('reading-detail-hidden',!details);eventUI.paintClaimAreas?.();}
    const regions=readingWorldRegions(cy),points=regions.flatMap(r=>r.points);if(!points.length){mini.hidden=true;return;}
    const x1=Math.min(...points.map(p=>p.x))-16,x2=Math.max(...points.map(p=>p.x))+16,y1=Math.min(...points.map(p=>p.y))-16,y2=Math.max(...points.map(p=>p.y))+16,extent=cy.extent();
    mini.hidden=extent.x1<=x1&&extent.x2>=x2&&extent.y1<=y1&&extent.y2>=y2;
    if(mini.hidden)return;
    const width=innerWidth<=650?130:180,height=innerWidth<=650?88:122,ratio=devicePixelRatio||1;
    map.width=width*ratio;map.height=height*ratio;map.style.width=width+'px';map.style.height=height+'px';
    const ctx=map.getContext('2d');ctx.scale(ratio,ratio);ctx.clearRect(0,0,width,height);ctx.fillStyle='#fbfcfa';ctx.fillRect(0,0,width,height);
    const scale=Math.min((width-10)/(x2-x1),(height-10)/(y2-y1)),ox=(width-(x2-x1)*scale)/2-x1*scale,oy=(height-(y2-y1)*scale)/2-y1*scale;
    mapping={scale,ox,oy,width,height,x1,x2,y1,y2};
    for(const r of regions){const selected=r.claim.event_id===eventUI.focusClaim;ctx.beginPath();r.points.forEach((p,i)=>ctx[i?'lineTo':'moveTo'](p.x*scale+ox,p.y*scale+oy));ctx.closePath();ctx.fillStyle=selected?'#ebbac3':'#f3dce0';ctx.strokeStyle=selected?'#a75469':'#cb9aa5';ctx.lineWidth=selected?1.4:.7;ctx.fill();ctx.stroke();}
    if(readingSupport.overlay)for(const part of readingSupport.projection?.parts||[]){
      const nodes=part.conceptIds.length?cy.nodes().filter(n=>part.conceptIds.includes(n.id())):cy.getElementById(part.slotId);if(!nodes.length)continue;
      const b=nodes.boundingBox({includeLabels:false});const cx=((b.x1+b.x2)/2)*scale+ox,centerY=((b.y1+b.y2)/2)*scale+oy,rx=Math.max(1.5,b.w*scale/2),ry=Math.max(1.5,b.h*scale/2);ctx.beginPath();ctx.ellipse(cx,centerY,rx,ry,0,0,Math.PI*2);GraphAnchorBookLayers.paint(ctx,part,{x1:cx-rx,y1:centerY-ry,x2:cx+rx,y2:centerY+ry},.8);
    }
    const vx=Math.max(0,extent.x1*scale+ox),vy=Math.max(0,extent.y1*scale+oy),vr=Math.min(width,extent.x2*scale+ox),vb=Math.min(height,extent.y2*scale+oy);
    ctx.fillStyle='rgba(41,105,82,.08)';ctx.strokeStyle='#276950';ctx.lineWidth=1.8;ctx.fillRect(vx,vy,Math.max(0,vr-vx),Math.max(0,vb-vy));ctx.strokeRect(vx,vy,Math.max(0,vr-vx),Math.max(0,vb-vy));
    mini.dataset.viewport=JSON.stringify({x:extent.x1,y:extent.y1,width:extent.w,height:extent.h});
  }
  const schedule=()=>{cancelAnimationFrame(scheduled);scheduled=requestAnimationFrame(draw);};
  function move(event){if(!mapping)return;const rect=map.getBoundingClientRect(),px=(event.clientX-rect.left)*mapping.width/rect.width,py=(event.clientY-rect.top)*mapping.height/rect.height;
    const x=(px-mapping.ox)/mapping.scale,y=(py-mapping.oy)/mapping.scale;cy.pan({x:cy.width()/2-x*cy.zoom(),y:cy.height()/2-y*cy.zoom()});}
  let dragging=false;
  map.onpointerdown=event=>{event.preventDefault();event.stopPropagation();dragging=true;map.setPointerCapture(event.pointerId);move(event);};
  map.onpointermove=event=>{if(dragging)move(event);};map.onpointerup=()=>{dragging=false;};map.onpointercancel=()=>{dragging=false;};
  map.onkeydown=event=>{const directions={ArrowLeft:[36,0],ArrowRight:[-36,0],ArrowUp:[0,36],ArrowDown:[0,-36]};if(directions[event.key]){event.preventDefault();cy.panBy({x:directions[event.key][0],y:directions[event.key][1]});}else if(event.key==='Enter'){event.preventDefault();clearConceptFocus();fitConceptMap();}};
  cy.on('tap','node,edge',event=>{const point=event.renderedPosition;if(!point)return;const hit=(eventUI.supportAreaHits||[]).find(h=>point.x>=h.box.x1&&point.x<=h.box.x2&&point.y>=h.box.y1&&point.y<=h.box.y2);if(hit)openReadingSupportLocation(hit.part,hit.claim);});
  cy.on('pan zoom resize position add',schedule);cy.on('destroy',()=>{cancelAnimationFrame(scheduled);mini.remove();});
  cy.scratch('updateReadingNavigation',schedule);draw();
}
const drawBeforeReadingNavigation=drawConceptMap;
drawConceptMap=function(){drawBeforeReadingNavigation();if(eventUI.cy)installReadingNavigation(eventUI.cy);};

// The comparison pane mounts the very same Cytoscape surface, not a second paper projection.
const sharedReadingComparison={active:false,home:eventCanvas.parentNode,next:eventCanvas.nextSibling,run:null,timer:null};
function moveReadingCanvas(parent,before=null){
  const cy=eventUI.cy,decorations=[...eventCanvas.children].filter(child=>!child.querySelector('canvas[data-id]'));
  const style=cy?.style().json();for(const child of decorations)child.remove();
  cy?.unmount();parent.insertBefore(eventCanvas,before);cy?.mount(eventCanvas);
  if(style)cy.style(style);eventCanvas.append(...decorations);cy?.resize();
}
function restoreReadingCanvas(){
  if(!sharedReadingComparison.active)return;
  moveReadingCanvas(sharedReadingComparison.home,sharedReadingComparison.next?.parentNode===sharedReadingComparison.home?sharedReadingComparison.next:null);
  sharedReadingComparison.active=false;eventCanvas.dataset.context='reading';eventUI.cy?.resize();
}
const showBeforeSharedReading=showEvents;
showEvents=function(active){if(active)restoreReadingCanvas();showBeforeSharedReading(active);};
const drawBeforeSharedReading=drawSource;
drawSource=function(source,view){
  if(source==='paper'&&eventUI.run===state.run&&eventUI.cy&&!eventUI.cy.destroyed()){
    const old=sourceUI.graphs.get('paper');if(old&&old!==eventUI.cy)old.destroy();sourceUI.graphs.delete('paper');return;
  }
  return drawBeforeSharedReading(source,view);
};
const fitBeforeSharedReading=fitComparedSource;
fitComparedSource=function(source){if(source==='paper'&&sharedReadingComparison.active){eventUI.cy?.resize();return;}return fitBeforeSharedReading(source);};
function returnToSharedReading(){
  showEvents(true);if(eventUI.cy){eventUI.cy.resize();fitConceptMap();renderConceptInspector();}readingReturn.hidden=true;
}
const eventTabBeforeShared=eventTab.onclick;
eventTab.onclick=()=>{if(eventUI.run===state.run&&eventUI.result&&eventUI.cy&&!eventUI.cy.destroyed()&&!eventUI.pendingTarget&&!eventUI.pendingBackgroundConnection){returnToSharedReading();return;}restoreReadingCanvas();return eventTabBeforeShared();};
const returnBeforeShared=readingReturn.onclick;
readingReturn.onclick=()=>{if(eventUI.run===state.run&&eventUI.cy&&!eventUI.cy.destroyed()){returnToSharedReading();if(readingBookmark?.run===state.run&&eventUI.result.claims.some(c=>c.event_id===readingBookmark.claim))selectConceptClaim(readingBookmark.claim);return;}return returnBeforeShared();};
function sharedComparisonSources(){
  const selected=eventUI.result?.claims.find(c=>c.event_id===eventUI.focusClaim),ids=new Set(selected?[selected.proposition_id]:(eventUI.result?.claims||[]).map(c=>c.proposition_id)),out=new Map();
  for(const unit of readingSupport.value?.knowledge||[]){if(!ids.has(unit.id))continue;
    for(const r of unit.preparation||[]){if(!['confirmed','partial'].includes(r.status)||r.not_for_preparation)continue;
      for(const source of r.sources||[r.source]){if(!source?.quote)continue;const key=[source.textbook?.id||source.source,source.textbook?.page||source.pdf_page,source.quote.normalize('NFKC').replace(/\s+/g,' ').trim()].join('|');const old=out.get(key);if(old){old.questions.add(r.question);old.sourceIds.add(source.id);continue;}out.set(key,{...source,sourceIds:new Set([source.id]),questions:new Set([r.question])});}
    }
  }
  return [...out.values()];
}
function comparisonSourceLocation(source,map){
  const clean=s=>(s||'').replace(/\s+/g,' ').toLowerCase();
  const path=source.heading_path||[],chapter=map.chapters.find(c=>path.some(p=>clean(p)===clean(c.title)))||map.chapters.find(c=>source.pdf_page>=c.start_page&&source.pdf_page<=c.end_page);
  const sections=map.sections.filter(s=>s.chapter_id===chapter?.id);
  const section=[...sections].reverse().find(s=>path.some(p=>clean(p)===clean(s.title)))||sections.filter(s=>source.pdf_page>=s.start_page&&source.pdf_page<=s.end_page).sort((a,b)=>b.level-a.level)[0];
  return {chapter,section};
}
function renderComparisonReadingSources(){
  if(!sharedReadingComparison.active||!sourceUI.result?.textbook_map)return;
  document.getElementById('comparison-reading-sources')?.remove();
  const map=sourceUI.result.textbook_map,sources=sharedComparisonSources(),section=el('section',undefined,'comparison-reading-sources');section.id='comparison-reading-sources';
  section.append(el('h3','선택한 논문 내용의 교과서 배경'));
  const selected=eventUI.result?.claims.find(c=>c.event_id===eventUI.focusClaim);if(selected)section.append(el('p',selected.quote,'comparison-selected-sentence'));
  if(!sources.length)section.append(el('p','이 내용에서 설명이 확인된 교과서 근거가 없습니다. 교과서 전체에 없다는 뜻은 아닙니다.'));
  const groups=new Map();
  for(const source of sources){const location=comparisonSourceLocation(source,map),key=location.chapter?.id||'unlocated';if(!groups.has(key))groups.set(key,{location,sources:[]});groups.get(key).sources.push(source);}
  for(const [id,group] of groups){
    const entry=el('details');entry.dataset.chapterId=id;entry.open=groups.size===1;entry.append(el('summary',(group.location.chapter?.title||'목차 위치 미확인')+' · 근거 '+group.sources.length+'곳'));
    const locate=el('button','목차·지식 지도에서 보기','secondary');locate.onclick=()=>{
      if(!group.location.chapter)return;textbookMapUI.chapter=id;textbookMapUI.section=group.location.section?.id||null;redrawTextbookMap();renderComparisonReadingSources();
      document.querySelector(`[data-chapter-id="${id}"]`)?.scrollIntoView({block:'nearest'});
    };entry.append(locate);
    for(const source of group.sources){const card=el('article',undefined,'comparison-reading-source');card.dataset.sourceId=source.id;card.dataset.sourceIds=[...source.sourceIds].join('|');card.append(el('p',[...source.questions].map(q=>'Q. '+q).join('\n')));
      card.append(compactSourceEvidence(source,0,false));
      const location=comparisonSourceLocation(source,map);
      if(location.chapter){const locate=readingIcon('map-pin','이 근거의 목차·지식 지도에서 보기',()=>{textbookMapUI.chapter=location.chapter.id;textbookMapUI.section=location.section?.id||null;redrawTextbookMap();renderComparisonReadingSources();});locate.classList.add('comparison-source-location');card.append(locate);}
      entry.append(card);}
    section.append(entry);
    const chapterButton=document.querySelector(`#focus-base .textbook-chapter[data-chapter-id="${id}"],#focus-base button[data-chapter-id="${id}"]`);if(chapterButton){chapterButton.dataset.explained='true';chapterButton.dataset.contributes='true';const count=chapterButton.querySelector('small');if(count)count.textContent='지도 지식 '+(group.location.chapter?.analyzed_units||0)+' · 원문 근거 '+group.sources.length;}
  }
  const contexts=document.querySelectorAll('#focus-base .textbook-map-context'),current=map.chapters.find(c=>c.id===textbookMapUI.chapter),sectionId=textbookMapUI.section;
  const withinSection=id=>!sectionId||map.sections.find(s=>s.id===id)?.path.includes(sectionId);
  const local=sources.filter(s=>{const location=comparisonSourceLocation(s,map);return location.chapter?.id===current?.id&&withinSection(location.section?.id);});
  const mapped=map.units.filter(u=>u.chapter_id===current?.id&&withinSection(u.section_id));
  if(sources.length){
    if(contexts[0])contexts[0].textContent='선택한 내용의 원문 근거 '+local.length+'곳 · 현재 지도의 지식 '+mapped.length+'개';
    for(const context of [...contexts].slice(1))context.hidden=true;
  }
  $('focus-base').after(section);highlightReadingSupportLocation();
}
function mountSharedReadingComparison(){
  if(eventUI.active||propositionUI.active||eventUI.run!==state.run||!eventUI.cy||eventUI.cy.destroyed()||!sourceUI.result)return;
  sourceUI.showSets=false;compare.hidden=false;compare.classList.add('shared-reading-comparison');
  sourceSummary.querySelector('#knowledge-set-toggle')?.remove();sourceSummary.querySelector('#comparison-foundation-sources')?.remove();
  const heading=sourceSummary.querySelector('header h2');if(heading)heading.textContent='교과서 배경과 논문 읽기 지도';
  for(const p of sourceSummary.querySelectorAll(':scope > p'))p.hidden=true;
  for(const d of sourceSummary.querySelectorAll(':scope > details:not(#comparison-foundation-sources)'))d.hidden=true;
  scopeLabel.hidden=true;
  legend.querySelector('.legend-lines').replaceChildren(el('span','교재색 · 확인된 설명'),el('span','초록 화살표 · 논문 문장 사이 관계'));
  sourceNotice.textContent='오른쪽에서 논문 내용을 선택하면 왼쪽에서 교과서 근거와 목차 위치를 확인합니다.';
  const host=$('focus-paper'),pane=host.parentElement;pane.querySelector('h2').textContent='논문 읽기 지도';
  pane.querySelector('header button').onclick=()=>{clearConceptFocus();fitReadingRegions(eventUI.result.claims);eventUI.paintClaimAreas?.();renderComparisonReadingSources();};
  if(eventCanvas.parentNode!==host){host.replaceChildren();moveReadingCanvas(host);sharedReadingComparison.active=true;sharedReadingComparison.run=state.run;eventCanvas.dataset.context='comparison';}
  let tools=pane.querySelector('.comparison-reading-tools');
  if(!tools){tools=el('div',undefined,'comparison-reading-tools');const overlay=el('input');overlay.type='checkbox';overlay.id='comparison-paper-overlay';const option=el('label',undefined,'reading-display-option');option.append(overlay,el('span','교과서 설명 겹쳐 보기'));overlay.onchange=()=>{if(overlay.checked!==readingSupport.overlay)supportOverlay.click();eventUI.cy?.scratch('updateReadingNavigation')?.();};
    const back=el('button','읽기 지도로 돌아가기','secondary');back.onclick=returnToSharedReading;tools.append(option,back);host.before(tools);}
  tools.querySelector('#comparison-paper-overlay').checked=readingSupport.overlay;
  $('graph-counts').textContent='읽기 지도와 동일한 논문 그래프';$('view-status').textContent='교재별 색은 확인된 설명 범위를 나타냅니다.';document.querySelector('.focus-caution').textContent='문장 사이 관계는 검토된 설명·뒷받침 관계이며 학습 순서 판정은 아닙니다.';
  state.cy=eventUI.cy;eventUI.cy.resize();
  const location=sharedReadingComparison.sourceLocation;if(location?.run===state.run&&location.claim===eventUI.focusClaim){textbookMapUI.chapter=location.chapter;textbookMapUI.section=location.section;redrawTextbookMap();}
  const selected=eventUI.result.claims.find(c=>c.event_id===eventUI.focusClaim);fitReadingRegions(selected?[selected]:eventUI.result.claims);eventUI.paintClaimAreas?.();eventUI.cy.scratch('updateReadingNavigation')?.();
  renderComparisonReadingSources();applyReadingSupportLocation();
}
const sourceSummaryBeforeShared=renderSourceSummary;
renderSourceSummary=function(){sourceUI.showSets=false;sourceSummaryBeforeShared();mountSharedReadingComparison();};
const comparisonBeforeShared=loadSourceComparison;
loadSourceComparison=async function(){
  if(eventUI.run!==state.run||!eventUI.result||!eventUI.cy||eventUI.cy.destroyed()){
    showEvents(true);await loadEvents();showEvents(false);
  }
  const run=state.run;sourceUI.showSets=false;await comparisonBeforeShared();
  if(state.run===run&&!eventUI.active&&!propositionUI.active)mountSharedReadingComparison();
};
const inspectorBeforeShared=renderConceptInspector;
renderConceptInspector=function(){
  inspectorBeforeShared();if(!sharedReadingComparison.active)return;
  renderComparisonReadingSources();
  const target=eventUI.focusClaim||'';if(sourceUI.reading?.params.target===target)return;
  clearTimeout(sharedReadingComparison.timer);sharedReadingComparison.timer=setTimeout(()=>{
    if(!sharedReadingComparison.active)return;
    rememberReadingComparison();sourceUI.showSets=false;loadSourceComparison();
  },100);
};

const redrawBeforeSharedReading=redrawTextbookMap;
redrawTextbookMap=function(){if(sharedReadingComparison.sourceLocation&&(textbookMapUI.chapter!==sharedReadingComparison.sourceLocation.chapter||textbookMapUI.section!==sharedReadingComparison.sourceLocation.section))sharedReadingComparison.sourceLocation=null;redrawBeforeSharedReading();renderComparisonReadingSources();};

let pendingReadingSupportLocation=null;
function openReadingSupportLocation(part,claim){
  if(!part.source?.quote)return false;
  eventUI.selectedConcept=null;
  if(!sharedReadingComparison.active){
    pendingReadingSupportLocation=null;
    readingSupport.selected={run:state.run,claim,preparationId:part.preparationId,targetSpan:part.targetSpan,graphSpans:part.graphSpans,partialScope:part.partialScope};
    selectConceptClaim(claim);
    openReadingSupportInInspector(part);return true;
  }
  pendingReadingSupportLocation={run:state.run,claim,source:part.source,preparationId:part.preparationId};
  selectConceptClaim(claim);applyReadingSupportLocation();
  return true;
}
function applyReadingSupportLocation(){
  const pending=pendingReadingSupportLocation,map=sourceUI.result?.textbook_map;
  if(!pending||!sharedReadingComparison.active||!map)return;
  if(pending.run!==state.run||pending.claim!==eventUI.focusClaim){pendingReadingSupportLocation=null;return;}
  if(sourceUI.reading?.params.target!==pending.claim)return;
  const {chapter,section}=comparisonSourceLocation(pending.source,map);
  pendingReadingSupportLocation=null;if(!chapter)return;
  // Preserve this source location when the selected sentence's GET refresh finishes.
  const unit=map.units.find(u=>u.proposition_id===pending.source.id||(u.quote===pending.source.quote&&u.pdf_page===pending.source.pdf_page));
  sharedReadingComparison.sourceLocation={...pending,chapter:chapter.id,section:section?.id||null,unitId:unit?.proposition_id||null};
  textbookMapUI.chapter=chapter.id;textbookMapUI.section=section?.id||null;redrawTextbookMap();
  highlightReadingSupportLocation();
}
function highlightReadingSupportLocation(){
  const location=sharedReadingComparison.sourceLocation;
  if(!location||location.run!==state.run||location.claim!==eventUI.focusClaim)return;
  const card=[...document.querySelectorAll('.comparison-reading-source')].find(c=>c.dataset.sourceId===location.source.id||c.dataset.sourceIds?.split('|').includes(location.source.id));
  if(card){card.dataset.selected='true';card.closest('details').open=true;}
  const nav=document.querySelector('#focus-base .textbook-map-chapters'),selected=nav?.querySelector(`[data-section-id="${location.section}"]`)||nav?.querySelector(`[data-chapter-id="${location.chapter}"]`);
  if(selected)nav.scrollTop+=selected.getBoundingClientRect().top-nav.getBoundingClientRect().top-60;
}

function openReadingSupportInInspector(part){
  if(part.relatedPreparationIds?.length&&part.contributions?.length){
    const claim=eventUI.result?.claims.find(c=>c.event_id===part.claim);
    const unit=readingSupport.value?.knowledge.find(u=>u.id===claim?.proposition_id);
    let scoped=false;
    const passages=readingTextbookPassages((unit?.preparation||[]).flatMap(row=>{
      if(!part.relatedPreparationIds.includes(row.id))return [];
      const aspects=new Set(part.contributions.filter(c=>c.preparationId===row.id).flatMap(c=>c.aspectLabels||[]));
      if(!Array.isArray(row.graph_evidence)||!aspects.size)return [row];
      scoped=true;
      const sources=row.sources?.length?row.sources:[row.source];
      return row.graph_evidence.filter(link=>aspects.has(link.span)&&sources[link.source]).map(link=>
        ({...row,source:sources[link.source],sources:[sources[link.source]],graph_spans:[link.span]}));
    }));
    if(passages.length&&(scoped||part.relatedPreparationIds.length>1)){
      const selected=el('section',undefined,'reading-clicked-background');selected.id='reading-clicked-background';
      selected.append(el('h4','선택한 부분의 교과서 근거 · '+passages.length+'곳'));
      for(const [index,{source,rows}] of passages.entries()){
        const card=el('article',undefined,'readiness-preparation-item');
        const spans=[...new Set(rows.flatMap(row=>row.graph_spans?.length?row.graph_spans:[row.target_span]).filter(Boolean))];
        if(spans.length)card.append(el('small',spans.join(' · '),'readiness-scope-label'));
        card.append(compactSourceEvidence({...source,evidence_group:index+1},index,true));selected.append(card);
      }
      document.getElementById('concept-selected-sentence')?.after(selected);
      eventDetails.scrollTop=0;icons();return;
    }
  }
  const sources=[...eventDetails.querySelectorAll('#reading-support-evidence .readiness-source')];
  const matches=node=>node.querySelector('blockquote')?.textContent===part.source.quote;
  let source=sources.find(node=>matches(node)&&node.closest('[data-preparation-id]')?.dataset.preparationId===part.preparationId)||sources.find(matches);
  if(!source){
    const selected=el('section',undefined,'reading-clicked-background');selected.id='reading-clicked-background';
    selected.append(el('h4','선택한 교과서 배경'),compactSourceEvidence(part.source,0,false));
    document.getElementById('concept-selected-sentence')?.after(selected);source=selected.querySelector('.readiness-source');icons();
  }
  const item=source.closest('.readiness-preparation-item')||source;
  for(let ancestor=source.parentElement;ancestor&&ancestor!==eventDetails;ancestor=ancestor.parentElement)if(ancestor.tagName==='DETAILS')ancestor.open=true;
  eventDetails.querySelectorAll('[data-reading-source-selected]').forEach(node=>node.removeAttribute('data-reading-source-selected'));
  source.dataset.readingSourceSelected='true';source.tabIndex=-1;
  requestAnimationFrame(()=>{
    if(!source.isConnected||!eventUI.active)return;
    source.focus({preventScroll:true});
    if(innerWidth<=650)item.scrollIntoView({block:'start'});
    else {
      const quoteHeight=document.getElementById('concept-selected-sentence')?.offsetHeight||0;
      eventDetails.scrollTop+=item.getBoundingClientRect().top-eventDetails.getBoundingClientRect().top-quoteHeight-16;
    }
  });
}
