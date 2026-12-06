"use strict";

const overlayUI={cy:null,limit:8,mode:"textbook",request:0};
const beforeOverlaySummary=renderSourceSummary;
renderSourceSummary=function(){
  overlayUI.cy?.destroy();overlayUI.cy=null;
  $('source-side-context')?.remove();
  beforeOverlaySummary();
  compare.hidden=!!sourceUI.showSets;sourceNotice.hidden=!!sourceUI.showSets;
  compare.classList.toggle('toc-separated',!sourceUI.showSets);
  if(!sourceUI.showSets){drawSeparatedTextbookMap();return;}
  const panel=$("knowledge-set-panel"),value=sourceUI.result?.graph_overlay;if(!panel||!value)return;
  panel.querySelector(".knowledge-set-diagram")?.remove();
  panel.querySelectorAll(".knowledge-coverage").forEach(n=>n.remove());
  // Source metadata remains available below the real graph.
  const toolbar=el("div",undefined,"overlay-toolbar"),modesControl=el("div",undefined,"segmented");
  for(const [mode,label] of [["textbook","교과서 지식 지도"],["union","Base/Paper KG - 집합"],["original","Base/Paper KG - 앵커링"]]){
    const button=el("button",label);button.setAttribute("aria-pressed",String(overlayUI.mode===mode));button.classList.toggle("active",overlayUI.mode===mode);
    button.onclick=()=>{overlayUI.mode=mode;renderSourceSummary();};modesControl.append(button);
  }
  const range=el("input");range.type="range";range.min=4;range.max=100;range.step=2;range.value=overlayUI.limit;range.id="overlay-limit";
  const label=el("label","관계 묶음 "),count=el("output",String(overlayUI.limit));label.append(range,count);
  label.hidden=overlayUI.mode==="original";
  range.oninput=()=>{overlayUI.limit=Number(range.value);count.value=range.value;clearTimeout(overlayUI.timer);overlayUI.timer=setTimeout(drawOverlay,120);};
  const fit=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide="scan";fit.append(icon);fit.title="겹친 그래프 전체 보기";fit.setAttribute("aria-label",fit.title);fit.onclick=()=>{if(overlayUI.cy){if(overlayUI.mode==="union")fitSetEnvelope(overlayUI.cy);else overlayUI.cy.fit(undefined,35);}};
  toolbar.append(modesControl,label,fit);
  for(const [name,title,factor] of [["zoom-out","축소",.8],["zoom-in","확대",1.25]]){const b=el("button",undefined,"icon-button"),i=el("i");i.dataset.lucide=name;b.append(i);b.title=title;b.setAttribute("aria-label",title);b.onclick=()=>{const cy=overlayUI.cy;if(cy)cy.zoom({level:Math.max(.2,Math.min(3,cy.zoom()*factor)),renderedPosition:{x:cy.width()/2,y:cy.height()/2}});};toolbar.append(b);}
  const stats=el("p",`분석된 자료에서 공통 개념 ${value.counts.shared_nodes}개`,"comparison-caution");
  const sets=sourceUI.result.knowledge_sets;
  if(overlayUI.mode==='textbook')stats.textContent=`전체 목차 · 분석된 교과서 지식 ${sourceUI.result.textbook_map?.units.length||0}개`;
  else stats.append(document.createTextNode(` · 논문 개념 중 공통 ${sets.paper_count?(100*sets.shared_count/sets.paper_count).toFixed(1):"0.0"}% · 교과서 개념 중 공통 ${sets.base_count?(100*sets.shared_count/sets.base_count).toFixed(1):"0.0"}%`));
  const bridges=sourceUI.result.proposition_bridges;
  const semantic=el("p",bridges?.status==="complete"?`명제 수준: ${bridges.pairs.length}개 검색 문장 쌍을 양방향 NLI로 분석 · 방향성 지지/동등 후보 ${bridges.pairs.filter(p=>/supports|equivalent/.test(p.kind)).length}쌍 · 충돌 경고 ${bridges.pairs.filter(p=>p.kind==='contradiction_candidate').length}쌍(오탐 포함). 점선은 지지 후보이며 선택 시 원문을 대조합니다. 검증된 지식 교집합·선행 관계는 아닙니다.`:"명제 수준 대응은 아직 분석되지 않았거나 원문 변경으로 재분석이 필요합니다. 현재 보라색은 개념 공유만 뜻합니다.","comparison-caution");
  const legend=el("p","파랑: 교과서만의 노드·연결 / 분홍: 논문만의 노드·연결 / 보라: 공통. 공통 개념 하나를 클릭하면 양쪽 연결이 함께 강조됩니다.","comparison-caution");
  const canvas=el("div",undefined,"overlay-canvas");canvas.id="source-overlay-graph";
  const status=el("p",undefined,"comparison-caution");status.id="overlay-status";
  const evidence=el("details");evidence.id="overlay-evidence";evidence.append(el("summary","선택한 연결의 문장"));
  const notes=el("details");notes.append(el("summary","비교 기준"),semantic,legend);
  panel.prepend(toolbar,stats,canvas,status,evidence,notes);
  const oldCaution=panel.querySelectorAll(":scope > .comparison-caution");
  for(const p of oldCaution)if(p.textContent.startsWith("영역의 면적"))p.textContent="리본은 같은 참여 개념 ID의 출처 간 대응입니다. 선행·인과 관계나 명제의 의미적 동일성을 뜻하지 않습니다. 전체 통계는 선택된 교과서 분석 범위 기준입니다.";
  requestAnimationFrame(drawOverlay);icons();
};

