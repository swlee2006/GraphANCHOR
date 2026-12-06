"use strict";
const semanticUI={active:false,result:null,cy:null,request:0,poll:null,run:null,expanded:new Set()};
const semanticTab=el("button","명제 KG");semanticTab.id="semantic-tab";semanticTab.setAttribute("aria-pressed","false");modes.append(semanticTab);
const semanticScreen=el("section",undefined,"semantic-workspace");semanticScreen.id="semantic-workspace";semanticScreen.hidden=true;
const semanticToolbar=el("div",undefined,"semantic-toolbar"),semanticStatus=el("span","", "semantic-status");
const semanticGenerate=el("button",undefined,"secondary"),semanticIcon=el("i");semanticIcon.dataset.lucide="refresh-cw";semanticGenerate.append(semanticIcon,document.createTextNode("의미 분석"));
const semanticFit=el("button",undefined,"icon-button"),semanticFitIcon=el("i");semanticFitIcon.dataset.lucide="scan";semanticFit.append(semanticFitIcon);semanticFit.title="명제 지도 전체 보기";
const semanticBudget=el("input");semanticBudget.type="range";semanticBudget.min=6;semanticBudget.max=30;semanticBudget.step=2;semanticBudget.value=10;semanticBudget.id="semantic-limit";
const semanticBudgetLabel=el("label","표시 명제"),semanticBudgetValue=el("output","10");semanticBudgetLabel.append(semanticBudget,semanticBudgetValue);
let semanticDebounce;semanticBudget.oninput=()=>{semanticBudgetValue.value=semanticBudget.value;clearTimeout(semanticDebounce);semanticDebounce=setTimeout(loadSemantic,220);};
semanticToolbar.append(semanticStatus,semanticBudgetLabel,semanticGenerate,semanticFit);
const semanticNotice=el("p","점선은 미검토 의미 관계 후보입니다. 모순 후보는 기본 지도에서 보류합니다. 교과서 설명의 충분성이나 학생의 준비도를 판정한 결과는 아닙니다.","semantic-notice");
const semanticCanvas=el("div",undefined,"semantic-canvas");semanticCanvas.id="semantic-graph";
const semanticLegend=el("div",undefined,"semantic-legend");
for(const [color,label] of [["#5188bb","교과서 명제"],["#d87a8a","논문 명제"],["#9877c2","내용 일치 후보"],["#43836e","방향성 함의 후보"],["#b88235","조건·범위 차이"],["#a64e53","상충 후보"]]){
  const item=el("span"),swatch=el("b");swatch.style.backgroundColor=color;item.append(swatch,document.createTextNode(label));semanticLegend.append(item);
}
const semanticInspector=el("section",undefined,"semantic-inspector");semanticInspector.id="semantic-inspector";semanticInspector.hidden=true;
const semanticAudit=el("details",undefined,"semantic-audit");semanticAudit.append(el("summary","분석 수량·모델·한계"));const semanticAuditBody=el("div");semanticAudit.append(semanticAuditBody);
semanticScreen.append(semanticToolbar,semanticNotice,semanticCanvas,semanticLegend,semanticInspector,semanticAudit);propSection.before(semanticScreen);

