/* Local-only UI. All graph and evidence data come from the typed pipeline API. */
"use strict";
// Retired local servers share assets but not their in-memory job state.
// Preserve the selected run while converging old bookmarks on one deployment.
if(["127.0.0.1","localhost"].includes(location.hostname)&&["8783","8784","8786"].includes(location.port)){
  const canonical=new URL(location.href);canonical.port="8788";location.replace(canonical.href);
}
const $ = id => document.getElementById(id);
const state = {files:{}, run:null, runInfo:null, mode:"integrated", view:null, cy:null,
  target:null, request:0, selection:0, poll:null, timer:null, started:0, schema:null};
const relationNames = {EXPLANATION_ANCHOR_CANDIDATE:"설명 대응 후보",PREREQUISITE_HYPOTHESIS:"선행 후보",DEFINITION_REFERENCES:"정의 참조",CO_OCCURS:"공출현",
  USED_FOR:"용도",FEATURE_OF:"특성",PART_OF:"부분",COMPARE:"비교",EVALUATE_FOR:"평가",CONJUNCTION:"병렬",HYPONYM_OF:"하위 유형",LEXICAL_MATCH_CANDIDATE:"표기 대응"};
const ontologyNames = {EntityConcept:"대상·물질",ProcessConcept:"과정",MethodConcept:"방법",ToolConcept:"도구",MetricConcept:"측정",ContextConcept:"맥락",TaskConcept:"과제",UnclassifiedConcept:"미분류"};
const stageGroups = [
  ["논문 PDF 읽기",["paper_pdf"]], ["논문 개념·관계 추출",["paper_prepare","paper_inference","paper_import"]],
  ["교과서 관심 범위 검색",["textbook_scope","index_scope"]], ["Base KG 구축",["base_prepare","base_inference","base_import"]],
  ["표기 대응·선행 후보 분석",["typed_graph_bundle"]], ["목표·요구 지식 분석",["learning_layers"]], ["원문 문장 분석",["propositions"]], ["사건·참여 역할 분석",["event_graph"]], ["그래프 준비 완료",["complete"]]
];
const statusNames={queued:"대기 중",running:"분석 중",complete:"완료",failed:"실패",interrupted:"중단됨"};
const dictionaryNames={not_checked:"사전 대조 안 됨",unique_catalog_form_match:"사전 표기 대응",no_unique_catalog_form_match:"유일한 표기 대응 없음"};
function icons(){ if(window.lucide) lucide.createIcons(); }
function el(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function showError(id,message){$(id).textContent=message;$(id).hidden=!message;}
function toast(text){$("toast").textContent=text;$("toast").hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$("toast").hidden=true,4200);}
function showScreen(name){for(const key of ["upload","progress","explore"])$(key+"-screen").hidden=key!==name;if(name==="explore")requestAnimationFrame(()=>state.cy?.resize());}
async function api(path,options){const response=await fetch(path,options);if(!response.ok){let data;try{data=await response.json();}catch{data={};}throw new Error(typeof data.detail==="string"?data.detail:`요청 실패 (${response.status})`);}return response.json();}
function stopPolling(){clearTimeout(state.poll);clearInterval(state.timer);state.poll=null;state.timer=null;}
function formatTime(seconds){return `${Math.floor(seconds/60).toString().padStart(2,"0")}:${Math.floor(seconds%60).toString().padStart(2,"0")}`;}
function chooseFile(kind,file){
  if(!file)return;
  if(!/\.pdf$/i.test(file.name)){showError("upload-error","PDF 파일을 선택해 주세요.");return;}
  if(file.size>256*1024*1024){showError("upload-error","파일당 최대 용량은 256 MiB입니다.");return;}
  state.files[kind]=file;$(kind+"-name").textContent=file.name;$(kind+"-drop").classList.add("has-file");
  document.querySelector(`[data-remove="${kind}"]`).hidden=false;
  $("generate").disabled=!state.files.paper;showError("upload-error","");
}
for(const kind of ["textbook","paper"]){
  $(kind+"-file").addEventListener("change",e=>chooseFile(kind,e.target.files[0]));
  const zone=$(kind+"-drop");
  for(const name of ["dragenter","dragover"])zone.addEventListener(name,e=>{e.preventDefault();zone.classList.add("dragover");});
  for(const name of ["dragleave","drop"])zone.addEventListener(name,e=>{e.preventDefault();zone.classList.remove("dragover");});
  zone.addEventListener("drop",e=>chooseFile(kind,e.dataTransfer.files[0]));
}
document.querySelectorAll("[data-remove]").forEach(button=>button.addEventListener("click",e=>{
  e.preventDefault();const kind=button.dataset.remove;delete state.files[kind];$(kind+"-file").value="";
  $(kind+"-name").textContent="파일 선택 또는 드래그";$(kind+"-drop").classList.remove("has-file");button.hidden=true;$("generate").disabled=!state.files.paper;
}));
// Native required file inputs do not reflect files supplied by drag-and-drop.
$("upload-form").noValidate=true;
$("upload-form").addEventListener("submit",async e=>{
  e.preventDefault();if(!state.files.paper)return;
  for(const id of ["seed-limit","scope-units"]){if(!$(id).checkValidity()){$(id).reportValidity();return;}}
  $("generate").disabled=true;$("generate").setAttribute("aria-busy","true");$("generate-label").textContent="PDF 업로드 중…";showError("upload-error","");
  const data=new FormData();for(const key of ["paper","textbook"])if(state.files[key])data.append(key,state.files[key]);
  data.append("seed_limit",$("seed-limit").value);data.append("scope_units",$("scope-units").value);
  data.append("knowledge_provider",$("upload-provider").value);
  try{const result=await api("/api/runs",{method:"POST",body:data});
    await openRun({run_id:result.run_id,paper_name:state.files.paper.name,textbook_name:state.files.textbook?.name||"교과서 미제공"});
  }catch(err){showError("upload-error",err.message);}finally{$("generate").disabled=!state.files.paper;$("generate").setAttribute("aria-busy","false");$("generate-label").textContent="Knowledge Graph 생성";}
});
async function loadHistory(){
  const list=$("history-list");list.replaceChildren();
  try{const {runs}=await api("/api/runs");if(!runs.length)list.append(el("p","아직 분석한 문서가 없습니다.","history-empty"));
    for(const run of runs){const row=el("div",undefined,"history-item");const text=el("div",undefined,"history-text");text.append(el("strong",run.paper_name),el("small",run.textbook_name));
      const button=el("button",run.status==="complete"?"열기":"상태 확인","secondary");button.onclick=()=>openRun(run);
      row.append(text,el("span",statusNames[run.status]||run.status,"history-status"),button);list.append(row);}
  }catch(err){list.append(el("p",err.message,"error"));}
}
function resetFilters(){state.mode="integrated";state.target=null;$("purpose").value="overview";$("limit").value=20;$("min-score").value=0;$("limit-value").value=20;$("score-value").value=0;$("search").value="";$("layout").value="overview";$("clear-target").hidden=true;
  document.querySelectorAll(".check-list input").forEach(e=>e.checked=true);document.querySelectorAll("[data-mode]").forEach(e=>{e.classList.toggle("active",e.dataset.mode===state.mode);e.setAttribute("aria-pressed",String(e.dataset.mode===state.mode));});}
