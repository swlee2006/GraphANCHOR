"use strict";

const sourceUI={run:null,result:null,request:0,graphs:new Map(),cache:new Map(),mode:"sources",baseTarget:"",paperTarget:"",anchor:"",intersection:"",intersectionStage:2};
const sourceSummary=el("section",undefined,"comparison-summary");sourceSummary.id="comparison-summary";compare.before(sourceSummary);
limit.min="2";limit.max="20";limit.step="1";limit.value="4";limitOutput.value="4";
limit.setAttribute("aria-label","각 자료의 표시 명제 수");scopeLabel.querySelector("span").textContent="각 자료 표시 명제";
document.querySelector(".focus-caution").textContent="화살표는 원문 명제 내부의 참여 역할을 나타냅니다. 교육적 선행 순서는 아닙니다.";
for(const source of ["base","paper"]){
  const pane=$("focus-"+source).parentElement;
  pane.querySelector("h2").textContent=source==="base"?"Base KG · 교과서 명제":"Paper KG · 논문 명제";
}
const sourceNotice=el("p",undefined,"source-comparison-status");sourceNotice.id="source-comparison-status";compare.before(sourceNotice);
const intersectionPane=el("section",undefined,"focus-pane source-intersection-pane");intersectionPane.hidden=true;
const intersectionHeader=el("header"),intersectionFit=el("button",undefined,"icon-button"),intersectionFitIcon=el("i");
intersectionFitIcon.dataset.lucide="scan";intersectionFit.append(intersectionFitIcon);intersectionFit.title="교집합 전체 보기";intersectionFit.setAttribute("aria-label",intersectionFit.title);
intersectionHeader.append(el("h2","명제 교집합 · 공통 참여 구조"),intersectionFit);
const intersectionStatus=el("p",undefined,"comparison-caution");intersectionStatus.id="source-intersection-status";
const intersectionCanvas=el("div",undefined,"focus-canvas");intersectionCanvas.id="source-intersection-graph";
intersectionPane.append(intersectionHeader,intersectionStatus,intersectionCanvas);compare.insertBefore(intersectionPane,$("focus-paper").parentElement);
let intersectionGraph=null,intersectionGraphKey="";

function currentIntersection(){return sourceUI.result?.intersections?.find(p=>p.intersection_id===sourceUI.intersection);}
async function selectIntersection(id){
  const pair=sourceUI.result.intersections.find(p=>p.intersection_id===id);if(!pair)return;
  sourceUI.intersection=id;sourceUI.mode="intersection";sourceUI.baseTarget=pair.base_event_id;sourceUI.paperTarget=pair.paper_event_id;
  await loadSourceComparison();
}

