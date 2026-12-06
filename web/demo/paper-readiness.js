"use strict";

// Whole-document overview. Expanding, selecting and changing colors never infer.
const readinessUI={active:false,initialRun:null,run:null,request:0,poll:null,value:null,cy:null,
  expanded:new Set(),overlay:true,selected:null};
const readinessTab=el('button','읽기 준비도');readinessTab.id='readiness-tab';readinessTab.type='button';
readinessTab.setAttribute('aria-pressed','false');modes.prepend(readinessTab);
const readinessScreen=el('section',undefined,'readiness-workspace');readinessScreen.id='readiness-workspace';readinessScreen.hidden=true;
const readinessHeading=el('div',undefined,'readiness-heading');
readinessHeading.append(el('h2','논문의 흐름과 교과서의 설명 범위'));
const readinessNotice=el('p',undefined,'readiness-notice');readinessNotice.setAttribute('role','status');
const readinessControls=el('div',undefined,'readiness-controls');
const readinessOverlay=el('button','교과서 설명 범위','secondary');readinessOverlay.type='button';readinessOverlay.id='readiness-overlay';readinessOverlay.setAttribute('aria-pressed','true');
const readinessCollapse=el('button','절별로 접기','secondary');readinessCollapse.type='button';
const readinessFit=el('button','전체 보기','secondary');readinessFit.type='button';
const readinessGenerate=el('button','논문 전체 흐름 분석','primary');readinessGenerate.type='button';readinessGenerate.id='readiness-generate';
readinessControls.append(readinessOverlay,readinessCollapse,readinessFit,readinessGenerate);
const readinessLegend=el('div',undefined,'readiness-legend');
const readinessLabels={covered:'설명 확인',partial:'일부 설명',unconfirmed:'검토 후보로 설명 미확인',pending:'미검토',failed:'분석 실패'};
for(const [status,label] of Object.entries(readinessLabels)){
  const item=el('span'),mark=el('i');mark.dataset.status=status;item.append(mark,document.createTextNode(label));readinessLegend.append(item);
}
const readinessBody=el('div',undefined,'readiness-body');
const readinessCanvas=el('div',undefined,'readiness-canvas');readinessCanvas.id='readiness-graph';readinessCanvas.setAttribute('role','img');readinessCanvas.setAttribute('aria-label','논문 전체의 내용과 교과서 설명 범위 지도');
const readinessDetail=el('section',undefined,'readiness-detail');readinessDetail.id='readiness-detail';readinessDetail.setAttribute('aria-live','polite');
readinessBody.append(readinessCanvas,readinessDetail);
const readinessList=el('details',undefined,'readiness-accessible-list');readinessList.append(el('summary','전체 내용을 목록으로 탐색'));
const readinessListBody=el('div');readinessList.append(readinessListBody);
const readinessFoot=el('p','부분 채움은 설명 비율이 아닌 상태 표시입니다. 회색 연결은 배경 설명 미검토이며, 점선의 원문 순서는 인과·학습 순서를 뜻하지 않습니다.','readiness-foot');
readinessScreen.append(readinessHeading,readinessNotice,readinessControls,readinessLegend,readinessBody,readinessList,readinessFoot);eventScreen.before(readinessScreen);

function showReadiness(active){
  readinessUI.active=active;readinessScreen.hidden=!active;
  document.body.classList.toggle('readiness-active',active);readinessTab.classList.toggle('active',active);readinessTab.setAttribute('aria-pressed',String(active));
  if(active){
    showEvents(false);showPropositionScreen(false);compare.hidden=true;document.querySelector('.graph-stage').hidden=true;
    legend.hidden=true;scopeLabel.hidden=true;toolbar.querySelector('.canvas-search').hidden=true;$('inspector').hidden=true;
    modes.querySelectorAll('[data-focus-view]').forEach(b=>{b.classList.remove('active');b.setAttribute('aria-pressed','false');});
    requestAnimationFrame(()=>{readinessUI.cy?.resize();});
  }else clearTimeout(readinessUI.poll);
}
readinessTab.onclick=()=>{readinessUI.initialRun=state.run;showReadiness(true);loadReadiness();};
modes.addEventListener('click',event=>{if(!event.target.closest('#readiness-tab'))showReadiness(false);},true);
const beforeReadinessRefresh=refreshView;
refreshView=async function(){
  const requested=new URL(location.href).searchParams.get('view');
  if(state.run&&readinessUI.initialRun!==state.run){
    readinessUI.initialRun=state.run;
    if(!requested||requested==='readiness'){showReadiness(true);await loadReadiness();return;}
    showReadiness(false);
  }
  if(readinessUI.active){await loadReadiness();return;}
  return beforeReadinessRefresh();
};