async function openRun(info){
  stopPolling();state.request++;state.selection++;state.run=info.run_id;state.runInfo=info;state.view=null;resetFilters();
  resetLearning();
  const url=new URL(location.href);url.searchParams.set("run",info.run_id);historyReplace(url);
  showScreen("progress");$("progress-title").textContent="지식을 구조화하고 있습니다.";$("progress-documents").textContent=`${info.paper_name||"Paper.pdf"} / ${info.textbook_name||"Textbook.pdf"}`;
  showError("pipeline-error","");$("retry-status").hidden=true;state.started=Date.now();
  state.timer=setInterval(()=>$("elapsed").textContent=formatTime((Date.now()-state.started)/1000),1000);
  await pollStatus(info.run_id);
}
function historyReplace(url){window.history.replaceState(null,"",url);}
async function pollStatus(run){
  if(run!==state.run)return;
  try{const data=await api(`/api/runs/${run}`);if(run!==state.run)return;
    if(data.elapsed_seconds!==undefined)state.started=Math.min(state.started,Date.now()-data.elapsed_seconds*1000);
    $("elapsed").textContent=formatTime((Date.now()-state.started)/1000);
    const groups=data.execution_mode==='native_whole_document'?[
      ['논문 전체 구조 확인',['fresh_pdf_structure']],['논문 전체 지식 분석',['fresh_paper_D']],
      ['교과서 배경 지식 확인',['prepared_background','shared_textbook_and_E','initial_map_background','independent_textbooks','library_catalog','book_relevance']],['원리·과정의 설명 범위 검토',['textbook_foundations','targeted_background_repair','background_explanation_precision','document_flow']],
      ['논문 뒷받침 문장 확인',['paper_support']],['배경 탐색 연결',['local_question_preparation']],['읽기 지도 완료',['complete']]]:stageGroups;
    let current=groups.findIndex(g=>g[1].includes(data.stage));if((data.stage||'').startsWith('textbook_'))current=2;if(current<0)current=0;if(data.status==="complete")current=groups.length;
    $("stages").replaceChildren();groups.forEach(([name,stages],i)=>{
      const row=el("li",undefined,i<current?"done":i===current?"active":"");row.append(el("span",i<current?"✓":String(i+1),"stage-symbol"),el("span",name));
      const times=(data.stages||[]).filter(s=>stages.includes(s.stage));if(times.length)row.append(el("span",`${times.reduce((sum,s)=>sum+s.seconds,0).toFixed(1)}s`,"stage-duration"));$("stages").append(row);
    });
    $("stage-label").textContent=data.status==="queued"?"분석 대기 중":current===groups.length?"분석 완료":groups[current][0];$("progress-bar").style.width=`${current/groups.length*100}%`;
    if(data.inference_progress){const p=data.inference_progress;$("stage-label").textContent+=` · ${p.stage==="entity"?"개념":"관계"} 배치 ${p.done}/${p.total}`;}
    if(data.analysis_progress){const p=data.analysis_progress;$("stage-label").textContent+=` · ${p.stage||"Qwen"}${Number.isInteger(p.done)?` ${p.done}/${p.total}`:""}${Number.isInteger(p.valid)?` · 성공 ${p.valid} · 실패 ${p.failed} · 대기 ${p.pending}`:""}${p.status==="blocked"?" · 반복 실패로 중단":""}`;}
    if(data.status==="complete"){stopPolling();await openGraph(run);return;}
    if(["failed","interrupted"].includes(data.status)){stopPolling();$("progress-title").textContent="분석을 완료하지 못했습니다.";showError("pipeline-error",data.error||"서버가 중단되었습니다. 새 분석으로 다시 시도해 주세요.");return;}
    state.poll=setTimeout(()=>pollStatus(run),1800);
  }catch(err){if(run!==state.run)return;stopPolling();showError("pipeline-error",err.message+" · 연결을 확인한 뒤 상태를 다시 확인해 주세요.");$("retry-status").hidden=false;}
}
$("retry-status").onclick=()=>openRun(state.runInfo);
async function openGraph(run){
  showScreen("explore");$("graph-title").textContent=(state.runInfo.paper_name||"Paper").replace(/\.pdf$/i,"");$("graph-documents").textContent=`${state.runInfo.textbook_name||"Textbook"} / ${state.runInfo.paper_name||"Paper"}`;
  $("downloads").replaceChildren();for(const name of ["base_nodes.csv","base_edges.csv","paper_nodes.csv","paper_edges.csv","alignments.csv","evidence.csv","run_manifest.json"]){const a=el("a",name);a.href=`/api/runs/${run}/files/${name}`;a.download=name;$("downloads").append(a);}
  await refreshView();
  await loadLearning();
  try{const manifest=await api(`/api/runs/${run}/files/run_manifest.json`);if(run!==state.run)return;
    const note=manifest.metadata||{};$("manifest-notes").textContent=`실행: ${manifest.execution_mode} · 범위 검색: ${note.scope_method||"기존 결과 가져오기"} · Schema ${manifest.schema_version}`;
    if(note.scope_method==="no_lexical_overlap_sequential_sample_not_relevance")toast("검색 어휘가 겹치지 않아 교과서를 순차 표본 추출했습니다. 관심 범위가 아닐 수 있습니다.");
  }catch(err){toast(err.message);}
}
function selectedValues(id){return [...$(id).querySelectorAll("input:checked")].map(e=>e.value);}
async function refreshView(){
  if(!state.run||$("explore-screen").hidden)return;
  const params=new URLSearchParams({mode:state.mode,purpose:$("purpose").value,limit:$("limit").value,min_score:$("min-score").value,depth:$("depth").value});
  if(state.target)params.set("target",state.target);
  if(learningState.objective)params.set("objective",learningState.objective);
  const ontology=selectedValues("ontology-filters"),relations=selectedValues("relation-filters");
  if(ontology.length)params.set("ontology",ontology.join(","));if(relations.length)params.set("relations",relations.join(","));
  const query=params.toString()+"|"+ontology.length+"|"+relations.length;
  if(state.viewInFlight){state.queuedView=state.pendingQuery!==query||state.pendingRun!==state.run;return;}
  state.viewInFlight=true;state.queuedView=false;state.pendingQuery=query;state.pendingRun=state.run;const requestedRun=state.run;
  const token=++state.request;state.viewController?.abort();state.viewController=new AbortController();state.selection++;$("inspector").hidden=true;$("graph-loading").hidden=Boolean(state.cy?.nodes().length);$("view-status").textContent="";
  try{const view=await api(`/api/runs/${requestedRun}/view?${params}`,{signal:state.viewController.signal});if(token!==state.request||requestedRun!==state.run||view.mode!==state.mode)return;
    // API empty lists mean no filter; enforce an explicit unchecked-all state locally.
    if(!ontology.length){view.nodes=[];view.edges=[];view.alignments=[];view.organization_edges=[];view.displayed_nodes=0;}
    if(!relations.length){view.edges=[];view.alignments=[];view.organization_edges=[];}
    state.appliedLimit=Number(params.get("limit"));state.view=view;renderGraph();$("graph-counts").textContent=`표시 ${view.nodes.length} / 저장 ${view.total_nodes} 개념 · ${view.edges.length+view.alignments.length} 관계`;
    $("view-status").textContent=state.target?"선택 개념의 선행 후보 범위":"선행관계: 검토 전 가설";
    if(typeof updateGraphDisplay==="function")updateGraphDisplay();
  }catch(err){if(token===state.request&&err.name!=="AbortError"){$("view-status").textContent=err.message;toast(err.message);}}
  finally{state.viewInFlight=false;if(token===state.request)$("graph-loading").hidden=true;if(state.queuedView){state.queuedView=false;refreshView();}}
}
let debounce,lastViewRequest=0;
function scheduleView(){if(debounce)return;debounce=setTimeout(()=>{debounce=null;lastViewRequest=performance.now();refreshView();},Math.max(0,250-(performance.now()-lastViewRequest)));}
function edgeColor(family){return {explanation:"#b2823d",prerequisite:"#43836e",definition:"#c19138",context:"#bdc6be",semantic:"#657f9a",alignment:"#9877c2"}[family]||"#9baba0";}
function graphElements(view){
  const matched=new Set(view.matched_node_ids||view.alignments.filter(a=>a.alignment_type==="LEXICAL_MATCH_CANDIDATE").flatMap(a=>[a.base_node_id,a.paper_node_id]));
  const elements=view.nodes.map(n=>({data:{...n,id:n.node_id,color:matched.has(n.node_id)?"#9877c2":n.source==="base"?"#5188bb":"#d87a8a",size:32+62*Math.log1p(9*(n.overview_importance??n.importance_score)/100)/Math.log(10),shape:n.ontology_class==="MethodConcept"?"diamond":n.ontology_class==="MetricConcept"?"hexagon":"ellipse"}}));
  const addEdge=(e,alignment=false)=>{
    let source=e.source_node_id||e.base_node_id,target=e.target_node_id||e.paper_node_id;
    if(e.direction==="paper_to_base")[source,target]=[target,source];
    const type=e.relation_type||e.alignment_type,family=e.relation_family||(type==="LEXICAL_MATCH_CANDIDATE"?"alignment":"prerequisite");
    elements.push({data:{...e,id:e.edge_id||e.alignment_id,source,target,type,family,color:edgeColor(family),arrow:alignment?(e.direction!=="undirected"?"triangle":"none"):(e.directed?"triangle":"none"),width:family==="prerequisite"?1+4*Math.max(0,e.score||0):1+Math.min(2,Math.log1p(e.support_count||1)*.55),dash:family==="definition"||family==="alignment"?"dashed":family==="context"?"dotted":"solid"}});
  };view.edges.forEach(e=>addEdge(e));(view.organization_edges||[]).forEach(e=>addEdge(e));view.alignments.forEach(e=>addEdge(e,true));
  return elements;
}
function renderGraph(){
  const view=state.view;if(state.cy)state.cy.destroy();
  state.cy=cytoscape({container:$("graph"),elements:graphElements(view),minZoom:.12,maxZoom:3,userZoomingEnabled:false,wheelSensitivity:.15,layout:{name:"preset"},style:[
    {selector:"node",style:{"width":"data(size)","height":"data(size)","shape":"data(shape)","background-color":"data(color)","border-color":"#ffffff","border-width":2,"label":"data(label)","color":"#263a33","font-size":21,"font-family":"Segoe UI, Malgun Gothic, sans-serif","font-weight":500,"text-valign":"bottom","text-margin-y":9,"text-wrap":"wrap","text-max-width":155,"text-background-color":"#fcfdfb","text-background-opacity":.92,"text-background-padding":3,"overlay-opacity":0}},
    {selector:"edge",style:{"width":"data(width)","line-color":"data(color)","target-arrow-color":"data(color)","target-arrow-shape":"data(arrow)","arrow-scale":.9,"curve-style":"bezier","control-point-step-size":32,"opacity":.65,"line-style":"data(dash)","overlay-opacity":0}},
    {selector:".faded",style:{opacity:.1,"text-opacity":.15}},
    {selector:".focused",style:{"border-color":"#244b3d","border-width":4}},
    {selector:"edge:selected",style:{"line-color":"#233f33","target-arrow-color":"#233f33","opacity":1,"width":4}},
    {selector:"node:selected",style:{"border-color":"#244b3d","border-width":4}}
  ]});
  layoutGraph();$("graph-empty").hidden=!!view.nodes.length;
  state.cy.on("mouseover","node",event=>{const n=event.target;state.cy.elements().addClass("faded");n.closedNeighborhood().removeClass("faded");});
  state.cy.on("mouseout","node",()=>state.cy.elements().removeClass("faded"));
  state.cy.on("tap","node,edge",event=>inspect(event.target));
  state.cy.on("tap",event=>{if(event.target===state.cy){state.selection++;$("inspector").hidden=true;}});
  applySearch();
}
function layoutGraph(){
  const cy=state.cy;if(!cy||!cy.nodes().length)return;
  if($("layout").value==="network")cy.layout({name:"cose",animate:false,nodeRepulsion:()=>150000,idealEdgeLength:()=>180,nodeOverlap:40,componentSpacing:160,fit:true,padding:85}).run();
  else{
    const groups=new Map();cy.nodes().forEach(n=>{const key=n.data("layer")===null?"isolated":n.data("layer");if(!groups.has(key))groups.set(key,[]);groups.get(key).push(n);});
    let x=0;const keys=[...groups.keys()].sort((a,b)=>a==="isolated"?1:b==="isolated"?-1:a-b);
    const maxRows=Math.max(3,Math.ceil(Math.sqrt(cy.nodes().length*1.1)));
    for(const key of keys){const nodes=groups.get(key).sort((a,b)=>b.data("importance_score")-a.data("importance_score"));const rows=Math.min(maxRows,nodes.length),columns=Math.ceil(nodes.length/rows);
      nodes.forEach((n,i)=>n.position({x:x+Math.floor(i/rows)*210+(i%2)*22,y:((i%rows)-(rows-1)/2)*175}));x+=columns*210+80;
    }cy.fit(undefined,85);
  }
}
function applySearch(){if(!state.cy)return;const q=$("search").value.trim().toLocaleLowerCase();state.cy.elements().removeClass("faded focused");if(!q)return;
  const matches=state.cy.nodes().filter(n=>n.data("label").toLocaleLowerCase().includes(q));state.cy.elements().addClass("faded");matches.closedNeighborhood().removeClass("faded");matches.addClass("focused");$("view-status").textContent=`검색 결과 ${matches.length}개`;}