function renderIntersectionGraph(){
  const pair=currentIntersection(),active=sourceUI.mode==="intersection"&&!!pair;
  intersectionPane.hidden=!active;compare.classList.toggle("with-intersection",active);
  if(!active){intersectionGraph?.destroy();intersectionGraph=null;intersectionGraphKey="";return;}
  const labels={shared_role_structure_candidate:"공통 술어·역할 구조 후보 · 의미 동치는 미검증",shared_structure_different_modifiers:"술어·역할은 공통이나 부정·수식·조건이 다름",shared_concepts_only:"공통 개념만 확인 · 동일 관계로 합치지 않음"};
  intersectionStatus.textContent=labels[pair.kind];
  const stage=Math.min(sourceUI.intersectionStage,2),key=pair.intersection_id+":"+stage;
  if(intersectionGraph&&intersectionGraphKey===key){intersectionGraph.resize();return;}
  intersectionGraph?.destroy();intersectionGraphKey=key;
  const nodes=pair.shared_concepts.map(c=>({data:{id:c.concept_id,label:c.label,kind:"concept",source:"both",size:42,color:"#9877c2"}})),edges=[];
  if(stage===2)for(const source of ["base","paper"]){
    const event=sourceUI.result.sources[source].events.find(e=>e.event_id===pair[source+"_event_id"]);
    const eid="intersection:"+event.event_id;
    const predicate=[{start:event.predicate.start,text:event.predicate.text},...event.arguments.filter(a=>["ARGM-NEG","ARGM-MOD"].includes(a.role))].sort((a,b)=>a.start-b.start).map(a=>a.text).join(" ");
    nodes.push({data:{id:eid,label:(source==="base"?"B · ":"P · ")+predicate,kind:"event",source,event_id:event.event_id,color:source==="base"?"#d4e6f3":"#f1d5dd"}});
    event.arguments.forEach((argument,index)=>{
      if(argument.role.startsWith("ARGM"))return;
      for(const cid of argument.concept_ids.filter(c=>pair.shared_concept_ids.includes(c))){
        const incoming=["ARG0","DEFINED"].includes(argument.role);
        edges.push({data:{id:eid+":"+index+":"+cid,kind:"argument",source:incoming?cid:eid,target:incoming?eid:cid,event_id:event.event_id,
          label:["ARG0","ARG1"].includes(argument.role)?"":argument.role,color:source==="base"?"#3979af":"#ad4962"}});
      }
    });
  }
  intersectionGraph=cytoscape({container:intersectionCanvas,elements:[...nodes,...edges],style:[...sourceStyles(),
    {selector:'node[kind="event"]',style:{"background-color":"data(color)"}},
    {selector:"edge",style:{"line-color":"data(color)","target-arrow-color":"data(color)",width:2.2}}],layout:{name:"preset"},minZoom:.15,maxZoom:3,userZoomingEnabled:false});
  arrangeDirectedConcepts(intersectionGraph,false);packSourceComponents(intersectionGraph);fitSource(intersectionGraph);installGraphBounds(intersectionGraph);
  intersectionGraph.on("tap",'node[kind="event"]',event=>inspectSourceEvent(event.target.data("source"),event.target.data("event_id"),event.target,event));
  intersectionFit.onclick=()=>fitSource(intersectionGraph,false);
  intersectionCanvas.onwheel=event=>{event.preventDefault();const cy=intersectionGraph;if(event.ctrlKey){const rect=intersectionCanvas.getBoundingClientRect();cy.zoom({level:Math.max(.15,Math.min(3,cy.zoom()*Math.exp(-event.deltaY*.008))),renderedPosition:{x:event.clientX-rect.left,y:event.clientY-rect.top}});}else cy.panBy({x:-event.deltaX,y:-event.deltaY});};
  intersectionCanvas.ontouchstart=()=>intersectionGraph.userZoomingEnabled(true);intersectionCanvas.ontouchend=()=>intersectionGraph.userZoomingEnabled(false);
}

function sourceStyles(){return [
  {selector:"node",style:{label:"data(label)","font-family":"Segoe UI, Malgun Gothic, sans-serif","font-size":20,color:"#263a33","text-wrap":"wrap","text-max-width":125,"overlay-opacity":0}},
  {selector:'node[kind="concept"]',style:{shape:"ellipse",width:"data(size)",height:"data(size)","background-color":"data(color)","border-width":0,"text-valign":"bottom","text-margin-y":7}},
  {selector:'node[kind="event"]',style:{shape:"roundrectangle",width:"label",height:25,padding:6,"font-size":14,"text-max-width":90,"text-valign":"center","background-color":"#e3ede7","border-width":0}},
  {selector:"edge",style:{label:"data(label)","font-size":10,"text-background-color":"#fafbf8","text-background-opacity":.95,"text-background-padding":2,"curve-style":"straight","target-arrow-shape":"triangle","arrow-scale":.8,"line-color":"#8ba698","target-arrow-color":"#8ba698",width:1.6}},
  {selector:'edge[kind="context_mention"]',style:{display:"none"}},
  {selector:'edge[kind="inter_event"]',style:{"line-style":"dashed","target-arrow-shape":"none","text-opacity":0}},
  {selector:".source-dim",style:{opacity:.12,"text-opacity":.15}},
  {selector:"edge.source-selected",style:{width:3.2,"line-color":"#375e4a","target-arrow-color":"#375e4a"}},
  {selector:'node[kind="event"].source-selected',style:{"background-color":"#c2dccc"}}
];}

