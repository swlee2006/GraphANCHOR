"use strict";

document.title = "GraphANCHOR | KG";
document.querySelector(".brand").href = "/kg";
loadLearning = async function() {};
renderReadingGuide = function() { $("reading-guide").hidden = true; };
const focusKG = {mode:"compare", graphs:new Map(), views:{}, viewCache:new Map(), run:null, request:0, busy:false};
const toolbar = document.querySelector(".graph-toolbar");
toolbar.querySelector(".segmented").classList.add("legacy-source-tabs");
const modes = el("div", undefined, "segmented focus-modes");
for (const [mode, label] of [["compare", "Base / Paper 비교"]]) {
  const button = el("button", label); button.dataset.focusView = mode;
  button.onclick = () => { focusKG.mode = mode; $("inspector").hidden = true; refreshView(); };
  modes.append(button);
}
toolbar.prepend(modes);
const scopeLabel = el("label", undefined, "focus-scope");
const limit = $("limit"), limitOutput = $("limit-value");
limit.max = "30"; limit.setAttribute("aria-label", "KG별 최대 표시 개념 수");
scopeLabel.append(el("span", "표시 개념", "focus-limit-label"), limit, limitOutput);
toolbar.append(scopeLabel, document.querySelector(".canvas-search"));
const compare = el("div", undefined, "focus-comparison"); compare.id = "focus-comparison";
document.querySelector(".graph-stage").before(compare);
for (const [source, title] of [["base", "Base KG · 교과서"], ["paper", "Paper KG · 논문"]]) {
  const panel = el("section", undefined, "focus-pane"), heading = el("header");
  const fit = el("button", undefined, "icon-button"), icon = el("i");
  fit.title = title + " 전체 보기"; fit.setAttribute("aria-label", fit.title); icon.dataset.lucide = "scan"; fit.append(icon);
  fit.onclick = () => focusKG.graphs.get(source)?.fit(undefined, 45);
  heading.append(el("h2", title), fit);
  const canvas = el("div", undefined, "focus-canvas"); canvas.id = "focus-" + source;
  panel.append(heading, canvas); compare.append(panel);
}
document.querySelector("#explore-screen").append($("inspector"));
const caution = el("p", "중앙 화살표는 선행 후보입니다. 위아래 배치는 관계 종류를 구분하며 학습 난이도나 필수성을 뜻하지 않습니다.", "focus-caution");
document.querySelector(".graph-footer").append(caution);
const legend = $("legend"); compare.after(legend);
legend.querySelector(".legend-lines").replaceChildren();
for (const [kind, text] of [["prerequisite", "중앙 · 선행 후보 →"], ["definition", "위 · 정의·설명"], ["context", "아래 · 의미·문맥 연결"], ["alignment", "점선 · 표기 대응"]]) {
  const span = el("span"); span.append(el("b", undefined, "line " + kind), document.createTextNode(text));
  legend.querySelector(".legend-lines").append(span);
}

function focusedStyles() {
  return [
    {selector:"node", style:{"width":"data(size)", "height":"data(size)", "shape":"ellipse", "border-width":0,
      "background-color":"data(color)", "label":"data(label)", "font-size":20, "font-family":"Segoe UI, Malgun Gothic, sans-serif",
      "color":"#263a33", "font-weight":600, "text-valign":"bottom", "text-margin-y":8, "text-wrap":"wrap", "text-max-width":150,
      "text-background-color":"#fafbf8", "text-background-opacity":.95, "text-background-padding":2, "overlay-opacity":0}},
    {selector:"edge", style:{"width":1.3, "line-color":"data(color)", "target-arrow-color":"data(color)", "target-arrow-shape":"data(arrow)",
      "curve-style":"bezier", "line-style":"data(dash)", "opacity":.28, "arrow-scale":.85}},
    {selector:'edge[family="prerequisite"]', style:{"width":2.4, "opacity":.85, "target-arrow-shape":"triangle"}},
    {selector:'edge[family="alignment"]', style:{"width":1.2, "opacity":.42}},
    {selector:"edge.focus-hidden", style:{"display":"none"}},
    {selector:"edge.focus-axis", style:{"width":3.2,"opacity":1}},
    {selector:".faded", style:{"opacity":.12, "text-opacity":.2}},
    {selector:"node:selected", style:{"background-blacken":.15}},
    {selector:"edge:selected", style:{"opacity":1, "width":3.5}}
  ];
}