function showSemantic(active){
  semanticUI.active=active;semanticScreen.hidden=!active;semanticTab.classList.toggle("active",active);semanticTab.setAttribute("aria-pressed",String(active));
  document.body.classList.toggle("semantic-active",active);
  if(active){showPropositionScreen(false);compare.hidden=true;document.querySelector(".graph-stage").hidden=true;legend.hidden=true;scopeLabel.hidden=true;toolbar.querySelector(".canvas-search").hidden=true;
    modes.querySelectorAll("[data-focus-view]").forEach(b=>{b.classList.remove("active");b.setAttribute("aria-pressed","false");});}
}
semanticTab.onclick=()=>{showSemantic(true);$("inspector").hidden=true;loadSemantic();};
modes.addEventListener("click",event=>{if(event.target.closest("[data-focus-view],#proposition-tab"))showSemantic(false);},true);
const preSemanticRefresh=refreshView;
refreshView=async function(){
  if(semanticUI.active){showSemantic(true);await loadSemantic();return;}
  await preSemanticRefresh();
  if(state.run&&semanticUI.initialRun!==state.run&&new URL(location.href).searchParams.get("view")==="semantic"){
    semanticUI.initialRun=state.run;showSemantic(true);await loadSemantic();
  }
};
async function loadSemantic(){
  if(!state.run)return;const run=state.run,token=++semanticUI.request;clearTimeout(semanticUI.poll);
  if(semanticUI.run!==run){semanticUI.result=null;semanticUI.run=run;semanticUI.expanded.clear();semanticUI.cy?.destroy();semanticUI.cy=null;}
  try{
    const value=await api(`/api/runs/${run}/semantic-propositions?limit=${semanticBudget.value}`);
    if(token!==semanticUI.request||run!==state.run)return;
    if(value.status==="complete"){
      semanticUI.result=value;semanticGenerate.disabled=false;semanticStatus.textContent=`${value.nodes.length}개 표시 · 후보 ${value.manifest.counts.raw} · 구조 제외 ${value.manifest.counts.excluded} · 자동 병합 ${value.manifest.counts.merged} · 축약 ${value.manifest.counts.shortened}`;
      drawSemantic();renderSemanticAudit();return;
    }
    const running=["running","queued"].includes(value.status);semanticGenerate.disabled=running;
    semanticStatus.textContent=running?`의미 분석 중 · ${value.progress?.stage||value.status} ${value.progress?.done||0}/${value.progress?.total||0}`:value.error||"아직 의미 분석 결과가 없습니다.";
    if(running&&semanticUI.active)semanticUI.poll=setTimeout(loadSemantic,1800);
  }catch(error){if(token===semanticUI.request){semanticStatus.textContent=error.message;semanticGenerate.disabled=false;}}
}
semanticGenerate.onclick=async()=>{semanticGenerate.disabled=true;try{await api(`/api/runs/${state.run}/semantic-propositions`,{method:"POST"});await loadSemantic();}catch(error){semanticStatus.textContent=error.message;semanticGenerate.disabled=false;}};
semanticFit.onclick=()=>semanticUI.cy?.fit(undefined,45);