function packSourceComponents(cy){
  const parts=cy.elements().components().map(group=>({group,box:group.boundingBox({includeLabels:true,includeOverlays:false})}));
  if(parts.length<2)return;
  parts.sort((a,b)=>b.box.h-a.box.h||a.group.nodes()[0].id().localeCompare(b.group.nodes()[0].id()));
  let best=null;
  for(let count=1;count<=Math.min(4,parts.length);count++){
    const columns=Array.from({length:count},()=>({height:0,width:0,items:[]}));
    for(const part of parts){
      const col=columns.reduce((a,b)=>a.height<=b.height?a:b);
      col.items.push({part,y:col.height});col.height+=part.box.h+28;col.width=Math.max(col.width,part.box.w);
    }
    const width=columns.reduce((sum,c)=>sum+c.width+28,0),height=Math.max(...columns.map(c=>c.height));
    const scale=Math.min((cy.width()-56)/width,(cy.height()-56)/height);
    if(!best||scale>best.scale)best={columns,scale};
  }
  let x=0;
  cy.batch(()=>{for(const col of best.columns){
    for(const item of col.items){const dx=x-item.part.box.x1,dy=item.y-item.part.box.y1;item.part.group.nodes().forEach(node=>node.position({x:node.position("x")+dx,y:node.position("y")+dy}));}
    x+=col.width+28;
  }});
}

function fitSource(cy,readable=true){
  cy.resize();cy.fit(undefined,28);
  const minimum=innerWidth<=650?.65:.52;
  if(readable&&cy.zoom()<minimum){cy.zoom(minimum);cy.center(cy.nodes('[kind="event"]').first());}
}

function fitComparedSource(source){
  const cy=sourceUI.graphs.get(source);if(!cy||cy.destroyed()||!cy.container()?.clientWidth)return;
  if(cy.scratch('textbookMap')){fitTextbookMap(cy);return;}
  const pair=sourceUI.mode==="intersection"?currentIntersection():sourceUI.mode==="anchors"?sourceUI.result?.anchors.find(a=>a.anchor_id===sourceUI.anchor):null;
  const id=pair?.[source+"_event_id"];
  if(!id){fitSource(cy);return;}
  const frame=cy.elements().filter(e=>e.data("event_id")===id&&e.data("kind")!=="context_mention");
  if(!frame.length){fitSource(cy);return;}
  cy.resize();cy.fit(frame.union(frame.edges().connectedNodes()),32);
}

function drawSource(source,view){
  sourceUI.graphs.get(source)?.destroy();
  const elements=[...view.nodes.map(n=>({data:{...n,color:n.source==="both"?"#9877c2":n.source==="base"?"#5188bb":"#d87a8a",size:n.size||32}})),...view.edges.map(e=>({data:{...e,label:typeof readingMapEdgeLabel==="function"?readingMapEdgeLabel(e,view):e.label}}))];
  const cy=cytoscape({container:$("focus-"+source),elements,style:sourceStyles(),layout:{name:"preset"},minZoom:.15,maxZoom:3,boxSelectionEnabled:false,userZoomingEnabled:false});
  sourceUI.graphs.set(source,cy);arrangeDirectedConcepts(cy,false);packSourceComponents(cy);fitSource(cy);installGraphBounds(cy);
  cy.on("tap","node,edge[kind=\"argument\"]",event=>{
    const item=event.target;const eid=item.data("kind")==="concept"?item.data("event_ids")[0]:item.data("event_id");
    if(eid)inspectSourceEvent(source,eid,item,event);
  });
  cy.on("tap",event=>{if(event.target===cy){$("inspector").hidden=true;cy.elements().removeClass("source-dim source-selected");}});
  const container=cy.container();
  container.onwheel=event=>{event.preventDefault();if(event.ctrlKey){const box=container.getBoundingClientRect();cy.zoom({level:Math.max(.15,Math.min(3,cy.zoom()*Math.exp(-event.deltaY*.008))),renderedPosition:{x:event.clientX-box.left,y:event.clientY-box.top}});}else cy.panBy({x:-event.deltaX,y:-event.deltaY});};
  container.ontouchstart=()=>cy.userZoomingEnabled(true);container.ontouchend=()=>cy.userZoomingEnabled(false);
  container.parentElement.querySelector("button").onclick=()=>fitSource(cy,false);
}

