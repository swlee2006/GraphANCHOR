"use strict";
const focusedRelations={data:null,run:null,request:0,poll:null,attempted:new Set(),expanded:false,typeFocus:"all"};
const focusedStatus=el("div",undefined,"event-status");focusedStatus.id="focused-relation-status";focusedStatus.setAttribute("role","status");
eventStatus.after(focusedStatus);
const relationTypeLabels={definition:"정의",property:"속성·구조",mechanism:"기전",procedure:"절차",observation:"관측",comparison:"비교",model_principle:"모형·원리",recommendation:"권고"};
const relationFunctionLabels={defines_term:"용어 정의",explains_mechanism:"작동 원리 설명",describes_method:"방법 설명",evidence_for:"주장 근거",elaborates:"내용 구체화",qualifies:"조건·한계",contrasts:"대조",related_only:"주제 관련",undetermined:"관계 미확인"};
const relationContentLabels={same_claim:"같은 주장 후보",left_entails_right:"앞 문장에서 뒤 문장으로 함의 후보",right_entails_left:"뒤 문장에서 앞 문장으로 함의 후보",different_claim:"서로 다른 주장",incompatible:"양립 불가 후보",undetermined:"주장 대응 미확인"};

function focusedParams(){
  return new URLSearchParams({limit:String(focusedRelations.expanded?Number(eventLimit.value):Math.min(3,Number(eventLimit.value))),
    target:focusedRelations.expanded?(focusedRelations.target||eventUI.target||""):(eventUI.target||""),
    concept:focusedRelations.expanded?(focusedRelations.concept||""):"",expanded:"true"});
}
async function loadFocusedRelations(auto=true){
  if(!state.run||!eventUI.result||!eventUI.active)return;
  const run=state.run,request=++focusedRelations.request;
  clearTimeout(focusedRelations.poll);
  if(focusedRelations.run!==run){focusedRelations.run=run;focusedRelations.data=null;focusedRelations.expanded=false;}
  const params=focusedParams();
  try{
    const value=await api(`/api/runs/${run}/claim-relations?${params}`);
    if(request!==focusedRelations.request||run!==state.run)return;
    focusedRelations.data=value;
    const valid=value.counts.valid||0,pending=value.counts.not_analyzed||0;
    const failed=value.pairs.length-valid-pending,running=["queued","running"].includes(value.status);
    focusedStatus.textContent=`핵심 문장 관계 · ${value.scope.selected_sentences}개 목표 · ${value.pairs.length}쌍 · 완료 ${valid} · 미분석 ${pending}${failed?` · 실패 ${failed}`:""}${running?" · Qwen 분석 중":""}`;
    if(value.scope.D_typing?.not_analyzed)focusedStatus.textContent+=` · D 유형 미분석 사건 ${value.scope.D_typing.not_analyzed}개 (기존 결과)`;
    if(!value.llm_available&&pending)focusedStatus.textContent+=" · 서버 연결 설정 필요";
    if(value.job?.status==="failed")focusedStatus.textContent+=" · 서버 요청 실패";
    if(eventUI.result)renderConceptInspector();
    const key=run+"|"+value.revision+"|"+params.toString()+"|"+JSON.stringify(value.scope.goal_ids);
    if(auto&&!eventUI.result?.reading_scope&&!eventUI.result?.background_requirements?.textbook_retrieval&&pending&&!running&&value.llm_available&&!(value.scope.D_typing?.not_analyzed>0)&&value.job?.status!=="failed"&&!focusedRelations.attempted.has(key)){
      focusedRelations.attempted.add(key);
      await api(`/api/runs/${run}/claim-relations?${params}`,{method:"POST"});
      if(run!==state.run)return;
      focusedRelations.poll=setTimeout(()=>loadFocusedRelations(),1500);
    }else if(running)focusedRelations.poll=setTimeout(()=>loadFocusedRelations(),1500);
  }catch(error){if(request===focusedRelations.request)focusedStatus.textContent="문장 관계 · "+error.message;}
}

