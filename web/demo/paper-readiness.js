"use strict";

// Reviewed textbook support lives in the existing proposition map and inspector.
const readingSupport={run:null,value:null,request:0,overlay:true,projection:null,error:null,selected:null};
const readinessLabels={covered:'설명 확인',partial:'일부 설명',unconfirmed:'검토 후보로 설명 미확인',pending:'미검토',failed:'분석 실패·보류'};
const supportOverlay=el('input');supportOverlay.id='reading-support-overlay';supportOverlay.type='checkbox';supportOverlay.checked=true;
const supportToggle=el('label',undefined,'reading-display-option');supportToggle.append(supportOverlay,el('span','교과서 설명 겹쳐 보기'));
const supportBack=el('button',undefined,'icon-button');supportBack.type='button';supportBack.id='reading-support-overview';supportBack.title='전체 지도에 맞추기';supportBack.setAttribute('aria-label','전체 지도에 맞추기');
const supportFitIcon=el('i');supportFitIcon.dataset.lucide='scan';supportBack.append(supportFitIcon);
supportBack.onclick=async()=>{if(eventUI.target){eventUI.target='';eventUI.pendingTarget=null;await loadEvents();}clearConceptFocus();fitConceptMap();};
supportOverlay.onchange=()=>{readingSupport.overlay=supportOverlay.checked;const comparison=document.getElementById('comparison-paper-overlay');if(comparison)comparison.checked=readingSupport.overlay;renderConceptInspector();eventUI.paintClaimAreas?.();};
claimAreaToggle.lastChild.textContent='핵심 문장 영역';
eventControls.prepend(supportToggle,supportBack);
const supportHint=el('p','문장에 마우스를 올려 지도에서 위치를 찾고, 클릭해 교과서가 설명하는 구절과 남은 부분을 살펴보세요.','reading-support-hint');eventControls.after(supportHint);
function readingFigureButton(figure){
  const button=readingPdfButton(figure.source);
  const picture=button.querySelector('[data-lucide]');if(picture)picture.dataset.lucide='image';
  button.classList.remove('icon-button');button.classList.add('secondary','reading-figure-button');button.dataset.figureId=figure.id;
  button.title=figure.label+' · PDF '+figure.source.pdf_page+'쪽 · 그림과 캡션 보기';button.setAttribute('aria-label',button.title);
  button.append(document.createTextNode(figure.label+' · '+figure.source.pdf_page+'쪽'));
  return button;
}
const supportScope=el('details',undefined,'reading-support-scope');supportScope.append(el('summary','지도 표시 설정·분석 범위'));
const supportScopeText=el('p');supportScope.append(supportScopeText);eventScreen.append(supportScope);
supportScope.append(eventLimitLabel,claimAreaToggle);