function focusSourceEvent(source,id){
  const cy=sourceUI.graphs.get(source),view=sourceUI.result.sources[source];
  const sentence=view.claims.find(c=>c.member_event_ids.includes(id));if(!sentence)return;
  const ids=new Set(sentence.member_event_ids);cy.elements().removeClass("source-dim source-selected").addClass("source-dim");
  const group=cy.elements().filter(n=>ids.has(n.data("event_id"))&&n.data("kind")!=="context_mention");group.removeClass("source-dim").addClass("source-selected");group.edges().connectedNodes().removeClass("source-dim");
}

function openSourceMap(id){eventUI.pendingTarget=id;eventTab.click();}

function inspectSourceEvent(source,id,item=null,event=null){
  state.cy=sourceUI.graphs.get(source);
  const view=sourceUI.result.sources[source],exact=view.events.find(e=>e.event_id===id);if(!exact)return;
  focusSourceEvent(source,id);const body=$("inspector-body");body.replaceChildren();$("inspector").hidden=false;
  $("inspector-kind").textContent=source==="base"?"교과서 명제":"논문 명제";
  const node=item?.data("kind")==="concept"?item.data():null;
  body.append(el("h2",node?.label||"선택한 명제"));
  if(node){
    body.append(el("h3","정의 · 교과서 Glossary"));
    const definitions=view.definitions[node.id]||[];
    for(const definition of definitions)body.append(el("p",definition.quote),el("small","교과서 · PDF p. "+(definition.pdf_page||"?")));
    if(!definitions.length)body.append(el("p","확인된 glossary 정의가 없습니다.","comparison-caution"));
  }
  body.append(el("small",(source==="base"?"교과서":"논문")+" · PDF p. "+(exact.pdf_page||"?")),el("blockquote",exact.quote));
  const pdf=el("button",undefined,"secondary"),icon=el("i");icon.dataset.lucide="file-search";pdf.append(icon,document.createTextNode("PDF 원문 확인"));pdf.disabled=!exact.pdf_page;pdf.onclick=()=>openSourcePdf(exact);body.append(pdf);
  const sentence=view.catalog.find(c=>c.member_event_ids.includes(id));
  if(source==="paper"&&sentence.can_open_map){
    const open=el("button","이 명제의 앵커링 지도 보기","secondary");open.id="source-open-map";open.onclick=()=>openSourceMap(sentence.event_id);body.append(open);
  }
  const audit=el("details");audit.append(el("summary","사건·참여 역할·조건"),el("pre",JSON.stringify(view.events.filter(e=>sentence.member_event_ids.includes(e.event_id)),null,2)));body.append(audit);
  positionFocusInspector(item||sourceUI.graphs.get(source).getElementById(id),event);icons();
}

async function selectAnchor(id){
  const anchor=sourceUI.result.anchors.find(a=>a.anchor_id===id);if(!anchor)return;
  sourceUI.anchor=id;sourceUI.mode="anchors";sourceUI.baseTarget=anchor.base_event_id;sourceUI.paperTarget=anchor.paper_event_id;
  $("inspector").hidden=true;await loadSourceComparison();
}