async function expandFocusedRelations(button){
  button.disabled=true;
  const run=state.run;
  focusedRelations.expanded=true;
  focusedRelations.target=eventUI.focusClaim||eventUI.target||"";
  focusedRelations.concept=eventUI.selectedConcept||"";
  const params=focusedParams();params.set("retry_failed","true");
  try{
    await api(`/api/runs/${run}/claim-relations?${params}`,{method:"POST"});
    if(state.run===run)await loadFocusedRelations(false);
  }catch(error){focusedStatus.textContent=error.message;button.disabled=false;}
}

function drawFocusedRelationEdges(rows){
  const cy=eventUI.cy;if(!cy)return;
  cy.edges('[kind="focused_relation"]').remove();
  cy.edges('[kind="explanation_candidate"]').removeClass("e-reviewed");
  for(const row of rows){
    if(row.status!=="valid")continue;
    const leftIds=new Set(row.pair.left.event_ids),rightIds=new Set(row.pair.right.event_ids);
    cy.edges('[kind="explanation_candidate"]').filter(e=>leftIds.has(e.source().id())&&rightIds.has(e.target().id())||rightIds.has(e.source().id())&&leftIds.has(e.target().id())).addClass("e-reviewed");
    if(["related_only","undetermined"].includes(row.relation.function))continue;
    const left=row.pair.left.event_ids.find(id=>cy.getElementById(id).length);
    const right=row.pair.right.event_ids.find(id=>cy.getElementById(id).length);
    if(!left||!right||left===right)continue;
    const reverse=row.relation.direction==="right_to_left";
    cy.add({group:"edges",data:{id:"focused_"+row.pair.id,source:reverse?right:left,target:reverse?left:right,
      kind:"focused_relation",label:relationFunctionLabels[row.relation.function]+" 후보",
      interpretation:"source_unit_relation_projected_to_representative_events_not_event_specific_causality"}});
    for(const id of [left,right]){
      const node=cy.getElementById(id);node.removeClass("dim");
      const argumentsOnly=node.connectedEdges('[kind="argument"]');argumentsOnly.removeClass("dim");argumentsOnly.connectedNodes().removeClass("dim");
    }
  }
  cy.style().selector('edge[kind="focused_relation"]').style({"width":1.8,"line-color":"#465b50","target-arrow-color":"#465b50",
    "target-arrow-shape":"triangle","curve-style":"straight","font-size":10,"label":"data(label)","text-background-opacity":1,"text-background-color":"#f9fcfa","text-background-padding":2})
    .selector("edge.e-reviewed").style({display:"none"}).update();
}