function drawOverlay(){
  const value=sourceUI.result?.graph_overlay,canvas=$("source-overlay-graph");if(!value||!canvas)return;
  overlayUI.cy?.destroy();
  canvas.replaceChildren();canvas.classList.toggle('textbook-map-active',overlayUI.mode==='textbook');
  if(overlayUI.mode==='textbook'){drawTextbookMap(canvas);return;}
  if(overlayUI.mode==="original"){drawOriginalOverlay(canvas);return;}
  const shared=new Set(value.nodes.filter(n=>n.kind==="concept"&&n.sources.length===2).map(n=>n.id));
  const degree=new Map();for(const e of value.edges){const cid=e.source===e.frame_id?e.target:e.source;degree.set(cid,(degree.get(cid)||0)+1);}
  const frames=value.nodes.filter(n=>n.kind==="event").map(n=>({...n,sharedDegree:value.edges.filter(e=>e.frame_id===n.id).filter(e=>shared.has(e.source)||shared.has(e.target)).reduce((s,e)=>s+(degree.get(e.source===e.frame_id?e.target:e.source)||0),0)}));
  const reviewed=(sourceUI.result.background_connections?.links||[]).filter(r=>["explanatory","context_only","reverse_relation"].includes(r.role));
  const activeConnection=reviewed.find(r=>r.id===sourceUI.result.selected_connection_id);
  const relevant=activeConnection?[activeConnection]:reviewed.filter(r=>r.paper_event_id===sourceUI.reading?.params.target);
  const semanticIds=new Set(relevant.flatMap(r=>[...r.relation.background_event_ids,...r.relation.paper_event_ids]));
  const bridgePairs=[...(sourceUI.result.proposition_bridges?.pairs||[])].sort((a,b)=>Number(/supports|equivalent/.test(b.kind))-Number(/supports|equivalent/.test(a.kind))||b.cosine-a.cosine);
  const preferred=new Set(bridgePairs.slice(0,2).flatMap(p=>[p.base_proposition_id,p.paper_proposition_id]));
  const focused=new Set(sourceUI.result.reading_focus?.event_ids||[]);
  frames.sort((a,b)=>Number(b.evidence.some(e=>semanticIds.has(e.event_id)))-Number(a.evidence.some(e=>semanticIds.has(e.event_id)))||Number(b.evidence.some(e=>focused.has(e.event_id)))-Number(a.evidence.some(e=>focused.has(e.event_id)))||Number(b.evidence.some(e=>preferred.has(e.proposition_id)))-Number(a.evidence.some(e=>preferred.has(e.proposition_id)))||b.sharedDegree-a.sharedDegree||a.id.localeCompare(b.id));
  let chosen;
  {
    const half=Math.floor(overlayUI.limit/2),ids=new Set();chosen=[];
    for(const source of ["base","paper"])for(const frame of frames.filter(n=>n.sources.includes(source)).slice(0,half))if(!ids.has(frame.id)){chosen.push(frame);ids.add(frame.id);}
  }
  if(activeConnection)for(const frame of frames.filter(f=>f.evidence.some(e=>semanticIds.has(e.event_id))))if(!chosen.some(f=>f.id===frame.id))chosen.push(frame);
  const ids=new Set(chosen.map(n=>n.id)),edges=value.edges.filter(e=>ids.has(e.frame_id));
  for(const e of edges){ids.add(e.source);ids.add(e.target);}
  const nodes=value.nodes.filter(n=>ids.has(n.id));
  const color=n=>n.sources.length===2?"#9877c2":n.sources[0]==="base"?"#5188bb":"#d87a8a";
  const positions={base:0,both:0,paper:0};
  const elements=[...nodes.map(n=>{const group=n.sources.length===2?"both":n.sources[0],i=positions[group]++;return {data:{...n,color:color(n),size:n.kind==="concept"?32+Math.min(15,Math.log2(1+(degree.get(n.id)||0))*3):20},position:{x:{base:100,both:500,paper:900}[group]+(i%3)*65,y:Math.floor(i/3)*90}};}),...edges.map(e=>({data:{...e,kind:"argument",shared:e.sources.length===2?1:0,color:color(e),label:""}}))];
  for(const [i,pair] of bridgePairs.entries()){
    if(!/supports|equivalent/.test(pair.kind))continue;
    const b=chosen.find(n=>n.evidence.some(e=>e.proposition_id===pair.base_proposition_id)),p=chosen.find(n=>n.evidence.some(e=>e.proposition_id===pair.paper_proposition_id));
    if(!b||!p||b.id===p.id)continue;
    const label=/contradiction/.test(pair.kind)?"모델 충돌 경고 · 미검토":pair.kind==="paper_supports_base_candidate"?"문장 함의 P→B 후보":pair.kind==="base_supports_paper_candidate"?"문장 함의 B→P 후보":/equivalent/.test(pair.kind)?"문장 동등 후보":"관련 문맥 · 미검증";
    elements.push({data:{id:"bridge:"+i,source:b.id,target:p.id,kind:"proposition_bridge",label,bridge:pair,color:/contradiction/.test(pair.kind)?"#b44949":"#aa8641"}});
  }
  for(const link of reviewed){
    const row=link.relation;
    const backgrounds=chosen.filter(n=>n.evidence.some(e=>row.background_event_ids.includes(e.event_id)));
    const targets=chosen.filter(n=>n.evidence.some(e=>row.paper_event_ids.includes(e.event_id)));
    for(const b of backgrounds)for(const p of targets){
      if(b.id===p.id)continue;
      elements.push({data:{id:`reviewed:${link.id}:${b.id}:${p.id}`,source:row.direction==="right_to_left"?p.id:b.id,target:row.direction==="right_to_left"?b.id:p.id,kind:"background_relation",relation_id:link.id,
        label:link.role==="context_only"?"관련 배경 · 설명 관계 미확인":backgroundFunctionLabels[row.function]||"배경 연결",connection_role:link.role,connection:link,color:"#598574"}});
    }
  }
  const cy=cytoscape({container:canvas,elements,style:[...sourceStyles(),{selector:'node[kind="event"]',style:{"background-color":"data(color)"}},{selector:"edge",style:{"line-color":"data(color)","target-arrow-color":"data(color)",width:1.8}},{selector:'edge[shared = 1]',style:{width:3}},{selector:'edge[kind="proposition_bridge"]',style:{"line-style":"dashed",width:2.5,"target-arrow-shape":"none","font-size":12,"text-opacity":0}},{selector:'.bridge-hover',style:{"text-opacity":1}}],minZoom:.12,maxZoom:3,layout:{name:"preset"}});
  overlayUI.cy=cy;
  cy.style().selector('edge[kind="background_relation"]').style({'line-style':'dashed',width:2.6,'target-arrow-shape':'triangle','font-size':12,'text-opacity':0}).selector('edge[connection_role="context_only"]').style({'line-style':'dotted','target-arrow-shape':'none',width:1.5}).selector('edge[kind="background_relation"].bridge-hover').style({'text-opacity':1}).update();
  arrangeDirectedConcepts(cy,false);centerSharedConcepts(cy);
  canvas.style.height=(innerWidth<=650?560:680)+"px";
  fitSetEnvelope(cy);installGraphBounds(cy);installSetEnvelope(cy);
  cy.on("mouseover",'edge[kind="proposition_bridge"]',e=>e.target.addClass("bridge-hover"));cy.on("mouseout",'edge[kind="proposition_bridge"]',e=>e.target.removeClass("bridge-hover"));
  cy.on('mouseover','edge[kind="background_relation"]',e=>e.target.addClass('bridge-hover'));cy.on('mouseout','edge[kind="background_relation"]',e=>e.target.removeClass('bridge-hover'));
  $("overlay-status").textContent=`표시 중: 개념 ${nodes.filter(n=>n.kind==="concept").length}개 · 관계 ${chosen.length}묶음`;
  cy.on("tap","node,edge",event=>{
    const item=event.target,group=item.isNode()?item.closedNeighborhood():item.connectedNodes().union(item);
    if(item.data('connection')){showConnection(item.data('connection'));return;}
    cy.elements().addClass("source-dim");group.removeClass("source-dim");
    const frameIds=new Set(item.data("kind")==="event"?[item.id()]:item.isEdge()?[item.data("frame_id")]:item.connectedEdges().map(e=>e.data("frame_id")));
    const detail=$("overlay-evidence");detail.replaceChildren(el("summary","선택한 연결의 문장"));
    if(item.data("bridge")){const pair=item.data("bridge");detail.append(el("h3",pair.kind),el("blockquote","B · "+pair.base_quote),el("blockquote","P · "+pair.paper_quote),el("small",`B→P 함의 ${pair.base_to_paper.entailment.toFixed(3)} · P→B 함의 ${pair.paper_to_base.entailment.toFixed(3)} · 문장 전체에 대한 미검토 모델 판정`));}
    const propositions=new Set();
    for(const frame of chosen.filter(n=>frameIds.has(n.id)))for(const e of frame.evidence){propositions.add(e.proposition_id);detail.append(el("small",`${e.source==="base"?"교과서":"논문"} · PDF p. ${e.pdf_page}`),el("blockquote",e.quote));}
    for(const pair of (sourceUI.result.proposition_bridges?.pairs||[]).filter(p=>propositions.has(p.paper_proposition_id)||propositions.has(p.base_proposition_id))){detail.append(el("h3",`명제 대응 · ${pair.kind}`),el("blockquote","B · "+pair.base_quote),el("blockquote","P · "+pair.paper_quote),el("small",`B→P 함의 ${pair.base_to_paper.entailment.toFixed(3)} · P→B 함의 ${pair.paper_to_base.entailment.toFixed(3)} · 미교정 모델 점수`));}
    detail.open=true;
  });
  cy.on("tap",event=>{if(event.target===cy)cy.elements().removeClass("source-dim");});
  function showConnection(link){
    const row=link.relation,matching=cy.edges().filter(e=>e.data('relation_id')===link.id);
    let group=matching.union(matching.connectedNodes());
    group=group.union(group.nodes().connectedEdges('[kind="argument"]'));group=group.union(group.edges().connectedNodes());
    cy.elements().addClass('source-dim');group.removeClass('source-dim');matching.addClass('bridge-hover');
    const detail=$('overlay-evidence'),prefix=link.role==='reverse_relation'?'핵심 내용 → 배경 · ':'';detail.replaceChildren(el('summary',prefix+(link.role==='context_only'?'관련 배경 · 설명 관계 미확인':backgroundFunctionLabels[row.function]||'배경 연결')),el('p',row.explanation));
    const quotes=el('div',undefined,'connection-quotes');
    for(const [unit,title] of [[link.background,link.background.source==='base'?'교과서 배경':'논문 내 배경'],[link.paper,'연결된 핵심 내용']]){const source=el('section');source.append(el('h4',title),el('blockquote',unit.quote),readingPdfButton(unit));quotes.append(source);}
    detail.append(quotes);
    const open=el('button',undefined,'secondary'),icon=el('i');icon.dataset.lucide='map';open.append(icon,document.createTextNode('명제 지도에서 이 연결 보기'));
    open.id='connection-open-map';open.onclick=()=>openReviewedMapConnection(link);detail.append(open);detail.open=true;detail.dataset.connectionId=link.id;icons();
  }
  if(activeConnection)showConnection(activeConnection);
}