async function loadReadiness(){
  if(!state.run)return;
  clearTimeout(readinessUI.poll);const run=state.run,request=++readinessUI.request;
  if(readinessUI.run!==run){
    readinessUI.run=run;readinessUI.value=null;readinessUI.selected=null;readinessUI.expanded=new Set();
    readinessUI.cy?.destroy();readinessUI.cy=null;readinessDetail.replaceChildren();
  }
  readinessNotice.textContent='논문 전체의 분석 범위를 확인하고 있습니다…';
  try{
    const value=await api(`/api/runs/${run}/paper-readiness`);
    if(request!==readinessUI.request||run!==state.run)return;
    readinessUI.value=value;
    const a=value.analysis,ex=a.extraction;
    readinessNotice.textContent=`논문 ${a.paragraphs}문단 · 내용 정리 ${a.summarized}/${a.paragraphs} · 지식 ${a.knowledge_units}개 중 배경 검토 ${a.background_reviewed}개`;
    if(ex.failed)readinessNotice.textContent+=` · 추출 실패 ${ex.failed}문단`;
    if(ex.pending)readinessNotice.textContent+=` · 추출 미완료 ${ex.pending}문단`;
    if(a.blank_pages.length)readinessNotice.textContent+=` · 텍스트를 읽지 못한 페이지 ${a.blank_pages.length}개`;
    const running=['queued','running'].includes(value.job.status);
    const stages={background_pool_retry:'배경 근거 대응 확인',paragraph_synthesis:'문단 내용 정리',section_synthesis:'절별 흐름 정리',content_grouping:'논문 전체 흐름 구성',paper_relations:'내용 간 관계 검토',relation_background:'관계의 교과서 배경 검토'};
    if(running)readinessNotice.textContent+=` · ${stages[value.job.stage]||'분석'} 중`;
    else if(value.job.status==='failed')readinessNotice.textContent+=' · 흐름 분석 실패: 이전 결과를 보존했습니다.';
    else if(value.flow_status==='stale')readinessNotice.textContent+=' · 원문 분석이 바뀌어 흐름을 다시 분석해야 합니다.';
    else if(value.flow_status==='partial')readinessNotice.textContent+=' · 일부 내용·관계의 정리가 완료되지 않았습니다.';
    if(!value.llm_available&&value.flow_status!=='complete')readinessNotice.textContent+=' · Qwen 연결 후 흐름을 분석할 수 있습니다.';
    if(value.background_analysis)readinessNotice.textContent+=' · 교과서 검색·분석을 완료하지 못해 해당 배경은 미평가 상태입니다.';
    if(!a.background_reviewed)readinessNotice.textContent+=' · 교과서에 없다는 판정이 아닙니다.';
    readinessGenerate.disabled=running||!value.llm_available;
    readinessGenerate.textContent=running?'논문 흐름 분석 중…':value.flow_status==='complete'?'논문 흐름 다시 확인':'논문 전체 흐름 분석';
    drawReadiness();renderReadinessList();
    if(!readinessUI.selected&&value.sections.length)readinessUI.selected={kind:'section',id:value.sections[0].id};
    renderReadinessDetail();
    if(running&&readinessUI.active)readinessUI.poll=setTimeout(loadReadiness,1800);
  }catch(error){
    if(request===readinessUI.request){readinessNotice.textContent=error.message;readinessGenerate.disabled=true;}
  }
}