function renderFocusedRelations(){
  if(!eventUI.result)return;
  const section=el("section",undefined,"focused-relations-panel");section.id="focused-relations-panel";
  section.append(el("h4","문장 사이의 관계"));
  const value=focusedRelations.data,cid=eventUI.selectedConcept;
  const claim=eventUI.result.claims.find(c=>c.event_id===eventUI.focusClaim);
  const rows=(value?.pairs||[]).filter(r=>cid?[...r.pair.left.concept_ids,...r.pair.right.concept_ids].includes(cid):
    claim?[r.pair.left.id,r.pair.right.id].includes(claim.proposition_id):false);
  if(!claim&&!cid)section.append(el("p","핵심 문장 관계 개요","concept-muted"));
  const shown=claim||cid?rows:(value?.pairs||[]);
  for(const row of shown){
    if(row.status!=="valid")continue;
    const relation=row.relation,detail=el("details");
    const leftSource=row.pair.left.source==="base"?"교과서":"논문",rightSource=row.pair.right.source==="base"?"교과서":"논문";
    const arrow=relation.direction==="right_to_left"?`${rightSource} → ${leftSource}`:relation.direction==="left_to_right"?`${leftSource} → ${rightSource}`:`${leftSource} / ${rightSource}`;
    detail.append(el("summary",`${arrow} · ${relationFunctionLabels[relation.function]}${["related_only","undetermined"].includes(relation.function)?"":" 후보"}`));
    detail.append(el("p",relationContentLabels[relation.content]+" · "+relation.aspect),el("p",relation.explanation));
    for(const side of ["left","right"]){
      const unit=row.pair[side],label=unit.source==="base"?"교과서":"논문";
      const types=cid&&unit.concept_ids.includes(cid)?[...new Set(unit.frames.filter(f=>f.roles.some(a=>!a.role.startsWith("ARGM")&&a.concept_ids?.includes(cid))).flatMap(f=>f.types))]:relation[side+"_types"];
      detail.append(el("small",`${label} · p. ${unit.pdf_page||"?"} · ${types.map(t=>relationTypeLabels[t]).join(" / ")}`),el("blockquote",relation["evidence_"+side]));
      const button=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide="file-search";button.append(icon);button.title=label+" PDF 원문";button.setAttribute("aria-label",button.title);
      button.disabled=!unit.pdf_page;button.onclick=()=>openSourcePdf({...unit,event_id:unit.event_ids?.[0],knowledge_id:unit.id||unit.proposition_id,proposition_id:unit.id});detail.append(button);
    }
    detail.append(el("small",relation.basis==="explicit"?"모델 판정: 원문에 명시된 연결 후보":"모델 추론 후보 · 선행 관계·의미 동치는 미검증"));
    section.append(detail);
  }
  if(!shown.some(r=>r.status==="valid"))section.append(el("p","이 범위에서 완료된 관계 분석이 없습니다.","concept-muted"));
  const more=el("button",undefined,"secondary"),plus=el("i");plus.dataset.lucide="plus";more.append(plus,document.createTextNode(claim||cid?"선택한 지식의 연결 추가 분석":"핵심 문장 연결 추가 분석"));more.id="focused-relations-expand";
  more.disabled=!value?.llm_available||["queued","running"].includes(value?.status);more.onclick=()=>expandFocusedRelations(more);section.append(more);
  const audit=el("details");audit.append(el("summary","선택 범위와 미분석 영역"));
  if(value)audit.append(el("p",`기존 구조화 자료 ${value.scope.analyzed_source_units}개 단위 중 목표 ${value.scope.selected_sentences}개와 직접 연결된 ${value.pairs.length}쌍만 선택했습니다. 미분석은 지식 부재가 아닙니다.`),
    el("small","초록 관련성·중심성·MMR에 따른 중요도 후보입니다. 논문 전체의 필수 지식이나 학생의 이해도를 검증한 결과는 아닙니다."));
  section.append(audit);eventDetails.append(section);
  const selectedSentence=eventDetails.querySelector("#concept-selected-sentence");
  if(selectedSentence)selectedSentence.after(section);
  drawFocusedRelationEdges(rows);renderTypedKnowledge();icons();
}

