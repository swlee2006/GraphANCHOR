"use strict";

// A display projection of saved evidence. No retrieval, inference or readiness score.
window.GraphAnchorReadinessMap=(()=>{
  const positive=new Set(['covered','partial']);
  function unitStatus(unit){
    const coverage=unit.coverage||{},status=coverage.status;
    if(positive.has(status)&&!(coverage.covered||[]).length)return 'pending';
    return ['covered','partial','unconfirmed','pending','failed'].includes(status)?status:'pending';
  }
  function bundleStatus(members){
    const statuses=members.map(r=>r.coverage?.status||'pending');
    if(statuses.every(s=>s==='covered'))return 'covered';
    if(statuses.every(s=>positive.has(s)))return 'partial';
    if(statuses.every(s=>s==='unconfirmed'))return 'unconfirmed';
    return 'pending';
  }
  function shortLabel(unit){
    const frame=unit.frames?.[0],phrase=unit.coverage?.covered?.[0]?.target_parts?.[0]?.text||
      frame?.roles?.find(r=>r.role==='ARG1')?.text||frame?.predicate||unit.quote;
    return phrase.length>32?phrase.slice(0,31)+'…':phrase;
  }
  function relationOrder(regions,edges,dagre){
    if(!dagre?.graphlib||!edges.length)return regions;
    const graph=new dagre.graphlib.Graph();
    graph.setGraph({rankdir:'LR',ranker:'network-simplex'});graph.setDefaultEdgeLabel(()=>({}));
    regions.forEach((r,i)=>graph.setNode(r.id,{width:1,height:1,original:i}));
    edges.forEach(e=>graph.setEdge(e.source,e.target));
    dagre.layout(graph);
    return [...regions].sort((a,b)=>graph.node(a.id).x-graph.node(b.id).x||graph.node(a.id).y-graph.node(b.id).y||regions.indexOf(a)-regions.indexOf(b));
  }
  function build(value,{focus=null,columns=3,dagre=null}={}){
    const paragraphs=new Map(value.paragraphs.map(p=>[p.id,p]));
    const units=new Map(value.knowledge.map(u=>[u.id,u]));
    const selected=value.sections.find(s=>s.id===focus),focused=Boolean(selected);
    const sections=focused?[selected]:value.sections,regions=[],paragraphRegion=new Map();
    for(const section of sections){
      const members=section.paragraph_ids.map(id=>paragraphs.get(id));
      if(members.some(p=>!p))throw new Error('내용 묶음의 원문 문단을 확인하지 못했습니다.');
      const groups=focused?members.map(p=>({id:'paragraph-region:'+p.id,sourceId:p.id,sectionId:section.id,kind:'paragraph',title:p.title,paragraphs:[p],number:p.order+1})):
        [{id:'section-region:'+section.id,sourceId:section.id,sectionId:section.id,kind:'section',title:section.title,paragraphs:members,number:value.sections.indexOf(section)+1}];
      for(const region of groups){regions.push(region);region.paragraphs.forEach(p=>paragraphRegion.set(p.id,region.id));}
    }
    const bundled=new Map();
    for(const relation of value.relations){
      const source=paragraphRegion.get(relation.source),target=paragraphRegion.get(relation.target);
      if(!source||!target||source===target)continue;
      const key=JSON.stringify([source,target]);
      if(!bundled.has(key))bundled.set(key,{source,target,members:[]});
      bundled.get(key).members.push(relation);
    }
    const connections=[...bundled.values()];
    const ordered=relationOrder(regions,connections,dagre),elements=[],seenUnits=new Set(),seenParagraphs=new Set();
    const regionWidth=focused?280:260,glyphColumns=focused?6:12,gap=focused?40:18;
    const glyphSize=focused?25:12,layoutColumns=Math.max(1,Math.min(columns,ordered.length||1));
    elements.push({data:{id:'paper-boundary',kind:'paper',label:focused?'선택한 내용의 세부 지도':'논문 전체',display_title:focused?selected.title:'논문 전체'}});
    let y=38,maxWidth=0;
    for(let offset=0;offset<ordered.length;offset+=layoutColumns){
      const row=ordered.slice(offset,offset+layoutColumns),heights=[];
      for(const [column,region] of row.entries()){
        const glyphs=[];
        for(const paragraph of region.paragraphs){
          seenParagraphs.add(paragraph.id);
          if(!paragraph.knowledge_ids.length)glyphs.push({id:'placeholder:'+paragraph.id,kind:'placeholder',paragraphId:paragraph.id,sectionId:region.sectionId,
            status:paragraph.extraction==='failed'?'failed':'pending',label:'?',hint:paragraph.extraction==='failed'?'문단 분석 실패 · 준비 부족으로 판단하지 않습니다.':'추출·검토할 내용을 아직 확인하지 못했습니다.'});
          for(const id of paragraph.knowledge_ids){
            const unit=units.get(id);
            if(!unit||seenUnits.has(id))throw new Error('지식 조각의 문단 연결을 다시 확인해야 합니다.');
            seenUnits.add(id);
            glyphs.push({id:'knowledge:'+id,kind:'knowledge',unitId:id,paragraphId:paragraph.id,sectionId:region.sectionId,
              status:unitStatus(unit),label:shortLabel(unit),hint:unit.quote,
              supportKind:(unit.coverage?.covered||[]).length&&(unit.coverage.covered||[]).every(r=>r.function==='defines_term')?'term':'background'});
          }
        }
        const height=Math.max(136,84+Math.ceil(glyphs.length/glyphColumns)*gap),x=30+column*(regionWidth+58);
        heights.push(height);maxWidth=Math.max(maxWidth,x+regionWidth+30);
        const title=region.title.length>52?region.title.slice(0,51)+'…':region.title;
        elements.push({data:{id:region.id,parent:'paper-boundary',kind:region.kind,sourceId:region.sourceId,sectionId:region.sectionId,
          label:region.title,display_title:String(region.number).padStart(2,'0')+'  '+title,
          caption:focused?'문단 '+region.number:region.paragraphs.length+'문단',status:'paper'}});
        for(const [i,position] of [{x,y},{x:x+regionWidth,y:y+height}].entries())
          elements.push({data:{id:'layout:'+region.id+':'+i,parent:region.id,kind:'layout'},position});
        glyphs.forEach((glyph,i)=>elements.push({data:{...glyph,parent:region.id,size:glyph.kind==='placeholder'?glyphSize+3:glyphSize},
          position:{x:x+23+(i%glyphColumns)*gap,y:y+81+Math.floor(i/glyphColumns)*gap}}));
      }
      y+=Math.max(...heights,136)+58;
    }
    connections.forEach((connection,i)=>{
      const labels=[...new Set(connection.members.map(r=>r.label))];
      elements.push({data:{id:'paper-relation:'+i,kind:'relation',source:connection.source,target:connection.target,
        label:labels.slice(0,2).join(' · '),status:bundleStatus(connection.members),members:connection.members.map(r=>r.id)}});
    });
    const expectedParagraphs=sections.flatMap(s=>s.paragraph_ids);
    if(expectedParagraphs.some(id=>!seenParagraphs.has(id)))throw new Error('전체 문단의 표시 범위를 확인하지 못했습니다.');
    if(!focused&&value.knowledge.some(u=>!seenUnits.has(u.id)))throw new Error('표시되지 않은 지식 조각이 있습니다.');
    return {elements,focused,sectionId:selected?.id||null,width:maxWidth,height:y,knowledgeIds:[...seenUnits],paragraphIds:[...seenParagraphs],
      regionIds:regions.map(r=>r.id),layoutPolicy:connections.length&&dagre?.graphlib?'relation-guided-wrapped-layout':'source-order-layout',
      policy:{area:'display geometry only, never readiness percentage',edges:'saved paragraph relations only, never inferred prerequisites'}};
  }
  return Object.freeze({build,unitStatus,bundleStatus});
})();
