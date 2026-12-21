"use strict";

const conceptHistory={key:null,entries:[],index:-1,restoring:false};
function saveConceptHistoryScroll(){
  const item=conceptHistory.entries[conceptHistory.index];if(item)item.scroll=eventDetails.scrollTop;
}
function recordConceptHistory(){
  const key=state.run+"|"+(eventUI.result.revision||"");
  if(conceptHistory.key!==key){conceptHistory.key=key;conceptHistory.entries=[];conceptHistory.index=-1;}
  if(conceptHistory.restoring)return;
  const item={concept:eventUI.selectedConcept||null,claim:eventUI.focusClaim||null,
    background:eventUI.activeBackground||null,event:eventUI.selectedEvent||null,scroll:0};
  item.question=typeof readingState!=='undefined'&&item.claim?(readingState.questionSelections?.[item.claim]||[]).join(','):null;
  item.purpose=typeof readingState!=='undefined'&&item.claim?readingState.questionPurposes?.[item.claim]||'paper_analysis':null;
  const previous=conceptHistory.entries[conceptHistory.index];
  if(previous&&["concept","claim","background","event","question","purpose"].every(k=>previous[k]===item[k]))return;
  conceptHistory.entries.splice(conceptHistory.index+1);
  conceptHistory.entries.push(item);conceptHistory.index=conceptHistory.entries.length-1;
}
async function navigateConceptHistory(delta){
  const index=conceptHistory.index+delta;
  if(index<0||index>=conceptHistory.entries.length)return;
  saveConceptHistoryScroll();conceptHistory.index=index;
  const item=conceptHistory.entries[index];conceptHistory.restoring=true;
  try{
    if(item.claim&&item.question!==null&&item.question!==undefined&&typeof readingState!=='undefined'){
      readingState.questionSelections={...(readingState.questionSelections||{}),[item.claim]:item.question?item.question.split(','):[]};
      readingState.questionPurposes={...(readingState.questionPurposes||{}),[item.claim]:item.purpose};
      await loadEvents();
    }
    eventUI.selectedConcept=item.concept;
    if(item.claim)selectConceptClaim(item.claim,item.background,item.event);
    else if(item.concept)selectConceptKeyword(item.concept);
    else clearConceptFocus();
    eventDetails.scrollTop=item.scroll;
  }catch(error){eventStatus.textContent=error.message;}finally{conceptHistory.restoring=false;}
}

function fitConceptMap(){
  const cy=eventUI.cy;if(!cy)return;
  if(innerWidth<=650&&typeof readingEventGroup==='function'){
    const ids=eventUI.activeBackgroundUnit?eventUI.result.events.filter(e=>e.proposition_id===eventUI.activeBackgroundUnit).map(e=>e.event_id):eventUI.result.claims.find(c=>c.event_id===eventUI.focusClaim)?.member_event_ids;
    const group=ids?.length?readingEventGroup(cy,ids):null;
    if(group?.length){cy.resize();cy.fit(group,28);if(cy.zoom()>1.35){cy.zoom(1.35);cy.center(group);}return;}
  }
  cy.resize();cy.fit(undefined,45);
  if(innerWidth<=650&&cy.zoom()<.7){cy.zoom(.7);const selected=eventUI.selectedConcept&&cy.getElementById(eventUI.selectedConcept);cy.center(selected?.length?selected:cy.nodes('[kind="concept"]').first());}
}