function focusArrange(cy, view) {
  // Lanes organize evidence types, not additional prerequisite claims.
  const axes = (view.reading_axis?.node_ids || []).filter(id => cy.getElementById(id).length);
  if (!axes.length && cy.nodes().length) axes.push(cy.nodes()[0].id());
  const groupSteps = new Map((view.overview_groups || []).flatMap((g, i) => g.node_ids.map(id => [id, i])));
  const lanes = new Map();
  for (const node of cy.nodes()) {
    const axisIndex = axes.indexOf(node.id());
    let stage = axisIndex >= 0 ? axisIndex : groupSteps.get(node.id());
    if (stage === undefined) stage = Math.max(0, Number(node.data("reading_step") || 1) - 1);
    stage = Math.min(Math.max(0, axes.length - 1), stage);
    const families = new Set(node.connectedEdges().map(e => e.data("family")));
    const role = axisIndex >= 0 ? "axis" :
      families.has("definition") || families.has("explanation") || node.data("definition_text") ? "definition" :
      families.has("context") || families.has("semantic") ? "context" : "prerequisite";
    node.data("focus_role", role);
    if (role === "axis") { node.position({x:stage*350, y:0}); continue; }
    const key = stage + ":" + role, index = lanes.get(key) || 0; lanes.set(key, index+1);
    const row = Math.floor(index / 2), x = stage*350 + (index%2 ? 78 : -78);
    const y = role === "prerequisite" ? (index%2 ? 1 : -1)*(135+row*150) :
      role === "definition" ? -330-row*170 : 330+row*170;
    node.position({x, y});
  }
  // Collision resolution runs on view changes, never as a global drag response.
  const fixed = new Set(axes);
  for (let pass=0; pass<80; pass++) {
    const pairs = collisionPairs(cy,14); if (!pairs.length) break;
    for (const {a,b} of pairs) {
      const boxA=a.boundingBox({includeLabels:true,includeOverlays:false}),boxB=b.boundingBox({includeLabels:true,includeOverlays:false});
      const overlapX=Math.min(boxA.x2,boxB.x2)-Math.max(boxA.x1,boxB.x1)+14;
      const overlapY=Math.min(boxA.y2,boxB.y2)-Math.max(boxA.y1,boxB.y1)+14;
      if(overlapX<=0||overlapY<=0)continue;
      if(fixed.has(a.id())&&fixed.has(b.id())){b.position("x",b.position("x")+overlapX+1);continue;}
      const sign=a.position("y")<=b.position("y")?-1:1;
      const shareA=fixed.has(a.id())?0:fixed.has(b.id())?1:.5;
      const shareB=fixed.has(b.id())?0:fixed.has(a.id())?1:.5;
      a.position("y",a.position("y")+sign*(overlapY+1)*shareA);
      b.position("y",b.position("y")-sign*(overlapY+1)*shareB);
    }
  }
  cy.fit(undefined,55);
}

function installFocusDrag(cy) {
  let drag;
  cy.on("grab","node",event => {
    const node = event.target; drag = {node, position:{...node.position()}, neighbors:new Map()};
    for (const edge of node.connectedEdges().filter(e=>e.visible())) {
      const other = edge.source().id() === node.id() ? edge.target() : edge.source();
      if (other.id() === node.id()) continue;
      drag.neighbors.set(other.id(),{node:other,position:{...other.position()},influence:.025+.035*relationStrength(edge)});
    }
  });
  cy.on("drag","node",event => {
    if (!drag || drag.node.id() !== event.target.id()) return;
    const dx = event.target.position("x")-drag.position.x, dy = event.target.position("y")-drag.position.y;
    cy.batch(() => { for (const other of drag.neighbors.values()) {
      const factor = Math.min(other.influence,18/Math.max(1,Math.hypot(dx,dy)));
      other.node.position({x:other.position.x+dx*factor,y:other.position.y+dy*factor});
    }});
  });
  cy.on("dragfree","node",() => { drag = null; });
}

function focusEdges(cy,view){
  const axis=new Set(view.reading_axis?.node_ids||[]),edgeIds=new Set(view.reading_axis?.edge_ids||[]);
  const selected=new Set(edgeIds);
  cy.edges().filter(e=>e.data("family")==="alignment").forEach(e=>selected.add(e.id()));
  for(const node of cy.nodes()){
    const edges=[...node.connectedEdges()];
    edges.sort((a,b)=>{
      const other=e=>e.source().id()===node.id()?e.target():e.source();
      return Number(axis.has(other(b).id()))-Number(axis.has(other(a).id())) ||
        Number(b.data("family")==="prerequisite")-Number(a.data("family")==="prerequisite") ||
        relationStrength(b)-relationStrength(a) || a.id().localeCompare(b.id());
    });
    if(edges.length)selected.add(edges[0].id());
    // Keep a non-prerequisite channel when it exists, without showing every pair.
    const content=edges.find(e=>["definition","explanation","semantic","context"].includes(e.data("family")));
    if(content)selected.add(content.id());
  }
  cy.edges().forEach(e=>{e.toggleClass("focus-hidden",!selected.has(e.id()));e.toggleClass("focus-axis",edgeIds.has(e.id()));});
}