function detailLine(dl,title,text){dl.append(el("dt",title),el("dd",String(text??"미제공")));}
async function inspect(item){
  const token=++state.selection,data=item.data(),node=item.isNode(),body=$("inspector-body");body.replaceChildren();$("inspector").hidden=false;
  $("inspector-kind").textContent=node?(data.source==="base"?"BASE CONCEPT":"PAPER CONCEPT"):"RELATION EVIDENCE";
  body.append(el("h2",node?data.label:relationNames[data.type]||data.type));
  if(!node)body.append(el("p",`${item.source().data("label")} ${data.arrow==="none"?"↔":"→"} ${item.target().data("label")}`));
  const dl=el("dl");body.append(dl);
  if(node){detailLine(dl,"개념 유형",ontologyNames[data.ontology_class]||data.ontology_class);detailLine(dl,"모델 유형",data.model_types);detailLine(dl,"Seed 연관도",Number(data.importance_score).toFixed(1)+" / 100");detailLine(dl,"등장 문장",data.sentence_count);detailLine(dl,"사전 대조",dictionaryNames[data.dictionary_status]||data.dictionary_status||"없음");
    if(data.definition_text)body.append(el("p",data.definition_text));
    const button=el("button","이 개념의 선행 후보 보기","primary");button.onclick=()=>{state.target=data.id;$("clear-target").hidden=false;$("clear-target").querySelector("span").textContent=data.label;refreshView();};body.append(button);
  }else{detailLine(dl,"종류",data.type);detailLine(dl,"점수",data.score===null?"모델 점수 미제공":Number(data.score).toFixed(4));detailLine(dl,"점수 기준",data.score_kind);detailLine(dl,"근거 수",data.support_count);detailLine(dl,"방법",data.method);detailLine(dl,"검토 상태",data.status);
    body.append(el("p",data.family==="prerequisite"?"참조 비대칭성에서 얻은 선행 후보입니다. 인과관계나 교육적 학습 순서의 검증 결과가 아닙니다.":data.family==="alignment"?"정규화한 표기가 같은 대응 후보입니다. 의미나 용도가 같다는 뜻은 아닙니다.":data.family==="context"?"같은 문장에 등장한 관계입니다. 선행관계나 의미 방향을 뜻하지 않습니다.":"정의 참조와 모델이 예측한 의미 관계는 선행관계와 다릅니다.","caution"));
  }
  body.append(el("h3","근거 문장"));const evidenceBox=el("div","불러오는 중…");body.append(evidenceBox);
  try{const result=data.evidence_records?{evidence:data.evidence_records}:await api(`/api/runs/${state.run}/evidence/${encodeURIComponent(data.id)}`);if(token!==state.selection)return;
    let page=0;const size=8;function render(){evidenceBox.replaceChildren();const records=result.evidence;
      for(const record of records.slice(page*size,(page+1)*size)){const entry=el("div",undefined,"evidence-item");entry.append(el("small",`${record.source==="base"?"교과서":"논문"} · ${record.pdf_page?"PDF p. "+record.pdf_page:"원문 페이지 미기록"} · ${record.kind}`),el("p",record.text));evidenceBox.append(entry);}
      if(!records.length)evidenceBox.append(el("p","기록된 근거가 없습니다."));
      if(records.length>size){const nav=el("div",undefined,"evidence-pagination"),prev=el("button","이전","secondary"),next=el("button","다음","secondary");prev.disabled=page===0;next.disabled=(page+1)*size>=records.length;prev.onclick=()=>{page--;render();};next.onclick=()=>{page++;render();};nav.append(prev,el("span",`${page+1} / ${Math.ceil(records.length/size)}`),next);evidenceBox.append(nav);}}
    render();
  }catch(err){if(token===state.selection)evidenceBox.textContent=err.message;}
}
document.querySelectorAll("[data-mode]").forEach(button=>button.onclick=()=>{state.mode=button.dataset.mode;state.target=null;$("clear-target").hidden=true;
  document.querySelectorAll("[data-mode]").forEach(b=>{b.classList.toggle("active",b===button);b.setAttribute("aria-pressed",String(b===button));});refreshView();});
