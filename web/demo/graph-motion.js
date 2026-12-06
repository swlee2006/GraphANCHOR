/* Incremental, constrained graph motion. Layout never changes KG semantics. */
"use strict";
function relationStrength(edge){
  const family=edge.data("family"),score=Number(edge.data("score"));
  if(family==="alignment")return 1;
  if(["prerequisite","explanation"].includes(family)&&Number.isFinite(score))return Math.max(0,Math.min(1,score));
  const count=Math.max(1,Number(edge.data("support_count"))||1);
  // Support counts are not comparable to RefD/cosine scores or model confidence.
  return count/(count+2);
}
function desiredEdgeLength(edge){
  return Number($("graph-spacing").value)/100*(150+220*(1-relationStrength(edge)));
}
function collisionPairs(cy,padding=8){
  const entries=cy.nodes().filter(n=>n.visible()).map(n=>({n,b:n.boundingBox({includeLabels:true,includeOverlays:false})})).sort((a,b)=>a.b.y1-b.b.y1);
  const pairs=[];
  for(let i=0;i<entries.length;i++)for(let j=i+1;j<entries.length;j++){
    const a=entries[i],b=entries[j];if(b.b.y1>=a.b.y2+padding)break;
    const x=Math.min(a.b.x2,b.b.x2)-Math.max(a.b.x1,b.b.x1)+padding;
    const y=Math.min(a.b.y2,b.b.y2)-Math.max(a.b.y1,b.b.y1)+padding;
    if(x>0&&y>0)pairs.push({a:a.n,b:b.n,x,y});
  }
  return pairs;
}
function separateLabels(cy){
  for(let iteration=0;iteration<100;iteration++){
    const pairs=collisionPairs(cy);if(!pairs.length)break;
    let changed=false;
    for(const pair of pairs){
      const {a,b}=pair;if(a.locked()&&b.locked())continue;
      const boxA=a.boundingBox({includeLabels:true,includeOverlays:false}),boxB=b.boundingBox({includeLabels:true,includeOverlays:false});
      const overlapX=Math.min(boxA.x2,boxB.x2)-Math.max(boxA.x1,boxB.x1)+9;
      const overlapY=Math.min(boxA.y2,boxB.y2)-Math.max(boxA.y1,boxB.y1)+9;
      if(overlapX<=0||overlapY<=0)continue;
      const horizontal=a.data("reading_spine")&&b.data("reading_spine")||$("layout").value==="network"&&overlapX<overlapY;
      const axis=horizontal?"x":"y",distance=(horizontal?overlapX:overlapY)+1;
      const sign=a.position(axis)<=b.position(axis)?-1:1;
      const shareA=a.locked()?0:b.locked()?1:.5,shareB=b.locked()?0:a.locked()?1:.5;
      a.position(axis,a.position(axis)+sign*distance*shareA);b.position(axis,b.position(axis)-sign*distance*shareB);changed=true;
    }
    if(!changed)break;
  }
}
function releaseTemporaryAnchor(){
  const node=graphWorkspace.temporaryAnchor;
  if(node&&!node.removed()&&!graphWorkspace.pins.has(workspaceKey()+":"+node.id()))node.unlock();
  graphWorkspace.temporaryAnchor=null;
}
layoutGraph=function(options={}){
  if(graphWorkspace.rendering)return;
  if(options instanceof Event)options={};
  const cy=state.cy;if(!cy||!cy.nodes().length){graphWorkspace.settled=true;return;}
  const token=++graphWorkspace.generation;graphWorkspace.layout?.stop();cy.stop(true,false);releaseTemporaryAnchor();
  graphWorkspace.settled=false;
  if(options.reset)cy.nodes().forEach(n=>{const p=n.data("learning_position");if(!n.locked()&&p)n.position(p);});
  if(options.anchor&&!options.anchor.locked()){options.anchor.lock();graphWorkspace.temporaryAnchor=options.anchor;}
  displayBackbone(cy);updateGraphDisplay();
  const nodes=cy.nodes().filter(n=>n.visible()),edges=cy.edges().filter(e=>e.visible()&&!e.hasClass("overview-hidden"));
  const anchors=(state.view.overview_groups||[]).map(g=>g.spine_node_ids?.map(id=>cy.getElementById(id)).filter(n=>n.length&&n.visible()).at(-1)).filter(Boolean);
  const gaps=[],mode=$("layout").value;
  if(mode!=="network"){
    for(let i=1;i<anchors.length;i++){
      const left=anchors[i-1],right=anchors[i];if(left.locked()&&right.locked())continue;
      const relation=edges.filter(e=>e.source().id()===left.id()&&e.target().id()===right.id()).first();
      gaps.push({axis:"x",left,right,gap:relation.length?Math.max(235,desiredEdgeLength(relation)):300});
    }
    if(mode==="overview")for(const n of nodes){
      const anchor=anchors.find(a=>a.data("reading_step")===n.data("reading_step"));
      if(!anchor||n.id()===anchor.id()||n.locked()||anchor.locked())continue;
      gaps.push({axis:"x",left:anchor,right:n,gap:-165},{axis:"x",left:n,right:anchor,gap:-165});
    }
  }
  const horizontal=anchors.filter(n=>!n.locked()).map(node=>({node,offset:0}));
  const done=()=>{
    if(token!==graphWorkspace.generation||cy!==state.cy)return;
    const start=new Map(nodes.map(n=>[n.id(),{...n.position()}]));
    // Keep an overview from becoming a tall strip; actual label bounds below
    // remain the final authority, so crowded views can expand again safely.
    if(mode!=="network"){
      const bounds=nodes.boundingBox({includeLabels:true,includeOverlays:false});
      const desiredHeight=bounds.w*Math.max(250,cy.height()-130)/Math.max(250,cy.width()-130);
      const factor=Math.max(.6,Math.min(1,desiredHeight/Math.max(1,bounds.h)));
      const center=anchors.length?anchors.reduce((sum,n)=>sum+n.position("y"),0)/anchors.length:(bounds.y1+bounds.y2)/2;
      nodes.forEach(n=>{if(!n.locked())n.position("y",center+(n.position("y")-center)*factor);});
    }
    separateLabels(cy);
    graphWorkspace.pinConflicts=collisionPairs(cy,0).filter(p=>p.a.locked()&&p.b.locked()).length;
    if(graphWorkspace.pinConflicts)toast("고정된 노드가 겹칩니다. 일부 노드의 위치 고정을 해제해 주세요.");
    const end=Object.fromEntries(nodes.map(n=>[n.id(),{...n.position()}]));
    nodes.forEach(n=>{if(!n.locked())n.position(start.get(n.id()));});
    const finish=()=>{
      if(token!==graphWorkspace.generation)return;releaseTemporaryAnchor();
      const mark=()=>{if(token!==graphWorkspace.generation)return;graphWorkspace.settled=true;saveArrangement();requestBands();};
      if(options.fit&&!matchMedia("(prefers-reduced-motion: reduce)").matches)cy.animate({fit:{eles:nodes,padding:65}},{duration:180,complete:mark});
      else{if(options.fit)cy.fit(nodes,65);mark();}
    };
    graphWorkspace.layout=nodes.layout({name:"preset",positions:end,animate:!matchMedia("(prefers-reduced-motion: reduce)").matches,animationDuration:180,fit:false,stop:finish});
    graphWorkspace.layout.run();
  };
  graphWorkspace.layout=nodes.union(edges).layout({name:"cola",animate:!matchMedia("(prefers-reduced-motion: reduce)").matches,refresh:2,
    randomize:false,centerGraph:false,fit:false,maxSimulationTime:1000,avoidOverlap:true,nodeDimensionsIncludeLabels:true,nodeSpacing:()=>24,
    handleDisconnected:true,edgeLength:desiredEdgeLength,convergenceThreshold:.025,
    gapInequalities:gaps,alignment:mode!=="network"&&horizontal.length>1?{horizontal:[horizontal]}:undefined,
    stop:done});
  if(options.fit&&!graphWorkspace.hasFitted){cy.fit(nodes,65);graphWorkspace.hasFitted=true;}
  graphWorkspace.layout.run();
};
function installElasticDrag(cy){
  let drag=null;
  cy.on("grab","node",event=>{
    ++graphWorkspace.generation;graphWorkspace.layout?.stop();releaseTemporaryAnchor();cy.stop(true,false);
    const node=event.target,neighbors=new Map();
    for(const edge of node.connectedEdges().filter(e=>e.visible())){
      const other=edge.source().id()===node.id()?edge.target():edge.source();
      if(other.locked()||other.data("reading_spine"))continue;
      const influence=.08+.17*relationStrength(edge),old=neighbors.get(other.id());
      if(!old||old.influence<influence)neighbors.set(other.id(),{node:other,position:{...other.position()},influence});
    }
    drag={node,position:{...node.position()},neighbors};graphWorkspace.settled=false;
  });
  cy.on("drag","node",event=>{
    if(!drag||drag.node.id()!==event.target.id())return;
    const delta={x:event.target.position("x")-drag.position.x,y:event.target.position("y")-drag.position.y};
    cy.batch(()=>{for(const entry of drag.neighbors.values())entry.node.position({x:entry.position.x+delta.x*entry.influence,y:entry.position.y+delta.y*entry.influence});});
    requestBands();
  });
  cy.on("dragfree","node",event=>{drag=null;layoutGraph({anchor:event.target});});
}
let motionTimer;
function scheduleMotion(){clearTimeout(motionTimer);motionTimer=setTimeout(()=>layoutGraph(),60);}
$("graph-spacing").oninput=scheduleMotion;$("graph-spacing").onchange=()=>layoutGraph();
$("graph-font").oninput=()=>{state.cy?.nodes().style("font-size",Number($("graph-font").value));scheduleMotion();};
$("graph-opacity").oninput=()=>{state.cy?.edges().not(".reading-route").style("opacity",Number($("graph-opacity").value)/100);};
$("layout").onchange=()=>layoutGraph({fit:true});
$("edge-display").onchange=()=>{updateGraphDisplay();layoutGraph();};