function semanticElements(){
  const value=semanticUI.result,elements=[];
  value.nodes.forEach(n=>elements.push({data:{id:n.claim_id,label:(n.definition_label?n.definition_label+"\n":"")+n.display_text,source:n.source,kind:"claim",claim:n,color:n.source==="base"?"#5188bb":"#d87a8a"}}));
  const ids=new Set(value.nodes.map(n=>n.claim_id));
  for(const edge of value.edges){
    if(!ids.has(edge.a)||!ids.has(edge.b)||edge.kind==="contradiction_candidate"||edge.kind==="not_assessed_long_input")continue;
    const colors={equivalent_candidate:"#9877c2",a_entails_b_candidate:"#43836e",b_entails_a_candidate:"#43836e",overlap_with_scope_difference:"#b88235",contradiction_candidate:"#a64e53"};
    elements.push({data:{id:edge.relation_id,source:edge.kind==="b_entails_a_candidate"?edge.b:edge.a,target:edge.kind==="b_entails_a_candidate"?edge.a:edge.b,
                        kind:"relation",relation:edge,color:colors[edge.kind]||"#b8c4be",arrow:edge.kind.includes("entails")?"triangle":"none",dash:edge.kind==="related_context_candidate"?"dotted":"dashed"}});
  }
  for(const claim of value.nodes){
    if(!semanticUI.expanded.has(claim.claim_id))continue;
    const concepts=new Map();claim.source_propositions.forEach(p=>p.concept_ids.forEach(id=>concepts.set(id,id)));
    for(const id of concepts.keys()){
      // Labels come from the same validated core graph, fetched only on expansion.
      const concept=semanticUI.concepts?.get(id);if(!concept)continue;
      const nodeId="participant:"+claim.claim_id+":"+id;
      elements.push({data:{id:nodeId,label:concept.label,kind:"concept",core_id:id,color:claim.source==="base"?"#5188bb":"#d87a8a"}});
      elements.push({data:{id:"in:"+nodeId,source:claim.claim_id,target:nodeId,kind:"participation",color:"#bac9c1",arrow:"none",dash:"dotted"}});
    }
  }
  return elements;
}
function drawSemantic(){
  const oldPositions=new Map(semanticUI.cy?.nodes().map(n=>[n.id(),{...n.position()}])||[]);
  semanticUI.cy?.destroy();
  const cy=cytoscape({container:semanticCanvas,elements:semanticElements(),layout:{name:"preset"},minZoom:.1,maxZoom:2.5,userZoomingEnabled:false,
    style:[{selector:'node[kind="claim"]',style:{shape:"roundrectangle",width:300,height:"label","padding":16,"background-color":"#fff","border-width":2,"border-color":"data(color)",label:"data(label)","text-wrap":"wrap","text-max-width":270,"text-valign":"center","font-size":16,"font-family":"Segoe UI, Malgun Gothic, sans-serif",color:"#263a33","overlay-opacity":0}},
           {selector:'node[kind="concept"]',style:{shape:"ellipse",width:32,height:32,"background-color":"data(color)","border-width":0,label:"data(label)","font-size":14,"text-valign":"bottom","text-margin-y":6,"text-wrap":"wrap","text-max-width":120}},
           {selector:"edge",style:{width:1.5,"line-color":"data(color)","target-arrow-color":"data(color)","target-arrow-shape":"data(arrow)","line-style":"data(dash)","curve-style":"bezier",opacity:.6}},
           {selector:'edge[kind="participation"]',style:{opacity:.45}},
           {selector:".faded",style:{opacity:.15,"text-opacity":.2}}]});
  semanticUI.cy=cy;
  const groups={base:[],paper:[]};cy.nodes('[kind="claim"]').forEach(n=>groups[n.data("source")].push(n));
  if(innerWidth>650)semanticCanvas.style.height=Math.max(650,Math.ceil(Math.max(groups.base.length,groups.paper.length)/2)*210+160)+"px";
  else semanticCanvas.style.height="65vh";
  const paperX=groups.base.length?(groups.base.length>1?760:400):0;
  for(const [source,nodes] of Object.entries(groups))nodes.forEach((n,i)=>n.position({x:(source==="base"?0:paperX)+(i%2)*350,y:Math.floor(i/2)*210}));
  cy.nodes('[kind="claim"]').forEach(n=>{if(oldPositions.has(n.id()))n.position(oldPositions.get(n.id()));});
  cy.nodes('[kind="concept"]').forEach((n,i)=>{const parent=n.incomers('node')[0];n.position({x:parent.position('x')+(i%3-1)*90,y:parent.position('y')+130+Math.floor(i/3)*65});});
  // Keep source organization stable and resolve labels using the shared layout tool.
  separateLabels(cy);cy.resize();cy.fit(undefined,35);
  cy.on("tap",'node[kind="claim"]',event=>inspectSemanticClaim(event.target.data("claim")));
  cy.on("tap",'node[kind="concept"]',event=>{const n=event.target;semanticInspector.hidden=false;semanticInspector.replaceChildren(el("h3",n.data("label")),el("p","원문 명제에 표기로 참여한 개념입니다."));});
  cy.on("tap",'edge[kind="relation"]',event=>inspectSemanticRelation(event.target.data("relation")));
  cy.on("mouseover","node",event=>{cy.elements().addClass("faded");event.target.closedNeighborhood().removeClass("faded");});cy.on("mouseout","node",()=>cy.elements().removeClass("faded"));
  semanticCanvas.onwheel=event=>{event.preventDefault();if(event.ctrlKey){const r=semanticCanvas.getBoundingClientRect();cy.zoom({level:Math.max(.1,Math.min(2.5,cy.zoom()*Math.exp(-event.deltaY*.008))),renderedPosition:{x:event.clientX-r.left,y:event.clientY-r.top}});}else cy.panBy({x:-event.deltaX,y:-event.deltaY});};
  semanticCanvas.ontouchstart=()=>cy.userZoomingEnabled(true);semanticCanvas.ontouchend=()=>cy.userZoomingEnabled(false);
}
async function inspectSemanticClaim(claim){
  const run=state.run;semanticInspector.hidden=false;semanticInspector.replaceChildren(el("h3",(claim.definition_label?claim.definition_label+": ":"")+claim.display_text));
  const expand=el("button",semanticUI.expanded.has(claim.claim_id)?"참여 개념 접기":"참여 개념 펼치기","secondary");
  expand.onclick=async()=>{
    if(semanticUI.expanded.has(claim.claim_id))semanticUI.expanded.delete(claim.claim_id);
    else{
      semanticUI.concepts=semanticUI.concepts||new Map();
      const ids=[...new Set(claim.source_propositions.flatMap(p=>p.concept_ids))];
      const values=await Promise.all(ids.filter(id=>!semanticUI.concepts.has(id)).map(id=>api(`/api/runs/${run}/concepts/${encodeURIComponent(id)}`)));
      if(run!==state.run)return;values.forEach(v=>semanticUI.concepts.set(v.node.node_id,v.node));semanticUI.expanded.add(claim.claim_id);
    }
    drawSemantic();inspectSemanticClaim(claim);
  };semanticInspector.append(expand);
  semanticInspector.append(el("p",`원문 ${claim.members.length}개 · ${claim.compression_status==="original"?"원문 대표 문장":"축약 후보 · NLI 통과, 미검토"}`));
  for(const source of claim.source_propositions){semanticInspector.append(el("small",`${source.source==="base"?"교과서":"논문"} · PDF p. ${source.pdf_page||"미기록"}`),el("blockquote",source.quote));}
  const audit=el("details");audit.append(el("summary","선정·축약 정보"),el("p",claim.ranking_basis),el("p",`순위 점수 ${claim.ranking_score.toFixed(4)} · 교육적 필수성 점수 아님`));semanticInspector.append(audit);
}
function inspectSemanticRelation(relation){
  semanticInspector.hidden=false;
  const labels={equivalent_candidate:"내용 일치 후보",a_entails_b_candidate:"방향성 함의 후보",b_entails_a_candidate:"방향성 함의 후보",overlap_with_scope_difference:"내용 겹침 · 조건·범위 차이",contradiction_candidate:"상충 후보",related_context_candidate:"관련 문맥 · 의미 관계 미확정"};
  semanticInspector.replaceChildren(el("h3",labels[relation.kind]||relation.kind),el("p","문장 의미에 대한 모델 후보입니다. 과학적 진실이나 학습 선행 순서의 검증이 아닙니다."));
  const propositions=semanticUI.result.nodes.flatMap(n=>n.source_propositions);
  for(const id of relation.evidence_proposition_ids||[]){const p=propositions.find(p=>p.proposition_id===id);if(p)semanticInspector.append(el("small",`${p.source==="base"?"교과서":"논문"} · PDF p. ${p.pdf_page||"미기록"}`),el("blockquote",p.quote));}
  const audit=el("details");audit.append(el("summary","양방향 NLI 점수"),el("pre",JSON.stringify({forward:relation.forward,reverse:relation.reverse,cosine:relation.cosine},null,2)));semanticInspector.append(audit);
}
function renderSemanticAudit(){
  const m=semanticUI.result.manifest;semanticAuditBody.replaceChildren(el("p",`원문 ${m.counts.raw} · 구조 필터 후 ${m.counts.eligible} · 병합 ${m.counts.merged} · 축약 채택 ${m.counts.shortened} · 길이 기준 통과 ${m.counts.display_eligible}`));
  Object.values(m.models).forEach(model=>semanticAuditBody.append(el("p",`${model.model} @ ${model.revision.slice(0,10)}`)));
  m.limitations.forEach(note=>semanticAuditBody.append(el("p",note)));
  for(const name of ["manifest.json","claims.json","relations.json","pair_audit.json","compression_audit.json","excluded.json"]){const a=el("a",name);a.href=`/api/runs/${state.run}/semantic-propositions/files/${name}`;a.download=name;semanticAuditBody.append(a);}
}
new ResizeObserver(()=>{semanticUI.cy?.resize();if(semanticUI.active)semanticUI.cy?.fit(undefined,45);}).observe(semanticCanvas);
icons();