function applyReadingSupport(){
  const cy=eventUI.cy,value=eventUI.result;if(!cy||!value)return;
  const saved=readingSupport.run===state.run?readingSupport.value:null;
  const projection=GraphAnchorReadingOverlay.project(value,saved);readingSupport.projection=projection;projection.allParts=projection.parts;
  const slots=projection.parts.filter(p=>!p.whole&&!p.conceptIds.length);
  slots.forEach((p,i)=>p.slotId='support-space:'+p.claim+':'+i);
  projection.parts=projection.allParts.map(p=>GraphAnchorBookLayers.visible(p)).filter(Boolean);
  const wanted=new Set(slots.map(p=>p.slotId)),existing=cy.nodes().filter(n=>n.data('kind')==='support-space');
  const changed=existing.length!==slots.length||existing.some(n=>!wanted.has(n.id()));
  if(changed){
    existing.remove();
    cy.add(slots.map(p=>({data:{id:p.slotId,kind:'support-space',support_claim:p.claim},position:{...cy.getElementById(p.event).position()}})));
    cy.style().selector('node[kind="support-space"]').style({width:190,height:76,label:'',opacity:0,events:'no','overlay-opacity':0}).update();
    arrangeReadingSources(cy,value);fitConceptMap();
  }

  cy.nodes().removeStyle('background-color border-color pie-size pie-1-background-color pie-1-background-size pie-2-background-color pie-2-background-size pie-3-background-color pie-3-background-size pie-4-background-color pie-4-background-size');
  cy.edges('.textbook-relation-facet').removeStyle('line-color target-arrow-color');
  cy.elements().removeClass('textbook-explained textbook-relation-facet textbook-explained-node textbook-supported-facet paper-content-node');
  const paperIds=new Set(value.claims.flatMap(c=>c.focus_node_ids));
  cy.nodes().filter(n=>n.data('kind')==='concept'&&paperIds.has(n.id())).addClass('paper-content-node');
  const visibleConcepts=new Set(projection.parts.flatMap(p=>p.conceptIds||[])),visibleEdges=new Set(projection.parts.flatMap(p=>p.edgeIds||[]));
  if(readingSupport.overlay&&projection.parts.length){
    cy.edges().filter(e=>projection.edgeIds.has(e.id())&&visibleEdges.has(e.id())).addClass('textbook-explained');
    for(const part of projection.parts.filter(p=>p.scopeKind==='relation-facet')){
      const color=GraphAnchorBookLayers.colors(part)[0];
      cy.edges().filter(e=>part.edgeIds.includes(e.id())&&!projection.edgeIds.has(e.id())).addClass('textbook-relation-facet').style({'line-color':color,'target-arrow-color':color});
    }
    cy.nodes().filter(n=>projection.nodeIds.has(n.id())&&visibleConcepts.has(n.id())).addClass('textbook-explained-node');
    cy.nodes().filter(n=>projection.facetNodeIds.has(n.id())&&visibleConcepts.has(n.id())&&!projection.nodeIds.has(n.id())).addClass('textbook-supported-facet');
  }
  if(!cy.scratch('textbookSupportStyles')){
    cy.scratch('textbookSupportStyles',true);
    cy.style().selector('node.paper-content-node').style({'background-color':'#939b98'})
      .selector('edge.textbook-explained').style({'line-color':'#2f80bd','target-arrow-color':'#2f80bd',width:3.1})
      .selector('edge.textbook-relation-facet').style({'line-style':'dashed',width:2.4})
      .selector('node.textbook-supported-facet').style({'background-color':'#b0d3ee','border-color':'#4287b9','border-width':2,'border-style':'dashed'})
      .selector('node.textbook-explained-node').style({'background-color':'#5d9fcd','border-color':'#2f80bd','border-width':2}).update();
  }
  if(readingSupport.overlay){
    const colorsByNode=new Map();for(const part of projection.parts)for(const id of part.conceptIds||[]){const colors=colorsByNode.get(id)||new Set();GraphAnchorBookLayers.colors(part).forEach(c=>colors.add(c));colorsByNode.set(id,colors);}
    colorsByNode.forEach((values,id)=>{const n=cy.getElementById(id);if(!n.hasClass('textbook-explained-node')&&!n.hasClass('textbook-supported-facet'))return;const colors=[...values].slice(0,4);n.style({'background-color':colors[0],'border-color':colors[0]});if(colors.length>1){n.style('pie-size','100%');colors.forEach((c,i)=>{n.style('pie-'+(i+1)+'-background-color',c);n.style('pie-'+(i+1)+'-background-size',100/colors.length);});}});
  }
  eventLegend.replaceChildren();
  for(const [color,label] of [['#939b98','논문의 개념 · 붉은 영역은 핵심 문장'],['#3578ad','문장 번호 옆 점 = 교재 근거 있음 · 확대하면 설명 범위 표시']]){
    const span=el('span'),mark=el('b');mark.style.backgroundColor=color;span.append(mark,document.createTextNode(label));eventLegend.append(span);
  }
  if(projection.parts.some(p=>p.scopeKind==='relation-facet')){
    const span=el('span', '교재색 점선 = 관계 일부의 교재 근거');eventLegend.append(span);
  }
  let supportMessage;
  if(!readingSupport.overlay) supportMessage='교재 설명 표시가 꺼져 있습니다.';
  else if(projection.parts.length) supportMessage='교재 근거가 있는 핵심 문장 '+new Set(projection.parts.map(p=>p.claim)).size+'개. 문장을 선택하면 설명 범위를 볼 수 있습니다.';
  else if(projection.allParts.length) supportMessage='선택한 교재의 설명 표시가 꺼져 있습니다.';
  else if(readingSupport.error) supportMessage='교재 설명을 불러오지 못했습니다.';
  else if(saved&&projection.pending) supportMessage='일부 문장의 교재 설명 검토가 완료되지 않았습니다.';
  else if(saved) supportMessage='검토한 후보에서 교재 설명을 확인하지 못했습니다.';
  else supportMessage='교재 설명을 확인하는 중입니다.';
  const incompletePaper=saved?.analysis?.extraction?.failed||0;
  eventStatus.textContent='핵심 문장 '+value.claims.length+'개 · '+supportMessage+(projection.pending?' 아직 배경 검토가 끝나지 않은 문장 '+projection.pending+'개가 있습니다.':'')+(incompletePaper?' 논문 분석 미완료 '+incompletePaper+'문단.':'');
  const a=saved?.analysis;
  supportScopeText.textContent='영역은 현재 선정된 핵심 문장들의 문장 묶음입니다. 논문 전체 문장·그림·표를 빠짐없이 표시한 것은 아닙니다. 교재별 색은 확인된 설명이며 개인의 이해도를 측정하지 않습니다. 같은 개념을 공유해도 다른 문장의 설명으로 확대하지 않습니다. 면적·거리·색의 비율은 준비도 점수가 아닙니다. 여러 교재의 동일한 설명은 같은 크기의 색띠로 표시하며 기여량의 비율을 뜻하지 않습니다.'+
    (a?` 전체 인식 범위: ${a.paragraphs}문단, 지식 조각 ${a.knowledge_units}개. 추출 실패 ${a.extraction.failed||0}문단, 추출 미완료 ${a.extraction.pending||0}문단.`:' 교과서 검토 결과를 아직 불러오지 못해 설명 범위 판단을 보류합니다.')+(saved?.retrieval_review?.status==='partial'?' 기존 추가 검색 근거 일부는 검토가 완료되지 않았습니다.':'');
}
function renderReadingSupport(){
  const claim=eventUI.result?.claims.find(c=>c.event_id===eventUI.focusClaim);
  if(!claim||readingSupport.run!==state.run)return;
  const core=document.getElementById('concept-selected-sentence');if(!core)return;
  const unit=readingSupport.value?.knowledge.find(u=>u.id===claim.proposition_id&&u.quote===claim.quote);
  if(!unit){core.append(el('small','이 문장의 교과서 설명 범위는 아직 확인하지 못했습니다.'));return;}
  // Preserve linked source text and its existing concept-hover handlers.
  const quote=core.querySelector('.workspace-quote');
  const selection=readingSupport.selected;
  const visibleSelection=readingSupport.overlay&&selection?.run===state.run&&selection.claim===claim.event_id&&
    readingSupport.projection?.parts.some(part=>part.preparationId===selection.preparationId||part.relatedPreparationIds?.includes(selection.preparationId));
  if(quote){markReadingSupportText(quote,unit,visibleSelection?selection:null);if(unit.coverage.covered.length&&!quote.querySelector('[data-support]'))core.append(el('small','관련 배경 설명은 있지만 정확히 설명되는 구절 범위를 확정하지 못해 지도와 문장 전체를 파랗게 칠하지 않았습니다.'));}
  core.querySelector('.reading-next-question')?.remove();
  const pending=(unit.preparation||[]).filter(r=>r.status==='needs_review'&&r.question&&!r.not_for_preparation);
  const role=claim.selection_basis?.content_role?.primary;
  const order=['result','contribution','conclusion'].includes(role)
    ?{compare:0,why:1,how:2,when:3,what:4}
    :{how:0,compare:1,why:2,when:3,what:4};
  pending.sort((a,b)=>(order[a.intent]??5)-(order[b.intent]??5));
  if(pending.length){
    const next=el('aside',undefined,'reading-next-question');
    next.append(el('small','교재에서 아직 확인하지 못한 내용'),el('p',pending[0].question));
    core.append(next);
  }
  eventDetails.querySelector('.workspace-coverage')?.remove();
  const evidence=renderReadinessUnit(unit);evidence.id='reading-support-evidence';
  const duplicate=evidence.querySelector('.readiness-quote');duplicate?.remove();core.after(evidence);icons();
}
function markReadingSupportText(root,unit,selection=null){
  const text=root.textContent;if(text!==unit.quote)return;
  const ranges=[];
  for(const row of unit.coverage.covered||[])for(const part of row.target_parts||[]){
    if(part.role==='assertion_relation'&&unit.coverage.status!=='covered')continue;
    const start=text.indexOf(part.text);if(start<0||text.lastIndexOf(part.text)!==start)continue;ranges.push([start,start+part.text.length]);
  }
  for(const r of unit.preparation||[]){
    if(r.status!=='confirmed'||r.intent!=='what'||r.relation!=='defines'||!r.source?.quote||!r.target_span||r.target!==unit.id)continue;
    const locations=Array.isArray(r.graph_spans)?r.graph_spans:[r.target_span];
    for(const location of locations){
      if(!eventUI.result?.nodes.some(n=>n.kind==='concept'&&n.label.normalize('NFKC').toLowerCase()===location.normalize('NFKC').toLowerCase()))continue;
      const start=text.indexOf(location);if(start>=0&&text.lastIndexOf(location)===start)ranges.push([start,start+location.length]);
    }
  }
  const selectedSpans=selection?.graphSpans??[selection?.targetSpan];
  for(const selected of selectedSpans){
    const start=selected?text.indexOf(selected):-1;
    if(start>=0&&text.lastIndexOf(selected)===start)ranges.push([start,start+selected.length,selection.partialScope?'partial':'covered',true]);
  }
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),nodes=[];let node,offset=0;
  while((node=walker.nextNode())){nodes.push({node,start:offset,end:offset+node.textContent.length});offset+=node.textContent.length;}
  for(const item of nodes){
    const cuts=[...new Set([item.start,item.end,...ranges.flatMap(r=>r).filter(x=>x>item.start&&x<item.end)])].sort((a,b)=>a-b),fragment=document.createDocumentFragment();
    for(let i=1;i<cuts.length;i++){const a=cuts[i-1],b=cuts[i],covered=ranges.some(r=>r[0]<=a&&r[1]>=b);
      const span=el('span',text.slice(a,b));
      const focus=ranges.find(r=>r[3]&&r[0]<=a&&r[1]>=b);
      if(covered)span.dataset.support=focus?.[2]||'covered';
      if(focus)span.dataset.selectedEvidence='true';
      fragment.append(span);}
    item.node.replaceWith(fragment);
  }
}
const supportBeforeFit=fitConceptMap;
function fitReadingRegions(claims,extraIds=[]){
  const cy=eventUI.cy;if(!cy||!claims?.length)return;
  const graphValue=eventUI.result;
  cy.scratch('readingEnclosureBounds',()=>{
    const all=graphValue.claims.flatMap(c=>GraphAnchorReadingOverlay.region(readingEventGroup(cy,c.member_event_ids).nodes().map(n=>{const b=n.boundingBox({includeLabels:true});return [{x:b.x1,y:b.y1},{x:b.x2,y:b.y1},{x:b.x2,y:b.y2},{x:b.x1,y:b.y2}];}).flat(),28));
    return all.length?{x1:Math.min(...all.map(p=>p.x)),x2:Math.max(...all.map(p=>p.x)),y1:Math.min(...all.map(p=>p.y)),y2:Math.max(...all.map(p=>p.y))}:null;
  });
  // A selected sentence fits its actual contents, not the ellipse's decorative margin.
  // This keeps keywords legible while the minimap retains the surrounding paper.
  const points=claims.flatMap(c=>{const nodes=readingEventGroup(cy,c.member_event_ids).nodes();if(claims.length===1&&eventUI.focusClaim){const b=nodes.boundingBox({includeLabels:true});return [{x:b.x1,y:b.y1},{x:b.x2,y:b.y2}];}return GraphAnchorReadingOverlay.region(nodes.map(n=>{const b=n.boundingBox({includeLabels:true});return [{x:b.x1,y:b.y1},{x:b.x2,y:b.y1},{x:b.x2,y:b.y2},{x:b.x1,y:b.y2}];}).flat(),28);});
  if(extraIds.length){const b=readingEventGroup(cy,extraIds).nodes().boundingBox({includeLabels:true});points.push({x:b.x1-28,y:b.y1-28},{x:b.x2+28,y:b.y2+28});}
  if(!points.length)return;
  const x1=Math.min(...points.map(p=>p.x)),x2=Math.max(...points.map(p=>p.x)),y1=Math.min(...points.map(p=>p.y)),y2=Math.max(...points.map(p=>p.y));
  const overview=!eventUI.focusClaim&&claims.length===graphValue.claims.length;
  const inset=overview&&readingSupport.run===state.run&&readingSupport.value&&readingSupport.projection?.parts?.length&&
    readingOverviewPair(graphValue,readingSupport.projection,readingSupport.value).length?66:0;
  const padding=innerWidth<=650?24:48,zoom=Math.min(1.4,(cy.width()-padding*2)/Math.max(1,x2-x1),Math.max(1,cy.height()-padding*2-inset)/Math.max(1,y2-y1));
  // A tall reading map can need a smaller overview than the generic graph limit.
  // Set the bound before computing pan so Cytoscape does not clamp only the zoom.
  cy.minZoom(Math.min(cy.minZoom(),zoom));
  cy.viewport({zoom,pan:{x:cy.width()/2-(x1+x2)*zoom/2,y:(cy.height()+inset)/2-(y1+y2)*zoom/2}});
  if(!eventUI.focusClaim&&claims.length===graphValue.claims.length)cy.scratch('readingOverviewZoom',cy.zoom());
}
fitConceptMap=function(){
  supportBeforeFit();
  if(eventUI.cy&&!eventUI.focusClaim&&!eventUI.selectedConcept){fitReadingRegions(eventUI.result?.claims);eventUI.paintClaimAreas?.();}
};
const supportBeforeSelect=selectConceptClaim;
selectConceptClaim=function(id,...args){
  supportBeforeSelect(id,...args);
  const claim=eventUI.result?.claims.find(c=>c.event_id===id),cy=eventUI.cy;if(!claim||!cy)return;
  const ids=[...claim.member_event_ids,...(eventUI.activeBackgroundUnit?eventUI.result.events.filter(e=>e.proposition_id===eventUI.activeBackgroundUnit).map(e=>e.event_id):[])];
  const group=readingEventGroup(cy,ids);if(!group.length)return;
  fitReadingRegions([claim],eventUI.activeBackgroundUnit?eventUI.result.events.filter(e=>e.proposition_id===eventUI.activeBackgroundUnit).map(e=>e.event_id):[]);eventUI.paintClaimAreas?.();
};
const supportBeforeClear=clearConceptFocus;
clearConceptFocus=function(){supportBeforeClear();fitConceptMap();};
const supportBeforeInspector=renderConceptInspector;
renderConceptInspector=function(){supportBeforeInspector();applyReadingSupport();renderReadingSupport();eventUI.paintClaimAreas?.();};
const supportBeforeLoad=loadEvents;
loadEvents=async function(){
  if(readingBookmark&&readingBookmark.run!==state.run){readingBookmark=null;readingReturn.hidden=true;}
  const run=state.run,request=++readingSupport.request;
  if(readingSupport.run!==run){readingSupport.run=run;readingSupport.value=null;readingSupport.error=null;}
  const snapshot=api(`/api/runs/${run}/paper-readiness`).then(value=>({value}),error=>({error}));
  await supportBeforeLoad();
  if(run!==state.run||request!==readingSupport.request)return;
  try{
    const result=await snapshot;if(result.error)throw result.error;const value=result.value;
    if(run!==state.run||request!==readingSupport.request)return;
    readingSupport.value=value;readingSupport.error=null;
  }catch(error){if(run!==state.run||request!==readingSupport.request)return;readingSupport.value=null;readingSupport.error=error.message;}
  applyReadingSupport();renderConceptInspector();
};
// Old readiness links open the same proposition map, never a parallel workspace.
const supportBeforeRefresh=refreshView;
refreshView=async function(){
  const requested=new URL(location.href).searchParams.get('view');
  if(state.run&&(eventUI.active||(readingSupport.initialRun!==state.run&&(!requested||['events','readiness'].includes(requested))))){readingSupport.initialRun=state.run;showEvents(true);await loadEvents();return;}
  await supportBeforeRefresh();
};