function arrangeDirectedConcepts(cy,report=true,direction="LR"){
  const graph=new dagre.graphlib.Graph({multigraph:true}).setGraph({
    rankdir:direction,ranker:"network-simplex",acyclicer:"greedy",
    nodesep:28,ranksep:34,edgesep:16,marginx:20,marginy:20
  }).setDefaultEdgeLabel(()=>({}));
  const offsets=new Map();
  cy.nodes().forEach(node=>{
    const box=node.boundingBox({includeLabels:true,includeOverlays:false});
    offsets.set(node.id(),{x:(box.x1+box.x2)/2-node.position("x"),y:(box.y1+box.y2)/2-node.position("y")});
    graph.setNode(node.id(),{width:box.w+26,height:box.h+26});
  });
  // Role arrows and reviewed explanation direction guide reading order.
  // Retrieval similarity never becomes a prerequisite constraint.
  cy.edges('[kind="argument"]').forEach(edge=>graph.setEdge(edge.source().id(),edge.target().id(),{
    weight:edge.source().data("source")==="paper"||edge.target().data("source")==="paper"?4:1
  },edge.id()));
  const order=typeof readingCoreOrderEdges==='function'?readingCoreOrderEdges(eventUI.result):[];
  for(const edge of order)if(graph.hasNode(edge.source)&&graph.hasNode(edge.target))
    graph.setEdge(edge.source,edge.target,{weight:2,minlen:1},'reading-order-'+edge.id);
  eventUI.coreOrderAudit={reviewed_explanation_constraints:order.length,policy:'explanation_order_not_verified_prerequisites'};
  dagre.layout(graph);
  cy.nodes().forEach(node=>{
    const p=graph.node(node.id()),offset=offsets.get(node.id());
    node.scratch("directedRankX",p.x);
    node.position({x:p.x-offset.x,y:p.y-offset.y});
  });
  // Preserve rank and arrow direction if model-space labels need final room.
  for(let pass=0;pass<80;pass++){
    const pairs=collisionPairs(cy,6);if(!pairs.length)break;
    for(const {a,b} of pairs){
      const aa=a.boundingBox({includeLabels:true,includeOverlays:false}),bb=b.boundingBox({includeLabels:true,includeOverlays:false});
      const overlap=Math.min(aa.y2,bb.y2)-Math.max(aa.y1,bb.y1)+8;
      if(overlap<=0)continue;
      const sign=a.position("y")<=b.position("y")?-1:1;
      a.position("y",a.position("y")+sign*(overlap/2+1));b.position("y",b.position("y")-sign*(overlap/2+1));
    }
  }
  cy.edges('[kind="argument"]').forEach(edge=>edge.data("flow_return",Number(edge.target().position("x")<=edge.source().position("x"))));
  if(report)eventUI.flowStats={
    forward:cy.edges('[kind="argument"]').filter(e=>!e.data("flow_return")).length,
    returning:cy.edges('[kind="argument"]').filter(e=>e.data("flow_return")).length
  };
}

