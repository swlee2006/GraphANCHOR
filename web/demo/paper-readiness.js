"use strict";

// Whole-document overview. Expanding, selecting and changing colors never infer.
const readinessUI={active:false,initialRun:null,run:null,request:0,poll:null,value:null,cy:null,
  expanded:new Set(),overlay:true,selected:null,focus:null,map:null};
const readinessTab=el('button','읽기 준비도');readinessTab.id='readiness-tab';readinessTab.type='button';
readinessTab.setAttribute('aria-pressed','false');modes.prepend(readinessTab);
const readinessScreen=el('section',undefined,'readiness-workspace');readinessScreen.id='readiness-workspace';readinessScreen.hidden=true;
const readinessHeading=el('div',undefined,'readiness-heading');
readinessHeading.append(el('h2','논문 전체와 교과서의 설명 범위'));
const readinessLead=el('p','논문의 내용 묶음에서 파란 지식 조각을 찾아보세요. 선택하면 설명된 구절과 교과서 근거를 확인할 수 있습니다.','readiness-lead');
const readinessAnalysis=el('details',undefined,'readiness-analysis');readinessAnalysis.append(el('summary','분석 범위 확인'));
const readinessNotice=el('p',undefined,'readiness-notice');readinessNotice.setAttribute('role','status');
const readinessControls=el('div',undefined,'readiness-controls');
const readinessOverlay=el('button','교과서 겹쳐 보기','secondary');readinessOverlay.type='button';readinessOverlay.id='readiness-overlay';readinessOverlay.setAttribute('aria-pressed','true');
const readinessCollapse=el('button','논문 전체','secondary');readinessCollapse.type='button';
const readinessFit=el('button','지도 맞추기','secondary');readinessFit.type='button';
const readinessGenerate=el('button','논문 전체 흐름 분석','primary');readinessGenerate.type='button';readinessGenerate.id='readiness-generate';
readinessControls.append(readinessOverlay,readinessCollapse,readinessFit);
readinessAnalysis.append(readinessNotice,readinessGenerate);
const readinessBreadcrumb=el('p','논문 전체','readiness-breadcrumb');readinessBreadcrumb.id='readiness-breadcrumb';
const readinessLegend=el('div',undefined,'readiness-legend');
const readinessLabels={covered:'설명 확인',partial:'일부 설명',unconfirmed:'검토 후보로 설명 미확인',pending:'미검토',failed:'분석 실패·보류'};
for(const [status,label] of Object.entries({paper:'논문이 다루는 내용',...readinessLabels})){
  const item=el('span'),mark=el('i');item.dataset.status=status;mark.dataset.status=status;item.append(mark,document.createTextNode(label));readinessLegend.append(item);
}
const readinessBody=el('div',undefined,'readiness-body');
const readinessCanvas=el('div',undefined,'readiness-canvas');readinessCanvas.id='readiness-graph';readinessCanvas.setAttribute('role','img');readinessCanvas.setAttribute('aria-label','논문 전체의 내용과 교과서 설명 범위 지도');
const readinessTooltip=el('div',undefined,'readiness-tooltip');readinessTooltip.hidden=true;readinessTooltip.setAttribute('role','tooltip');readinessCanvas.append(readinessTooltip);
const readinessDetail=el('section',undefined,'readiness-detail');readinessDetail.id='readiness-detail';readinessDetail.setAttribute('aria-live','polite');
readinessBody.append(readinessCanvas,readinessDetail);
const readinessList=el('details',undefined,'readiness-accessible-list');readinessList.append(el('summary','전체 내용을 목록으로 탐색'));
const readinessListBody=el('div');readinessList.append(readinessListBody);
const readinessFoot=el('p','붉은 경계는 논문이 다루는 내용, 파란 표시는 교과서가 설명하는 조각입니다. 붉은 테두리가 남은 파란 점은 일부 구절만 설명됩니다. 번호는 원문 순서이며, 영역의 면적·거리와 연결 수는 준비도 점수가 아닙니다.','readiness-foot');
readinessScreen.append(readinessHeading,readinessLead,readinessControls,readinessLegend,readinessBreadcrumb,readinessBody,readinessList,readinessFoot,readinessAnalysis);eventScreen.before(readinessScreen);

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
    readinessUI.run=run;readinessUI.value=null;readinessUI.selected=null;readinessUI.expanded=new Set();readinessUI.focus=null;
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
  const columns=readinessUI.focus?(readinessCanvas.clientWidth>620?2:1):(readinessCanvas.clientWidth>850?3:readinessCanvas.clientWidth>550?2:1);
  readinessUI.map=GraphAnchorReadinessMap.build(readinessUI.value,{focus:readinessUI.focus,columns,dagre:window.dagre});
  return readinessUI.map.elements;
}