function renderSourceSummary(){
  const value=sourceUI.result,s=value.summary;sourceSummary.replaceChildren();
  const header=el("header");header.append(el("h2","출처별 명제 구조와 앵커링"));const controls=el("div",undefined,"segmented");
  for(const [mode,label] of [["sources","자료별 명제"],["anchors","앵커링 비교"],["intersection","명제 교집합"]]){
    const button=el("button",label);button.dataset.sourceMode=mode;button.setAttribute("aria-pressed",String(sourceUI.mode===mode));button.classList.toggle("active",sourceUI.mode===mode);
    button.onclick=()=>{
      sourceUI.mode=mode;
      if(mode==="anchors"&&value.anchors.length)selectAnchor(value.anchors.some(a=>a.anchor_id===sourceUI.anchor)?sourceUI.anchor:value.anchors[0].anchor_id);
      else if(mode==="intersection"&&value.intersections?.length)selectIntersection(value.intersections.some(p=>p.intersection_id===sourceUI.intersection)?sourceUI.intersection:value.intersections[0].intersection_id);
      else renderSourceSummary();
    };controls.append(button);
  }
  header.append(controls);sourceSummary.append(header);
  const metrics=el("dl",undefined,"comparison-metrics");
  for(const [title,count,detail] of [["교과서 명제",s.base_sentences,"선택된 교과서 범위"],["논문 명제",s.paper_sentences,"표시 예산과 별개의 전체 후보"],["배경 후보가 연결된 논문 명제",s.anchored_paper_sentences,"필요성·충분성은 미검증"],["교과서–논문 명제 대응",s.anchor_pairs,"문장 쌍 · 하위 사건 대응 보존"]]){
    const group=el("div");group.append(el("dt",title),el("dd",String(count)),el("small",detail));metrics.append(group);
  }
  sourceSummary.append(metrics,el("p","원문 명제마다 참여 개념과 술어를 연결합니다. 기본 표시는 여러 페이지에 분산하며, 전체 목록에서 다른 명제를 선택할 수 있습니다. 배경 후보 미발견도 그대로 남깁니다.","comparison-caution"));
  const vocabulary=value.vocabulary;
  if(vocabulary){
    const overlap=el("details");overlap.id="source-vocabulary-overlap";
    overlap.append(el("summary","개념 표기 교집합 · "+vocabulary.common_count+"개 (기존 PURE 추출 기준)"),
      el("p","교과서 "+vocabulary.base_count+"개 · 논문 "+vocabulary.paper_count+"개 · 논문 표기 중 공통 "+(vocabulary.paper_shared_ratio===null?"미산출":(100*vocabulary.paper_shared_ratio).toFixed(1)+"%")),
      el("p",vocabulary.common.map(n=>n.label).join(" · ")||"공통 표기 미발견"),
      el("small","선택 교과서 범위 기준의 표기 겹침입니다. 명제의 의미적 교집합, 학생 숙련도나 읽기 가능 점수는 아닙니다."));sourceSummary.append(overlap);
  }
  if(sourceUI.mode==="intersection"){
    const pairs=value.intersections||[],picker=el("select");picker.id="source-intersection-picker";picker.setAttribute("aria-label","명제 교집합 후보");
    for(const pair of pairs){const option=el("option",pair.shared_concepts.map(c=>c.label).join(" · ")+" | B p. "+pair.base_page+" / P p. "+pair.paper_page);option.value=pair.intersection_id;picker.append(option);}
    picker.value=sourceUI.intersection;picker.onchange=()=>selectIntersection(picker.value);sourceSummary.append(picker);
    const pair=currentIntersection();
    if(pair){
      const stages=el("div",undefined,"segmented intersection-stages");
      for(const [stage,label] of [[1,"공통 개념"],[2,"관계 비교"],[3,"원문 대조"]]){
        const button=el("button",label);button.dataset.intersectionStage=stage;button.setAttribute("aria-pressed",String(sourceUI.intersectionStage===stage));button.classList.toggle("active",sourceUI.intersectionStage===stage);button.onclick=()=>{sourceUI.intersectionStage=stage;renderSourceSummary();};stages.append(button);
      }
      sourceSummary.append(stages,el("p","중앙은 같은 개념들이 두 원문에서 어떤 역할로 참여하는지 비교한 투영입니다. 같은 술어·역할도 의미가 같거나 필수 배경이라는 판정은 아닙니다.","comparison-caution"));
      const quotes=el("details");quotes.id="source-intersection-quotes";quotes.open=sourceUI.intersectionStage===3;
      quotes.append(el("summary","양쪽 원문과 수식·역할 비교"),el("blockquote","B · "+pair.base_quote),el("blockquote","P · "+pair.paper_quote),el("pre",JSON.stringify({kind:pair.kind,role_bindings:pair.shared_role_bindings,base_modifiers:pair.base_modifiers,paper_modifiers:pair.paper_modifiers,matches:pair.matches},null,2)));sourceSummary.append(quotes);
      focusSourceEvent("base",pair.base_event_id);focusSourceEvent("paper",pair.paper_event_id);
      if(pair.map_target_event_id){const open=el("button","이 논문 명제의 지도 보기","secondary");open.id="comparison-open-map";open.onclick=()=>openSourceMap(pair.map_target_event_id);sourceSummary.append(open);}
    }else{
      for(const cy of sourceUI.graphs.values())cy.elements().removeClass("source-dim source-selected");
      sourceSummary.append(el("p","현재 구조화된 명제에서 두 개 이상의 공통 참여 개념을 가진 문장 쌍을 찾지 못했습니다.","comparison-caution"));
    }
  }else if(sourceUI.mode==="anchors"){
    const picker=el("select");picker.id="source-anchor-picker";picker.setAttribute("aria-label","교과서 논문 명제 대응 후보");
    for(const anchor of value.anchors){const option=el("option","P p. "+anchor.paper_page+" ↔ B p. "+anchor.base_page+" · "+anchor.paper_quote.slice(0,95));option.value=anchor.anchor_id;option.title=anchor.paper_quote+"\n↔\n"+anchor.base_quote;picker.append(option);}
    picker.value=sourceUI.anchor;picker.onchange=()=>selectAnchor(picker.value);sourceSummary.append(picker);
    const anchor=value.anchors.find(a=>a.anchor_id===sourceUI.anchor);
    if(anchor){
      const evidence=el("details");evidence.id="source-anchor-evidence";evidence.append(el("summary","이 연결의 원문과 분석 근거"),el("blockquote",anchor.base_quote),el("blockquote",anchor.paper_quote),el("pre",JSON.stringify(anchor.matches,null,2)));sourceSummary.append(evidence);
      const open=el("button","이 연결을 명제 지도에서 보기","secondary");open.id="comparison-open-map";open.onclick=()=>openSourceMap(anchor.paper_event_id);sourceSummary.append(open);
      focusSourceEvent("base",anchor.base_event_id);focusSourceEvent("paper",anchor.paper_event_id);
    }else sourceSummary.append(el("p","현재 기준에서 명제 간 배경 연결 후보를 찾지 못했습니다.","comparison-caution"));
  }else{
    for(const cy of sourceUI.graphs.values())cy.elements().removeClass("source-dim source-selected");
    const open=el("button","명제 지도에서 연결 확인","secondary");open.id="comparison-open-map";open.onclick=()=>eventTab.click();sourceSummary.append(open);
  }
  const audit=el("details");audit.append(el("summary","표시·앵커링 기준"),el("p","두 자료의 명제 목록은 각각 독립적으로 구성합니다. 화면은 페이지 분산 기준으로 일부 표시하며, 중요도 순위가 아닙니다. 앵커링은 저장된 원문 어휘·참여 개념·술어 대응의 후보를 사용합니다. 연결이 많다고 핵심 기여인 것은 아닙니다."));sourceSummary.append(audit);icons();
  renderIntersectionGraph();
  for(const source of ["base","paper"])fitComparedSource(source);
}