function arrangeViewportConcepts(cy){
  if(!cy.nodes().length)return;
  const candidates=[],width=Math.max(1,cy.width()-80),height=Math.max(1,cy.height()-80),target=width/height;
  const snapshot=()=>Object.fromEntries(cy.nodes().map(n=>[n.id(),{...n.position()}]));
  const restore=positions=>cy.nodes().forEach(n=>n.position(positions[n.id()]));
  const roleGraph=cy.nodes().union(cy.edges('[kind="argument"]'));
  const hasReadingOrder=typeof readingCoreOrderEdges==='function'&&readingCoreOrderEdges(eventUI.result).length>0;
  function finish(name){
    for(let pass=0;pass<100;pass++){
      const pairs=collisionPairs(cy,8);if(!pairs.length)break;
      for(const {a,b} of pairs){
        const aa=a.boundingBox({includeLabels:true}),bb=b.boundingBox({includeLabels:true});
        const ox=Math.min(aa.x2,bb.x2)-Math.max(aa.x1,bb.x1)+10,oy=Math.min(aa.y2,bb.y2)-Math.max(aa.y1,bb.y1)+10;
        if(ox<=0||oy<=0)continue;
        const axis=ox<oy?"x":"y",amount=(axis==="x"?ox:oy)/2+1,sign=a.position(axis)<=b.position(axis)?-1:1;
        a.position(axis,a.position(axis)+sign*amount);b.position(axis,b.position(axis)-sign*amount);
      }
    }
    const parts=roleGraph.components().map(group=>({group,box:group.boundingBox({includeLabels:true})}));
    if(parts.length>1&&!hasReadingOrder){
      let best;
      for(let count=1;count<=Math.min(6,parts.length);count++){
        const columns=Array.from({length:count},()=>({height:0,width:0,items:[]}));
        for(const part of [...parts].sort((a,b)=>b.box.h-a.box.h)){
          const column=columns.reduce((a,b)=>a.height<=b.height?a:b);column.items.push({part,y:column.height});column.height+=part.box.h+40;column.width=Math.max(column.width,part.box.w);
        }
        const w=columns.reduce((sum,c)=>sum+c.width+40,0),h=Math.max(...columns.map(c=>c.height)),fit=Math.min(width/w,height/h);
        if(!best||fit>best.fit)best={columns,fit};
      }
      let x=0;for(const column of best.columns){for(const {part,y} of column.items){const dx=x-part.box.x1,dy=y-part.box.y1;part.group.nodes().forEach(n=>n.position({x:n.position("x")+dx,y:n.position("y")+dy}));}x+=column.width+40;}
    }
    const box=cy.nodes().boundingBox({includeLabels:true}),fit=Math.min(width/Math.max(1,box.w),height/Math.max(1,box.h));
    const aspect=box.w/Math.max(1,box.h),collisions=collisionPairs(cy,0).length;
    candidates.push({name,positions:snapshot(),aspect,collisions,score:fit/(1+collisions),fit});
  }
  arrangeDirectedConcepts(cy,false,"LR");finish("directed_lr");
  // Pack peers within each rank, never rotate or reverse the reading axis.
  for(const component of (hasReadingOrder?[roleGraph]:roleGraph.components())){
    const ranks=new Map();
    for(const node of component.nodes()){
      const key=Math.round(node.scratch("directedRankX")*100)/100;
      if(!ranks.has(key))ranks.set(key,[]);ranks.get(key).push(node);
    }
    let x=0;
    for(const [,nodes] of [...ranks].sort((a,b)=>a[0]-b[0])){
      nodes.sort((a,b)=>a.position("y")-b.position("y"));
      const columns=nodes.length>=12?3:nodes.length>=6?2:1;
      const boxes=new Map(nodes.map(n=>[n.id(),n.boundingBox({includeLabels:true,includeOverlays:false})]));
      const cellWidth=Math.max(...[...boxes.values()].map(b=>b.w))+24;
      const rows=[];let height=0;
      for(let start=0;start<nodes.length;start+=columns){const row=nodes.slice(start,start+columns),h=Math.max(...row.map(n=>boxes.get(n.id()).h));rows.push({row,y:height,h});height+=h+24;}
      for(const {row,y,h} of rows)row.forEach((node,col)=>{
        const box=boxes.get(node.id()),dx=(box.x1+box.x2)/2-node.position("x"),dy=(box.y1+box.y2)/2-node.position("y");
        node.position({x:x+col*cellWidth+cellWidth/2-dx,y:y+h/2-height/2-dy});
      });
      x+=columns*cellWidth+70;
    }
  }
  finish("directed_lr_peer_groups");
  const preferred=candidates[1].collisions===0&&candidates[1].fit>=candidates[0].fit*.95?candidates[1]:candidates[0];
  restore(preferred.positions);
  cy.edges('[kind="argument"]').forEach(e=>e.data("flow_return",Number(e.target().position("x")<=e.source().position("x"))));
  eventUI.flowStats={forward:cy.edges('[kind="argument"]').filter(e=>!e.data("flow_return")).length,returning:cy.edges('[kind="argument"]').filter(e=>e.data("flow_return")).length};
  eventUI.layoutAudit={method:preferred.name,target_aspect:target,graph_aspect:preferred.aspect,policy:"fixed_left_to_right_ranks_peer_group_packing",candidates:candidates.map(({positions,...metadata})=>metadata)};
  eventUI.layoutWidth=cy.width();eventUI.layoutHeight=cy.height();
}

