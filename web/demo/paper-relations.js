"use strict";
const paperRelationUI={visible:true,selected:null};
const paperRelationLabels={motivates:'문제 제기',describes_method:'방법 설명',evidence_for:'뒷받침',explains:'설명',elaborates:'구체화',qualifies:'조건·한계',contrasts:'대조',same_claim:'같은 내용'};
const paperRelationsToggle=el('input');paperRelationsToggle.id='paper-relations-toggle';paperRelationsToggle.type='checkbox';paperRelationsToggle.checked=true;
const paperRelationsOption=el('label',undefined,'reading-display-option');paperRelationsOption.append(paperRelationsToggle,el('span','문장 관계'));eventControls.append(paperRelationsOption);
paperRelationsToggle.onchange=()=>{paperRelationUI.visible=paperRelationsToggle.checked;eventUI.paintClaimAreas?.();};
function paperRelationSkeleton(rows,claims){
  const parent=new Map(claims.map(c=>[c.proposition_id,c.proposition_id]));
  const find=x=>parent.get(x)===x?x:find(parent.get(x));
  const priority={evidence_for:0,describes_method:1,qualifies:2,elaborates:3,contrasts:4,explains:5,motivates:6,same_claim:7};
  const ranked=[...rows].filter(r=>r.type!=='same_claim').sort((a,b)=>(priority[a.type]??8)-(priority[b.type]??8)||Number(b.prominence==='main')-Number(a.prominence==='main')||a.id.localeCompare(b.id)),out=[];
  for(const r of ranked){if(!parent.has(r.left)||!parent.has(r.right))continue;const a=find(r.left),b=find(r.right);if(a===b)continue;parent.set(a,b);out.push(r);}
  for(const r of ranked)if(['qualifies','contrasts'].includes(r.type)&&r.prominence==='main'&&!out.some(e=>e.id===r.id)&&out.length<claims.length+1)out.push(r);
  return out;
}
function openPaperRelation(id){
  const value=eventUI.result,r=value?.paper_relations?.relations.find(r=>r.id===id);if(!r)return;
  paperRelationUI.selected=id;const claim=value.claims.find(c=>c.proposition_id===r.left);
  selectConceptClaim(claim.event_id);const right=value.claims.find(c=>c.proposition_id===r.right);
  const group=readingEventGroup(eventUI.cy,[...claim.member_event_ids,...right.member_event_ids]);
  if(typeof fitReadingRegions==='function')fitReadingRegions([claim,right]);else eventUI.cy.fit(group,65);
  eventUI.paintClaimAreas?.();document.querySelector(`[data-paper-relation="${id}"]`)?.scrollIntoView({block:'nearest'});
}
function selectPaperRelationAt(point){
  if(!paperRelationUI.visible)return false;
  const hit=eventUI.paperRelationHits?.find(h=>point.x>=h.x1&&point.x<=h.x2&&point.y>=h.y1&&point.y<=h.y2);
  if(!hit)return false;openPaperRelation(hit.id);return true;
}
function drawPaperRelations(context,cy,value,regions,active){
  eventUI.paperRelationHits=[];if(!paperRelationUI.visible)return;
  const rows=value.paper_relations?.relations||[],claimByPid=new Map(value.claims.map(c=>[c.proposition_id,c])),byClaim=new Map(regions.map(r=>[r.claim,r]));
  const focused=value.claims.find(c=>c.event_id===active)?.proposition_id;
  let shown=focused?rows.filter(r=>r.left===focused||r.right===focused):paperRelationSkeleton(rows,value.claims);
  const selected=rows.find(r=>r.id===paperRelationUI.selected);
  if(selected&&!shown.some(r=>r.id===selected.id))shown=[...shown,selected];
  const center=r=>({x:r.points.reduce((s,p)=>s+p.x,0)/r.points.length,y:r.points.reduce((s,p)=>s+p.y,0)/r.points.length});
  const boundary=(r,a,b)=>{const dx=b.x-a.x,dy=b.y-a.y;let nearest=null;
    for(let i=0;i<r.points.length;i++){const p=r.points[i],q=r.points[(i+1)%r.points.length],ex=q.x-p.x,ey=q.y-p.y,den=dx*ey-dy*ex;if(Math.abs(den)<1e-8)continue;
      const t=((p.x-a.x)*ey-(p.y-a.y)*ex)/den,u=((p.x-a.x)*dy-(p.y-a.y)*dx)/den;
      if(t>0&&u>=0&&u<=1&&(!nearest||t<nearest.t))nearest={t,x:a.x+t*dx,y:a.y+t*dy};}return nearest||a;};
  shown.forEach((r,index)=>{
    const left=claimByPid.get(r.left),right=claimByPid.get(r.right);if(!left||!right)return;
    const a=byClaim.get(left.event_id),b=byClaim.get(right.event_id);if(!a||!b)return;
    const ca=center(a),cb=center(b),reverse=r.direction==='right_to_left';
    let from=boundary(a,ca,cb),to=boundary(b,cb,ca);
    const overlap=GraphAnchorReadingOverlay.intersects(a.points,b.points),bend=overlap?Math.max(45,Math.abs(ca.x-cb.x)*.22):18;
    let control={x:(from.x+to.x)/2,y:(from.y+to.y)/2-bend};
    if(!overlap){
      const obstacles=regions.filter(r=>r!==a&&r!==b).map(r=>{const c=center(r);return {...c,rx:Math.max(...r.points.map(p=>p.x))-c.x+9,ry:Math.max(...r.points.map(p=>p.y))-c.y+9};});
      const candidates=[0,-80,80,-160,160,-280,280].map(offset=>({x:Math.max(12,Math.min(cy.width()-12,control.x+offset)),y:control.y}));
      const cost=c=>{
        const f=boundary(a,ca,c),t=boundary(b,cb,c);let collisions=0;
        for(let step=1;step<20;step++){const v=step/20,u=1-v,p={x:u*u*f.x+2*u*v*c.x+v*v*t.x,y:u*u*f.y+2*u*v*c.y+v*v*t.y};for(const o of obstacles)if(((p.x-o.x)/o.rx)**2+((p.y-o.y)/o.ry)**2<1)collisions++;}
        return collisions*10000+Math.abs(c.x-(ca.x+cb.x)/2);
      };
      control=candidates.sort((x,y)=>cost(x)-cost(y))[0];from=boundary(a,ca,control);to=boundary(b,cb,control);
    }
    if(overlap){from={x:ca.x,y:Math.min(...a.points.map(p=>p.y))};to={x:cb.x,y:Math.min(...b.points.map(p=>p.y))};control={x:(from.x+to.x)/2,y:Math.max(14,Math.min(from.y,to.y)-50-index*4)};}
    if(reverse)[from,to]=[to,from];
    const strong=r.id===paperRelationUI.selected,color=r.type==='contrasts'?'#9b7945':'#54776a';
    context.save();context.strokeStyle=color;context.fillStyle=color;context.lineWidth=strong?2.8:1.5;context.globalAlpha=strong||focused?.length?1:.75;context.setLineDash(r.prominence==='detail'?[4,4]:[]);
    context.beginPath();context.moveTo(from.x,from.y);context.quadraticCurveTo(control.x,control.y,to.x,to.y);context.stroke();context.setLineDash([]);
    if(r.direction!=='none'){const angle=Math.atan2(to.y-control.y,to.x-control.x);context.beginPath();context.moveTo(to.x,to.y);context.lineTo(to.x-9*Math.cos(angle-.4),to.y-9*Math.sin(angle-.4));context.lineTo(to.x-9*Math.cos(angle+.4),to.y-9*Math.sin(angle+.4));context.closePath();context.fill();}
    if(typeof readingMapDetailsVisible==='function'&&!readingMapDetailsVisible(cy)){context.restore();return;}
    if([ca,cb].some(p=>p.x<0||p.y<0||p.x>cy.width()||p.y>cy.height())){context.restore();return;}
    const mid={x:.25*from.x+.5*control.x+.25*to.x,y:.25*from.y+.5*control.y+.25*to.y};
    const numbers=r.direction==='right_to_left'?`${right.number} → ${left.number}`:r.direction==='left_to_right'?`${left.number} → ${right.number}`:`${left.number} ↔ ${right.number}`;
    const text=numbers+' · '+(paperRelationLabels[r.type]||r.label);context.font='600 11px Segoe UI, Malgun Gothic, sans-serif';const width=context.measureText(text).width+14;
    const obstacles=[...(eventUI.claimLabelHits||[]),...(eventUI.supportAreaHits||[]).map(h=>h.box),...eventUI.paperRelationHits,...cy.nodes().filter(n=>n.data('kind')!=='support-space').map(n=>n.renderedBoundingBox({includeLabels:true}))];
    const overlapArea=(a,b)=>Math.max(0,Math.min(a.x2,b.x2)-Math.max(a.x1,b.x1))*Math.max(0,Math.min(a.y2,b.y2)-Math.max(a.y1,b.y1));
    const choices=[0,-26,26,-52,52].map(d=>({x1:mid.x-width/2,y1:mid.y-10+d,x2:mid.x+width/2,y2:mid.y+11+d})).filter(p=>p.x1>=3&&p.y1>=3&&p.x2<=cy.width()-3&&p.y2<=cy.height()-3);
    if(!choices.length){context.restore();return;}
    const position=choices.sort((a,b)=>obstacles.reduce((s,o)=>s+overlapArea(a,o)-overlapArea(b,o),0))[0],x=position.x1,y=position.y1;
    context.globalAlpha=1;context.fillStyle='#fafcf9';context.strokeStyle=color;context.lineWidth=.8;context.beginPath();context.roundRect(x,y,width,21,5);context.fill();context.stroke();context.fillStyle=color;context.fillText(text,x+7,y+14);context.restore();
    eventUI.paperRelationHits.push({id:r.id,x1:x,y1:y,x2:x+width,y2:y+21});
  });
}
const renderBeforePaperRelations=renderConceptInspector;
renderConceptInspector=function(){
  renderBeforePaperRelations();const value=eventUI.result;if(!value)return;
  const current=value.claims.find(c=>c.event_id===eventUI.focusClaim),data=value.paper_relations;
  const selected=data?.relations.find(r=>r.id===paperRelationUI.selected);
  if(!current||(selected&&![selected.left,selected.right].includes(current.proposition_id)))paperRelationUI.selected=null;
  const rows=(data?.relations||[]).filter(r=>!current||r.left===current.proposition_id||r.right===current.proposition_id);
  const section=el('section',undefined,'reading-paper-relations');section.id='reading-paper-relations';
  section.append(el('h4',current?'다른 핵심 내용과의 관계':'논문의 내용 흐름'));
  section.append(el('p',['reviewed','partially_reviewed'].includes(data?.status)?'확인된 관계를 배치에 반영합니다. 화살표는 설명 방향이며, 거리·면적은 난이도나 설명 정도의 수치가 아닙니다.':'문장 사이 관계는 아직 검토되지 않았습니다. 가까이 놓였다는 이유만으로 관계를 추정하지 않습니다.','paper-relations-hint'));
  if(data?.unassessed_pairs)section.append(el('small','원문 근거를 아직 확인하지 못해 연결을 보류한 문장 쌍도 있습니다.','paper-relations-hint'));
  const shown=current?rows:paperRelationSkeleton(rows,value.claims);
  if(!current&&rows.length)section.append(el('small','전체 보기에는 주요 연결을 표시합니다. 핵심 문장을 선택하면 나머지 관계도 확인할 수 있습니다.','paper-relations-hint'));
  for(const r of shown){
    const a=value.claims.find(c=>c.proposition_id===r.left),b=value.claims.find(c=>c.proposition_id===r.right);if(!a||!b)continue;
    const item=el('details',undefined,'paper-relation-item');item.dataset.paperRelation=r.id;item.open=r.id===paperRelationUI.selected;
    const heading=r.direction==='right_to_left'?`${b.number} → ${a.number}`:r.direction==='left_to_right'?`${a.number} → ${b.number}`:`${a.number} ↔ ${b.number}`;
    const summary=el('summary',heading+' · '+(paperRelationLabels[r.type]||r.label));item.append(summary);
    const action=el('button','지도에서 함께 보기','secondary');action.onclick=()=>openPaperRelation(r.id);item.append(el('p',r.explanation),action);
    for(const [claim,evidence] of [[a,r.left_evidence],[b,r.right_evidence]]){
      const row=el('div',undefined,'paper-relation-evidence');row.append(el('small','핵심 문장 '+claim.number+' · '+(claim.selection_basis?.content_role?.label||'')),el('blockquote',evidence));
      const unit=readingSupport.value?.knowledge.find(u=>u.id===claim.proposition_id);if(unit)row.append(readingPdfButton(unit));item.append(row);
    }
    item.ontoggle=()=>{if(item.open){paperRelationUI.selected=r.id;eventUI.paintClaimAreas?.();}};section.append(item);
  }
  if(!shown.length&&['reviewed','partially_reviewed'].includes(data?.status))section.append(el('p','현재 선택 범위에서 설명 관계를 확인하지 못했습니다. 관계가 없다는 뜻은 아닙니다.','paper-relations-hint'));
  const host=document.getElementById('reading-support-evidence')||document.getElementById('concept-selected-sentence');if(host)host.after(section);else eventDetails.append(section);
  if(data?.relations?.length&&!eventLegend.querySelector('.paper-relation-legend')){
    const legend=el('span',undefined,'paper-relation-legend'),line=el('b');line.style.cssText='width:22px;height:0;border-radius:0;background:transparent;border-top:2px solid #54776a';legend.append(line,document.createTextNode('문장 관계 · 화살표는 설명 방향'));eventLegend.append(legend);
  }
  eventUI.paintClaimAreas?.();icons();
};