function centerSharedConcepts(cy){
  const groups={base:[],both:[],paper:[]};
  for(const node of cy.nodes()){
    groups[node.data("sources").length===2?"both":node.data("sources")[0]].push(node);
  }
  const scale=Math.max(1,Math.sqrt(Math.max(...Object.values(groups).map(g=>g.length))/14));overlayUI.envelopeScale=scale;
  const zones={base:{x:-420*scale,rx:235*scale,ry:300*scale},both:{x:0,rx:140*scale,ry:270*scale},paper:{x:420*scale,rx:235*scale,ry:300*scale}};
  const zoneById=new Map();
  function constrain(node){const z=zoneById.get(node.id()),p=node.position(),dx=(p.x-z.x)/z.rx,dy=p.y/z.ry,r=Math.hypot(dx,dy);if(r>1)node.position({x:z.x+dx*z.rx/r,y:dy*z.ry/r});}
  cy.batch(()=>{
    for(const [key,nodes] of Object.entries(groups)){
      const z=zones[key];nodes.sort((a,b)=>a.position("y")-b.position("y")||a.id().localeCompare(b.id()));
      nodes.forEach((node,i)=>{const angle=i*Math.PI*(3-Math.sqrt(5)),r=.88*Math.sqrt((i+.5)/nodes.length);node.position({x:z.x+Math.cos(angle)*z.rx*r,y:Math.sin(angle)*z.ry*r});zoneById.set(node.id(),z);});
    }
  });
    for(let pass=0;pass<120;pass++){
      const pairs=collisionPairs(cy,10);if(!pairs.length)break;
      for(const {a,b} of pairs){
        const aa=a.boundingBox({includeLabels:true}),bb=b.boundingBox({includeLabels:true});
        const ox=Math.min(aa.x2,bb.x2)-Math.max(aa.x1,bb.x1)+12,oy=Math.min(aa.y2,bb.y2)-Math.max(aa.y1,bb.y1)+12;
        if(ox<=0||oy<=0)continue;
        const axis=ox<oy?"x":"y",amount=(axis==="x"?ox:oy)/2+1,sign=a.position(axis)<=b.position(axis)?-1:1;
        a.position(axis,a.position(axis)+sign*amount);b.position(axis,b.position(axis)-sign*amount);constrain(a);constrain(b);
      }
    }
}