$("purpose").onchange=refreshView;$("depth").onchange=()=>{if($("depth").checkValidity())refreshView();else $("depth").reportValidity();};
for(const [id,out] of [["limit","limit-value"],["min-score","score-value"]])$(id).oninput=()=>{$(out).value=$(id).value;scheduleView();};
$("toggle-controls").onclick=()=>{$("controls").hidden=!$("controls").hidden;$("toggle-controls").setAttribute("aria-expanded",String(!$("controls").hidden));state.cy?.resize();};
$("layout").onchange=layoutGraph;$("search").oninput=applySearch;$("fit").onclick=()=>state.cy?.fit(undefined,85);
function zoom(factor){const cy=state.cy;if(cy)cy.zoom({level:Math.min(3,Math.max(.12,cy.zoom()*factor)),renderedPosition:{x:cy.width()/2,y:cy.height()/2}});}
$("zoom-in").onclick=()=>zoom(1.2);$("zoom-out").onclick=()=>zoom(1/1.2);
$("graph").addEventListener("wheel",e=>{if(!state.cy)return;e.preventDefault();if(e.ctrlKey){const bounds=$("graph").getBoundingClientRect();state.cy.zoom({level:Math.min(3,Math.max(.12,state.cy.zoom()*Math.exp(-e.deltaY*.008))),renderedPosition:{x:e.clientX-bounds.left,y:e.clientY-bounds.top}});}else state.cy.panBy({x:-(e.shiftKey&&!e.deltaX?e.deltaY:e.deltaX),y:e.shiftKey&&!e.deltaX?0:-e.deltaY});},{passive:false});
// Cytoscape handles touch panning; enable its built-in two-finger pinch zoom for touch only.
$("graph").addEventListener("touchstart",()=>state.cy?.userZoomingEnabled(true),{passive:true});
$("graph").addEventListener("touchend",()=>state.cy?.userZoomingEnabled(false),{passive:true});
let graphWidth=0,resizeTimer;
new ResizeObserver(entries=>{const width=entries[0].contentRect.width;if(width>0&&width!==graphWidth){graphWidth=width;clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(state.cy){state.cy.resize();if(typeof requestBands==="function")requestBands();}},120);}}).observe($("graph"));
$("clear-target").onclick=()=>{state.target=null;$("clear-target").hidden=true;refreshView();};
$("close-inspector").onclick=()=>{state.selection++;$("inspector").hidden=true;};
document.addEventListener("keydown",e=>{if(e.key==="Escape"){$("inspector").hidden=true;state.selection++;}});
$("export-png").onclick=()=>{if(!state.cy?.nodes().length)return;const link=el("a");link.download="GraphANCHOR-"+state.mode+".png";link.href=state.cy.png({full:true,scale:2,bg:"#fcfdfb",maxWidth:7000,maxHeight:7000});link.click();};
function toUpload(){stopPolling();state.request++;state.selection++;state.run=null;state.target=null;resetLearning();historyReplace(new URL(location.pathname,location.origin));showScreen("upload");loadHistory();}
$("new-run").onclick=toUpload;$("background").onclick=toUpload;
async function boot(){icons();try{state.schema=await api("/api/schema");$("connection").textContent="로컬 파이프라인 연결됨";
  let capabilities={llm_configured:false};try{capabilities=await api("/api/learning-capabilities");}catch{learningState.enabled=false;$("learning-panel").hidden=true;}
  for(const id of ["learning-provider","upload-provider"])$(id).querySelector('[value="llm"]').disabled=!capabilities.llm_configured;
  for(const [id,values,names] of [["ontology-filters",state.schema.ontology_classes,ontologyNames],["relation-filters",Object.keys(state.schema.relations),relationNames]]){
    for(const value of values){const label=el("label"),input=el("input");input.type="checkbox";input.value=value;input.checked=true;input.onchange=refreshView;label.append(input,document.createTextNode(names[value]||value));$(id).append(label);}}
  await loadHistory();const run=new URL(location.href).searchParams.get("run");if(run){const data=await api("/api/runs");await openRun(data.runs.find(r=>r.run_id===run)||{run_id:run});}
  if(!window.cytoscape)throw new Error("Cytoscape.js 파일을 불러오지 못했습니다.");
}catch(err){$("connection").textContent="연결 확인 필요";$("connection").classList.add("offline");showError("upload-error",err.message);}}
// Deferred extensions install their state and wrappers before initialization.
if(document.readyState==='complete')boot();
else document.addEventListener('DOMContentLoaded',()=>boot(),{once:true});