function drawConceptMap(){
  const value=eventUI.result;
  const previous={concept:eventUI.selectedConcept,claim:eventUI.focusClaim,background:eventUI.activeBackground};
  eventUI.cy?.destroy();eventUI.settled=false;eventUI.layoutMobile=innerWidth<=650;
  eventUI.selectedConcept=null;eventUI.focusClaim=null;eventUI.activeBackground=null;
  eventDetails.hidden=false;
  eventCanvas.style.height=innerWidth<=650?"68vh":Math.max(460,Math.min(760,innerHeight*.68))+"px";
  eventLegend.replaceChildren();
  for(const [color,label] of [["#5188bb","교과서 개념"],["#d87a8a","논문 개념"],["#9877c2","공통 표기"],["#bed4c6","술어·관계 묶음"]]){
    const span=el("span"),mark=el("b");mark.style.backgroundColor=color;span.append(mark,document.createTextNode(label));eventLegend.append(span);
  }
  for(const [color,line,label] of [["#a5b1aa","solid","내용 내부"],["#7fa6c4","dashed","배경 연결"],["#7fa6c4","dotted","관련 참고"]]){
    const span=el("span"),mark=el("b");mark.style.cssText=`width:20px;height:0;border-radius:0;background:transparent;border-top:2px ${line} ${color}`;
    span.append(mark,document.createTextNode(label));eventLegend.append(span);
    if(line==="dashed")span.title="화살표는 설명 방향이며, 인과·학습 순서를 보증하지 않습니다.";
    if(line==="dotted")span.title="설명 관계가 확인되지 않은 참고 연결입니다. 화살표가 없습니다.";
  }
  const elements=[...value.nodes.map(n=>{
    const context=n.kind==="event"?(n.reading_context||[]).slice(0,1):[];
    const detail=context.length?n.label+"\n"+context[0]:(n.reading_label||n.label);
    const height=context.length?Math.max(48,18*(1+Math.ceil(context[0].length/19))):28;
    return {data:{...n,label:n.label,display_label:detail,event_height:height,size:n.size||32,color:n.kind==="concept"?({base:"#5188bb",paper:"#d87a8a",both:"#9877c2"}[n.source]):"#e3ede7"}};
  }),
    ...value.edges.map(e=>({data:{...e,label:typeof readingMapEdgeLabel==="function"?readingMapEdgeLabel(e,value):eventRelationNames[e.label]||e.label,arrow:e.kind==="inter_event"&&e.label==="explicit_contrast"?"none":"triangle"}}))];
  const cy=cytoscape({container:eventCanvas,elements,layout:{name:"preset"},minZoom:.15,maxZoom:3,userZoomingEnabled:false,
    style:[
      {selector:"node",style:{label:"data(label)","font-family":"Segoe UI, Malgun Gothic, sans-serif","font-size":18,color:"#263a33","text-wrap":"wrap","text-max-width":135,"overlay-opacity":0}},
      {selector:'node[kind="concept"]',style:{label:"data(display_label)",shape:"ellipse",width:"data(size)",height:"data(size)","background-color":"data(color)","border-width":0,"text-valign":"bottom","text-margin-y":8}},
      {selector:'node[kind="event"]',style:{label:"data(display_label)",shape:"roundrectangle",width:"label",height:"data(event_height)",padding:8,"font-size":15,"text-max-width":145,"text-valign":"center","background-color":"data(color)","border-width":0}},
      {selector:"edge",style:{label:"data(label)","font-size":10,"text-background-color":"#f9fcfa","text-background-opacity":.95,"text-background-padding":2,"text-rotation":"autorotate","curve-style":"straight","target-arrow-shape":"data(arrow)","arrow-scale":.8,"line-color":"#bac3bd","target-arrow-color":"#bac3bd",width:1.2}},
      {selector:'edge[kind="explanation_candidate"]',style:{display:"none","line-style":"dashed","line-color":"#af8538","target-arrow-color":"#af8538","text-rotation":"none"}},
      {selector:'edge[kind="explanation_candidate"][requirement_reviewed=1]',style:{display:"element","line-color":"#7fa6c4","target-arrow-color":"#7fa6c4",width:1.8}},
      {selector:'edge[connection_role="context_only"]',style:{"line-style":"dotted","target-arrow-shape":"none",width:1.2}},
      {selector:'edge[kind="context_mention"]',style:{display:"none","line-style":"dotted","line-color":"#9b9b9b","target-arrow-color":"#9b9b9b","text-rotation":"none"}},
      {selector:'edge[kind="inter_event"]',style:{"line-style":"dashed","line-color":"#bac3bd","target-arrow-color":"#bac3bd","text-opacity":0}},
      {selector:".dim",style:{opacity:.12,"text-opacity":.12}},
      {selector:"edge.focus-paper,edge.focus-background",style:{width:2,"line-color":"#a5b1aa","target-arrow-color":"#a5b1aa"}},
      {selector:"node.background-secondary",style:{opacity:.58,"text-opacity":.9}},
      {selector:"edge.background-secondary",style:{opacity:.38,"text-opacity":.65,width:1.8}},
      {selector:"edge.focus-path,edge.focus-context",style:{display:"element",width:2.2,"text-opacity":1,opacity:1}},
      {selector:'edge[kind="explanation_candidate"]',style:{opacity:.28,"text-opacity":0}},
      {selector:'edge[kind="explanation_candidate"].dim',style:{opacity:.06,"text-opacity":0}},
      {selector:'edge.relation-hover,edge.background-active-link',style:{opacity:1,"text-opacity":1,width:2.4}},
      {selector:'edge.group-connection-replaced',style:{opacity:0,"text-opacity":0}},
      {selector:'.background-preview',style:{opacity:1,"text-opacity":1}},
      {selector:'edge.background-preview',style:{"line-color":"#a5b1aa","target-arrow-color":"#a5b1aa"}},
      {selector:"node.selected-concept",style:{"border-width":3,"border-color":"#263e32"}},
      {selector:'node[kind="event"].focus-paper,node[kind="event"].focus-background',style:{"background-color":"#e3ede7"}}
    ]});
  eventUI.cy=cy;
  arrangeViewportConcepts(cy);if(typeof arrangeReadingSources==="function")arrangeReadingSources(cy,value);
  eventUI.settled=true;fitConceptMap();installGraphBounds(cy);
  if(typeof installClaimHighlights==="function")installClaimHighlights(cy,value);
  cy.on("tap",'node[kind="concept"]',event=>selectConceptKeyword(event.target.id()));
  cy.on("tap",'node[kind="event"],edge[kind="argument"]',event=>{
    const eid=event.target.data("event_id");
    const linked=value.claims.filter(c=>c.member_event_ids.includes(eid)||c.background_event_ids.includes(eid));
    const claim=linked.find(c=>c.event_id===eventUI.focusClaim)||linked.find(c=>c.event_id===readingState.backgroundTarget)||linked[0];
    if(claim){eventUI.selectedConcept=null;selectConceptClaim(claim.event_id,claim.background_event_ids.includes(eid)?eid:null,eid);}
  });
  cy.on("tap",'edge[kind="explanation_candidate"]',event=>selectConceptClaim(event.target.data("p_event_id"),event.target.data("background_event_id")||event.target.data("source")));
  cy.on("mouseover",'edge[kind="explanation_candidate"]',event=>event.target.addClass("relation-hover"));
  cy.on("mouseout",'edge[kind="explanation_candidate"]',event=>event.target.removeClass("relation-hover"));
  cy.on("tap",event=>{if(event.target===cy){if(typeof selectReadingBackgroundArea==="function"&&selectReadingBackgroundArea(event.renderedPosition))return;clearConceptFocus();}});
  cy.on("mouseover","node",event=>{eventCanvas.title=event.target.data("label");});
  eventCanvas.onwheel=event=>{event.preventDefault();if(event.ctrlKey){const r=eventCanvas.getBoundingClientRect();cy.zoom({level:Math.max(.15,Math.min(3,cy.zoom()*Math.exp(-event.deltaY*.008))),renderedPosition:{x:event.clientX-r.left,y:event.clientY-r.top}});}else cy.panBy({x:-event.deltaX,y:-event.deltaY});};
  eventCanvas.ontouchstart=()=>cy.userZoomingEnabled(true);eventCanvas.ontouchend=()=>cy.userZoomingEnabled(false);
  if(previous.concept&&value.nodes.some(n=>n.id===previous.concept))selectConceptKeyword(previous.concept);
  else if(previous.claim&&value.claims.some(c=>c.event_id===previous.claim))selectConceptClaim(previous.claim,previous.background&&value.events.some(e=>e.event_id===previous.background)?previous.background:null);
  else{if(typeof applyReadingOverview==="function")applyReadingOverview();renderConceptInspector();}
}