function paintReadiness(){
  const cy=readinessUI.cy;if(!cy)return;
  cy.batch(()=>{
    cy.nodes().filter(n=>['knowledge','placeholder'].includes(n.data('kind'))).forEach(node=>{
      const status=node.data('status'),shown=readinessUI.overlay&&['covered','partial'].includes(status);
      const gray=['pending','failed'].includes(status),partial=shown&&status==='partial';
      node.style({'background-color':shown?'#388cca':gray?'#e4e9ed':'#fff9f6',
        'border-color':partial?'#b96559':shown?'#2678b1':gray?'#8799a4':'#ce8c7f',
        'border-width':partial?2.5:1.3,'border-style':gray||partial?'dashed':'solid',
        color:gray?'#536873':'#214d6b'});
    });
    cy.edges().forEach(edge=>{
      const status=readinessUI.overlay?edge.data('status'):'pending';
      const blue=['covered','partial'].includes(status),color=blue?'#287eb5':status==='unconfirmed'?'#ad8c64':'#91a0a8';
      edge.style({'line-color':color,'target-arrow-color':color,'line-style':status==='partial'?'dashed':'solid',opacity:blue?.9:.58});
    });
  });
  readinessOverlay.setAttribute('aria-pressed',String(readinessUI.overlay));
  readinessLegend.dataset.overlay=String(readinessUI.overlay);
}

function fitReadiness(){
  const cy=readinessUI.cy;if(!cy)return;cy.resize();cy.fit(undefined,28);
  if(cy.zoom()>1.05){cy.zoom(1.05);cy.center();}
  if(cy.zoom()<.72){
    cy.zoom(.72);const first=cy.nodes('[kind="section"],[kind="paragraph"]').first();
    if(first.length)cy.pan({x:readinessCanvas.clientWidth/2-first.position('x')*.72,y:130-first.position('y')*.72});
  }
}

function drawReadiness(){
  if(!readinessUI.value||!readinessUI.active)return;
  if(readinessUI.focus&&!readinessUI.value.sections.some(s=>s.id===readinessUI.focus))readinessUI.focus=null;
  const elements=readinessElements(),signature=JSON.stringify(elements);
  const section=readinessUI.value.sections.find(s=>s.id===readinessUI.focus);
  readinessBreadcrumb.textContent=section?'논문 전체  /  '+section.title+'  /  지식 조각 선택':'논문 전체  /  내용 묶음 선택';
  readinessCollapse.disabled=!readinessUI.focus;
  if(readinessUI.cy&&readinessUI.signature===signature){paintReadiness();return;}
  readinessUI.signature=signature;readinessUI.cy?.destroy();
  readinessCanvas.style.height=Math.min(880,Math.max(innerWidth<700?480:520,readinessUI.map.height*.95))+'px';
  const cy=cytoscape({container:readinessCanvas,elements,layout:{name:'preset'},minZoom:.2,maxZoom:3,userZoomingEnabled:false,
    autoungrabify:true,style:[
      {selector:'node',style:{'font-family':'Segoe UI, Malgun Gothic, sans-serif','overlay-opacity':0}},
      {selector:'node[kind="paper"]',style:{shape:'round-rectangle','background-color':'#fff6f2','background-opacity':.35,
        'border-color':'#b7aaa6','border-style':'dashed','border-width':1.4,padding:30,label:'data(label)',
        'text-valign':'top','text-halign':'left','text-margin-y':-8,'font-size':15,'font-weight':600,color:'#65514a'}},
      {selector:'node[kind="section"],node[kind="paragraph"]',style:{shape:'round-rectangle','background-color':'#fce9e3','background-opacity':.55,
        'border-color':'#d59889','border-width':1.25,padding:10,label:'data(display_title)',color:'#51423e',
        'text-wrap':'wrap','text-max-width':238,'font-size':14,'font-weight':600,'text-valign':'top','text-halign':'center','text-margin-y':49,
        'compound-sizing-wrt-labels':'exclude'}},
      {selector:'node[kind="layout"]',style:{width:1,height:1,opacity:0,label:'',events:'no'}},
      {selector:'node[kind="knowledge"],node[kind="placeholder"]',style:{shape:'ellipse',width:'data(size)',height:'data(size)',label:'',
        'font-size':12,'text-wrap':'wrap','text-max-width':130,'text-valign':'bottom','text-margin-y':8}},
      {selector:'node[kind="placeholder"]',style:{shape:'diamond',label:'?','font-size':11,'text-valign':'center','text-margin-y':0}},
      {selector:'node[kind="knowledge"]:selected',style:{label:'data(label)','border-color':'#167969','border-width':3,'z-index':20}},
      {selector:'edge',style:{'curve-style':'bezier','control-point-step-size':30,'target-arrow-shape':'triangle','arrow-scale':.7,
        width:1.35,label:'data(label)','font-size':11,color:'#5e6e77','text-background-color':'#fffaf7',
        'text-background-opacity':.94,'text-background-padding':3,'text-rotation':'autorotate'}},
      {selector:'edge:selected',style:{width:2.7,opacity:1,'z-index':30}}
    ]});
  readinessUI.cy=cy;
  cy.on('tap','node',event=>{
    const node=event.target,kind=node.data('kind');
    if(kind==='section'||kind==='paragraph')selectReadiness(kind,node.data('sourceId'));
    else if(kind==='knowledge')selectReadiness('knowledge',node.data('unitId'));
    else if(kind==='placeholder')selectReadiness('paragraph',node.data('paragraphId'));
  });
  cy.on('tap','edge',event=>{readinessUI.selected={kind:'relation',ids:event.target.data('members')};renderReadinessDetail();});
  cy.on('mouseover','node[kind="knowledge"],node[kind="placeholder"]',event=>{
    const node=event.target,p=node.renderedPosition();readinessTooltip.textContent=(node.data('label')||'원문 문단')+' · '+readinessLabels[node.data('status')];
    readinessTooltip.style.left=Math.max(8,Math.min(readinessCanvas.clientWidth-210,p.x+12))+'px';
    readinessTooltip.style.top=Math.max(8,p.y-40)+'px';readinessTooltip.hidden=false;
  });
  cy.on('mouseout pan zoom',()=>{readinessTooltip.hidden=true;});
  readinessCanvas.onwheel=event=>{
    event.preventDefault();if(event.ctrlKey){const box=readinessCanvas.getBoundingClientRect();cy.zoom({level:Math.max(.2,Math.min(3,cy.zoom()*Math.exp(-event.deltaY*.006))),renderedPosition:{x:event.clientX-box.left,y:event.clientY-box.top}});}
    else cy.panBy({x:-event.deltaX,y:-event.deltaY});
  };
  paintReadiness();requestAnimationFrame(fitReadiness);
}