function fitSetEnvelope(cy){
  cy.resize();const s=overlayUI.envelopeScale||1,zoom=Math.min((cy.width()-70)/(1520*s),(cy.height()-70)/(820*s));
  cy.zoom(Math.max(.12,Math.min(3,zoom)));cy.pan({x:cy.width()/2,y:cy.height()/2});
}

function installSetEnvelope(cy){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");svg.classList.add("kg-set-envelope");svg.setAttribute("aria-hidden","true");
  const ellipses=["base","paper"].map(source=>{const e=document.createElementNS(svg.namespaceURI,"ellipse");e.classList.add(source);svg.append(e);return e;});
  cy.container().append(svg);
  function update(){if(cy.destroyed())return;const p=cy.pan(),z=cy.zoom(),s=overlayUI.envelopeScale||1;svg.setAttribute("width",cy.width());svg.setAttribute("height",cy.height());
    ellipses.forEach((e,i)=>{e.setAttribute("cx",p.x+(i===0?-280:280)*s*z);e.setAttribute("cy",p.y);e.setAttribute("rx",480*s*z);e.setAttribute("ry",390*s*z);});
  }
  cy.on("pan zoom resize",update);cy.on("destroy",()=>svg.remove());update();
}

function installAnchoringRibbons(cy,copies,sets){
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");svg.classList.add("anchoring-ribbons");
  const corridor=el("section",undefined,"anchor-corridor"),heading=el("header");
  heading.append(el("strong",`공통 개념 ${sets.shared_count}`),el("small",`Base ${sets.base_count?Math.round(100*sets.shared_count/sets.base_count):0}% · Paper ${sets.paper_count?Math.round(100*sets.shared_count/sets.paper_count):0}%`));
  const list=el("div",undefined,"anchor-corridor-list");corridor.append(heading,list);const rows=new Map();
  const concepts=[...sets.regions.shared].sort((a,b)=>Object.keys(copies.get(b.concept_id)||{}).length-Object.keys(copies.get(a.concept_id)||{}).length||a.label.localeCompare(b.label));
  for(const concept of concepts){
    const row=el("button",concept.label,"anchor-corridor-row"),sides=copies.get(concept.concept_id)||{};
    row.dataset.conceptId=concept.concept_id;row.classList.toggle("outside-view",!Object.keys(sides).length);
    row.title=`${concept.label} · Base PDF p. ${concept.base_pages.join(", ")} · Paper PDF p. ${concept.paper_pages.join(", ")} · 현재 표시: ${sides.base?"Base":""} ${sides.paper?"Paper":""}`;
    row.onclick=()=>{cy.elements().addClass("source-dim");for(const id of Object.values(sides))cy.getElementById(id).closedNeighborhood().removeClass("source-dim");};
    list.append(row);rows.set(concept.concept_id,row);
  }
  cy.container().append(svg,corridor);let pending=false;
  function update(){
    pending=false;if(cy.destroyed())return;svg.replaceChildren();
    svg.setAttribute("width",cy.width());svg.setAttribute("height",cy.height());
    const container=cy.container().getBoundingClientRect(),center=corridor.getBoundingClientRect(),scroll=list.getBoundingClientRect();
    for(const [cid,sides] of copies){
      const row=rows.get(cid),box=row.getBoundingClientRect();if(box.bottom<scroll.top||box.top>scroll.bottom)continue;
      const y=(box.top+box.bottom)/2-container.top;
      for(const [source,id] of Object.entries(sides)){
        const point=cy.getElementById(id).renderedPosition(),x=(source==="base"?center.left:center.right)-container.left;
        const path=document.createElementNS(svg.namespaceURI,"path"),mid=(point.x+x)/2;
        path.setAttribute("d",`M ${point.x} ${point.y} C ${mid} ${point.y}, ${mid} ${y}, ${x} ${y}`);
        path.dataset.conceptId=cid;svg.append(path);
      }
    }
  }
  const schedule=()=>{if(!pending){pending=true;requestAnimationFrame(update);}};
  cy.on("pan zoom resize position",schedule);list.addEventListener("scroll",schedule);
  cy.on("destroy",()=>{svg.remove();corridor.remove();});update();
}