function readinessSourceLink(source,page,label){
  const link=el('a',label||'원문 PDF 열기','readiness-source-link');
  const p=Number.isInteger(Number(page))&&Number(page)>0?Number(page):1;
  link.href=`/api/runs/${state.run}/source-pdf?source=${source}#page=${p}`;link.target='_blank';link.rel='noopener';return link;
}
function readinessQuotedParts(unit){
  const quote=el('p',undefined,'readiness-quote'),text=unit.quote,ranges=[];
  for(const key of ['covered','uncovered'])for(const row of unit.coverage[key]||[]){
    const status=key==='covered'?'covered':['not_assessed','insufficient_context'].includes(row.reason)?'pending':'unconfirmed';
    for(const part of row.target_parts||[]){
      const start=text.indexOf(part.text);if(start<0||text.lastIndexOf(part.text)!==start)continue;
      ranges.push({start,end:start+part.text.length,status});
    }
  }
  const boundaries=[...new Set([0,text.length,...ranges.flatMap(r=>[r.start,r.end])])].sort((a,b)=>a-b);
  for(let i=1;i<boundaries.length;i++){
    const a=boundaries[i-1],b=boundaries[i],states=new Set(ranges.filter(r=>r.start<=a&&r.end>=b).map(r=>r.status));
    const span=el('span',text.slice(a,b));if(states.size)span.dataset.support=states.size>1?(states.has('pending')?'partial-pending':'partial'):[...states][0];quote.append(span);
  }
  return quote;
}
function renderLegacyReadinessUnit(unit){
  const card=el('article',undefined,'readiness-knowledge');card.dataset.status=unit.coverage.status;card.dataset.knowledgeId=unit.id;
  card.append(el('h4',unit.coverage.status==='pending'&&unit.background_review_completed?'검토 후 판단 보류':readinessLabels[unit.coverage.status]),readinessQuotedParts(unit));
  const novelty=unit.types.some(t=>['observation','comparison','recommendation'].includes(t));
  if(novelty)card.append(el('small','논문의 새 결과·비교·제안은 읽으며 배울 내용입니다. 설명 미확인이 곧 준비 부족을 뜻하지 않습니다.'));
  for(const row of unit.coverage.covered){
    card.append(el('p','교과서가 설명하는 부분: '+row.explanation));
    if(row.limitation)card.append(el('p','남는 부분: '+row.limitation,'readiness-limitation'));
    const answer=unit.coverage.answers.find(a=>a.unit.id===row.unit_id);
    if(answer){
      const evidence=el('details');evidence.append(el('summary','교과서 근거와 위치'),el('blockquote',answer.unit.quote),
        el('small',(answer.unit.heading_path||[]).join(' → ')||'목차 위치 미확인'),
        readingPdfButton(answer.unit));
      if(unit.explorer_event_id){
        const mapButton=el('button','교과서 목차 지도','secondary');mapButton.type='button';
        mapButton.onclick=async()=>{
          const run=state.run;mapButton.disabled=true;
          try{
            showEvents(true);if(!eventUI.result?.claims.some(c=>c.event_id===unit.explorer_event_id)){eventUI.pendingTarget=unit.explorer_event_id;await loadEvents();}
            if(run!==state.run)return;
            if(!eventUI.result?.claims.some(c=>c.event_id===unit.explorer_event_id))throw new Error('선택한 내용의 탐색 지도를 확인하지 못했습니다.');
            selectConceptClaim(unit.explorer_event_id);
            openTextbookKnowledgeUnit(answer.unit,{event_id:unit.explorer_event_id});
          }catch(error){if(run===state.run){showEvents(true);eventStatus.textContent=error.message;}}
          finally{mapButton.disabled=false;}
        };
        evidence.append(mapButton);
      }
      card.append(evidence);
    }
  }
  for(const row of unit.coverage.uncovered)card.append(el('p','추가 확인: '+row.explanation,'readiness-limitation'));
  if(unit.coverage.status==='pending')card.append(el('p',unit.background_review_completed?'검토했지만 설명 범위를 확정하지 못했습니다. 교과서에 없다는 뜻은 아닙니다.':'아직 충분히 검토되지 않았습니다. 교과서에 없다는 뜻은 아닙니다.'));
  const tools=el('div',undefined,'readiness-detail-actions');
  tools.append(readingPdfButton({...unit,event_ids:[]}));
  if(unit.explorer_event_id){
    const detail=el('button','배경 질문 펼치기','secondary');detail.type='button';
    detail.onclick=()=>{selectConceptClaim(unit.explorer_event_id);document.getElementById("claim-background-explorer")?.scrollIntoView({block:"nearest"});};tools.append(detail);
  }
  card.append(tools);
  return card;
}