async function loadSourceComparison(){
  if(!state.run)return;const run=state.run,request=++sourceUI.request;
  $("inspector").hidden=true;
  focusKG.busy=true;$("graph-loading").hidden=false;sourceNotice.textContent="출처별 명제를 불러오는 중…";
  if(sourceUI.run!==run){sourceUI.graphs.forEach(cy=>cy.destroy());sourceUI.graphs.clear();sourceUI.cache.clear();sourceUI.result=null;sourceUI.run=run;sourceUI.baseTarget="";sourceUI.paperTarget="";sourceUI.anchor="";sourceUI.intersection="";sourceUI.mode="sources";renderIntersectionGraph();limit.value="4";limitOutput.value="4";}
  try{
    const params=new URLSearchParams({limit:limit.value,base_target:sourceUI.baseTarget,paper_target:sourceUI.paperTarget});
    if(sourceUI.reading?.run===run){for(const [key,value] of Object.entries(sourceUI.reading.params))params.set(key,value);params.set("reading","true");}
    const key=params.toString();
    if(!sourceUI.cache.has(key)){
      if(sourceUI.cache.size>=16)sourceUI.cache.delete(sourceUI.cache.keys().next().value);
      sourceUI.cache.set(key,api(`/api/runs/${run}/proposition-comparison?${params}`).catch(error=>{if(sourceUI.run===run)sourceUI.cache.delete(key);throw error;}));
    }
    const value=await sourceUI.cache.get(key);if(request!==sourceUI.request||run!==state.run||eventUI.active||propositionUI.active)return;
    compare.hidden=false;document.querySelector(".graph-stage").hidden=true;
    modes.querySelectorAll("button").forEach(button=>{const active=button.dataset.focusView==="compare";button.classList.toggle("active",active);button.setAttribute("aria-pressed",String(active));});
    if(value.status!=="complete"){
      sourceUI.graphs.forEach(cy=>cy.destroy());sourceUI.graphs.clear();sourceUI.result=null;compare.hidden=true;
      renderIntersectionGraph();
      sourceUI.cache.delete(key);sourceSummary.replaceChildren(el("p",value.status==="not_generated"?"아직 구조화된 명제 분석이 없습니다. 원문 명제 생성과 역할 분석을 먼저 실행해 주세요.":"명제 역할 분석이 진행 중입니다.","comparison-caution"));
      sourceNotice.textContent="명제 분석 상태: "+value.status;
      if(["queued","running"].includes(value.status))setTimeout(()=>{if(run===state.run&&!eventUI.active&&!propositionUI.active)loadSourceComparison();},1500);
      return;
    }
    sourceUI.result=value;focusKG.graphs.forEach(cy=>cy.destroy());focusKG.graphs.clear();
    for(const source of ["base","paper"])drawSource(source,value.sources[source]);
    state.cy=sourceUI.graphs.get("paper");
    renderSourceSummary();
    legend.querySelector(".legend-lines").replaceChildren(el("span","화살표 · 명제 내부의 참여 역할 → 술어 → 대상"),el("span","보라 · 두 출처의 공통 표기, 동일 의미는 미검증"));
    sourceNotice.textContent=(value.reading_focus?"분석된 전체 자료 · ":"")+["base","paper"].map(s=>(s==="base"?"Base":"Paper")+" 명제 "+value.sources[s].shown_sentences+" / "+value.sources[s].total_sentences+"개 표시").join(" · ");
    $("graph-counts").textContent="출처별 원문 명제 · 사건별 역할 묶음 보존";$("view-status").textContent="기본 표시: 페이지 분산, 중요도 순위 아님";
  }catch(error){if(request===sourceUI.request){sourceNotice.textContent=error.message;sourceSummary.replaceChildren(el("p","명제 비교를 불러오지 못했습니다: "+error.message));}}
  finally{if(request===sourceUI.request){focusKG.busy=false;$("graph-loading").hidden=true;}}
}
const beforeSourceRefresh=refreshView;
refreshView=async function(){
  if(state.run&&sourceUI.initialRun!==state.run){
    sourceUI.initialRun=state.run;
    if(["events","propositions","semantic","integrated","overview","pkb"].includes(new URL(location.href).searchParams.get("view")))return beforeSourceRefresh();
  }
  if(state.run&&!$("explore-screen").hidden&&!eventUI.active&&!propositionUI.active)return loadSourceComparison();
  return beforeSourceRefresh();
};
eventGenerate.addEventListener("click",()=>sourceUI.cache.clear());
$("search").oninput=()=>{const query=$("search").value.trim().toLocaleLowerCase();for(const cy of sourceUI.graphs.values()){cy.elements().removeClass("source-dim");if(query){cy.elements().addClass("source-dim");cy.nodes().filter(n=>n.data("label").toLocaleLowerCase().includes(query)).closedNeighborhood().removeClass("source-dim");}}};
$("reset-layout").onclick=()=>{for(const cy of sourceUI.graphs.values()){arrangeDirectedConcepts(cy,false);packSourceComponents(cy);fitSource(cy);}};
new ResizeObserver(()=>{for(const source of sourceUI.graphs.keys())fitComparedSource(source);if(intersectionGraph&&intersectionCanvas.clientWidth)fitSource(intersectionGraph);}).observe(compare);