function clearConceptFocus(){
  if(!conceptHistory.restoring)saveConceptHistoryScroll();
  eventUI.selectedConcept=null;eventUI.focusClaim=null;eventUI.activeBackground=null;
  eventUI.selectedEvent=null;
  eventUI.previewBackground=null;
  eventUI.cy?.elements().removeClass("dim focus-paper focus-background focus-path focus-context selected-concept background-secondary background-active-link relation-hover group-connection-replaced");
  if(typeof applyReadingOverview==="function")applyReadingOverview();renderConceptInspector();
}

function selectConceptKeyword(cid){
  if(!conceptHistory.restoring)saveConceptHistoryScroll();
  eventDetails.scrollTop=0;
  eventUI.selectedConcept=cid;
  const node=eventUI.result.nodes.find(n=>n.id===cid);
  const first=node?.paper_event_ids?.includes(eventUI.focusClaim)?eventUI.focusClaim:node?.paper_event_ids?.[0];
  if(first)selectConceptClaim(first,null,null,true);
  else{eventUI.focusClaim=null;eventUI.activeBackground=null;eventUI.selectedEvent=null;eventUI.cy.elements().removeClass("dim focus-paper focus-background focus-path focus-context selected-concept background-secondary background-active-link relation-hover");eventUI.cy.getElementById(cid).addClass("selected-concept");renderConceptInspector();}
}