// A sibling sidebar reserves canvas width instead of hiding it behind controls.
const stage=el("div",undefined,"graph-stage"),frame=document.querySelector(".graph-frame");frame.before(stage);stage.append(frame,$("controls"));
$("controls").setAttribute("aria-label","그래프 표시 설정");
const controlsHeader=el("div",undefined,"controls-heading"),close=el("button",undefined,"icon-button");close.title="표시 설정 닫기";close.setAttribute("aria-label","표시 설정 닫기");const closeIcon=el("i");closeIcon.setAttribute("data-lucide","x");close.append(closeIcon);controlsHeader.append(el("strong","표시 설정"),close);$("controls").prepend(controlsHeader);
function toggleSidebar(open){$("controls").hidden=!open;stage.classList.toggle("controls-open",open);$("toggle-controls").setAttribute("aria-expanded",String(open));requestAnimationFrame(()=>{state.cy?.resize();requestBands();if(state.cy&&graphWorkspace.settled)state.cy.animate({fit:{eles:state.cy.nodes().filter(n=>n.visible()),padding:65}},{duration:180});});}
$("toggle-controls").onclick=()=>toggleSidebar($("controls").hidden);close.onclick=()=>toggleSidebar(false);
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("controls").hidden)toggleSidebar(false);});
icons();
