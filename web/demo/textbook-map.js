"use strict";

const textbookMapUI={run:null,chapter:null,section:null,focus:null};
function drawSeparatedTextbookMap(){
  const canvas=$('focus-base');if(!canvas||!sourceUI.result)return;
  $('source-side-context')?.remove();
  sourceUI.graphs.get('base')?.destroy();canvas.onwheel=null;canvas.ontouchstart=null;canvas.ontouchend=null;canvas.replaceChildren();canvas.classList.add('textbook-map-active','textbook-map-separated');
  canvas.parentElement.querySelector('h2').textContent='Base KG · 교과서 목차 지도';
  const context=el('section');context.id='source-side-context';
  const status=el('p',undefined,'comparison-caution');status.id='overlay-status';
  const detail=el('details');detail.id='overlay-evidence';detail.append(el('summary','선택한 교과서 지식'));context.append(status,detail);compare.after(context);
  scopeLabel.querySelector('span').textContent='논문 표시 문장';
  drawTextbookMap(canvas);
  if(overlayUI.cy){sourceUI.graphs.set('base',overlayUI.cy);overlayUI.cy.scratch('textbookMap',true);canvas.parentElement.querySelector('header button').onclick=()=>fitTextbookMap(overlayUI.cy);}
}
function openTextbookKnowledgeUnit(unit,claim,link){
  readingState.bookUnit={run:state.run,core:claim.event_id,id:unit.id};readingState.connection=link?.id||'';
  sourceUI.showSets=true;overlayUI.mode='textbook';readingCompare.click();
}
function textbookPath(map,unit){
  const section=map.sections.find(s=>s.id===unit.section_id);
  return (section?.path||[]).map(id=>map.sections.find(s=>s.id===id)?.title).filter(Boolean).join(' → ');
}
function packTextbookFrames(graph){
  const parts=dagre.graphlib.alg.components(graph).map(ids=>{
    const points=ids.map(id=>graph.node(id)),x=Math.min(...points.map(p=>p.x-p.width/2)),y=Math.min(...points.map(p=>p.y-p.height/2));
    return {ids,x,y,width:Math.max(...points.map(p=>p.x+p.width/2))-x,height:Math.max(...points.map(p=>p.y+p.height/2))-y};
  }).sort((a,b)=>b.height-a.height);
  let best;
  for(let count=1;count<=Math.min(3,parts.length);count++){
    const columns=Array.from({length:count},()=>({width:0,height:0,items:[]}));
    for(const part of parts){const column=columns.reduce((a,b)=>a.height<=b.height?a:b);column.items.push({part,y:column.height});column.width=Math.max(column.width,part.width);column.height+=part.height+45;}
    const width=columns.reduce((n,c)=>n+c.width+45,0),height=Math.max(...columns.map(c=>c.height)),cost=Math.max(width,height*1.5);
    if(!best||cost<best.cost)best={columns,width,height,cost};
  }
  let x=0;for(const column of best.columns){for(const {part,y} of column.items)for(const id of part.ids){const p=graph.node(id);p.x+=x-part.x;p.y+=y-part.y;}x+=column.width+45;}
  return best;
}
function fitTextbookMap(cy){cy.resize();cy.fit(undefined,35);if(cy.zoom()>1.2){cy.zoom(1.2);cy.center();}}
function textbookRelatedLinks(unit){
  const links=(sourceUI.result.background_connections?.links||[]).filter(l=>l.background_id===unit.proposition_id&&l.role==='explanatory');
  const active=(sourceUI.result.background_connections?.links||[]).find(l=>l.id===sourceUI.result.selected_connection_id);
  const target=active?.paper_id||sourceUI.reading?.params.target;
  return links.filter(l=>!target||l.paper_id===target||l.paper_event_id===target||l.relation.paper_event_ids.includes(target));
}
function showTextbookUnit(unit){
  const map=sourceUI.result.textbook_map,detail=$('overlay-evidence');detail.replaceChildren(el('summary','선택한 교과서 지식'));
  detail.dataset.bookUnit=unit.proposition_id;delete detail.dataset.connectionId;
  detail.append(el('p',textbookPath(map,unit)||'목차 위치 미확인','textbook-location-path'),el('blockquote',unit.quote),readingPdfButton({...unit,id:unit.proposition_id}));
  if(unit.location_basis==='ambiguous_page_range')detail.append(el('small','같은 페이지에 여러 절이 시작하여 공통 상위 단원에 배치했습니다.'));
  const links=textbookRelatedLinks(unit),active=links.find(l=>l.id===sourceUI.result.selected_connection_id)||links[0];
  if(active){
    detail.dataset.connectionId=active.id;const row=active.relation;
    detail.append(el('small',active.answer_status==='partial'?'부분 설명':'설명 연결'));
    detail.append(el('h4','연결된 논문 내용'),el('blockquote',active.paper.quote),el('p',`${backgroundFunctionLabels[row.function]||'배경 연결'} · ${row.aspect}`),el('p',row.explanation));
    if(row.limitation)detail.append(el('p',row.limitation));
    if(row.scope_note)detail.append(el('p','적용 범위 · '+row.scope_note));
    const open=readingIcon('map','읽기 지도에서 이 연결 보기',()=>openReviewedMapConnection(active));
    open.id='connection-open-map';open.classList.add('workspace-question-action');open.append(document.createTextNode('읽기 지도에서 이 연결 보기'));detail.append(open);
  }else detail.append(el('p','이 지식과 선택한 논문 내용의 설명 관계는 아직 확인되지 않았습니다.','comparison-caution'));
  detail.open=true;icons();
}
function drawTextbookMap(canvas){
  const map=sourceUI.result.textbook_map;
  if(!map?.chapters.length){canvas.append(el('p',map?.basis==='outline_unavailable'?'PDF 목차가 없습니다. 분석된 지식의 단원 소속을 확인할 수 없습니다.':'교과서 지도가 없습니다.','comparison-caution'));return;}
  const active=(sourceUI.result.background_connections?.links||[]).find(l=>l.id===sourceUI.result.selected_connection_id);
  const clicked=typeof sharedReadingComparison!=='undefined'?sharedReadingComparison.sourceLocation:null;
  const unitId=clicked?.run===state.run&&clicked.claim===eventUI.focusClaim?clicked.unitId:sourceUI.result.selected_textbook_unit_id||(active?.background.source==='base'?active.background_id:null);
  const selected=map.units.find(u=>u.proposition_id===unitId),target=active?.paper_id||sourceUI.reading?.params.target;
  const relevant=map.contributions.filter(l=>!target||l.paper_id===target||l.paper_event_id===target||
    (sourceUI.result.sources.paper.catalog.find(c=>c.proposition_id===l.paper_id)?.member_event_ids||[]).includes(target));
  const contributes=new Set(relevant.map(l=>l.unit_id));
  const candidates=(map.candidate_locations||[]).filter(c=>!target||c.paper_id===target||c.paper_event_id===target).sort((a,b)=>Number(b.glossary_lookup)-Number(a.glossary_lookup));
  const candidateUnit=map.units.find(u=>u.proposition_id===candidates[0]?.unit_id);
  const key=state.run+'|'+(unitId||'')+'|'+(target||'');
  if(textbookMapUI.focus!==key){
    textbookMapUI.focus=key;textbookMapUI.run=state.run;textbookMapUI.section=null;
    textbookMapUI.chapter=selected?.chapter_id||map.chapters.find(c=>map.units.some(u=>u.chapter_id===c.id&&contributes.has(u.proposition_id)))?.id||candidateUnit?.chapter_id||
      [...map.chapters].sort((a,b)=>b.analyzed_units-a.analyzed_units)[0]?.id;
    if(selected&&selected.section_id!==selected.chapter_id)textbookMapUI.section=selected.section_id;
  }
  if(clicked?.run===state.run&&clicked.claim===eventUI.focusClaim){textbookMapUI.chapter=clicked.chapter;textbookMapUI.section=clicked.section;}
  const nav=el('nav',undefined,'textbook-map-chapters');nav.setAttribute('aria-label','교과서 목차 지식 지도');nav.tabIndex=0;
  // Keep native trackpad scrolling out of legacy graph wheel handlers.
  nav.addEventListener('wheel',event=>event.stopPropagation(),{passive:true});
  nav.append(el('h3',map.title),el('p','색 있는 단원: 분석 지식 있음 · 파란 윗선: 선택한 내용의 설명 연결','comparison-caution'));
  const grid=el('div',undefined,'textbook-map-grid');nav.append(grid);
  for(const chapter of map.chapters){
    const n=map.units.filter(u=>u.chapter_id===chapter.id&&contributes.has(u.proposition_id)).length;
    const button=el('button',undefined,'textbook-chapter');button.type='button';button.dataset.chapterId=chapter.id;
    button.dataset.analyzed=String(chapter.analyzed_units>0);button.dataset.contributes=String(n>0);
    button.setAttribute('aria-pressed',String(textbookMapUI.chapter===chapter.id));
    button.append(el('span',chapter.title),el('small',chapter.analyzed_units?`분석 ${chapter.analyzed_units} · 설명 연결 ${n}`:'미분석'));
    button.onclick=()=>{textbookMapUI.chapter=chapter.id;textbookMapUI.section=null;redrawTextbookMap();};grid.append(button);
    if(textbookMapUI.chapter===chapter.id){
      const list=el('div',undefined,'textbook-section-list');
      for(const section of map.sections.filter(s=>s.parent===chapter.id)){
        const n=map.units.filter(u=>map.sections.find(s=>s.id===u.section_id)?.path.includes(section.id)).length;
        const child=el('button',section.title);child.type='button';child.dataset.sectionId=section.id;
        child.setAttribute('aria-pressed',String(textbookMapUI.section===section.id));child.append(el('small',n?`분석 ${n}`:'미분석'));
        child.onclick=()=>{textbookMapUI.section=textbookMapUI.section===section.id?null:section.id;redrawTextbookMap();};list.append(child);
      }
      grid.append(list);
    }
  }
  const chapter=map.chapters.find(c=>c.id===textbookMapUI.chapter)||map.chapters[0];
  const stage=el('section',undefined,'textbook-map-stage'),header=el('header',undefined,'textbook-map-heading');
  const selectedSection=map.sections.find(s=>s.id===textbookMapUI.section);
  header.append(el('h3',chapter.title+(selectedSection?' → '+selectedSection.title:'')));
  if(selectedSection)header.append(readingIcon('arrow-left','단원 전체 보기',()=>{textbookMapUI.section=null;redrawTextbookMap();}));
  const back=readingIcon('map','읽기 지도로 돌아가기',()=>eventTab.click());header.append(back);stage.append(header);
  const budget=el('input');budget.type='number';budget.min=1;budget.max=Math.max(1,map.units.length);budget.value=overlayUI.limit;budget.setAttribute('aria-label','교과서 표시 지식 수');
  const budgetLabel=el('label','표시 지식 ','textbook-map-budget');budgetLabel.append(budget);header.append(budgetLabel);
  budget.onchange=()=>{if(budget.reportValidity()){overlayUI.limit=Number(budget.value);redrawTextbookMap();}};
  const units=map.units.filter(u=>u.chapter_id===chapter.id&&(!selectedSection||map.sections.find(s=>s.id===u.section_id)?.path.includes(selectedSection.id))),sorted=[...units].sort((a,b)=>Number(b.proposition_id===unitId)-Number(a.proposition_id===unitId)||Number(contributes.has(b.proposition_id))-Number(contributes.has(a.proposition_id))||(a.pdf_page||0)-(b.pdf_page||0));
  const shown=sorted.slice(0,overlayUI.limit);
  for(const u of sorted.filter(u=>u.proposition_id===unitId||contributes.has(u.proposition_id)))if(!shown.includes(u))shown.push(u);
  const context=el('p',`${target?'선택한 논문 내용':'분석된 논문 내용'}의 설명 연결 ${units.filter(u=>contributes.has(u.proposition_id)).length}개 · 교과서 지식 ${shown.length}/${units.length}개 표시`,'textbook-map-context');stage.append(context);
  if(target&&!relevant.length)stage.append(el('p',candidates.length?'이 핵심 문장의 교과서 설명 연결은 아직 없습니다. 검색 후보의 단원 위치를 표시합니다.':'이 핵심 문장과 연결된 교과서 배경은 현재 분석 범위에서 확인되지 않았습니다.','textbook-map-context'));
  const graph=el('div',undefined,'textbook-map-graph');graph.id='textbook-map-graph';stage.append(graph);canvas.append(nav,stage);
  const sections=map.sections.filter(s=>s.chapter_id===chapter.id),groups=new Map();
  for(const u of shown){if(!groups.has(u.section_id))groups.set(u.section_id,[]);groups.get(u.section_id).push(u);}
  // Unprocessed sections remain in the TOC, not as invented knowledge nodes.
  if(!groups.size)groups.set(selectedSection?.id||chapter.id,[]);
  const overlay=sourceUI.result.graph_overlay,byId=new Map(overlay.nodes.map(n=>[n.id,n])),elements=[],panels=[];
  for(const [sid,members] of groups){
    const section=map.sections.find(s=>s.id===sid),parent='toc:'+sid,nodes=new Map(),edges=[];
    const ids=new Set(members.flatMap(u=>u.member_event_ids));
    const frames=overlay.nodes.filter(n=>n.kind==='event'&&n.evidence.some(e=>e.source==='base'&&ids.has(e.event_id)));
    const local=id=>sid+'|'+id;
    for(const frame of frames){
      const owners=members.filter(u=>frame.evidence.some(e=>u.member_event_ids.includes(e.event_id))),owner=owners.find(u=>u.proposition_id===unitId)||owners[0];
      nodes.set(frame.id,{data:{id:local(frame.id),original_id:frame.id,label:frame.label,kind:'event',parent,unit_id:owner.proposition_id,color:'#e3ede7',active:owner.proposition_id===unitId?1:0,contributes:contributes.has(owner.proposition_id)?1:0}});
      for(const e of overlay.edges.filter(e=>e.frame_id===frame.id&&e.sources.includes('base'))){
        const cid=e.source===frame.id?e.target:e.source,c=byId.get(cid);
        if(!nodes.has(cid))nodes.set(cid,{data:{id:local(cid),original_id:cid,label:c.label,kind:'concept',parent,color:c.sources.includes('paper')?'#9877c2':'#5188bb',size:27}});
        edges.push({data:{id:local(e.id),source:local(e.source),target:local(e.target),kind:'argument',label:'',frame_id:local(frame.id)}});
      }
    }
    if(!nodes.size)nodes.set('empty',{data:{id:parent+':empty',kind:'unprocessed',label:units.some(u=>u.section_id===sid)?'현재 범위에서 접힌 지식':'아직 분석하지 않은 절',parent,color:'#e7ebe8'}});
    const dg=new dagre.graphlib.Graph().setGraph({rankdir:'LR',nodesep:34,ranksep:50}).setDefaultEdgeLabel(()=>({}));
    for(const n of nodes.values())dg.setNode(n.data.id,{width:n.data.kind==='concept'?125:100,height:n.data.kind==='concept'?70:35});
    for(const e of edges)dg.setEdge(e.data.source,e.data.target);dagre.layout(dg);
    const packed=packTextbookFrames(dg),width=Math.max(230,packed.width+35),height=Math.max(120,packed.height+60);
    panels.push({sid,parent,nodes:[...nodes.values()],edges,width,height,layout:dg,title:section?.title||'목차 위치 미확인'});
  }
  let x=0,y=0,rowHeight=0;const columns=graph.clientWidth>650?2:1;
  panels.forEach((panel,index)=>{
    if(index&&index%columns===0){x=0;y+=rowHeight+55;rowHeight=0;}
    elements.push({data:{id:panel.parent,kind:'section',label:panel.title}});
    for(const node of panel.nodes){const p=panel.layout.node(node.data.id);elements.push({...node,position:{x:x+p.x,y:y+p.y}});}
    elements.push(...panel.edges);x+=panel.width+55;rowHeight=Math.max(rowHeight,panel.height);
  });
  const cy=cytoscape({container:graph,elements,layout:{name:'preset'},minZoom:.12,maxZoom:3,userZoomingEnabled:false,style:[...sourceStyles(),
    {selector:'node[kind="section"]',style:{shape:'roundrectangle','background-opacity':.025,'background-color':'#5188bb','border-color':'#c5d3db','border-width':1,'text-valign':'top','text-halign':'left','text-margin-x':8,'text-margin-y':-8,'font-size':15,'text-max-width':260,padding:24}},
    {selector:'node[kind="unprocessed"]',style:{shape:'rectangle',width:180,height:30,'font-size':13,'background-opacity':0,color:'#829087'}},
    {selector:'node[kind="event"][contributes=1]',style:{'border-width':2,'border-color':'#5188bb'}},
    {selector:'node[kind="event"][active=1]',style:{'background-color':'#cbdfea','border-width':3}},
    {selector:'edge',style:{'line-color':'#b3c0b8','target-arrow-color':'#b3c0b8',width:1.3}},
    {selector:'.map-unit-selected',style:{opacity:1,'text-opacity':1}},
    {selector:'.map-context-muted',style:{opacity:.48,'text-opacity':.75}},
    {selector:'edge.map-unit-selected',style:{width:2,'line-color':'#91a79a','target-arrow-color':'#91a79a'}}]});
  overlayUI.cy=cy;fitTextbookMap(cy);installGraphBounds(cy);
  graph.onwheel=event=>{event.preventDefault();if(event.ctrlKey){const r=graph.getBoundingClientRect();cy.zoom({level:Math.max(.12,Math.min(3,cy.zoom()*Math.exp(-event.deltaY*.008))),renderedPosition:{x:event.clientX-r.left,y:event.clientY-r.top}});}else cy.panBy({x:-event.deltaX,y:-event.deltaY});};
  graph.ontouchstart=()=>cy.userZoomingEnabled(true);graph.ontouchend=()=>cy.userZoomingEnabled(false);
  const observer=new ResizeObserver(()=>{if(!cy.destroyed())fitTextbookMap(cy);});observer.observe(graph);cy.on('destroy',()=>observer.disconnect());
  const activeChapter=grid.querySelector('[aria-pressed="true"]');if(activeChapter)nav.scrollTop=Math.max(0,activeChapter.offsetTop-nav.offsetTop-80);
  const focusUnit=unit=>{
    const eventIds=new Set(overlay.nodes.filter(n=>n.kind==='event'&&n.evidence.some(e=>unit.member_event_ids.includes(e.event_id))).map(n=>n.id));
    const frames=cy.nodes().filter(n=>eventIds.has(n.data('original_id'))),group=frames.union(frames.connectedEdges()).union(frames.connectedEdges().connectedNodes());
    cy.elements().removeClass('map-unit-selected map-context-muted');cy.elements().not('[kind="section"]').addClass('map-context-muted');group.removeClass('map-context-muted').addClass('map-unit-selected');
    showTextbookUnit(unit);
  };
  cy.on('tap','node[kind="event"],edge[kind="argument"]',e=>{
    const node=e.target.isEdge()?cy.getElementById(e.target.data('frame_id')):e.target;
    const unit=shown.find(u=>u.proposition_id===node.data('unit_id'));if(unit)focusUnit(unit);
  });
  cy.on('tap','node[kind="concept"]',e=>{const frame=e.target.connectedEdges().connectedNodes('[kind="event"]').first(),unit=shown.find(u=>u.proposition_id===frame.data('unit_id'));if(unit)focusUnit(unit);});
  cy.on('tap',e=>{if(e.target===cy)cy.elements().removeClass('map-unit-selected map-context-muted');});
  if(selected&&shown.includes(selected))focusUnit(selected);
  else{const detail=$('overlay-evidence');detail.replaceChildren(el('summary','선택한 교과서 지식'));detail.open=false;delete detail.dataset.connectionId;delete detail.dataset.bookUnit;}
  $('overlay-status').textContent='절별 영역은 PDF 목차의 소속 관계입니다. 설명 연결은 모델 검토 결과이며 필수 선행 관계를 뜻하지 않습니다.';
  icons();
}
function redrawTextbookMap(){
  if(sourceUI.showSets){drawOverlay();return;}
  overlayUI.cy?.destroy();overlayUI.cy=null;drawSeparatedTextbookMap();
}