function readinessColor(status){return {covered:'#dbeefa',partial:'#f4f7fa',unconfirmed:'#f9ecd8',pending:'#edf0f2',failed:'#f8e6e5'}[status]||'#edf0f2';}
function readinessSupportLabel(item){
  const v=readinessUI.value,ids=new Set(item.knowledge_ids||v.paragraphs.filter(p=>(item.paragraph_ids||[]).includes(p.id)).flatMap(p=>p.knowledge_ids));
  const rows=v.knowledge.filter(u=>ids.has(u.id)).flatMap(u=>u.coverage.covered);
  if(item.coverage_status==='partial'&&rows.length&&rows.every(r=>r.function==='defines_term'))return '용어 설명만 확인';
  return readinessLabels[item.coverage_status];
}
function readinessElements(){
  const v=readinessUI.value,paragraphs=new Map(v.paragraphs.map(p=>[p.id,p])),visible=new Map(),nodes=[],edges=[];
  for(const section of v.sections){
    if(readinessUI.expanded.has(section.id)){
      for(const id of section.paragraph_ids){const p=paragraphs.get(id);visible.set(id,id);nodes.push({data:{id,label:p.title,status:p.coverage_status,kind:'paragraph',section:section.title,caption:`문단 ${p.order+1} · ${readinessSupportLabel(p)}`}});}
    }else{
      nodes.push({data:{id:section.id,label:section.title,status:section.coverage_status,kind:'section',caption:`${section.paragraph_ids.length}문단 · ${readinessSupportLabel(section)}`}});
      for(const id of section.paragraph_ids)visible.set(id,section.id);
    }
  }
  const groups=new Map();
  for(const relation of v.relations){
    const source=visible.get(relation.source),target=visible.get(relation.target);if(!source||!target||source===target)continue;
    // Keep separate reviewed relations: aggregation must not transfer blue from one
    // relation to another sharing the same pair of collapsed section nodes.
    const status=relation.coverage.status,key=[source,target,relation.type,status].join('|');
    if(!groups.has(key))groups.set(key,{source,target,type:relation.type,label:relation.label,status,members:[]});
    groups.get(key).members.push(relation.id);
  }
  let i=0;for(const group of groups.values())edges.push({data:{...group,id:'readiness-edge-'+i++,kind:'relation',label:group.label+(group.members.length>1?` (${group.members.length})`:'')}});
  const ids=nodes.map(n=>n.data.id);
  for(let j=1;j<ids.length;j++)edges.push({data:{id:'readiness-order-'+j,source:ids[j-1],target:ids[j],kind:'order',status:'pending',label:'원문 순서'}});
  nodes.forEach((node,index)=>{
    node.data.order=index;
    const title=node.data.label;
    node.data.display_title=title.length>70?title.slice(0,69)+'…':title;
    node.data.height=Math.max(96,Math.ceil(node.data.display_title.length/13)*21+38);
  });
  return [...nodes,...edges];
}

function paintReadiness(){
  const cy=readinessUI.cy;if(!cy)return;
  cy.batch(()=>{
    cy.nodes().forEach(node=>{
      const status=readinessUI.overlay?node.data('status'):'pending';
      node.style({'background-color':readinessColor(status),'border-style':status==='pending'?'dashed':'solid',
        'border-color':status==='failed'?'#b65b54':'#aebdc6','pie-size':'100%',
        'pie-1-background-color':'#c4e3f8','pie-1-background-size':status==='partial'?50:0});
    });
    cy.edges().forEach(edge=>{
      const status=readinessUI.overlay?edge.data('status'):'pending',order=edge.data('kind')==='order';
      const color=status==='covered'||status==='partial'?'#347fae':status==='unconfirmed'?'#b48340':'#aeb9c1';
      edge.style({'line-color':color,'target-arrow-color':color,'line-style':order||status==='partial'?'dashed':'solid',
        'curve-style':order?'bezier':'unbundled-bezier',
        'control-point-distances':Math.abs(edge.source().position('x')-edge.target().position('x'))>400?-130:-55,
        'control-point-weights':.5,
        opacity:order?.38:1,'target-arrow-shape':order?'none':'triangle',width:order?1:1.8,
        label:order?'':'data(label)'});
    });
  });
  readinessOverlay.setAttribute('aria-pressed',String(readinessUI.overlay));
  readinessLegend.hidden=!readinessUI.overlay;
}

