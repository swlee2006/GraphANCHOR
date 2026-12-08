/* Render the pipeline's statement-anchored content modules; keep raw channels available. */
"use strict";
const graphWorkspace={positions:new Map(),pins:new Set(),local:null,groups:[],frame:0,layout:null,generation:0,settled:true};
function workspaceKey(){return `${state.run}:${state.mode}`;}
function saveArrangement(){
  if(!state.cy)return;
  const key=workspaceKey(),saved=graphWorkspace.positions.get(key)||{};
  state.cy.nodes().forEach(n=>{saved[n.id()]={...n.position()};});
  graphWorkspace.positions.set(key,saved);
}
function displayBackbone(cy){
  // Scores are comparable only within a relation family. Select strongest incident
  // edges per family; a spanning forest then preserves undirected connectivity.
  const selected=new Set(),families=new Map();
  const spineIds=new Set(state.view?.reading_axis?.edge_ids||[]);
  cy.edges().forEach(e=>{const family=e.data("family");if(!families.has(family))families.set(family,[]);families.get(family).push(e);});
  const rank=(a,b)=>Number(b.data("score")||b.data("support_count")||0)-Number(a.data("score")||a.data("support_count")||0)||a.id().localeCompare(b.id());
  if($("layout").value==="overview"){
    cy.edges().forEach(e=>{if(spineIds.has(e.id())||e.data("family")==="alignment")selected.add(e.id());});
    cy.nodes().forEach(n=>{
      const edges=[...n.connectedEdges()];
      edges.sort((a,b)=>{
        const other=e=>e.source().id()===n.id()?e.target():e.source();
        const priority=e=>[!spineIds.has(e.id()),!other(e).data("reading_spine"),other(e).data("reading_step")!==n.data("reading_step"),e.data("family")==="context"];
        const x=priority(a),y=priority(b);for(let i=0;i<x.length;i++)if(x[i]!==y[i])return Number(x[i])-Number(y[i]);return rank(a,b);
      });
      if(edges.length)selected.add(edges[0].id());
    });
  }
  for(const [family,edges] of families){
    if($("layout").value==="overview")continue;
    edges.sort(rank);
    if(family==="alignment"){edges.forEach(e=>selected.add(e.id()));continue;}
    const used=new Set();
    for(const e of edges){const a=e.source().id(),b=e.target().id();if(!used.has(a)||!used.has(b)){selected.add(e.id());used.add(a);used.add(b);}}
  }
  const parent=new Map(cy.nodes().map(n=>[n.id(),n.id()]));
  function root(id){while(parent.get(id)!==id){parent.set(id,parent.get(parent.get(id)));id=parent.get(id);}return id;}
  function join(e){const a=root(e.source().id()),b=root(e.target().id());if(a===b)return false;parent.set(a,b);return true;}
  cy.edges().filter(e=>selected.has(e.id())).forEach(join);
  [...cy.edges()].sort((a,b)=>a.id().localeCompare(b.id())).forEach(e=>{if(join(e))selected.add(e.id());});
  cy.edges().forEach(e=>e.toggleClass("overview-hidden",!selected.has(e.id())));
  cy.edges().forEach(e=>e.toggleClass("reading-route",spineIds.has(e.id())));
  cy.nodes().forEach(n=>n.toggleClass("reading-spine",Boolean(n.data("reading_spine"))));
}
function visibleNeighborhood(node){
  const edges=node.connectedEdges().filter(e=>!e.hasClass("overview-hidden")||$("edge-display").value==="all");
  return node.union(edges).union(edges.connectedNodes());
}
function updateGraphDisplay(){
  const cy=state.cy;if(!cy)return;
  cy.elements().removeClass("local-hidden");
  cy.edges(".overview-hidden").style("display",$("edge-display").value==="all"?"element":"none");
  if(graphWorkspace.local){const center=cy.getElementById(graphWorkspace.local);if(center.length){const scope=visibleNeighborhood(center);cy.elements().difference(scope).addClass("local-hidden");}else graphWorkspace.local=null;}
  $("exit-local").hidden=!graphWorkspace.local;
  const drawn=cy.edges().filter(e=>e.visible()).length;
  const sources=state.view.knowledge_organization?.source_counts;
  $("graph-counts").textContent=`표시 ${cy.nodes().filter(n=>n.visible()).length} / 저장 ${state.view.total_nodes} 개념${sources?` · 교과서 ${sources.base||0} / 논문 ${sources.paper||0}`:""} · 관계 ${drawn} / ${cy.edges().length}`;
  requestBands();
}
const originalRenderGraph=renderGraph;
renderGraph=function(){
  renderReadingGuide();
  const prior=state.cy,oldKey=graphWorkspace.activeKey;
  const priorCount=prior?.nodes().length;
  ++graphWorkspace.generation;graphWorkspace.layout?.stop();releaseTemporaryAnchor();prior?.stop();
  if(prior&&oldKey===workspaceKey())saveArrangement();
  const viewport=prior&&oldKey===workspaceKey()?{zoom:prior.zoom(),pan:{...prior.pan()}}:null;
  graphWorkspace.activeKey=workspaceKey();
  const incremental=prior&&!prior.destroyed()&&graphWorkspace.run===state.run;
  if(!incremental)graphWorkspace.hasFitted=false;
  graphWorkspace.rendering=true;
  try{
    if(incremental){
      const elements=graphElements(state.view),ids=new Set(elements.map(e=>e.data.id));
      prior.batch(()=>{
        prior.elements().filter(e=>!ids.has(e.id())).remove();
        for(const item of elements){const old=prior.getElementById(item.data.id);if(old.length)old.data(item.data);else{
          if(item.data.node_id){
            const cached=graphWorkspace.positions.get(workspaceKey())?.[item.data.id],p=item.data.learning_position;
            item.position=cached||p||{x:0,y:0};
          }prior.add(item);
        }}
      });
      $("graph-empty").hidden=!!state.view.nodes.length;
    }else originalRenderGraph();
  }finally{graphWorkspace.rendering=false;}
  graphWorkspace.run=state.run;
  const cy=state.cy;
  if(!incremental){cy.style().selector("node").style({"font-size":Number($("graph-font").value),"text-max-width":180,"font-weight":600})
    .selector('node[source="base"]').style({"border-color":"#5188bb","border-width":3})
    .selector('node[source="paper"]').style({"border-color":"#d87a8a","border-width":3})
    .selector("edge").style({"opacity":Number($("graph-opacity").value)/100,"width":"data(width)","arrow-scale":.75})
    .selector(".local-hidden").style({"display":"none"})
    .selector("node.pinned").style({"border-width":5,"border-color":"#b58b36"}).update();
  cy.style().selector(".reading-spine").style({"border-width":5,"font-weight":700})
    .selector("edge.reading-route").style({"width":5,"line-color":"#284f65","target-arrow-color":"#284f65","target-arrow-shape":"triangle","arrow-scale":1.6,"opacity":1,"z-index":10}).update();}
  cy.nodes().style("font-size",Number($("graph-font").value));
  displayBackbone(cy);
  cy.edges().not(".reading-route").style("opacity",Number($("graph-opacity").value)/100);cy.edges(".reading-route").style("opacity",1);
  const positions=graphWorkspace.positions.get(workspaceKey());
  if(!incremental)cy.nodes().forEach((n,i)=>n.position(positions?.[n.id()]||n.data("learning_position")||{x:i*90,y:(i%2)*160}));
  if(viewport){cy.zoom(viewport.zoom);cy.pan(viewport.pan);}
  cy.nodes().forEach(n=>{if(graphWorkspace.pins.has(workspaceKey()+":"+n.id()))n.addClass("pinned").lock();else n.removeClass("pinned").unlock();});
  cy.removeListener("mouseover","node");cy.removeListener("mouseout","node");
  cy.on("mouseover","node",event=>{cy.elements().addClass("faded");visibleNeighborhood(event.target).removeClass("faded");});
  cy.on("mouseout","node",applySearch);
  if(!incremental){
    installElasticDrag(cy);
    cy.on("position pan zoom resize",requestBands);
  }
  updateGraphDisplay();applySearch();layoutGraph({fit:!incremental||oldKey!==workspaceKey()||priorCount!==state.view.nodes.length});
};
function requestBands(){cancelAnimationFrame(graphWorkspace.frame);graphWorkspace.frame=requestAnimationFrame(drawBands);}
function drawBands(){
  const canvas=$("layer-bands"),cy=state.cy;if(!cy)return;
  const width=canvas.clientWidth,height=canvas.clientHeight,ratio=devicePixelRatio||1;canvas.width=width*ratio;canvas.height=height*ratio;
  const ctx=canvas.getContext("2d");ctx.scale(ratio,ratio);ctx.clearRect(0,0,width,height);
  drawMap();
  if($("layout").value==="network")return;
  const overview=$("layout").value==="overview";
  const groups=new Map();cy.nodes().filter(n=>n.visible()).forEach(n=>{const key=(overview?n.data("overview_group"):n.data("layer"))??"isolated";if(!groups.has(key))groups.set(key,[]);groups.get(key).push(n);});
  for(const [key,nodes] of groups){
    const boxes=nodes.map(n=>n.renderedBoundingBox({includeLabels:true,includeOverlays:false}));
    const x=Math.min(...boxes.map(b=>b.x1))-20,y=Math.min(...boxes.map(b=>b.y1))-38;
    const w=Math.max(...boxes.map(b=>b.x2))-x+20,h=Math.max(...boxes.map(b=>b.y2))-y+20;
    ctx.fillStyle=key==="isolated"?"#eff1f0":Number(key)%2?"#eeedf5":"#edf3ee";ctx.strokeStyle="#d7ded7";
    ctx.beginPath();if(overview)ctx.ellipse(x+w/2,y+h/2,w*.58,h*.54,0,0,Math.PI*2);else ctx.roundRect(x,y,w,h,8);ctx.fill();ctx.stroke();
    ctx.fillStyle="#68756e";ctx.font="12px Segoe UI, Malgun Gothic, sans-serif";
    const group=state.view.overview_groups?.find(g=>g.id===key);
    const label=overview?`${Number(key)+1}. ${group?.label||"주변 지식"}`:key==="isolated"?"순서 미정":`선행 후보층 ${Number(key)+1}`;
    ctx.save();ctx.beginPath();ctx.rect(x+10,y+2,Math.max(0,w-20),30);ctx.clip();ctx.fillText(label,x+14,y+21);ctx.restore();
  }
}
function drawMap(){
  const cy=state.cy,canvas=$("graph-map"),ctx=canvas.getContext("2d"),box=cy.nodes().boundingBox({includeLabels:false});
  const scale=Math.min(200/Math.max(1,box.w),80/Math.max(1,box.h));
  graphWorkspace.map={box,scale};ctx.clearRect(0,0,220,100);
  const point=n=>({x:10+(n.position("x")-box.x1)*scale,y:10+(n.position("y")-box.y1)*scale});
  ctx.strokeStyle="#d5ded8";cy.edges().filter(e=>e.visible()).forEach(e=>{const a=point(e.source()),b=point(e.target());ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke();});
  cy.nodes().forEach(n=>{const a=point(n);ctx.fillStyle=n.data("color");ctx.beginPath();ctx.arc(a.x,a.y,2.7,0,Math.PI*2);ctx.fill();});
  const extent=cy.extent();ctx.strokeStyle="#23766b";ctx.lineWidth=1.3;ctx.strokeRect(10+(extent.x1-box.x1)*scale,10+(extent.y1-box.y1)*scale,extent.w*scale,extent.h*scale);
}
$("graph-map").onclick=e=>{const cy=state.cy,map=graphWorkspace.map;if(!cy||!map)return;const rect=e.currentTarget.getBoundingClientRect();const x=map.box.x1+((e.clientX-rect.left)*220/rect.width-10)/map.scale,y=map.box.y1+((e.clientY-rect.top)*100/rect.height-10)/map.scale;cy.pan({x:cy.width()/2-x*cy.zoom(),y:cy.height()/2-y*cy.zoom()});};
$("graph-map").onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();state.cy?.fit(undefined,80);}};
const originalInspect=inspect;
inspect=async function(item){
  const pending=originalInspect(item);
  if(item.isNode()){
    const row=el("div",undefined,"node-actions"),key=workspaceKey()+":"+item.id();
    const pin=el("button",undefined,"secondary");pin.title="노드 위치 고정 / 해제";
    const icon=el("i");icon.setAttribute("data-lucide","pin");pin.append(icon,document.createTextNode(item.locked()?"고정 해제":"위치 고정"));
    pin.onclick=()=>{if(item.locked()){item.unlock().removeClass("pinned");graphWorkspace.pins.delete(key);}else{item.lock().addClass("pinned");graphWorkspace.pins.add(key);}saveArrangement();inspect(item);};
    const local=el("button","연결 개념만","secondary");local.onclick=()=>{graphWorkspace.local=item.id();updateGraphDisplay();state.cy.fit(state.cy.elements().filter(e=>e.visible()),75);$("inspector").hidden=true;};
    row.append(pin,local);$("inspector-body").insertBefore(row,$("inspector-body").children[1]);icons();
    const annotation=el("p",`문장 연결 ${item.data("proposition_count")||0} · 지식 차원 ${Object.keys(item.data("knowledge_dimensions")||{}).join(", ")||"미분류"}`);
    $("inspector-body").append(annotation);
    if(item.data("selection_reason"))$("inspector-body").append(el("h3","선정 근거"),el("p",item.data("selection_reason")));
  }else if(item.data("family")==="explanation"){
    const caution=$("inspector-body").querySelector(".caution");if(caution)caution.textContent=item.data("reason")+". 선행관계나 의미 동일성이 아닙니다.";
    for(const [key,title] of [["objective_text","논문 목표 후보"],["required_text","요구 진술 후보"],["provided_text","교과서 설명 후보"]])if(item.data(key))$("inspector-body").append(el("h3",title),el("p",item.data(key)));
  }
  await pending;
};
$("edge-display").onchange=()=>{updateGraphDisplay();applySearch();};
$("graph-spacing").onchange=layoutGraph;
$("graph-font").oninput=()=>{state.cy?.style().selector("node").style("font-size",Number($("graph-font").value)).update();requestBands();};
$("graph-opacity").oninput=()=>state.cy?.style().selector("edge").style("opacity",Number($("graph-opacity").value)/100).update();
$("layout").onchange=layoutGraph;
$("exit-local").onclick=()=>{graphWorkspace.local=null;updateGraphDisplay();state.cy?.fit(undefined,80);};
$("reset-layout").onclick=()=>{if(!state.cy)return;for(const n of state.cy.nodes())graphWorkspace.pins.delete(workspaceKey()+":"+n.id());state.cy.nodes().unlock().removeClass("pinned");graphWorkspace.positions.delete(workspaceKey());graphWorkspace.local=null;layoutGraph({reset:true,fit:true});};
const explanationLegend=el("span"),explanationLine=el("b",undefined,"line explanation");explanationLegend.append(explanationLine,document.createTextNode("설명 대응 후보 →"));$("legend").querySelector(".legend-lines").append(explanationLegend);
document.querySelector(".analysis-notes").after($("learning-panel"));
document.querySelector(".graph-footer").append($("graph-map"));
const readingGuide=el("section",undefined,"reading-guide");readingGuide.id="reading-guide";document.querySelector(".graph-frame").before(readingGuide);
function renderReadingGuide(){
  const guide=$("reading-guide"),axis=state.view?.reading_axis;guide.replaceChildren();guide.hidden=state.mode!=="integrated"||!axis||!state.view.nodes.length;if(guide.hidden)return;
  const title=el("div",undefined,"reading-guide-title");title.append(el("strong","권장 복습 흐름"),el("small","근거 기반 후보 · 학습자 숙련도 미평가"));guide.append(title);
  const flow=el("ol",undefined,"reading-flow");for(const step of axis.steps){const li=el("li");li.append(el("span",String(step.id+1),"reading-number"),el("strong",step.label));flow.append(li);}guide.append(flow);
  const detail=el("div",undefined,"reading-checks");
  const review=[...new Set((axis.node_ids||[]).map(id=>state.view.nodes.find(n=>n.node_id===id)).filter(n=>n?.source==="base").map(n=>n.label).concat(axis.review_concepts||[]))];
  for(const [label,values] of [["우선 복습 후보",review],["선택 교과서 범위에서 대응 미확인",axis.unresolved_goals]]){const item=el("div");item.append(el("small",label),el("p",values.length?values.join(" · "):"해당 후보 없음"));detail.append(item);}guide.append(detail);
  guide.append(el("small",`자동 목표 후보: 표기 대응 ${axis.shared_goals.length} · 배경 설명 후보 ${axis.review_goals.length} · 대응 미확인 ${axis.unresolved_goals.length}${axis.basis.length?" · 순서는 RefD/대응 근거의 검토 전 제안":" · 현재 근거로 선행 순서 제안 불가"}`));
}