function focusDraw(mode, view) {
  const container = mode === "integrated" ? $("graph") : $("focus-"+mode);
  let cy = focusKG.graphs.get(mode); const elements = graphElements(view);
  for (const item of elements) if (item.data.node_id) {
    item.data.shape = "ellipse";
    item.data.display_label = item.data.label + (mode === "integrated" ? "\n[" + (item.data.source === "base" ? "교과서" : "논문") + "]" : "");
  }
  if (!cy) {
    cy = cytoscape({container,elements,style:focusedStyles(),layout:{name:"preset"},minZoom:.08,maxZoom:3,userZoomingEnabled:false,boxSelectionEnabled:false});
    focusKG.graphs.set(mode,cy); installFocusDrag(cy);
    cy.on("tap","node,edge",event => inspect(event.target,event));
    cy.on("tap",event => { if(event.target===cy){state.selection++;$("inspector").hidden=true;} });
    cy.on("mouseover","node",event => {cy.elements().addClass("faded");event.target.closedNeighborhood().removeClass("faded");});
    cy.on("mouseout","node",() => applySearch());
    if (mode !== "integrated") container.addEventListener("wheel",event => {
      event.preventDefault();
      if(event.ctrlKey){const r=container.getBoundingClientRect();cy.zoom({level:Math.max(.08,Math.min(3,cy.zoom()*Math.exp(-event.deltaY*.008))),renderedPosition:{x:event.clientX-r.left,y:event.clientY-r.top}});}
      else cy.panBy({x:-event.deltaX,y:-event.deltaY});
    },{passive:false});
    container.addEventListener("touchstart",()=>cy.userZoomingEnabled(true),{passive:true});
    container.addEventListener("touchend",()=>cy.userZoomingEnabled(false),{passive:true});
  } else {
    const ids=new Set(elements.map(e=>e.data.id));
    cy.batch(()=>{cy.elements().filter(e=>!ids.has(e.id())).remove();for(const item of elements){const current=cy.getElementById(item.data.id);if(current.length)current.data(item.data);else cy.add(item);}});
  }
  cy.style().selector("node").style({"font-size":mode==="integrated"?22:26,"label":"data(display_label)"}).update();
  focusEdges(cy,view);cy.resize(); focusArrange(cy,view); return cy;
}

refreshView = async function() {
  if(!state.run || $("explore-screen").hidden) return;
  const token=++focusKG.request,run=state.run,budget=Math.min(30,Number(limit.value)),mode=focusKG.mode;
  focusKG.busy=true;$("graph-loading").hidden=false;$("view-status").textContent="불러오는 중";
  if(focusKG.run!==run){focusKG.graphs.forEach(cy=>cy.destroy());focusKG.graphs.clear();focusKG.views={};focusKG.viewCache=new Map();focusKG.run=run;}
  try {
    const sources=mode==="compare"?["base","paper"]:["integrated"];
    const cache=focusKG.viewCache;
    const views=await Promise.all(sources.map(async source=>{
      const key=source+":"+budget;
      if(!cache.has(key))cache.set(key,api(`/api/runs/${run}/view?mode=${source}&purpose=overview&limit=${budget}&depth=2`));
      try{return await cache.get(key);}catch(error){cache.delete(key);throw error;}
    }));
    if(token!==focusKG.request || run!==state.run)return;
    compare.hidden=mode!=="compare";document.querySelector(".graph-stage").hidden=mode==="compare";
    for(const button of modes.children){const active=button.dataset.focusView===mode||(mode==="integrated"&&button.dataset.focusView==="compare");button.classList.toggle("active",active);button.setAttribute("aria-pressed",String(active));}
    document.querySelector(".focus-limit-label").textContent=mode==="compare"?"각 KG 최대 개념":"표시 개념";
    for(let i=0;i<sources.length;i++){focusKG.views[sources[i]]=views[i];focusDraw(sources[i],views[i]);}
    state.cy=focusKG.graphs.get(mode==="compare"?"base":"integrated");state.view=views[0];state.mode=mode==="compare"?"base":"integrated";state.appliedLimit=budget;
    $("graph-counts").textContent=views.map((view,i)=>`${sources[i]==="base"?"Base":sources[i]==="paper"?"Paper":"Integrated"}: ${view.nodes.length} 개념 · 관계 ${focusKG.graphs.get(sources[i]).edges().filter(e=>e.visible()).length} / ${view.edges.length+view.alignments.length+(view.organization_edges||[]).length}`).join(" / ");
    $("view-status").textContent="선행관계: 검토 전 가설";graphWorkspace.settled=true;applySearch();
  }catch(error){if(token===focusKG.request){$("view-status").textContent=error.message;toast(error.message);}}
  finally{if(token===focusKG.request){focusKG.busy=false;$("graph-loading").hidden=true;}}
};
renderGraph = function() {};
layoutGraph = function(){for(const [source,cy] of focusKG.graphs)if(focusKG.views[source])focusArrange(cy,focusKG.views[source]);};
applySearch = function(){
  const query=$("search").value.trim().toLocaleLowerCase();
  for(const cy of focusKG.graphs.values()){cy.elements().removeClass("faded focused");if(!query)continue;cy.elements().addClass("faded");cy.nodes().filter(n=>n.data("label").toLocaleLowerCase().includes(query)).closedNeighborhood().removeClass("faded");}
};
$("search").placeholder="개념 찾기";$("fit").onclick=()=>focusKG.graphs.get("integrated")?.fit(undefined,55);$("reset-layout").onclick=layoutGraph;
const focusResize=new ResizeObserver(()=>{for(const cy of focusKG.graphs.values()){cy.resize();if(cy.container().clientWidth)cy.fit(undefined,55);}});
focusResize.observe(compare);focusResize.observe($("graph"));