function drawReadiness(){
  if(!readinessUI.value||!readinessUI.active)return;
  const elements=readinessElements(),columns=Math.max(1,Math.min(3,Math.floor(Math.max(260,readinessCanvas.clientWidth-40)/270))),signature=JSON.stringify([elements,columns]);
  if(readinessUI.cy&&readinessUI.signature===signature){paintReadiness();return;}
  readinessUI.signature=signature;readinessUI.cy?.destroy();
  const cy=cytoscape({container:readinessCanvas,elements,layout:{name:'preset'},minZoom:.15,maxZoom:2.5,userZoomingEnabled:false,
    style:[{selector:'node',style:{shape:'round-rectangle',width:210,height:'data(height)',label:n=>n.data('display_title')+'\n'+n.data('caption'),
      color:'#243b48','font-size':15,'font-family':'Segoe UI, Malgun Gothic, sans-serif','text-wrap':'wrap','text-max-width':188,
      'text-valign':'center','text-halign':'center','border-width':1,'overlay-opacity':0}},
      {selector:'edge',style:{'curve-style':'bezier','control-point-step-size':32,'font-size':12,color:'#506573',
        'text-background-color':'#fafcfb','text-background-opacity':.95,'text-background-padding':3,'arrow-scale':.8}},
      {selector:':selected',style:{'border-color':'#244b61','border-width':3}},
      {selector:'edge:selected',style:{width:3}}]});
  readinessUI.cy=cy;
  // Wrap the source order instead of shrinking a long paper to illegible text.
  // Distances encode neither difficulty nor prerequisite strength.
  const all=[...cy.nodes()];
  const cellHeight=Math.max(96,...all.map(n=>n.data('height')))+72;
  readinessCanvas.style.height=Math.min(1000,Math.max(innerWidth<700?420:460,Math.ceil(all.length/columns)*cellHeight+60))+'px';
  all.forEach((node,index)=>{const row=Math.floor(index/columns),column=index%columns;node.position({x:135+(row%2?columns-1-column:column)*290,y:40+cellHeight/2+row*cellHeight});});
  cy.on('tap','node',event=>selectReadiness(event.target.data('kind'),event.target.id()));
  cy.on('tap','edge[kind="relation"]',event=>{
    readinessUI.selected={kind:'relation',ids:event.target.data('members')};renderReadinessDetail();
  });
  readinessCanvas.onwheel=event=>{event.preventDefault();if(event.ctrlKey){const box=readinessCanvas.getBoundingClientRect();cy.zoom({level:Math.max(.15,Math.min(2.5,cy.zoom()*Math.exp(-event.deltaY*.008))),renderedPosition:{x:event.clientX-box.left,y:event.clientY-box.top}});}else cy.panBy({x:-event.deltaX,y:-event.deltaY});};
  paintReadiness();requestAnimationFrame(()=>{cy.resize();cy.fit(undefined,35);if(cy.zoom()>1.1){cy.zoom(1.1);cy.center();}else if(cy.zoom()<.7){cy.zoom(.7);cy.center(cy.nodes().first());}});
}

