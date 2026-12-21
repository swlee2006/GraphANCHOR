"use strict";

// Book identity and visibility never alter the source graph or its layout.
window.GraphAnchorBookLayers={
  books:new Map(),hidden:new Set(),
  setBooks(books){this.books=new Map(books.map(b=>[b.id,b]));},
  id(part){return part.bookId||part.source?.textbook?.id||(this.books.size===1?[...this.books.keys()][0]:'legacy');},
  color(id){const color=this.books.get(id)?.color;return /^#[0-9a-f]{6}$/i.test(color||'')?color:'#3578ad';},
  entries(part){return part.contributions||[{bookId:this.id(part),source:part.source,preparationId:part.preparationId}];},
  visible(part){const contributions=this.entries(part).filter(c=>!this.hidden.has(c.bookId));if(!contributions.length)return null;const [lead]=contributions;return {...part,contributions,source:lead.source,preparationId:lead.preparationId,graphSpans:lead.graphSpans,targetSpan:lead.targetSpan,partialScope:lead.partialScope,relatedPreparationIds:contributions.map(c=>c.preparationId).filter(Boolean)};},
  colors(part){return [...new Set(this.entries(part).map(c=>this.color(c.bookId)))];},
  paint(context,part,box,alpha){const colors=this.colors(part);context.save();context.clip();context.globalAlpha=alpha;const width=(box.x2-box.x1)/colors.length;colors.forEach((color,i)=>{context.fillStyle=color;context.fillRect(box.x1+i*width,box.y1,width+1,box.y2-box.y1);});context.restore();},
};

// Exact-ID, exact-source projection. Shared concepts do not transfer support.
window.GraphAnchorReadingOverlay=(()=>{
  function locatorWords(text){
    return (text||'').normalize('NFKC').toLowerCase().match(/[\p{L}\p{N}]+/gu)?.map(word=>
      word.length>4&&word.endsWith('ies')?word.slice(0,-3)+'y':
        word.length>3&&/[^su]s$/.test(word)?word.slice(0,-1):word
    ).join(' ')||'';
  }
  function includesLocator(text,locator){
    return Boolean(locator)&&(' '+text+' ').includes(' '+locator+' ');
  }
  function adjacentLocators(quote,spans){
    const single=spans.filter(text=>locatorWords(text).split(' ').length===1);
    const positions=single.map(text=>({text,start:quote.indexOf(text)})).filter(loc=>
      loc.start>=0&&quote.lastIndexOf(loc.text)===loc.start).sort((a,b)=>a.start-b.start);
    const merged=[];
    for(const loc of positions){
      const end=loc.start+loc.text.length;
      const last=merged.at(-1);
      if(last&&/^ +$/.test(quote.slice(last.end,loc.start))){
        last.end=end;last.parts.push(loc.text);
      }else merged.push({start:loc.start,end,parts:[loc.text]});
    }
    const joined=merged.filter(loc=>loc.parts.length>1);
    const consumed=new Set(joined.flatMap(loc=>loc.parts));
    return [...new Set([...spans.filter(text=>!consumed.has(text)),...joined.map(loc=>quote.slice(loc.start,loc.end))])];
  }
  function locateAspects(nodes,spans){
    const names=nodes.map(node=>({id:node.id,name:locatorWords(node.label),label:node.label}));
    const anchored=[];
    for(const span of spans){
      const location=locatorWords(span).replace(/^(?:a|an|the) /,'');
      const complete=names.filter(node=>includesLocator(location,node.name));
      for(const node of complete){
        if(complete.some(other=>other.name!==node.name&&includesLocator(other.name,node.name)))continue;
        anchored.push({id:node.id,facet:null,span});
      }
      const compounds=names.filter(node=>!complete.includes(node)&&includesLocator(node.name,location));
      if(compounds.length!==1)continue;
      const node=compounds[0];
      const alternatives=node.label.split(/\b(?:or|and)\b/i).map(text=>text.trim());
      const named=alternatives.length>1&&alternatives.find(text=>{
        const branch=locatorWords(text);
        return branch===location||branch.startsWith(location+' ');
      });
      // A shared suffix such as "connection" is not the second alternative.
      const sharedSuffix=alternatives.length>1&&!named&&alternatives.some(text=>
        locatorWords(text).endsWith(' '+location));
      anchored.push({id:node.id,facet:named||span,span,sharedSuffix});
    }
    return anchored;
  }
  function project(graph,saved){
    const edgeIds=new Set(),nodeIds=new Set(),wholeEvents=new Set(),roleEdges=new Set(),facetNodeIds=new Set(),facetEvents=new Map(),parts=[],claims=[];
    const events=new Map(graph.events.map(e=>[e.event_id,e]));
    const units=new Map((saved?.knowledge||[]).map(u=>[u.id,u]));
    for(const claim of graph.claims){
      const unit=units.get(claim.proposition_id);
      const valid=unit&&unit.quote===claim.quote;
      claims.push({id:claim.event_id,status:valid?unit.coverage.status:'pending',reviewed:valid&&(unit.preparation?.length>0||(unit.background_review_completed??!['pending','failed'].includes(unit.coverage.status))),types:unit?.types||[]});
      if(!valid)continue;
      // A reviewed foundation is local to its claim, not proof of the novel relation.
      for(const r of unit.preparation||[]){
        if(!['confirmed','partial'].includes(r.status)||!r.source?.quote||!unit.quote.includes(r.anchor)||r.target!==unit.id||(r.target_span&&!unit.quote.includes(r.target_span)))continue;
        // A useful textbook passage can remain in the inspector even when
        // no exact paper location passed the final alignment review.
        if(Array.isArray(r.graph_spans)&&!r.graph_spans.length)continue;
        const normalize=text=>(text||'').normalize('NFKC').toLowerCase().replace(/\s+/g,' ').trim();
        const localEvents=claim.member_event_ids.map(id=>events.get(id)).filter(Boolean);
        const localConcepts=new Set(localEvents.flatMap(e=>e.arguments.flatMap(a=>a.concept_ids||[])));
        const supportedNames=new Set([r.label,r.target_span].filter(Boolean).map(normalize));
        const wordForm=text=>normalize(text).replace(/[^\p{L}\p{N}]+/gu,' ').trim();
        const topicWords=new Set(wordForm(r.label).split(' ')),span=' '+wordForm(r.target_span)+' ';
        const localNodes=graph.nodes.filter(n=>n.kind==='concept'&&localConcepts.has(n.id));
        const contains=phrase=>{const words=wordForm(phrase);return words&&span.includes(' '+words+' ');};
        const relationKinds=new Set(['provides_principle','explains_process','explains_measure','justifies','contrasts']);
        const relationEvent=r.status==='confirmed'&&r.scope==='same_scope'&&relationKinds.has(r.relation)
          ?localEvents.find(event=>{
            const participants=event.arguments.filter(a=>a.concept_ids?.length);
            const qualifiers=[...(event.qualifiers||[]),...(event.conditions||[])].map(a=>a.text);
            const modifiers=Object.values(event.modifiers||{}).flat();
            return !event.predicate?.implicit&&contains(event.predicate?.text)&&participants.length>=2&&
              [...participants.map(a=>a.text),...qualifiers,...modifiers].every(contains);
          }):null;
        const conditionEvent=r.relation==='bounds_conditions'
          ?localEvents.find(event=>[...(event.qualifiers||[]),...event.arguments.filter(a=>String(a.role).startsWith('ARGM-'))].some(a=>contains(a.text))):null;
        const directConcepts=localNodes.filter(n=>{
          const name=wordForm(n.label);
          // This is positioning of an already reviewed facet, not evidence by keywords.
          return (supportedNames.has(normalize(n.label))&&(!r.target_span||contains(n.label)))||
            (r.target_span&&contains(n.label)&&name.split(' ').every(w=>topicWords.has(w)));
        });
        let concepts=directConcepts.map(n=>n.id);
        let locatedBySpan=false;
        if(!concepts.length&&r.target_span){
          // A textbook heading can name the background in different words.
          // Use the unique most specific concept contained in the reviewed
          // paper span, without coloring related concepts elsewhere in the claim.
          const names=localNodes.map(node=>({node,name:wordForm(node.label)})).filter(n=>n.name&&span.includes(' '+n.name+' '));
          const mostSpecific=names.filter(({name})=>!names.some(other=>other.name!==name&&(' '+other.name+' ').includes(' '+name+' ')));
          const topicScore=({name})=>name.split(' ').filter(word=>topicWords.has(word)).length;
          const ranked=mostSpecific.sort((a,b)=>topicScore(b)-topicScore(a));
          if(ranked.length===1||(ranked.length>1&&topicScore(ranked[0])>topicScore(ranked[1]))){
            concepts=[ranked[0].node.id];
            locatedBySpan=true;
          }
        }
        const graphSpans=Array.isArray(r.graph_spans)
          ?adjacentLocators(unit.quote,r.graph_spans.filter(text=>typeof text==='string'&&text.trim()&&unit.quote.includes(text)))
          :null;
        const anchorForSpans=spans=>{
          const locations=localEvents.filter(event=>{
            const text=[event.predicate?.text,...event.arguments.map(a=>a.text),...(event.qualifiers||[]).map(q=>q.text)].map(locatorWords);
            return spans.some(span=>text.some(value=>includesLocator(value,locatorWords(span))));
          });
          return locations.length===1?locations[0].event_id:null;
        };
        const mapped=graphSpans===null?null:locateAspects(localNodes,graphSpans);
        const anchoredNodes=new Set(mapped?.filter(a=>!a.facet).map(a=>a.id));
        const relationMapped=mapped===null||(graphSpans.some(text=>locatorWords(text)===locatorWords(relationEvent?.predicate?.text))&&
          relationEvent?.arguments.flatMap(a=>a.concept_ids||[]).every(id=>anchoredNodes.has(id)));
        const relationEdges=relationEvent&&relationMapped?graph.edges.filter(e=>e.kind==='argument'&&e.event_id===relationEvent.event_id):[];
        if(relationEdges.length){
          concepts=[...new Set(relationEvent.arguments.flatMap(a=>a.concept_ids||[]))];
          for(const edge of relationEdges)edgeIds.add(edge.id);
        }
        if(!relationEdges.length){
          if(mapped!==null)concepts=[...new Set(mapped.map(a=>a.id))];
          else if(conditionEvent)concepts=[];
        }
        for(const id of concepts){const uses=facetEvents.get(id)||new Set();
          for(const e of graph.edges)if(e.kind==='argument'&&claim.member_event_ids.includes(e.event_id)&&(e.source===id||e.target===id))uses.add(e.event_id);
          facetEvents.set(id,uses);
        }
        // Exact supported concept labels can live inside a longer D argument. Match
        // within the selected claim, not by whole-role string equality or globally.
        if(mapped===null&&!locatedBySpan&&r.status==='confirmed'&&r.intent==='what'&&r.relation==='defines')for(const id of concepts){
          for(const e of graph.edges)if(e.kind==='argument'&&claim.member_event_ids.includes(e.event_id)&&(e.source===id||e.target===id))roleEdges.add(e.id);
        }
        const part={claim:claim.event_id,event:(relationEvent||conditionEvent)?.event_id||claim.event_id,text:r.label,whole:false,role:'background_requirement',types:[r.knowledge_type],conceptIds:concepts,edgeIds:relationEdges.map(e=>e.id),anchored:concepts.length>0,
          scopeKind:relationEdges.length?'relation':conditionEvent?'condition':concepts.length?'concept':'foundation',
          partialScope:r.status==='partial'||(r.scope==='general_principle'&&r.relation!=='defines'),intent:r.intent,function:r.relation,
          preparationId:r.id,targetSpan:r.target_span,graphSpans,relatedPreparationIds:[r.id],source:r.source,explanation:r.explanation,limitation:r.limitation};
        if(graphSpans?.length&&!concepts.length)part.anchorEvent=anchorForSpans(graphSpans);
        function evidenceAt(span){
          const links=(r.graph_evidence||[]).filter(link=>includesLocator(locatorWords(span),locatorWords(link.span)));
          const sources=r.sources?.length?r.sources:[r.source];
          const hit=links.find(link=>sources[link.source]);
          return {source:hit?sources[hit.source]:r.source,
                  graphSpans:[span],aspectLabels:links.length?links.map(link=>link.span):[span]};
        }
        if(mapped?.length&&!relationEdges.length){
          const locations=new Map();
          for(const aspect of mapped){
            const otherAspects=mapped.filter(other=>other!==aspect&&other.id===aspect.id);
            if(aspect.facet&&otherAspects.some(other=>!other.facet||
              (aspect.sharedSuffix&&!other.sharedSuffix)||
              (locatorWords(other.facet)!==locatorWords(aspect.facet)&&includesLocator(locatorWords(other.facet),locatorWords(aspect.facet)))))continue;
            const key=aspect.id+'|'+(aspect.facet||'');
            const evidence=evidenceAt(aspect.span);
            if(!locations.has(key))locations.set(key,{...part,...evidence,conceptIds:[aspect.id],scopeKind:'concept',
              anchored:true,facet:aspect.facet});
            else{
              const location=locations.get(key);
              location.aspectLabels=[...new Set([...location.aspectLabels,...evidence.aspectLabels])];
              location.graphSpans=[...new Set([...location.graphSpans,...evidence.graphSpans])];
            }
          }
          // A source-reviewed phrase can clarify a predicate and one of its
          // participants without supporting the whole research assertion.
          // Keep this explicitly weaker than a fully explained relation.
          for(const location of locations.values()){
            if(location.facet)continue;
            const id=location.conceptIds[0],node=localNodes.find(n=>n.id===id);
            if(!node)continue;
            const matches=[];
            for(const event of localEvents){
              const predicate=locatorWords(event.predicate?.text);
              if(event.predicate?.implicit||!predicate||/^(?:is|are|was|were|be|has|have|had)$/.test(predicate))continue;
              const edges=graph.edges.filter(e=>e.kind==='argument'&&e.event_id===event.event_id&&(e.source===id||e.target===id));
              if(!edges.length)continue;
              const link=(r.graph_evidence||[]).find(link=>link.quote&&includesLocator(locatorWords(link.span),predicate)&&includesLocator(locatorWords(link.span),locatorWords(node.label)));
              if(!link)continue;
              matches.push({event,edges,link});
            }
            if(matches.length===1){
              const {event,edges,link}=matches[0];
              Object.assign(location,evidenceAt(link.span),{scopeKind:'relation-facet',event:event.event_id,partialScope:true,
                edgeIds:edges.map(e=>e.id)});
            }
          }
          parts.push(...locations.values());
        }else if(relationEdges.length||!graphSpans?.length)parts.push(part);
        if(graphSpans?.length&&!relationEdges.length){
          // An exact phrase not drawn by the extraction belongs next to its claim,
          // without borrowing the location or color of another keyword.
          const unmatched=graphSpans.filter(text=>{
            const words=locatorWords(text);
            return words.split(' ').length>=2&&words.split(' ').length<=7&&
              !mapped.some(aspect=>includesLocator(words,locatorWords(aspect.span)));
          });
          const phrases=unmatched.filter(text=>!unmatched.some(other=>other!==text&&
            locatorWords(other)!==locatorWords(text)&&includesLocator(locatorWords(text),locatorWords(other))));
          for(const span of phrases)parts.push({...part,...evidenceAt(span),text:span,conceptIds:[],anchored:false,anchorEvent:anchorForSpans([span]),
            targetSpan:span,scopeKind:'claim-detail'});
          if(!mapped.length&&!phrases.length)parts.push(part);
        }
      }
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
        const source=unit.coverage.answers?.find(a=>a.unit?.id===row.unit_id)?.unit;
        const sourceTypes=[...new Set((source?.frames||[]).filter(f=>(row.background_event_ids||[]).includes(f.event_id)).flatMap(f=>f.types||[]))];
        parts.push({claim:claim.event_id,event:event.event_id,text:part.text,whole,source,role:part.role,function:row.function,partialScope:row.scope==='general_principle'&&row.function!=='defines_term',limitation:row.limitation,explanation:row.explanation,types:sourceTypes.length?sourceTypes:(source?.types||[]),
          // A partial assertion or modifier without a drawn concept stays a local evidence label.
          edgeIds:edges.map(e=>e.id),conceptIds:[...concepts],anchored:whole||edges.length>0});
      }
    }
    // A shared node is blue only if all its visible paper usages are explained.
    for(const node of graph.nodes.filter(n=>n.kind==='concept')){
      const usage=graph.edges.filter(e=>e.kind==='argument'&&(e.source===node.id||e.target===node.id)&&events.get(e.event_id)?.source==='paper');
      if(usage.length&&usage.every(e=>roleEdges.has(e.id)))nodeIds.add(node.id);
      if(usage.length&&usage.every(e=>facetEvents.get(node.id)?.has(e.event_id)))facetNodeIds.add(node.id);
    }
    // One visual location for the same exact reviewed aspect, regardless of
    // how many books cite it. All original questions remain in the inspector.
    for(const part of parts)part.contributions=[{bookId:GraphAnchorBookLayers.id(part),source:part.source,
      preparationId:part.preparationId,aspectLabels:part.aspectLabels||[part.scopeKind==='claim-detail'?part.targetSpan:null].filter(Boolean),
      graphSpans:part.graphSpans,targetSpan:part.targetSpan,partialScope:part.partialScope}];
    const displayParts=[],unmapped=new Map();
    for(const part of parts){
      if(part.role==='background_requirement'&&!part.conceptIds.length){
        const key=[part.claim,part.targetSpan].join('|');
        const previous=unmapped.get(key);
        if(previous){previous.relatedPreparationIds.push(...part.relatedPreparationIds);previous.contributions.push(...part.contributions);previous.types=[...new Set([...previous.types,...part.types])];previous.partialScope=previous.partialScope||part.partialScope;if(previous.anchorEvent!==part.anchorEvent)previous.anchorEvent=null;continue;}
        unmapped.set(key,part);
      }
      displayParts.push(part);
    }
    return {edgeIds,nodeIds,facetNodeIds,wholeEvents,parts:displayParts,claims,reviewed:claims.filter(c=>c.reviewed).length,pending:claims.filter(c=>!c.reviewed).length};
  }
  function clearSupportSlots(cy,claims){
    const slots=cy.nodes().filter(n=>n.data('kind')==='support-space');
    const groups=claims.map(c=>{const ns=cy.nodes().filter(n=>c.member_event_ids.includes(n.id()));return {claim:c.event_id,nodes:ns.union(ns.connectedEdges('[kind="argument"]').connectedNodes()).union(slots.filter(n=>n.data('support_claim')===c.event_id))};});
    const occupied=cy.nodes().filter(n=>n.data('kind')!=='support-space').map(n=>n.boundingBox({includeLabels:true}));
    const intersects=(a,b)=>a.x1<b.x2+12&&a.x2>b.x1-12&&a.y1<b.y2+12&&a.y2>b.y1-12;
    for(const slot of slots){
      const ownClaim=claims.find(c=>c.event_id===slot.data('support_claim')),membersForPlacement=cy.nodes().filter(n=>ownClaim?.member_event_ids.includes(n.id()));
      const placementBox=membersForPlacement.union(membersForPlacement.connectedEdges('[kind="argument"]').connectedNodes()).boundingBox({includeLabels:true});
      const siblings=slots.filter(n=>n.data('support_claim')===slot.data('support_claim')),index=siblings.toArray().findIndex(n=>n.id()===slot.id());
      const original={x:(placementBox.x1+placementBox.x2)/2+(index%3-1)*215,y:placementBox.y2+90+Math.floor(index/3)*100},box=p=>({x1:p.x-100,x2:p.x+100,y1:p.y-42,y2:p.y+42});
      const claim=claims.find(c=>c.event_id===slot.data('support_claim'));
      const members=cy.nodes().filter(n=>claim?.member_event_ids.includes(n.id()));
      const own=members.union(members.connectedEdges('[kind="argument"]').connectedNodes()).union(slot).boundingBox({includeLabels:true});
      const candidates=[original];
      for(let ring=1;ring<=2;ring++)for(let x=-ring;x<=ring;x++)for(let y=-ring;y<=ring;y++)if(Math.max(Math.abs(x),Math.abs(y))===ring)candidates.push({x:original.x+x*215,y:original.y+y*100});
      const ownGroup=groups.find(g=>g.claim===claim?.event_id);
      const corners=b=>[{x:b.x1-40,y:b.y1-40},{x:b.x2+40,y:b.y1-40},{x:b.x2+40,y:b.y2+40},{x:b.x1-40,y:b.y2+40}];
      const ownPoints=ownGroup?.nodes.filter(n=>n.id()!==slot.id()).map(n=>corners(n.boundingBox({includeLabels:true}))).flat()||[];
      const otherPolys=groups.filter(g=>g.claim!==claim?.event_id&&!g.nodes.intersection(ownGroup.nodes).length).map(g=>region(g.nodes.map(n=>corners(n.boundingBox({includeLabels:true}))).flat(),0));
      const safe=p=>!occupied.some(b=>intersects(box(p),b))&&!otherPolys.some(poly=>window.GraphAnchorReadingOverlay.intersects(region([...ownPoints,...corners(box(p))],0),poly));
      const inside=candidates.filter(p=>{const b=box(p);return b.x1>=own.x1&&b.x2<=own.x2&&b.y1>=own.y1&&b.y2<=own.y2;});
      const chosen=inside.find(safe)||candidates.find(safe)||original;slot.position(chosen);occupied.push(box(chosen));
    }
  }
  function packClusters(cy,claims,relations=[]){
    const groups=claims.map((c,i)=>{const events=cy.nodes().filter(n=>c.member_event_ids.includes(n.id()));
      return {order:i,nodes:events.union(events.connectedEdges('[kind="argument"]').connectedNodes())};});
    const components=[];
    for(const group of groups){
      const matches=components.filter(c=>c.nodes.intersection(group.nodes).length);
      const merged={order:group.order,nodes:group.nodes};
      for(const match of matches){merged.order=Math.min(merged.order,match.order);merged.nodes=merged.nodes.union(match.nodes);components.splice(components.indexOf(match),1);}
      components.push(merged);
    }
    const claimById=new Map(claims.map(c=>[c.proposition_id,c]));
    const backbone=paperRelationBackbone(relations,claims);
    const backboneClaims=new Set(backbone.ids);
    const roleOf=claim=>claim.selection_basis?.content_role?.primary;
    for(const component of components){
      if(!window.dagre?.graphlib)continue;
      const graph=new dagre.graphlib.Graph().setGraph({rankdir:'TB',nodesep:42,ranksep:64,marginx:10,marginy:10}).setDefaultEdgeLabel(()=>({}));
      const offsets=new Map();component.nodes.forEach(n=>{const b=n.boundingBox({includeLabels:true});offsets.set(n.id(),{x:(b.x1+b.x2)/2-n.position('x'),y:(b.y1+b.y2)/2-n.position('y')});graph.setNode(n.id(),{width:b.w+16,height:b.h+16});});
      component.nodes.connectedEdges('[kind="argument"]').forEach(e=>{if(graph.hasNode(e.source().id())&&graph.hasNode(e.target().id()))graph.setEdge(e.source().id(),e.target().id());});
      for(const r of relations){
        if(['none','same_claim','contrasts'].includes(r.type))continue;
        const display=paperRelationDisplay(r,claimById);
        if(!display?.directed||paperReadingStage(display.from)>paperReadingStage(display.to))continue;
        const source=display.from.member_event_ids[0],target=display.to.member_event_ids[0];
        if(graph.hasNode(source)&&graph.hasNode(target))graph.setEdge(source,target,{weight:r.prominence==='main'?3:1,minlen:1});
      }
      const byStage=new Map();
      for(const claim of claims){const role=paperReadingStages[roleOf(claim)];if(role===undefined)continue;
        const ids=claim.member_event_ids.filter(id=>graph.hasNode(id));if(!ids.length)continue;
        const row=byStage.get(role)||[];row.push(...ids);byStage.set(role,row);
      }
      const ordered=[...byStage.keys()].sort();
      ordered.forEach(stage=>graph.setNode('layout:stage:'+stage,{width:1,height:1}));
      ordered.forEach((stage,i)=>{const anchor='layout:stage:'+stage,next=ordered[i+1];
        for(const id of byStage.get(stage)){graph.setEdge(anchor,id,{weight:8,minlen:1});if(next!==undefined)graph.setEdge(id,'layout:stage:'+next,{weight:8,minlen:1});}
      });
      dagre.layout(graph);component.nodes.forEach(n=>{const p=graph.node(n.id()),o=offsets.get(n.id());n.position({x:p.x-o.x,y:p.y-o.y});});
    }
    const membership=groups.map(g=>components.findIndex(c=>c.nodes.intersection(g.nodes).length));
    // Within a connected component A may share with B and B with C while A and
    // C share nothing. Separate those unrelated hulls too, retaining source IDs and edges.
    function translation(a,b){
      let best=null;
      for(const polygon of [a,b])for(let k=0;k<polygon.length;k++){
        const p=polygon[k],q=polygon[(k+1)%polygon.length],length=Math.hypot(q.x-p.x,q.y-p.y);if(!length)continue;
        const axis={x:-(q.y-p.y)/length,y:(q.x-p.x)/length};
        const aa=a.map(p=>p.x*axis.x+p.y*axis.y),bb=b.map(p=>p.x*axis.x+p.y*axis.y);
        const low=Math.min(...aa)-Math.max(...bb),high=Math.max(...aa)-Math.min(...bb);
        if(low>=0||high<=0)return null;
        const delta=Math.abs(low)<Math.abs(high)?-low:-high;
        if(!best||Math.abs(delta)<best.depth)best={x:axis.x*delta,y:axis.y*delta,depth:Math.abs(delta)};
      }
      return best;
    }
    let separationPasses=0;
    // Shared concepts couple neighboring sentence hulls. A bounded local
    // relaxation avoids stretching the entire paper while trying to remove
    // every overlap in a connected component.
    for(;separationPasses<24;separationPasses++){
      const polygons=groups.map(g=>region(g.nodes.map(n=>{const b=n.boundingBox({includeLabels:true});return [{x:b.x1,y:b.y1},{x:b.x2,y:b.y1},{x:b.x2,y:b.y2},{x:b.x1,y:b.y2}];}).flat(),42));
      const moves=new Map();let collisions=0;
      for(let i=0;i<groups.length;i++)for(let j=0;j<i;j++){
        if(membership[i]!==membership[j]||groups[i].nodes.intersection(groups[j].nodes).length)continue;
        const overlap=translation(polygons[i],polygons[j]);if(!overlap)continue;collisions++;
        const delta=overlap;
        const scale=Math.min(1,18/Math.max(delta.depth,1));
        for(const [group,sign] of [[groups[i],1],[groups[j],-1]])group.nodes.forEach(n=>{const m=moves.get(n.id())||{x:0,y:0,count:0};m.x+=sign*delta.x*.52*scale;m.y+=sign*delta.y*.52*scale;m.count++;moves.set(n.id(),m);});
      }
      if(!collisions)break;
      cy.batch(()=>moves.forEach((m,id)=>{const n=cy.getElementById(id);n.position({x:n.position('x')+m.x/m.count,y:n.position('y')+m.y/m.count});}));
    }
    const parts=components.sort((a,b)=>a.order-b.order).map(c=>{
      const polygons=groups.filter(g=>g.nodes.intersection(c.nodes).length).flatMap(g=>region(g.nodes.map(n=>{const b=n.boundingBox({includeLabels:true});return [{x:b.x1,y:b.y1},{x:b.x2,y:b.y1},{x:b.x2,y:b.y2},{x:b.x1,y:b.y2}];}).flat(),42));
      const x1=Math.min(...polygons.map(p=>p.x)),x2=Math.max(...polygons.map(p=>p.x)),y1=Math.min(...polygons.map(p=>p.y)),y2=Math.max(...polygons.map(p=>p.y));
      return {...c,box:{x1,x2,y1,y2,w:x2-x1,h:y2-y1}};
    });
    if(parts.length<2&&!claims.some(c=>c.selection_basis?.content_role)){clearSupportSlots(cy,claims);return {components:parts.length,separationPasses,relations:relations.filter(r=>r.direction!=='none').length,policy:relations.length?'reviewed_relations_within_shared_node_component':'shared_node_component_preserved'};}
    const peerEdges=[];
    for(const r of relations){
      if(['none','same_claim','contrasts'].includes(r.type))continue;
      const left=claims.find(c=>c.proposition_id===r.left),right=claims.find(c=>c.proposition_id===r.right);
      const a=left&&parts.findIndex(p=>p.nodes.some(n=>n.id()===left.member_event_ids[0])),b=right&&parts.findIndex(p=>p.nodes.some(n=>n.id()===right.member_event_ids[0]));
      if(a>=0&&b>=0&&a!==b)peerEdges.push({a,b,r});
    }
    // Pack whole shared-node components. Never average the locations of one
    // concept across independent sentence layouts, or turn predicate flow into a ring.
    if(window.dagre?.graphlib&&claims.some(c=>roleOf(c) in paperReadingStages)){
      const gap=140,heights=new Map(),blocks=parts.map((part,i)=>{
        const members=claims.filter(c=>c.member_event_ids.some(id=>part.nodes.some(n=>n.id()===id)));
        const roles=members.map(paperReadingStage);
        const start=Math.min(...roles),end=Math.max(...roles),perStage=part.box.h/(end-start+1);
        for(let stage=start;stage<=end;stage++)heights.set(stage,Math.max(heights.get(stage)||0,perStage));
        return {part,i,start,end,main:members.some(c=>backboneClaims.has(c.proposition_id))};
      }).sort((a,b)=>Number(b.main)-Number(a.main)||a.start-b.start||b.end-a.end||a.i-b.i);
      const lanes=[];
      for(const block of blocks){let lane=lanes.find(l=>l.blocks.every(b=>block.end<b.start||block.start>b.end));
        if(!lane){lane={blocks:[],width:0};lanes.push(lane);}lane.blocks.push(block);lane.width=Math.max(lane.width,block.part.box.w);
      }
      const tops=new Map();let y=0;
      for(const [stage,height] of [...heights].sort((a,b)=>a[0]-b[0])){tops.set(stage,y);y+=height+gap;}
      const centers=[0];let left=-lanes[0].width/2,right=lanes[0].width/2;
      for(let i=1;i<lanes.length;i++){
        const width=lanes[i].width;
        if(i%2){centers.push(left-gap-width/2);left-=gap+width;}
        else{centers.push(right+gap+width/2);right+=gap+width;}
      }
      cy.batch(()=>lanes.forEach((lane,i)=>{
        for(const {part,start,end} of lane.blocks){
          const available=tops.get(end)+heights.get(end)-tops.get(start);
          const dx=centers[i]-part.box.w/2-part.box.x1,dy=tops.get(start)+(available-part.box.h)/2-part.box.y1;
          part.nodes.forEach(n=>n.position({x:n.position('x')+dx,y:n.position('y')+dy}));
        }
      }));
      // A shared concept may bind several sentence regions into one rigid
      // component. Keep the sentence anchors in reading order within it too.
      const stages=new Map(),shifts=new Map();
      for(const claim of claims){
        const events=cy.nodes().filter(n=>claim.member_event_ids.includes(n.id()));
        if(!events.length)continue;
        const stage=paperReadingStage(claim),representative=cy.getElementById(claim.event_id);
        const center=representative.length?representative.position('y'):events.reduce((sum,n)=>sum+n.position('y'),0)/events.length;
        const band=stages.get(stage)||[];
        band.push({claim,center});stages.set(stage,band);
      }
      let priorBottom=-Infinity;
      for(const [,band] of [...stages].sort(([a],[b])=>a-b)){
        const dy=Math.max(0,priorBottom+65-Math.min(...band.map(row=>row.center)));
        for(const {claim} of band)shifts.set(claim.proposition_id,dy);
        priorBottom=Math.max(...band.map(row=>row.center))+dy;
      }
      const moves=new Map();
      for(const [i,group] of groups.entries())for(const node of group.nodes){
        const claim=claims[i],event=node.data('kind')==='event';
        if(event&&!claim.member_event_ids.includes(node.id()))continue;
        const offsets=moves.get(node.id())||[];
        offsets.push(shifts.get(claim.proposition_id)||0);moves.set(node.id(),offsets);
      }
      cy.batch(()=>moves.forEach((offsets,id)=>{
        const node=cy.getElementById(id),dy=offsets.reduce((sum,offset)=>sum+offset,0)/offsets.length;
        if(dy)node.position('y',node.position('y')+dy);
      }));
      clearSupportSlots(cy,claims);
      return {components:parts.length,separationPasses,direction:'TB',relations:relations.length,policy:'top_down_paper_roles_with_reviewed_backbone',stages:[...heights.keys()].sort(),columns:lanes.length};
    }
    if(peerEdges.length&&window.dagre?.graphlib){
      const choices=[];
      for(const direction of ['TB']){
        const graph=new dagre.graphlib.Graph({multigraph:true}).setGraph({rankdir:direction,nodesep:100,ranksep:130,edgesep:25,marginx:25,marginy:25,acyclicer:'greedy'}).setDefaultEdgeLabel(()=>({}));
        parts.forEach((p,i)=>graph.setNode(String(i),{width:p.box.w,height:p.box.h}));
        for(const {a,b,r} of peerEdges){const [from,to]=r.direction==='right_to_left'?[b,a]:[a,b];graph.setEdge(String(from),String(to),{weight:r.prominence==='main'?3:1,minlen:1},r.id);}
        dagre.layout(graph);const size=graph.graph();choices.push({graph,direction,fit:Math.min((cy.width()-65)/size.width,(cy.height()-65)/size.height)});
      }
      const best=choices.sort((a,b)=>b.fit-a.fit)[0];
      cy.batch(()=>parts.forEach((part,i)=>{const center=best.graph.node(String(i)),dx=center.x-(part.box.x1+part.box.x2)/2,dy=center.y-(part.box.y1+part.box.y2)/2;part.nodes.forEach(n=>n.position({x:n.position('x')+dx,y:n.position('y')+dy}));}));
      clearSupportSlots(cy,claims);return {components:parts.length,separationPasses,direction:best.direction,relations:relations.length,policy:'reviewed_relations_between_compact_shared_node_groups'};
    }
    const gap=100,availableW=Math.max(300,cy.width()-70),availableH=Math.max(300,cy.height()-70);let best;
    // Place connected groups as complete shapes: unrelated hulls cannot overlap.
    for(let columns=1;columns<=Math.min(parts.length,4);columns++){
      const slots=Array.from({length:columns},()=>({height:0,width:0,items:[]}));
      for(const part of parts){const slot=slots.reduce((a,b)=>a.height<=b.height?a:b);slot.items.push({part,y:slot.height});slot.height+=part.box.h+gap;slot.width=Math.max(slot.width,part.box.w);}
      const width=slots.reduce((s,c)=>s+c.width+gap,0)-gap,height=Math.max(...slots.map(c=>c.height))-gap;
      const score=Math.min(availableW/Math.max(width,1),availableH/Math.max(height,1));
      if(!best||score>best.score)best={slots,score,width,height};
    }
    let x=0;
    cy.batch(()=>{for(const slot of best.slots){for(const {part,y} of slot.items){const dx=x-part.box.x1,dy=y-part.box.y1;part.nodes.forEach(n=>n.position({x:n.position('x')+dx,y:n.position('y')+dy}));}x+=slot.width+gap;}});
    clearSupportSlots(cy,claims);
    return {components:parts.length,separationPasses,policy:'pack_shared_node_components_with_hull_clearance',gap};
  }
  function intersects(a,b){
    for(const polygon of [a,b])for(let i=0;i<polygon.length;i++){
      const p=polygon[i],q=polygon[(i+1)%polygon.length],axis={x:-(q.y-p.y),y:q.x-p.x};
      const aa=a.map(v=>v.x*axis.x+v.y*axis.y),bb=b.map(v=>v.x*axis.x+v.y*axis.y);
      if(Math.max(...aa)<=Math.min(...bb)||Math.max(...bb)<=Math.min(...aa))return false;
    }
    return true;
  }
  function hull(points){
    const sorted=[...points].sort((a,b)=>a.x-b.x||a.y-b.y);
    if(sorted.length<3)return sorted;
    const cross=(a,b,c)=>(b.x-a.x)*(c.y-a.y)-(b.y-a.y)*(c.x-a.x);
    const half=items=>{const out=[];for(const point of items){while(out.length>1&&cross(out[out.length-2],out[out.length-1],point)<=0)out.pop();out.push(point);}return out;};
    return [...half(sorted).slice(0,-1),...half([...sorted].reverse()).slice(0,-1)];
  }
  function region(points,pad=28){
    // Fit one smooth ellipse to the actual node/label bounds. The enclosing
    // scale is geometric padding, never a measure of knowledge or readiness.
    if(!points.length)return [];
    const x1=Math.min(...points.map(p=>p.x))-pad,x2=Math.max(...points.map(p=>p.x))+pad;
    const y1=Math.min(...points.map(p=>p.y))-pad,y2=Math.max(...points.map(p=>p.y))+pad;
    const cx=(x1+x2)/2,cy=(y1+y2)/2,rx=Math.max(1,(x2-x1)/2),ry=Math.max(1,(y2-y1)/2);
    const padded=points.flatMap(p=>[{x:p.x-pad,y:p.y-pad},{x:p.x+pad,y:p.y-pad},{x:p.x+pad,y:p.y+pad},{x:p.x-pad,y:p.y+pad}]);
    const scale=Math.max(1,...padded.map(p=>Math.hypot((p.x-cx)/rx,(p.y-cy)/ry))),out=[];
    for(let i=0;i<64;i++){const angle=Math.PI*2*i/64;out.push({x:cx+rx*scale*Math.cos(angle),y:cy+ry*scale*Math.sin(angle)});}
    return out;
  }
  function outline(context,points){
    if(points.length<3)return;
    const mid=(a,b)=>({x:(a.x+b.x)/2,y:(a.y+b.y)/2});
    let start=mid(points[points.length-1],points[0]);context.beginPath();context.moveTo(start.x,start.y);
    points.forEach((p,i)=>{const end=mid(p,points[(i+1)%points.length]);context.quadraticCurveTo(p.x,p.y,end.x,end.y);});context.closePath();
  }
  return Object.freeze({project,hull,region,outline,packClusters,placeSupportSlots:clearSupportSlots,intersects});
})();