function selectReadiness(kind,id){
  const value=readinessUI.value;
  if(kind==='section')readinessUI.focus=id;
  else if(kind==='paragraph')readinessUI.focus=value.paragraphs.find(p=>p.id===id)?.section_id||null;
  else if(kind==='knowledge')readinessUI.focus=value.paragraphs.find(p=>p.knowledge_ids.includes(id))?.section_id||null;
  readinessUI.selected={kind,id};drawReadiness();
  if(kind==='knowledge'){readinessUI.cy?.nodes().unselect();readinessUI.cy?.getElementById('knowledge:'+id).select();}
  renderReadinessDetail();
}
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
    const expand=el('button',readinessUI.focus===section.id?'논문 전체로 돌아가기':'이 영역 자세히 보기','secondary');expand.type='button';
    expand.onclick=()=>{if(readinessUI.focus===section.id){readinessUI.focus=null;drawReadiness();renderReadinessDetail();}else selectReadiness('section',section.id);};readinessDetail.append(expand);
    for(const id of section.paragraph_ids){const p=v.paragraphs.find(p=>p.id===id),button=el('button',`${p.title} · ${readinessSupportLabel(p)}`,'readiness-paragraph-choice');button.type='button';button.onclick=()=>selectReadiness('paragraph',p.id);readinessDetail.append(button);}
  }else if(selection.kind==='knowledge'){
    const unit=v.knowledge.find(u=>u.id===selection.id),p=v.paragraphs.find(p=>p.knowledge_ids.includes(selection.id));if(!unit||!p)return;
    const back=el('button','이 문단 전체 보기','secondary');back.type='button';back.onclick=()=>selectReadiness('paragraph',p.id);
    readinessDetail.append(el('h3',p.title),back,renderReadinessUnit(unit));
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
readinessCollapse.onclick=()=>{readinessUI.focus=null;readinessUI.expanded.clear();drawReadiness();readinessUI.selected=readinessUI.value.sections[0]?{kind:'section',id:readinessUI.value.sections[0].id}:null;renderReadinessDetail();};
readinessFit.onclick=fitReadiness;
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