function selectReadiness(kind,id){readinessUI.selected={kind,id};renderReadinessDetail();}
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
function renderReadinessUnit(unit){
  const card=el('article',undefined,'readiness-knowledge');card.dataset.status=unit.coverage.status;card.dataset.knowledgeId=unit.id;
  card.append(el('h4',readinessLabels[unit.coverage.status]),readinessQuotedParts(unit));
  const novelty=unit.types.some(t=>['observation','comparison','recommendation'].includes(t));
  if(novelty)card.append(el('small','논문의 새 결과·비교·제안은 읽으며 배울 내용입니다. 설명 미확인이 곧 준비 부족을 뜻하지 않습니다.'));
  for(const row of unit.coverage.covered){
    card.append(el('p','교과서가 설명하는 부분: '+row.explanation));
    if(row.limitation)card.append(el('p','남는 부분: '+row.limitation,'readiness-limitation'));
    const answer=unit.coverage.answers.find(a=>a.unit.id===row.unit_id);
    if(answer){
      const evidence=el('details');evidence.append(el('summary','교과서 근거와 위치'),el('blockquote',answer.unit.quote),
        el('small',(answer.unit.heading_path||[]).join(' → ')||'목차 위치 미확인'),
        readinessSourceLink('base',answer.unit.pdf_page,'교과서 원문 확인'));
      if(unit.explorer_event_id){
        const mapButton=el('button','교과서 목차 지도','secondary');mapButton.type='button';
        mapButton.onclick=async()=>{
          const run=state.run;mapButton.disabled=true;
          try{
            showReadiness(false);showEvents(true);eventUI.pendingTarget=unit.explorer_event_id;await loadEvents();
            if(run!==state.run)return;
            if(!eventUI.result?.claims.some(c=>c.event_id===unit.explorer_event_id))throw new Error('선택한 내용의 탐색 지도를 확인하지 못했습니다.');
            selectConceptClaim(unit.explorer_event_id);
            openTextbookKnowledgeUnit(answer.unit,{event_id:unit.explorer_event_id});
          }catch(error){if(run===state.run){showReadiness(true);readinessNotice.textContent=error.message;}}
          finally{mapButton.disabled=false;}
        };
        evidence.append(mapButton);
      }
      card.append(evidence);
    }
  }
  for(const row of unit.coverage.uncovered)card.append(el('p','추가 확인: '+row.explanation,'readiness-limitation'));
  if(unit.coverage.status==='pending')card.append(el('p','아직 충분히 검토되지 않았습니다. 교과서에 없다는 뜻은 아닙니다.'));
  const tools=el('div',undefined,'readiness-detail-actions');
  tools.append(readinessSourceLink('paper',unit.pdf_page,'논문 원문 확인'));
  if(unit.explorer_event_id){
    const detail=el('button','배경 질문 펼치기','secondary');detail.type='button';
    detail.onclick=()=>{showReadiness(false);eventUI.pendingTarget=unit.explorer_event_id;eventTab.click();};tools.append(detail);
  }
  card.append(tools);
  return card;
}
function renderReadinessParagraph(p){
  const v=readinessUI.value,section=el('section',undefined,'readiness-paragraph');section.append(el('h3',p.title));
  section.append(el('small',`문단 ${p.order+1} · PDF ${p.pdf_page||'?'}쪽 · ${readinessLabels[p.coverage_status]}`));
  if(p.summary)section.append(el('p',p.summary,'readiness-synthesis'));
  else section.append(el('p','전체 흐름을 분석하면 이 문단의 내용을 정리해 보여줍니다.'));
  if(p.extraction==='failed')section.append(el('p','지식 추출에 실패한 문단입니다. 배경지식 부족으로 판정하지 않습니다.','readiness-warning'));
  else if(p.extraction==='no_units')section.append(el('p','추출이 끝났지만 사용할 지식 단위가 없습니다. 이 문단에 지식이 없다는 뜻은 아닙니다.'));
  const original=el('details');original.append(el('summary','문단 원문'),el('blockquote',p.quote),readinessSourceLink('paper',p.pdf_page));section.append(original);
  for(const id of p.knowledge_ids){const unit=v.knowledge.find(u=>u.id===id);if(unit)section.append(renderReadinessUnit(unit));}
  return section;
}
function renderReadinessDetail(){
  const v=readinessUI.value,selection=readinessUI.selected;readinessDetail.replaceChildren();if(!v||!selection)return;
  if(selection.kind==='relation'){
    for(const id of selection.ids){
      const r=v.relations.find(e=>e.id===id);if(!r)continue;
      const block=el('section',undefined,'readiness-relation-detail');
      block.append(el('h3',r.label),el('p',r.explanation),el('small','원문에 근거해 추정한 내용 간 관계입니다. 인과·학습 순서를 보증하지 않습니다.'));
      for(const evidence of r.evidence){const p=v.paragraphs.find(p=>p.id===evidence.paragraph_id);block.append(el('blockquote',evidence.quote),readinessSourceLink('paper',p?.pdf_page,'이 근거의 원문 확인'));}
      block.append(el('h4','관계를 이해할 교과서 배경'),el('p',readinessLabels[r.coverage.status]));
      for(const explanation of r.coverage.explanations||[]){block.append(el('p',explanation.explanation),el('blockquote',explanation.quote));if(explanation.limitation)block.append(el('p',explanation.limitation));block.append(readinessSourceLink('base',explanation.unit.pdf_page,'교과서 근거 확인'));}
      if(r.coverage.status==='pending')block.append(el('p','두 내용의 배경이 각각 설명되더라도, 그 연결까지 설명되는지는 별도로 검토해야 합니다.'));
      if(r.coverage.note)block.append(el('p',r.coverage.note));readinessDetail.append(block);
    }
  }else if(selection.kind==='section'){
    const section=v.sections.find(s=>s.id===selection.id);if(!section)return;
    readinessDetail.append(el('h3',section.title),el('small',section.source_title),el('p',section.summary||'이 절의 모든 문단을 포함합니다. 내용을 선택해 설명 범위를 확인하세요.'));
    const expand=el('button',readinessUI.expanded.has(section.id)?'이 절 접기':'문단으로 펼치기','secondary');expand.type='button';
    expand.onclick=()=>{if(readinessUI.expanded.has(section.id))readinessUI.expanded.delete(section.id);else readinessUI.expanded.add(section.id);drawReadiness();renderReadinessDetail();};readinessDetail.append(expand);
    for(const id of section.paragraph_ids){const p=v.paragraphs.find(p=>p.id===id),button=el('button',`${p.title} · ${readinessSupportLabel(p)}`,'readiness-paragraph-choice');button.type='button';button.onclick=()=>selectReadiness('paragraph',p.id);readinessDetail.append(button);}
  }else{
    const p=v.paragraphs.find(p=>p.id===selection.id);if(!p)return;
    const back=el('button','절 전체로 돌아가기','secondary');back.type='button';back.onclick=()=>selectReadiness('section',p.section_id);readinessDetail.append(back,renderReadinessParagraph(p));
  }
  icons();
}
function renderReadinessList(){
  readinessListBody.replaceChildren();for(const s of readinessUI.value.sections){
    const section=el('details');section.append(el('summary',s.title+' · '+readinessSupportLabel(s)));
    for(const id of s.paragraph_ids){const p=readinessUI.value.paragraphs.find(p=>p.id===id),button=el('button',`${p.title} · ${readinessSupportLabel(p)}`,'readiness-paragraph-choice');button.type='button';button.onclick=()=>selectReadiness('paragraph',id);section.append(button);}readinessListBody.append(section);
  }
}
readinessOverlay.onclick=()=>{readinessUI.overlay=!readinessUI.overlay;paintReadiness();};
readinessCollapse.onclick=()=>{readinessUI.expanded.clear();drawReadiness();};
readinessFit.onclick=()=>{readinessUI.cy?.resize();readinessUI.cy?.fit(undefined,35);};
readinessGenerate.onclick=async()=>{
  const run=state.run;readinessGenerate.disabled=true;
  try{await api(`/api/runs/${run}/paper-readiness`,{method:'POST'});if(run===state.run&&readinessUI.active)await loadReadiness();}
  catch(error){if(run===state.run){readinessNotice.textContent=error.message;readinessGenerate.disabled=false;}}
};
const beforeReadinessExport=$('export-png').onclick;
$('export-png').onclick=async event=>{
  if(!readinessUI.active)return beforeReadinessExport?.(event);
  if(!readinessUI.cy)return;
  const link=el('a');link.download='GraphANCHOR-reading-map.png';
  link.href=readinessUI.cy.png({full:true,scale:2,bg:'#ffffff',maxWidth:4000,maxHeight:4000});link.click();
};
new ResizeObserver(()=>{if(readinessUI.active){drawReadiness();readinessUI.cy?.resize();}}).observe(readinessCanvas);