function selectConceptClaim(id,background=null,exactEvent=null,fromKeyword=false){
  if(!conceptHistory.restoring&&!fromKeyword)saveConceptHistoryScroll();
  const cy=eventUI.cy,value=eventUI.result,claim=value.claims.find(c=>c.event_id===id);if(!claim)return;
  const sameClaim=eventUI.focusClaim===id;
  eventUI.focusClaim=id;eventUI.activeBackground=background;
  if(!sameClaim||fromKeyword)eventDetails.scrollTop=0;
  eventUI.selectedEvent=exactEvent||background||id;
  const backgroundUnit=value.events.find(e=>e.event_id===background)?.proposition_id;
  const papers=new Set(claim.paper_event_ids),bases=new Set(background?value.events.filter(e=>e.proposition_id===backgroundUnit&&claim.background_event_ids.includes(e.event_id)).map(e=>e.event_id):claim.background_event_ids);
  eventUI.activeBackgroundUnit=backgroundUnit||null;
  cy.elements().removeClass("dim focus-paper focus-background focus-path focus-context selected-concept background-active-link relation-hover group-connection-replaced").addClass("dim");
  const showGroup=(ids,style)=>{
    const group=cy.elements().filter(e=>ids.has(e.data("event_id"))&&!['concept','context_mention'].includes(e.data("kind")));
    group.removeClass("dim").addClass(style);group.edges().connectedNodes().removeClass("dim");
  };
  showGroup(papers,"focus-paper");showGroup(bases,"focus-background");
  cy.elements().removeClass("background-secondary");
  const selectedPaths=cy.edges().filter(e=>e.data("kind")==="explanation_candidate"&&e.data("p_event_id")===id&&bases.has(e.data("background_event_id")||e.data("source"))).removeClass("dim").addClass("focus-path");
  if(background)selectedPaths.addClass("background-active-link");
  cy.edges().filter(e=>e.data("kind")==="inter_event"&&papers.has(e.data("source"))&&papers.has(e.data("target"))).removeClass("dim").addClass("focus-path");
  cy.edges().filter(e=>e.data("kind")==="context_mention"&&e.data("source")===eventUI.selectedConcept&&(papers.has(e.data("event_id"))||bases.has(e.data("event_id")))).removeClass("dim").addClass("focus-context");
  if(eventUI.selectedConcept)cy.getElementById(eventUI.selectedConcept).removeClass("dim").addClass("selected-concept");
  renderConceptInspector();
}

const conceptDetailCache=new Map();
function conceptDetailEntry(node){
  const run=state.run,key=run+":"+node.id;
  if(conceptDetailCache.has(key))return conceptDetailCache.get(key);
  const entry={status:node.core_node_ids.length?"loading":"complete",definitions:[],related:[],error:false};
  conceptDetailCache.set(key,entry);
  if(!node.core_node_ids.length)return entry;
  Promise.all(node.core_node_ids.map(id=>api("/api/runs/"+run+"/concepts/"+encodeURIComponent(id)).catch(()=>{entry.error=true;return null;}))).then(results=>{
    const seen=new Set();
    for(const result of results.filter(Boolean)){
      for(const definition of result.definitions){
        const pages=definition.evidence.map(e=>e.pdf_page).filter(Boolean);
        const id=definition.text+"|"+pages.join(",");
        if(seen.has(id))continue;seen.add(id);
        entry.definitions.push({text:definition.text,pages,basis:definition.basis});
      }
      entry.related.push(...result.related);
    }
    entry.status="complete";
    if(state.run===run&&eventUI.active&&eventUI.selectedConcept===node.id)renderConceptInspector();
  });
  return entry;
}