const typeUsageNames={definition:"정의 후보",property:"속성·구조",mechanism:"기전·설명",procedure:"방법·절차",observation:"관측·증거",comparison:"비교",model_principle:"모형·원리",recommendation:"권고"};
function typedKnowledgeUnits(){
  if(focusedRelations.data?.knowledge)return focusedRelations.data.knowledge.units;
  const groups=new Map();
  for(const e of eventUI.result?.events||[]){
    let u=groups.get(e.proposition_id);
    if(!u){u={id:e.proposition_id,source:e.source,quote:e.quote,pdf_page:e.pdf_page,event_ids:[],concept_ids:[],types:[],frames:[]};groups.set(u.id,u);}
    u.event_ids.push(e.event_id);u.frames.push({event_id:e.event_id,types:e.knowledge_types||[],typing_status:e.typing_status||"not_analyzed",concept_ids:e.arguments.flatMap(a=>a.concept_ids)});
    u.types=[...new Set([...u.types,...(e.knowledge_types||[])])];
    u.concept_ids=[...new Set([...u.concept_ids,...e.arguments.filter(a=>!a.role.startsWith("ARGM")).flatMap(a=>a.concept_ids)])];
  }
  return [...groups.values()];
}
function scopedTypedUnits(){
  const units=typedKnowledgeUnits(),cid=eventUI.selectedConcept;
  if(cid)return units.filter(u=>u.concept_ids.includes(cid)).map(u=>({...u,
    types:u.types.filter(t=>u.frames.some(f=>f.types.includes(t)&&f.concept_ids.includes(cid)))})).filter(u=>u.types.length);
  const claim=eventUI.result.claims.find(c=>c.event_id===eventUI.focusClaim);
  if(!claim)return units;
  const neighbors=new Set([claim.proposition_id]);
  for(const row of focusedRelations.data?.pairs||[]){
    if([row.pair.left.id,row.pair.right.id].includes(claim.proposition_id)){
      neighbors.add(row.pair.left.id);neighbors.add(row.pair.right.id);
    }
  }
  return units.filter(u=>neighbors.has(u.id));
}
function scopedRoles(unit,type=null){
  return unit.frames.flatMap(f=>(f.type_scopes||[]).filter(s=>(!type||s.type===type)&&unit.types.includes(s.type)));
}
function unitScopeRole(unit){
  const cid=eventUI.selectedConcept,type=focusedRelations.typeFocus;
  if(!cid)return "overview";
  const scopes=scopedRoles(unit,type==="all"?null:type);
  const usable=s=>["resolved","partially_resolved"].includes(s.status);
  if(scopes.some(s=>usable(s)&&s.about_concept_ids.includes(cid)))return "about";
  if(scopes.some(s=>usable(s)&&s.reference_concept_ids.includes(cid)))return "reference";
  if(scopes.some(s=>usable(s)&&s.outcome_concept_ids.includes(cid)))return "outcome";
  return scopes.length&&scopes.every(s=>s.status==="resolved")?"participant":"unknown";
}
function applyTypeFocus(){
  const cy=eventUI.cy;if(!cy)return;
  cy.elements().removeClass("type-muted type-focus");
  const type=focusedRelations.typeFocus;if(type==="all")return;
  const cid=eventUI.selectedConcept;
  const ids=new Set(scopedTypedUnits().flatMap(u=>u.frames.filter(f=>f.types.includes(type)&&(!cid||f.concept_ids.includes(cid))).map(f=>f.event_id)));
  const active=cy.nodes().filter(n=>ids.has(n.id()));
  if(!active.length)return;
  // A type is not a new causal edge or a prerequisite. Preserve positions and source colors.
  cy.elements().addClass("type-muted");
  active.removeClass("type-muted").addClass("type-focus");
  const roles=active.connectedEdges('[kind="argument"]');roles.removeClass("type-muted");roles.connectedNodes().removeClass("type-muted");
  cy.edges('[kind="focused_relation"]').filter(e=>ids.has(e.source().id())||ids.has(e.target().id())).forEach(e=>{
    e.removeClass("type-muted");e.connectedNodes().removeClass("type-muted");
  });
  cy.style().selector(".type-muted").style({opacity:.16}).selector("node.type-focus").style({"font-weight":"bold"}).update();
}
function typedSourceButton(unit){
  const button=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide="file-search";button.append(icon);
  button.title="PDF 원문 근거";button.setAttribute("aria-label",button.title);button.disabled=!unit.pdf_page;
  button.onclick=()=>openSourcePdf({...unit,proposition_id:unit.id,event_id:unit.event_ids?.[0],knowledge_id:unit.id||unit.proposition_id});return button;
}
let readingHoverOwner=null,readingCanvasBound=false;
let selectedReadingUnit=null;
function highlightReadingUnit(unit){
  selectedReadingUnit=unit;
  const cy=eventUI.cy;if(!cy||cy.destroyed())return;
  cy.elements().removeClass("reading-unit-focus reading-unit-muted");
  if(unit){
    const concepts=new Set(unit.concept_ids),events=new Set(unit.event_ids);
    cy.elements().addClass("reading-unit-muted");
    cy.nodes().filter(n=>concepts.has(n.id())||events.has(n.id())).removeClass("reading-unit-muted").addClass("reading-unit-focus");
    cy.edges('[kind="argument"]').filter(e=>events.has(e.data("event_id"))||events.has(e.source().id())||events.has(e.target().id())).removeClass("reading-unit-muted").addClass("reading-unit-focus");
  }
  cy.style().selector(".reading-unit-muted").style({opacity:.12,"text-opacity":.12})
    .selector(".reading-unit-focus").style({opacity:1,"text-opacity":1}).update();
  eventDetails.querySelectorAll(".reading-entry").forEach(e=>{
    const active=e.dataset.propositionId===unit?.id;e.classList.toggle("reading-entry-selected",active);
    e.querySelector(".reading-entry-title")?.setAttribute("aria-pressed",String(active));
  });
}
function readingUnitName(unit){
  const type=unit.types[0],peers=typedKnowledgeUnits().filter(u=>u.types.includes(type));
  return (relationTypeLabels[type]||"관련")+" 문장 "+(peers.findIndex(u=>u.id===unit.id)+1);
}
function readingLabel(cid){
  return focusedRelations.data?.knowledge?.concept_labels?.[cid]||eventUI.result?.participant_labels?.[cid]||eventUI.result?.nodes.find(n=>n.id===cid)?.label||cid;
}
function highlightReadingConcept(cid,owner){
  readingHoverOwner=cid?owner:null;
  const cy=eventUI.cy;
  if(cy&&!cy.destroyed()){
    cy.elements().removeClass("reading-hover reading-link");
    if(cid){
      const node=cy.getElementById(cid);
      if(node.length){
        node.addClass("reading-hover");
      }
    }
    cy.style().selector(".reading-link").style({opacity:1,"text-opacity":1})
      .selector("node.reading-hover").style({opacity:1,"text-opacity":1,"underlay-color":"#92b5a1","underlay-opacity":.4,"underlay-padding":8,"z-index":30}).update();
  }
  eventDetails.querySelectorAll("[data-reading-concept]").forEach(word=>word.classList.toggle("reading-word-active",!!cid&&word.dataset.readingConcept===cid));
}
function clearReadingHover(owner){if(readingHoverOwner===owner)highlightReadingConcept(null,null);}
function readingConceptLink(cid,text,basis="D_role_bound_surface"){
  const button=el("button",text,"reading-concept-link");button.type="button";button.dataset.readingConcept=cid;
  if(cid===eventUI.selectedConcept)button.classList.add("reading-selected");
  const label=readingLabel(cid),visible=eventUI.cy?.getElementById(cid).length;
  button.title=label+(basis==="resolved_reference_candidate"?" · 문맥 대응 후보":"")+(visible?"":" · 현재 지도 밖");
  button.setAttribute("aria-label",button.title);
  if(!visible)button.setAttribute("aria-disabled","true");
  const owner=button;
  button.onpointerenter=()=>highlightReadingConcept(cid,owner);
  button.onpointerleave=()=>{if(document.activeElement!==button)clearReadingHover(owner);};
  button.onfocus=()=>highlightReadingConcept(cid,owner);
  button.onblur=()=>{if(!button.matches(":hover"))clearReadingHover(owner);};
  button.onclick=()=>{if(visible){highlightReadingConcept(null,null);selectConceptKeyword(cid);}};
  return button;
}
function linkedPropositionText(unit){
  const paragraph=el("p",undefined,"reading-proposition"),chars=Array.from(unit.quote);let cursor=0;
  for(const mention of unit.mentions||[]){
    if(mention.start<cursor||mention.end>chars.length||mention.start>=mention.end||chars.slice(mention.start,mention.end).join("")!==mention.text)continue;
    paragraph.append(document.createTextNode(chars.slice(cursor,mention.start).join("")),readingConceptLink(mention.concept_id,mention.text,mention.basis));cursor=mention.end;
  }
  paragraph.append(document.createTextNode(chars.slice(cursor).join("")));return paragraph;
}
function readingKnowledgeEntry(unit,definition=false){
  const entry=el("article",undefined,definition?"typed-definition reading-entry":"typed-knowledge-entry reading-entry");entry.dataset.propositionId=unit.id;
  entry.dataset.scopeRole=unitScopeRole(unit);
  const header=el("div",undefined,"reading-entry-header");
  const title=el("button",readingUnitName(unit),"reading-entry-title");title.type="button";title.setAttribute("aria-pressed","false");
  title.onclick=()=>highlightReadingUnit(selectedReadingUnit?.id===unit.id?null:unit);header.append(title);
  const actions=el("span",undefined,"reading-entry-actions");actions.append(typedSourceButton(unit));
  const copy=el("button",undefined,"icon-button"),copyIcon=el("i");copyIcon.dataset.lucide="copy";copy.append(copyIcon);
  copy.title="원문 문장 복사";copy.setAttribute("aria-label",copy.title);
  copy.onclick=async()=>{try{await navigator.clipboard.writeText(unit.quote);copy.title="복사됨";}catch{copy.title="클립보드 접근 불가";}copy.setAttribute("aria-label",copy.title);};actions.append(copy);
  const visible=unit.event_ids.find(id=>eventUI.cy?.getElementById(id).length);
  if(visible){
    const locate=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide="locate-fixed";locate.append(icon);locate.title="지도에서 문장 위치 확인";locate.setAttribute("aria-label",locate.title);
    locate.onclick=()=>{const n=eventUI.cy.getElementById(visible);eventUI.cy.animate({center:{eles:n},duration:200});};actions.append(locate);
  }
  header.append(actions);entry.append(header);
  const badges=el("div",undefined,"reading-type-badges");
  for(const type of unit.types){const badge=el("span",relationTypeLabels[type]||type,"reading-type-badge");badge.dataset.type=type;badges.append(badge);}entry.append(badges);
  entry.append(linkedPropositionText(unit));
  const main=unit.source==="paper"&&eventUI.result.claims.find(c=>c.proposition_id===unit.id);
  const sectionLabel=unit.section_role==="abstract"?" · 초록"+(unit.abstract_basis?.includes("block")?" 후보":""):unit.section_role==="body"?" · 본문":"";
  entry.append(el("small",`${unit.source==="base"?"교과서":"논문"}${sectionLabel} · PDF p. ${unit.pdf_page||"?"}${main?" · 논문 핵심 문장 "+main.number:""}`,"reading-source"));
  const extra=el("details",undefined,"reading-extra");extra.append(el("summary","추가 정보"));
  const scope=scopedRoles(unit,focusedRelations.typeFocus==="all"?null:focusedRelations.typeFocus).filter(s=>["resolved","partially_resolved"].includes(s.status));
  if(scope.length){
    const line=el("div",undefined,"reading-scope-line");
    for(const [field,label] of [["about_concept_ids","대상"],["reference_concept_ids","참조·비교"],["outcome_concept_ids","결과·측정"]]){
      const ids=[...new Set(scope.flatMap(s=>s[field]))];if(!ids.length)continue;
      ids.sort((a,b)=>Number(b===eventUI.selectedConcept)-Number(a===eventUI.selectedConcept));
      const part=el("span");part.append(el("small",label+" "));
      ids.slice(0,2).forEach((id,i)=>{if(i)part.append(document.createTextNode(", "));part.append(readingConceptLink(id,readingLabel(id)));});
      if(ids.length>2){const more=el("small"," +"+(ids.length-2));more.title=ids.slice(2).map(readingLabel).join(", ");part.append(more);}line.append(part);
    }
    extra.append(line);
    if(scope.some(s=>s.status==="partially_resolved"))extra.append(el("small","복합 참여 구절의 세부 대상은 미확인입니다."));
  }else extra.append(el("small","유형 대상 미확인 · 참여만으로 설명 대상이라고 판단하지 않습니다."));
  const inline=new Set((unit.mentions||[]).filter(m=>m.basis!=="resolved_reference_candidate").map(m=>m.concept_id));
  const references=unit.concept_ids.filter(id=>id!==eventUI.selectedConcept&&!inline.has(id));
  if(references.length){const links=el("div",undefined,"reading-references");links.append(el("small","연결 개념 "));for(const cid of references)links.append(readingConceptLink(cid,readingLabel(cid)));extra.append(links);}
  if(!visible)extra.append(el("small","현재 지도 밖의 관련 문장 · 지도에 있는 참여 개념만 강조됩니다."));
  if(unit.frames.every(f=>f.typing_basis==="publisher_glossary_not_model_inference"))extra.append(el("small","출판사 glossary 정의"));
  else if(definition)extra.append(el("small","D 정의 후보 · 정의 대상과 의미 일치는 원문 확인 필요"));
  const links=(focusedRelations.data?.pairs||[]).filter(r=>r.status==="valid"&&[r.pair.left.id,r.pair.right.id].includes(unit.id));
  if(links.length){
    const relation=el("details",undefined,"reading-relation-note");relation.append(el("summary","관계 주석 · "+links.length));
    for(const row of links)relation.append(el("p",relationFunctionLabels[row.relation.function]+" 후보 · "+row.relation.explanation));extra.append(relation);
  }
  entry.append(extra);
  entry.onclick=e=>{if(!e.target.closest("button,summary,details,a"))highlightReadingUnit(selectedReadingUnit?.id===unit.id?null:unit);};
  return entry;
}
function bindReadingMapHover(){
  const cy=eventUI.cy;if(!cy||cy.scratch("readingHoverBound"))return;
  cy.scratch("readingHoverBound",true);
  cy.on("mouseover",'node[kind="concept"]',e=>highlightReadingConcept(e.target.id(),"map:"+e.target.id()));
  cy.on("mouseout",'node[kind="concept"]',e=>clearReadingHover("map:"+e.target.id()));
  if(!readingCanvasBound){
    eventCanvas.addEventListener("pointerleave",()=>{if(typeof readingHoverOwner==="string"&&readingHoverOwner.startsWith("map:"))highlightReadingConcept(null,null);});
    readingCanvasBound=true;
  }
}
function renderTypedKnowledge(){
  highlightReadingConcept(null,null);
  highlightReadingUnit(null);
  const units=scopedTypedUnits(),cid=eventUI.selectedConcept;
  const section=el("section",undefined,"typed-knowledge-panel");section.id="typed-knowledge-panel";
  const heading=el("div",undefined,"typed-knowledge-heading");heading.append(el("h4","관련 문장"));
  const select=el("select");select.id="knowledge-type-focus";select.setAttribute("aria-label","지식 종류 강조");
  for(const [key,label] of [["all","전체"],...Object.entries(typeUsageNames)]){
    const option=el("option",label);option.value=key;select.append(option);
  }
  select.value=focusedRelations.typeFocus;select.onchange=()=>{focusedRelations.typeFocus=select.value;renderConceptInspector();};heading.append(select);section.append(heading);
  const definitionsShown=new Set();
  const shown=new Set(definitionsShown);
  const groups=cid?[["about","선택한 개념을 다루는 문장"],["reference","비교·설명에 사용된 문장"],
    ["outcome","결과·측정 항목으로 등장한 문장"],["participant","함께 등장한 문장"],["unknown","대상 확인이 필요한 문장"]]:[["overview","관련 문장"]];
  for(const [role,label] of groups){
    const matching=units.filter(u=>!shown.has(u.id)&&(focusedRelations.typeFocus==="all"||u.types.includes(focusedRelations.typeFocus))&&unitScopeRole(u)===role);if(!matching.length)continue;
    const group=el("section",undefined,"reading-type-group");group.dataset.scopeGroup=role;
    group.append(el("h5",`${label} · ${matching.length}개`));
    for(const unit of matching){
      shown.add(unit.id);group.append(readingKnowledgeEntry(unit));
    }
    section.append(group);
  }
  if(!units.some(u=>u.types.length))section.append(el("p","이 범위에는 아직 유형이 분류된 문장이 없습니다.","concept-muted"));
  else if(focusedRelations.typeFocus!=="all"&&!units.some(u=>u.types.includes(focusedRelations.typeFocus)))section.append(el("p","현재 분석 범위에서 이 유형으로 분류된 문장이 없습니다.","concept-muted"));
  section.append(el("small","본문 유형은 D 분석 후보이며 glossary는 출판사 정의입니다. 미분류·검색 누락은 지식 부재가 아닙니다."));
  const definition=eventDetails.querySelector("#concept-definition");
  if(definition)definition.after(section);
  else {const sentence=eventDetails.querySelector("#concept-selected-sentence");if(sentence)sentence.after(section);else eventDetails.append(section);}
  const exact=(eventUI.result.events||[]).find(e=>e.event_id===eventUI.selectedEvent);
  const sentence=eventDetails.querySelector("#concept-selected-sentence");
  if(sentence&&exact){
    const unit=typedKnowledgeUnits().find(u=>u.id===exact.proposition_id),quote=sentence.querySelector("blockquote");
    if(unit&&quote)quote.replaceWith(linkedPropositionText(unit));
    sentence.append(el("small","지식 유형: "+((exact.knowledge_types||[]).map(t=>relationTypeLabels[t]).join(" / ")||"미분류")));
  }
  applyTypeFocus();bindReadingMapHover();
}
const inspectorBeforeFocusedRelations=renderConceptInspector;
renderConceptInspector=function(){inspectorBeforeFocusedRelations();renderFocusedRelations();};
const loadBeforeFocusedRelations=loadEvents;
let progressivePoll=null;
async function watchProgressiveD(run, revision){
  clearTimeout(progressivePoll);
  if(run!==state.run||!eventUI.active)return;
  try{
    const value=await api(`/api/runs/${run}/event-graph/progress`);
    if(run!==state.run||!eventUI.active)return;
    if(value.revision&&value.revision!==revision){
      // Do not rearrange the graph under an active selection; refresh on return to overview.
      if(!eventUI.focusClaim&&!eventUI.selectedConcept){await loadEvents();return;}
      focusedStatus.textContent+=" · 추가 범위 분석 완료 (전체 보기에서 갱신)";
    }
    if(["queued","running"].includes(value.background_analysis?.status))progressivePoll=setTimeout(()=>watchProgressiveD(run,revision),4000);
  }catch(error){focusedStatus.textContent+=" · 추가 분석 상태 확인 실패";}
}
loadEvents=async function(){await loadBeforeFocusedRelations();if(eventUI.active&&eventUI.result){
  focusedRelations.expanded=false;focusedRelations.target="";focusedRelations.concept="";loadFocusedRelations();
  clearTimeout(progressivePoll);
  if(["queued","running"].includes(eventUI.result.background_analysis?.status)){
    eventStatus.textContent+=" · 나머지 범위 백그라운드 분석 중";
    progressivePoll=setTimeout(()=>watchProgressiveD(state.run,eventUI.result.revision),4000);
  }
  if(eventUI.result.background_analysis?.status==="failed")eventStatus.textContent+=" · 추가 분석 실패: 먼저 완성된 범위를 표시 중";
}};
let relationCanvasWidth=0,relationResizeTimer;
new ResizeObserver(entries=>{
  const width=entries[0].contentRect.width,previous=relationCanvasWidth;relationCanvasWidth=width;
  if(!previous||Math.abs(width-previous)<3)return;
  clearTimeout(relationResizeTimer);
  relationResizeTimer=setTimeout(()=>{
    const cy=eventUI.cy;if(!eventUI.active||!cy||cy.destroyed())return;
    cy.resize();
    const focus=cy.elements().filter(item=>!item.hasClass("dim"));
    cy.fit(eventUI.focusClaim&&focus.nodes().length?focus:cy.elements(),30);
  },100);
}).observe(eventCanvas);
