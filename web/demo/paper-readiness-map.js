"use strict";

// Exact-ID, exact-source projection. Shared concepts do not transfer support.
window.GraphAnchorReadingOverlay=(()=>{
  function project(graph,saved){
    const edgeIds=new Set(),nodeIds=new Set(),wholeEvents=new Set(),roleEdges=new Set(),parts=[],claims=[];
    const events=new Map(graph.events.map(e=>[e.event_id,e]));
    const units=new Map((saved?.knowledge||[]).map(u=>[u.id,u]));
    for(const claim of graph.claims){
      const unit=units.get(claim.proposition_id);
      const valid=unit&&unit.quote===claim.quote;
      claims.push({id:claim.event_id,status:valid?unit.coverage.status:'pending',reviewed:valid&&(unit.background_review_completed??!['pending','failed'].includes(unit.coverage.status)),types:unit?.types||[]});
      if(!valid)continue;
      for(const row of unit.coverage.covered||[])for(const part of row.target_parts||[]){
        const event=events.get(part.event_id);
        if(!event||!claim.member_event_ids.includes(part.event_id)||event.quote!==unit.quote||!part.text||!unit.quote.includes(part.text))continue;
        const whole=part.role==='assertion_relation'&&unit.coverage.status==='covered'&&part.text===unit.quote;
        if(whole){wholeEvents.add(event.event_id);nodeIds.add(event.event_id);}
        const roles=event.arguments.filter(a=>whole||(a.role===part.role&&a.text===part.text));
        const concepts=new Set(roles.flatMap(a=>a.concept_ids||[]));
        const edges=graph.edges.filter(e=>e.kind==='argument'&&e.event_id===event.event_id&&
          (whole||e.role===part.role)&&(concepts.has(e.source)||concepts.has(e.target)));
        for(const edge of edges){if(whole||row.function==='defines_term'||row.scope==='same_scope')roleEdges.add(edge.id);if(whole)edgeIds.add(edge.id);}
        parts.push({claim:claim.event_id,event:event.event_id,text:part.text,whole,role:part.role,function:row.function,partialScope:row.scope==='general_principle'&&row.function!=='defines_term',limitation:row.limitation,explanation:row.explanation,types:unit.types,
          // A partial assertion or modifier without a drawn concept stays a local evidence label.
          edgeIds:edges.map(e=>e.id),conceptIds:[...concepts],anchored:whole||edges.length>0});
      }
    }
    // A shared node is blue only if all its visible paper usages are explained.
    for(const node of graph.nodes.filter(n=>n.kind==='concept')){
      const usage=graph.edges.filter(e=>e.kind==='argument'&&(e.source===node.id||e.target===node.id)&&events.get(e.event_id)?.source==='paper');
      if(usage.length&&usage.every(e=>roleEdges.has(e.id)))nodeIds.add(node.id);
    }
    return {edgeIds,nodeIds,wholeEvents,parts,claims,reviewed:claims.filter(c=>c.reviewed).length,pending:claims.filter(c=>!c.reviewed).length};
  }
  function hull(points){
    const sorted=[...points].sort((a,b)=>a.x-b.x||a.y-b.y);
    if(sorted.length<3)return sorted;
    const cross=(a,b,c)=>(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
    const half=items=>{const out=[];for(const point of items){while(out.length>1&&cross(out[out.length-2],out[out.length-1],point)<=0)out.pop();out.push(point);}return out;};
    return [...half(sorted).slice(0,-1),...half([...sorted].reverse()).slice(0,-1)];
  }
  function outline(context,points){
    if(points.length<3)return;
    const mid=(a,b)=>({x:(a.x+b.x)/2,y:(a.y+b.y)/2});
    let start=mid(points[points.length-1],points[0]);context.beginPath();context.moveTo(start.x,start.y);
    points.forEach((p,i)=>{const end=mid(p,points[(i+1)%points.length]);context.quadraticCurveTo(p.x,p.y,end.x,end.y);});context.closePath();
  }
  return Object.freeze({project,hull,outline});
})();