function renderConceptInspector(){
  const value=eventUI.result,cid=eventUI.selectedConcept,node=value.nodes.find(n=>n.id===cid);
  const scroll=eventDetails.scrollTop;eventDetails.hidden=false;eventDetails.replaceChildren();
  recordConceptHistory();
  const navigation=el("nav",undefined,"concept-history");navigation.setAttribute("aria-label","키워드 탐색 이력");
  for(const [delta,name,iconName] of [[-1,"이전","arrow-left"],[1,"다음","arrow-right"]]){
    const button=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide=iconName;button.append(icon);
    button.type="button";button.title=name;button.setAttribute("aria-label",name);button.dataset.history=String(delta);
    button.disabled=delta<0?conceptHistory.index<=0:conceptHistory.index>=conceptHistory.entries.length-1;
    button.onclick=()=>navigateConceptHistory(delta);navigation.append(button);
  }
  eventDetails.append(navigation);
  const heading=el("div",undefined,"concept-panel-heading");heading.append(el("h3",node?.label||"논문 문장"));
  const reset=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide="rotate-ccw";reset.append(icon);reset.title="선택 해제";reset.setAttribute("aria-label","선택 해제");reset.onclick=clearConceptFocus;heading.append(reset);eventDetails.append(heading);
  const contextBindings=[];
  for(const event of value.events||[]){
    if(node&&!node.event_ids?.includes(event.event_id))continue;
    if(!node&&event.event_id!==eventUI.selectedEvent)continue;
    for(const arg of event.arguments){
      const binding=arg.context_resolution;
      if(binding&&(!node||arg.concept_ids.includes(cid)))contextBindings.push(binding);
    }
  }
  let contextSection;
  if(contextBindings.length){
    const section=el("details");section.append(el("summary","원문 표현과 문맥 대응"));
    const seen=new Set();
    for(const binding of contextBindings){
      const key=binding.original_text+"|"+binding.entity+"|"+binding.evidence;if(seen.has(key))continue;seen.add(key);
      section.append(el("p",binding.original_text+" → "+(binding.status==="resolved"?binding.entity:binding.status==="ambiguous"?"대응 모호":"미해결")));
      if(binding.evidence)section.append(el("blockquote",binding.evidence),el("small","원문 문맥 근거 · PDF p. "+(binding.reference_pdf_page||"?")+" · 모델 대응 후보"));
    }
    contextSection=section;
  }
  if(node){
    eventDetails.append(el("small",{base:"교과서",paper:"논문",both:"교과서·논문 공통 표기"}[node.source]));
    const entry=conceptDetailEntry(node),definition=el("section",undefined,"concept-definition");
    definition.id="concept-definition";definition.dataset.status=entry.status;definition.append(el("h4","정의 · 교과서 Glossary"));
    const definitions=[...entry.definitions];
    for(const d of value.definitions[cid]||[]){
      if(!definitions.some(item=>item.text===d.quote))definitions.push({text:d.quote,pages:d.pdf_page?[d.pdf_page]:[],basis:"own_glossary"});
    }
    for(const d of definitions){definition.append(el("p",d.text));if(d.pages.length)definition.append(el("small","교과서 · PDF p. "+d.pages.join(", ")));if(d.basis!=="own_glossary")definition.append(el("small","동일 표기 정의 · 논문에서의 의미 일치는 미검증"));}
    if(definitions.length)eventDetails.append(definition);
    if(entry.related.length){
      const related=el("details");related.append(el("summary","기존 개념 관계"));
      const seen=new Set();
      for(const item of entry.related){
        const key=item.node_id+":"+item.relation_type;if(seen.has(key))continue;seen.add(key);
        const visible=value.nodes.find(n=>n.kind==="concept"&&n.core_node_ids.includes(item.node_id));
        const label=item.label+" · "+(relationNames[item.relation_type]||item.relation_type);
        if(visible){const button=el("button",label,"event-relation-button");button.onclick=()=>selectConceptKeyword(visible.id);related.append(button);}
        else related.append(el("p",label,"concept-muted"));
      }
      eventDetails.append(related);
    }
  }
  if(contextSection)eventDetails.append(contextSection);
  const selected=value.claims.find(c=>c.event_id===eventUI.focusClaim);
  if(selected){
    const exact=value.events.find(e=>e.event_id===eventUI.selectedEvent)||value.events.find(e=>e.event_id===selected.event_id);
    const sentence=el("section",undefined,"concept-selected-sentence");sentence.id="concept-selected-sentence";
    sentence.dataset.eventId=exact.event_id;
    sentence.append(el("h4",exact.source==="base"?"선택한 교과서 문장":"논문 핵심 문장 "+selected.number),
      el("small",(exact.source==="base"?"교과서":"논문")+" · PDF p. "+(exact.pdf_page||"?")),el("blockquote",exact.quote));
    const sourceButton=el("button",undefined,"secondary");sourceButton.id="open-source-pdf";
    const sourceIcon=el("i");sourceIcon.dataset.lucide="file-search";
    sourceButton.append(sourceIcon,document.createTextNode("PDF 원문 확인"));
    sourceButton.disabled=!exact.pdf_page;sourceButton.onclick=()=>openSourcePdf(exact);sentence.append(sourceButton);
    eventDetails.append(sentence);
    if(node&&!node.role_event_ids.some(id=>selected.member_event_ids.includes(id)))eventDetails.append(el("p","이 개념은 원문에 언급되지만, 해당 문장의 참여 역할로는 분리되지 않았습니다.","concept-caution"));
  }
  const claims=node?value.claims.filter(c=>node.paper_event_ids.includes(c.event_id)):value.claims;
  eventDetails.append(el("h4",node?"관련 논문 문장":"표시한 논문 문장"));
  const list=el("div",undefined,"concept-claim-list");
  claims.forEach(claim=>{
    const p=value.events.find(e=>e.event_id===claim.event_id),roleLabel=role=>(p.arguments.find(a=>a.role===role)?.concept_ids||[]).map(c=>value.participant_labels[c]||c).join(" / ");
    const title=[roleLabel("ARG0"),value.nodes.find(n=>n.id===p.event_id)?.label||p.predicate.text,roleLabel("ARG1")].filter(Boolean).join(" → ");
    const button=el("button","논문 핵심 문장 "+claim.number+" · "+title,"concept-claim-option");button.dataset.claimId=claim.event_id;
    button.setAttribute("aria-pressed",String(claim.event_id===eventUI.focusClaim));button.onclick=()=>selectConceptClaim(claim.event_id);list.append(button);
  });eventDetails.append(list);
  if(selected){
    const basis=selected.selection_basis,why=el("details");why.id="claim-selection-reason";
    if(value.selection_summary?.shared_with_pdf)why.append(el("summary","이 문장을 먼저 보여주는 이유"),el("p",basis.shared_importance_rank?`원문 PDF와 공유하는 중요도 후보 순위 ${basis.shared_importance_rank}위입니다. ${value.selection_summary.method==="paper_content_role_reviewed_selection"?"분야 배경·연구 방법·새로운 기여·실험 결과·결론에서 중요한 내용을 골라 구성합니다. 새로운 기여는 논문 저자가 제시하는 내용입니다.":value.selection_summary.method==="abstract_guided_importance_mmr"?"초록 관련성을 우선하고 문장 간 연결과 중복을 함께 고려합니다.":"확인 가능한 문장 간 연결을 기준으로 선정합니다."}`:"개별 탐색으로 선택한 문장입니다. 자동 강조 순위에 포함되지 않을 수 있습니다."),el("small","핵심 기여나 학습 필요성을 직접 측정한 검증된 중요도는 아닙니다."));
    else why.append(el("summary","이 문장을 먼저 보여주는 이유"),
      el("p",basis.anchor_paragraph?"논문 도입 문맥의 문장입니다. 참여 역할을 갖춘 사건을 우선합니다.":"참여 역할을 갖추고 원문 위치를 확인할 수 있는 문장 후보입니다."),
      el("p",basis.generic_predicate_penalty?"일반적인 술어로 분류되어 우선순위 감점이 적용됩니다.":"일반적인 술어보다 구체적인 관계를 우선하는 규칙을 적용했습니다."),
      el("small","읽기 준비에 중요한 문장을 고르려는 대리 기준입니다. 핵심 기여·학습 필요성을 직접 측정한 점수는 아닙니다."));
    eventDetails.append(why);
    eventDetails.append(el("h4","배경 문장 후보 "+selected.paths.length+"개"));
    if(!selected.paths.length)eventDetails.append(el("p",state.runInfo?.textbook_name==="교과서 미제공"?"교과서 미제공: 배경 지식 연결은 분석하지 않았습니다.":"현재 분석 범위에서는 연결 후보를 찾지 못했습니다. 교과서에 지식이 없다는 판정은 아닙니다.","concept-caution"));
    else{
      eventDetails.append(el("small","검색·참여 개념에 따른 후보이며 필수 선수지식으로 검증되지는 않았습니다."));
      selected.paths.forEach(path=>{
        const b=value.events.find(e=>e.event_id===path.background_event_id),section=el("section",undefined,"concept-background-entry");
        const button=el("button",(b.source==="base"?"교과서":"논문 내부 배경")+" · p. "+(b.pdf_page||"?")+" · "+(path.k_text.length>100?path.k_text.slice(0,100)+"…":path.k_text),"concept-claim-option");button.dataset.backgroundId=b.event_id;
        button.setAttribute("aria-pressed",String(eventUI.activeBackground===b.event_id));button.onclick=()=>selectConceptClaim(selected.event_id,b.event_id);section.append(button);
        const evidence=el("details");evidence.append(el("summary",b.source==="base"?"교과서의 배경 설명 근거":"논문 내부의 배경 설명 근거"),el("p",path.k_text),el("blockquote",b.quote));
        const subclaim=value.events.find(e=>e.event_id===path.explained_event_id);evidence.append(el("small","대응하는 논문 사건: "+subclaim.predicate.text));
        const audit=el("details");audit.append(el("summary","연결 근거와 점수"),el("pre",JSON.stringify(path,null,2)));evidence.append(audit);section.append(evidence);eventDetails.append(section);
      });
    }
    const audit=el("details");audit.append(el("summary","사건·역할·조건"),el("pre",JSON.stringify(value.events.filter(e=>selected.member_event_ids.includes(e.event_id)),null,2)));eventDetails.append(audit);
  }
  eventDetails.scrollTop=scroll;icons();
}