const readingReturn=el('button','선택한 핵심 문장으로 돌아가기','secondary');readingReturn.id='reading-return-context';readingReturn.type='button';readingReturn.hidden=true;modes.after(readingReturn);
let readingBookmark=null;
function rememberReadingPlace(unit){readingBookmark={run:state.run,claim:unit.explorer_event_id||eventUI.focusClaim};readingReturn.hidden=false;}
const beforeCompactComparison=readingCompare.onclick;
readingCompare.onclick=event=>{if(eventUI.focusClaim)rememberReadingPlace({explorer_event_id:eventUI.focusClaim});return beforeCompactComparison(event);};
readingReturn.onclick=async()=>{
  if(!readingBookmark||readingBookmark.run!==state.run){readingReturn.hidden=true;return;}
  showEvents(true);await loadEvents();
  if(eventUI.result?.claims.some(c=>c.event_id===readingBookmark.claim))selectConceptClaim(readingBookmark.claim);
  readingReturn.hidden=true;
};
async function openReadingOriginal(unit){
  const run=state.run;rememberReadingPlace(unit);showEvents(false);showPropositionScreen(true);await loadPropositions();
  if(run!==state.run)return;
  const norm=s=>(s||'').normalize('NFKC').replace(/\s+/g,' ').trim();
  const selected=propositionUI.result?.propositions.find(p=>p.source==='paper'&&(p.proposition_id===unit.parent_id||norm(p.quote).includes(norm(unit.quote))));
  if(selected){propSearch.value=selected.statement;propositionUI.page=0;propositionUI.paper=selected.proposition_id;propositionUI.base=null;renderPropositions();}
  else{propSearch.value=unit.quote;renderPropositions();propStatus.textContent='선택한 구절과 일치하는 원문 문장을 확인하지 못했습니다. 검색 범위를 바꾸거나 원문 하이라이트로 확인하세요.';}
}
function compactSourceEvidence(source,index,multiple){
  const block=el('section',undefined,'readiness-source');
  const location=el('div',undefined,'readiness-source-location');
  const headings=(source.heading_path||[]).filter(Boolean),path=headings.join(' → ')||'목차 위치 미확인';
  const leaf=headings.at(-1),shortPath=leaf&&/^\d+\.\d+/.test(leaf)?leaf:headings.slice(-2).join(' → ')||path;
  const reference=el('small',(multiple?'근거 '+(source.evidence_group||index+1)+' · ':'')+shortPath+' · PDF '+(source.pdf_page||'?')+'쪽');reference.title=path;location.append(reference);
  const button=readingPdfButton({...source,event_ids:[]});button.title=(source.source==='paper'?'논문':'교과서')+' 원문 하이라이트 보기';button.setAttribute('aria-label',button.title);button.classList.add('readiness-highlight');location.append(button);
  if(source.textbook){block.style.setProperty('--book-color',GraphAnchorBookLayers.color(source.textbook.id));const book=el('button',source.textbook.title+' · 다시 펼치기','library-evidence-link');book.type='button';book.dataset.bookId=source.textbook.id;book.onclick=()=>button.click();block.append(book);reference.textContent=(multiple?'근거 '+(source.evidence_group||index+1)+' · ':'')+shortPath+' · PDF '+source.textbook.page+'쪽';}
  block.append(el('blockquote',source.quote),location);return block;
}
function readingTextbookPassages(requirements){
  const passages=new Map();
  for(const row of requirements){
    if(!['confirmed','partial'].includes(row.status)||!row.source?.quote||row.not_for_preparation)continue;
    const book=row.book_id||row.source.textbook?.id||'legacy';
    if(GraphAnchorBookLayers.hidden.has(book))continue;
    for(const source of row.sources?.length?row.sources:[row.source]){
      const key=JSON.stringify([source.textbook?.id||book,source.textbook?.page||source.pdf_page,source.quote.normalize('NFKC').replace(/\s+/g,' ').trim()]);
      if(!passages.has(key))passages.set(key,{source,rows:[]});
      passages.get(key).rows.push(row);
    }
  }
  return [...passages.values()];
}
function renderReadinessUnit(unit){
  const card=el('article',undefined,'readiness-knowledge');card.dataset.status=unit.coverage.status;card.dataset.knowledgeId=unit.id;
  const nav=el('div',undefined,'readiness-detail-actions');
  const compareButton=el('button','교재와 비교','secondary');compareButton.type='button';compareButton.id='reading-evidence-compare';compareButton.title='선택한 논문 핵심 문장의 기존 분석 범위로 비교';
  compareButton.onclick=()=>{rememberReadingPlace(unit);readingCompare.click();};
  const original=el('button','원문 문장에서 보기','secondary');original.type='button';original.id='reading-evidence-propositions';original.onclick=()=>openReadingOriginal(unit);
  nav.append(compareButton,original);card.append(nav);
  const linkedFigures=unit.figures||[];
  if(linkedFigures.length){const figures=el('div',undefined,'reading-linked-figures');figures.append(el('small','함께 볼 그림·표'));
    for(const figure of linkedFigures)figures.append(readingFigureButton(figure));card.append(figures);}
  for(const [button,name] of [[compareButton,'columns-2'],[original,'file-text']]){const icon=el('i');icon.dataset.lucide=name;button.prepend(icon);}
  const support=el('details',undefined,'readiness-paper-support');support.id='reading-paper-support';
  const supportTitle=el('summary'),supportIcon=el('i');supportIcon.dataset.lucide='flask-conical';
  const paperRoleOrder=['experimental_setup','measurement','observation','reasoning','definition'];
  const supporting=[...(unit.supporting_sentences||[])].sort((a,b)=>paperRoleOrder.indexOf(a.role)-paperRoleOrder.indexOf(b.role));
  supportTitle.append(supportIcon,document.createTextNode('논문 속 뒷받침 문장'+(supporting.length?' · '+supporting.length+'개':'')));support.append(supportTitle);
  const roles={experimental_setup:'실험 설계·조건',measurement:'측정 방법',observation:'관찰·결과',reasoning:'해석의 근거',definition:'용어 설명'};
  for(const row of supporting){
    const item=el('article',undefined,'readiness-paper-support-item');item.dataset.role=row.role;
    item.append(el('small',roles[row.role]||'뒷받침 문장','readiness-paper-role'),el('h5','Q. '+row.question),compactSourceEvidence(row.source,0,false));
    const more=el('details',undefined,'readiness-additional');more.append(el('summary','추가 정보'),el('p',row.explanation),el('p',row.limitation,'readiness-limitation'));item.append(more);support.append(item);
  }
  if(!supporting.length)support.append(el('p','아직 연결이 확인된 뒷받침 문장이 없습니다. 논문에 근거가 없다는 뜻은 아닙니다.'));
  support.append(el('small','논문 저자가 제시한 설명·근거입니다. 교과서의 설명 범위에는 포함하지 않습니다.'));
  const citations=readingTextbookPassages(unit.preparation||[]);
  const count=citations.length?' · 근거 '+citations.length+'곳':'';
  card.append(support,el('h4','교과서 배경 지식'+count,'readiness-background-heading'));
  const requirements=(unit.preparation||[]).filter(r=>!r.not_for_preparation);
  if(!requirements.length){
    for(const [index,row] of unit.coverage.covered.entries()){
      const answer=unit.coverage.answers.find(a=>a.unit.id===row.unit_id);if(!answer)continue;
      const scope=(row.target_parts||[]).map(p=>p.text).join(' · ');
      requirements.push({id:'legacy-'+index,status:unit.coverage.status==='covered'?'confirmed':'partial',question:scope?'교과서는 “'+(scope.length>90?scope.slice(0,89)+'…':scope)+'”를 어떻게 설명하나요?':'교과서는 이 핵심 문장의 어떤 부분을 설명하나요?',source:answer.unit,explanation:row.explanation,limitation:row.limitation});
    }
  }
  requirements.sort((a,b)=>(['confirmed','partial'].includes(b.status)-['confirmed','partial'].includes(a.status))||((b.priority==='gap_repair')-(a.priority==='gap_repair'))||((b.priority==='foundation')-(a.priority==='foundation'))||((a.intent==='what')-(b.intent==='what')));
  const groups=new Map();for(const row of requirements){const key=row.question_id||row.id;const group=groups.get(key)||[];group.push(row);groups.set(key,group);}
  const extraQuestions=el('details',undefined,'readiness-more-questions');extraQuestions.append(el('summary','배경 질문 '+Math.max(0,groups.size-3)+'개 더 보기'));
  let questionIndex=0;
  for(const rows of groups.values()){
    const group=el('section',undefined,'readiness-question-group');group.append(el('h5','Q. '+rows[0].question));
    for(const r of rows){
      const item=el('article',undefined,'readiness-preparation-item');item.dataset.preparationId=r.id;
      const supported=['confirmed','partial'].includes(r.status)&&r.source;
      const book=GraphAnchorBookLayers.books.get(r.book_id||r.source?.textbook?.id);
      if(book){item.style.setProperty('--book-color',book.color);const label=el('small',book.title,'evidence-book-name');item.append(label);}
      if(supported){
        item.dataset.confirmed='true';item.dataset.explanationScope=r.status;
        if(r.status==='partial')item.append(el('small','일부 설명','readiness-scope-label'));
        const geometry=readingSupport.projection?.parts.find(part=>part.claim===eventUI.focusClaim&&
          (part.preparationId===r.id||part.relatedPreparationIds?.includes(r.id)));
        if(geometry&&r.target_span){
          const onMap=el('button','설명 위치 보기','secondary reading-evidence-position');onMap.type='button';
          onMap.onclick=()=>openReadingSupportLocation({...geometry,preparationId:r.id},geometry.claim);
          item.append(onMap);
        }
        if(Array.isArray(r.graph_spans)&&!r.graph_spans.length){
          item.append(el('small','복습 근거 · 지도 위치 미확인','readiness-scope-label'));
        }
        const sources=r.sources?.length?r.sources:[r.source];item.append(compactSourceEvidence(sources[0],0,sources.length>1));
        if(sources.length>1){const additional=el('details',undefined,'readiness-more-sources');additional.append(el('summary','함께 읽을 교재 근거 '+(sources.length-1)+'곳'));for(const [i,source] of sources.slice(1).entries())additional.append(compactSourceEvidence(source,i+1,true));item.append(additional);}
      }else item.append(el('small','검토 후보에서 설명을 확인하지 못했습니다.','readiness-scope-label'));
      const more=el('details',undefined,'readiness-additional');more.append(el('summary','추가 정보'));
      if(r.explanation)more.append(el('p','교재의 설명: '+r.explanation));
      if(r.bridge)more.append(el('p','논문을 읽는 기반: '+r.bridge,'readiness-bridge'));
      if(r.status==='partial'&&r.answered_question)more.append(el('p','여기까지 답합니다: '+r.answered_question));
      if(r.limitation)more.append(el('p','남은 부분: '+r.limitation,'readiness-limitation'));
      if(!supported)more.append(el('small','미확인은 교재 전체에 해당 지식이 없다는 뜻이 아닙니다.'));
      item.append(more);group.append(item);
    }
    (questionIndex++<3?card:extraQuestions).append(group);
  }
  if(groups.size>3)card.append(extraQuestions);
  if(!requirements.length)card.append(el('p','아직 확인된 교재 근거가 없습니다.','readiness-scope-label'));
  return card;
}