function drawOriginalOverlay(canvas){
  const value=sourceUI.result,fullShared=new Set(value.knowledge_sets.regions.shared.map(n=>n.concept_id)),elements=[],copies=new Map();
  const width=canvas.clientWidth||1000,corridor=innerWidth<=650?100:180,half=(width-corridor)/2,height=innerWidth<=650?620:680;canvas.style.height=height+"px";
  for(const [index,source] of ["base","paper"].entries()){
    const original=sourceUI.graphs.get(source);if(!original)continue;
    const box=original.elements().boundingBox({includeLabels:true,includeOverlays:false});
    const scale=Math.min((half-55)/Math.max(1,box.w),(height-100)/Math.max(1,box.h));
    for(const node of original.nodes()){
      const shared=node.data("kind")==="concept"&&fullShared.has(node.id()),id=source+":"+node.id();
      const data={...node.data(),id,original_id:node.id(),origin:source,sources:shared?["base","paper"]:[source],color:shared?"#9877c2":source==="base"?"#5188bb":"#d87a8a",size:Math.max(14,(node.data("size")||32)*scale)};
      elements.push({data,position:{x:index*(half+corridor)+half/2+(node.position("x")-(box.x1+box.w/2))*scale,y:height/2+(node.position("y")-(box.y1+box.h/2))*scale}});
      if(shared){if(!copies.has(node.id()))copies.set(node.id(),{});copies.get(node.id())[source]=id;}
    }
    for(const edge of original.edges())elements.push({data:{...edge.data(),id:source+":"+edge.id(),source:source+":"+edge.source().id(),target:source+":"+edge.target().id(),origin:source,color:source==="base"?"#5188bb":"#d87a8a"}});
  }
  let pairs=0;
  for(const sides of copies.values())if(sides.base&&sides.paper)pairs++;
  const cy=cytoscape({container:canvas,elements,layout:{name:"preset"},style:[...sourceStyles(),
    {selector:"node",style:{"font-size":12,"text-max-width":100}},
    {selector:'node[kind="event"]',style:{"font-size":10,"background-color":"data(color)",height:20,padding:3}},
    {selector:"edge",style:{"line-color":"data(color)","target-arrow-color":"data(color)","font-size":8}},
    {selector:'edge[kind="correspondence"]',style:{"line-style":"dashed","target-arrow-shape":"none",label:"","opacity":.65,width:2,"curve-style":"bezier"}}],minZoom:.2,maxZoom:3});
  overlayUI.cy=cy;cy.fit(undefined,30);installGraphBounds(cy);installAnchoringRibbons(cy,copies,value.knowledge_sets);
  const titles=el("div",undefined,"original-overlay-titles");titles.append(el("strong","Base KG · 원래 배치"),el("strong","Paper KG · 원래 배치"));canvas.append(titles);
  cy.on("destroy",()=>titles.remove());
  $("overlay-status").textContent=`전체 공통 개념 ${fullShared.size}개 중 현재 양쪽 KG에 동시에 보이는 대응 ${pairs}쌍. 중앙 목록은 전체 공통 개념이며, 리본은 현재 표시된 실제 노드에만 연결됩니다. 두 KG의 상대 배치는 유지했습니다. 휠은 제한된 공간 이동, 확대·축소는 버튼입니다. 표시 범위는 상단 ‘각 자료 표시 명제’로 조절합니다.`;
  cy.on("tap","node",event=>{
    const node=event.target,cid=node.data("original_id");cy.elements().addClass("source-dim");
    cy.nodes().filter(n=>n.data("original_id")===cid).forEach(n=>n.closedNeighborhood().removeClass("source-dim"));
    const source=node.data("origin");
    const eventIds=node.data("kind")==="event"?[node.data("event_id")]:node.data("event_ids")||[];
    const detail=$("overlay-evidence");detail.replaceChildren(el("summary","선택한 개념·관계의 원문 근거"));
    for(const s of ["base","paper"]){const ids=s===source?eventIds:cy.nodes().filter(n=>n.data("original_id")===cid&&n.data("origin")===s).map(n=>n.data("event_ids")||[]).flat();
      for(const e of value.sources[s].events.filter(e=>ids.includes(e.event_id)))detail.append(el("small",`${s==="base"?"교과서":"논문"} · PDF p. ${e.pdf_page}`),el("blockquote",e.quote));}
    detail.open=true;
  });
  cy.on("tap",event=>{if(event.target===cy)cy.elements().removeClass("source-dim");});
}