function positionFocusInspector(item,event){
  const box=item.cy().container().getBoundingClientRect(),point=event?.renderedPosition||item.renderedPosition?.()||{x:box.width/2,y:box.height/2};
  const panel=$("inspector"),width=Math.min(410,innerWidth-24);
  panel.style.left=Math.max(12,Math.min(innerWidth-width-12,box.left+point.x+18))+"px";
  panel.style.top=Math.max(12,Math.min(innerHeight-Math.min(620,innerHeight*.65)-12,box.top+point.y-40))+"px";
  panel.scrollTop=0;
}

inspect = async function(item,event){
  const token=++state.selection,run=state.run,node=item.isNode(),data=item.data(),body=$("inspector-body");
  body.replaceChildren();$("inspector").hidden=false;
  $("inspector-kind").textContent=node?(data.source==="base"?"교과서 개념":"논문 개념"):"개념 사이의 관계";
  body.append(el("h2",node?data.label:relationNames[data.type]||data.type));positionFocusInspector(item,event);
  const definition=el("section",undefined,"focus-definition"),related=el("section"),evidence=el("section");
  if(node){definition.append(el("h3","정의 · 교과서 Glossary"),el("p","확인 중…"));body.append(definition);}
  else{
    body.append(el("p",`${item.source().data("label")} ${data.arrow==="none"?"↔":"→"} ${item.target().data("label")}`));
    body.append(el("p",data.family==="prerequisite"?"먼저 이해하면 도움이 될 것으로 추정한 관계입니다. 검증된 학습 순서는 아닙니다.":data.family==="context"?"같은 문장에 등장한 개념입니다. 선행관계는 아닙니다.":data.family==="alignment"?"양쪽 자료에서 표기가 대응됩니다. 의미가 같다는 판단은 아닙니다.":"원문에서 추출한 연결입니다. 정의·용도·부분 등의 관계를 근거 문장에서 확인하세요.","caution"));
  }
  evidence.append(el("h3","근거 문장"));const evidenceRows=el("div","불러오는 중…");evidence.append(evidenceRows);body.append(evidence);
  if(node){related.append(el("h3","연결된 개념"));body.append(related);}
  const metrics=el("details",undefined,"focus-metrics"),values=el("dl");metrics.append(el("summary","점수·분석 정보"),values);body.append(metrics);
  if(node){detailLine(values,"개념 유형",ontologyNames[data.ontology_class]||data.ontology_class);detailLine(values,"Seed 문맥 연관도",Number(data.importance_score).toFixed(1));detailLine(values,"등장 문장 수",data.sentence_count);}
  else{detailLine(values,"점수",data.score??"미제공");detailLine(values,"점수 기준",data.score_kind);detailLine(values,"근거 수",data.support_count);detailLine(values,"분석 방법",data.method);}
  try{
    const result=node?await api(`/api/runs/${run}/concepts/${encodeURIComponent(data.id)}`):data.evidence_records?{evidence:data.evidence_records}:await api(`/api/runs/${run}/evidence/${encodeURIComponent(data.id)}`);
    if(token!==state.selection||run!==state.run)return;
    if(node){
      definition.replaceChildren(el("h3","정의 · 교과서 Glossary"));
      if(!result.definitions.length)definition.append(el("p","이 실행 결과에서 확인된 glossary 정의가 없습니다."));
      for(const entry of result.definitions){definition.append(el("p",entry.text));if(entry.basis!=="own_glossary")definition.append(el("small","교과서의 동일 표기 정의입니다. 논문에서 같은 뜻으로 사용되는지는 확인이 필요합니다."));for(const record of entry.evidence)definition.append(el("small",`교과서 · PDF p. ${record.pdf_page||"미기록"}`));}
      const seen=new Set(),entries=[];
      for(const entry of result.related){const key=entry.node_id+":"+entry.relation_type+":"+entry.direction;if(seen.has(key))continue;seen.add(key);entries.push(entry);}
      const visible=new Set(item.cy().nodes().map(n=>n.id()));
      entries.sort((a,b)=>Number(visible.has(b.node_id))-Number(visible.has(a.node_id))||a.label.localeCompare(b.label));
      const more=el("details",undefined,"focus-more-relations");more.append(el("summary",`다른 연결 ${Math.max(0,entries.length-8)}개`));
      entries.forEach((entry,index)=>{
        const directed=entry.directed===true||String(entry.directed).toLowerCase()==="true";
        (index<8?related:more).append(el("p",`${directed?entry.direction==="outgoing"?"→":"←":"↔"} ${entry.label} · ${relationNames[entry.relation_type]||entry.relation_type}`,"focus-related"));
      });
      if(entries.length>8)related.append(more);
      if(!seen.size)related.append(el("p","기록된 개념 연결이 없습니다."));
    }
    const records=result.evidence||[];let page=0;const pageSize=4;
    function showEvidence(){
      evidenceRows.replaceChildren();
      for(const record of records.slice(page*pageSize,(page+1)*pageSize)){const row=el("div",undefined,"evidence-item");row.append(el("small",`${record.source==="base"?"교과서":"논문"} · PDF p. ${record.pdf_page||"미기록"}`),el("p",record.text));evidenceRows.append(row);}
      if(!records.length)evidenceRows.append(el("p","기록된 근거가 없습니다."));
      if(records.length>pageSize){const nav=el("div",undefined,"evidence-pagination"),prev=el("button","이전","secondary"),next=el("button","다음","secondary");prev.disabled=page===0;next.disabled=(page+1)*pageSize>=records.length;prev.onclick=()=>{page--;showEvidence();};next.onclick=()=>{page++;showEvidence();};nav.append(prev,el("span",`${page+1} / ${Math.ceil(records.length/pageSize)}`),next);evidenceRows.append(nav);}
    }
    showEvidence();
  }catch(error){if(token===state.selection){if(node)definition.replaceChildren(el("h3","정의"),el("p","정의를 확인하지 못했습니다."));evidenceRows.textContent=error.message;}}
};
$("export-png").onclick=async()=>{
  const sources=focusKG.mode==="compare"?["base","paper"]:["integrated"];
  try{
    const images=await Promise.all(sources.map(source=>new Promise((resolve,reject)=>{
      const image=new Image();image.onload=()=>resolve(image);image.onerror=reject;
      image.src=focusKG.graphs.get(source).png({full:true,scale:2,bg:"#fafbf8",maxWidth:3000,maxHeight:3000});
    })));
    const canvas=document.createElement("canvas");canvas.width=sources.length*1600;canvas.height=1400;
    const context=canvas.getContext("2d");context.fillStyle="#fafbf8";context.fillRect(0,0,canvas.width,canvas.height);
    images.forEach((image,i)=>{
      context.fillStyle="#263a33";context.font="28px Segoe UI";context.fillText(sources[i]==="base"?"Base KG":sources[i]==="paper"?"Paper KG":"Integrated KG",i*1600+40,55);
      const scale=Math.min(1500/image.width,1260/image.height),w=image.width*scale,h=image.height*scale;
      context.drawImage(image,i*1600+(1600-w)/2,90+(1260-h)/2,w,h);
    });
    const link=el("a");link.download=`GraphANCHOR-${focusKG.mode}.png`;link.href=canvas.toDataURL("image/png");link.click();
  }catch(error){toast("이미지를 내보내지 못했습니다. "+error.message);}
};
icons();