// Keep the newly reviewed evidence accessible when comparing the two sources.
// These citations do not invent new extracted graph nodes or relations.
const beforeFoundationComparison=renderSourceSummary;
renderSourceSummary=function(){
  beforeFoundationComparison();
  if(sourceUI.reading?.run!==state.run||readingSupport.run!==state.run)return;
  const target=sourceUI.reading.params.target;
  const unit=readingSupport.value?.knowledge.find(u=>u.explorer_event_id===target||u.id===target);
  if(!unit)return;
  const rows=(unit.preparation||[]).filter(r=>['confirmed','partial'].includes(r.status)&&r.source);
  if(!rows.length)return;
  const section=el('details',undefined,'comparison-foundation-sources');section.id='comparison-foundation-sources';
  section.append(el('summary','선택한 핵심 문장의 교과서 근거 · '+rows.length+'개 질문'));
  for(const r of rows){
    const question=el('details');question.append(el('summary','Q. '+r.question));
    const sources=r.sources||[r.source];sources.forEach((s,i)=>question.append(compactSourceEvidence(s,i,sources.length>1)));
    section.append(question);
  }
  sourceSummary.append(section);icons();
};

const supportBeforeExport=$('export-png').onclick;
$('export-png').onclick=async event=>{
  if(!eventUI.active)return supportBeforeExport?.(event);
  const cy=eventUI.cy;if(!cy)return;
  try{
    eventUI.paintClaimAreas?.();await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    const graph=new Image();graph.src=cy.png({full:false,scale:2,bg:'#f9fcfa'});await graph.decode();
    const output=document.createElement('canvas'),width=eventCanvas.clientWidth,height=eventCanvas.clientHeight;
    output.width=width*2;output.height=(height+52)*2;const context=output.getContext('2d');context.scale(2,2);
    context.fillStyle='#f9fcfa';context.fillRect(0,0,width,height+52);context.fillStyle='#263a33';context.font='14px Segoe UI, Malgun Gothic, sans-serif';
    context.fillText('논문 핵심 문장 · 교재색: 확인된 설명',16,30);context.drawImage(graph,0,52,width,height);
    const areas=eventCanvas.querySelector('.claim-area-canvas');if(areas)context.drawImage(areas,0,52,width,height);
    const link=el('a');link.download='GraphANCHOR-reading-map.png';link.href=output.toDataURL('image/png');link.click();
  }catch(error){toast('이미지를 내보내지 못했습니다. '+error.message);}
};
