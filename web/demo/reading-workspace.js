"use strict";

const readingGroupColors={
  core:{ink:'#a15169',rgb:'173,73,98',surface:'#fcf5f7'},
  paper:{ink:'#8b692d',rgb:'174,133,62',surface:'#fbf8f0'},
  base:{ink:'#356f9b',rgb:'81,136,187',surface:'#f0f6fc'}
};

// One reading surface replaces the accumulated diagnostic inspector sections.
const knowledgeTypeIcons={definition:"book-open",property:"shapes",mechanism:"settings-2",procedure:"list-ordered",observation:"chart-no-axes-combined",comparison:"git-compare-arrows",model_principle:"network",recommendation:"lightbulb"};
const backgroundFunctionLabels={defines_term:"정의",explains_mechanism:"원리",describes_method:"방법",evidence_for:"근거",elaborates:"구체화",qualifies:"조건",contrasts:"비교",background_explanation:"배경 연결"};
function readingIcon(name,label,action){
  const button=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide=name;
  button.append(icon);button.title=label;button.setAttribute("aria-label",label);button.onclick=action;return button;
}
function knowledgeBadge(type){
  const badge=el("span",undefined,"reading-type-badge"),icon=el("i");icon.dataset.lucide=knowledgeTypeIcons[type]||"circle";
  badge.dataset.type=type;badge.append(icon,document.createTextNode(relationTypeLabels[type]||type));return badge;
}
function readingMapEdgeLabel(edge,value){
  if(edge.kind==="argument"){
    const frame=value.events.find(e=>e.event_id===edge.event_id);
    return edge.role==="ARG2"&&frame?.knowledge_types?.includes("comparison")?"비교 대상":"";
  }
  if(edge.kind==="explanation_candidate")return edge.relation_id?edge.label:"배경 연결";
  return eventRelationNames[edge.label]||edge.label;
}
function readingUnitForEvents(events){
  const first=events[0];return {id:first.proposition_id,source:first.source,quote:first.quote,pdf_page:first.pdf_page,
    event_ids:events.map(e=>e.event_id),concept_ids:[...new Set(events.flatMap(e=>e.arguments.flatMap(a=>a.concept_ids||[])))],
    types:[...new Set(events.flatMap(e=>e.knowledge_types||[]))],frames:events.map(e=>({event_id:e.event_id,types:e.knowledge_types||[]}))};
}
function readingQuote(unit){
  const annotated=focusedRelations.run===state.run?typedKnowledgeUnits().find(u=>u.id===unit.id&&u.quote===unit.quote):null;
  const quote=linkedPropositionText(annotated||unit);quote.classList.add("workspace-quote");return quote;
}
function readingPdfButton(unit){
  const button=typedSourceButton(unit);button.title=`${unit.source==="base"?"교과서":"논문"} PDF ${unit.pdf_page||"?"}쪽 · 문장 하이라이트`;
  button.setAttribute("aria-label",button.title);return button;
}
function readingBackgroundSubject(unit){
  const term=unit.frames?.find(f=>f.defined_term)?.defined_term;if(term)return term;
  const ids=(unit.frames||[]).flatMap(f=>(f.type_scopes||[]).filter(s=>["definition","property"].includes(s.type)&&s.status==="resolved").flatMap(s=>(s.about||[]).flatMap(i=>f.roles?.[i]?.concept_ids||[])));
  return [...new Set(ids.map(id=>eventUI.result.nodes.find(n=>n.id===id)?.label).filter(Boolean))].join(", ");
}
function openReviewedMapConnection(link){
  const claim=eventUI.result?.claims.find(c=>c.proposition_id===link.paper_id);
  const id=claim?.event_id||link.paper_event_id;
  const types=[...new Set(link.background.frames.filter(f=>link.relation.background_event_ids.includes(f.event_id)).flatMap(f=>f.types))];
  readingState.run=state.run;readingState.backgroundTarget=id;readingState.types=types;
  readingState.expansions={...(readingState.expansions||{}),[id]:types};readingState.connection=link.id;
  if(link.question_id){
    readingState.questionSelections={...(readingState.questionSelections||{}),[id]:[link.question_id]};
    readingState.questionPurposes={...(readingState.questionPurposes||{}),[id]:link.purpose};
  }
  eventUI.pendingBackgroundConnection={paper_id:link.paper_id,id:link.id};eventUI.target="";
  if(!claim)eventUI.pendingTarget=id;
  eventTab.click();
}
function readingBackgroundCard(candidate,claim,index){
  const unit=candidate.unit,card=el("article",undefined,"workspace-background");card.dataset.propositionId=unit.id;card.dataset.groupRole=unit.source;
  const subject=readingBackgroundSubject(unit),title=`${unit.source==="base"?"교과서":"논문"} 배경 ${index+1}${subject?" · "+subject:""}`;
  eventUI.backgroundLabels=eventUI.backgroundLabels||new Map();eventUI.backgroundLabels.set(`${claim.event_id}|${unit.id}`,title);
  if(candidate.connection)card.dataset.connectionId=candidate.connection.id;
  const header=el("header"),types=el("div",undefined,"reading-type-badges");
  for(const type of unit.types)types.append(knowledgeBadge(type));
  const tools=el("div",undefined,"workspace-actions");
  const path=eventUI.result.paths.find(p=>p.p_event_id===claim.event_id&&unit.event_ids.includes(p.background_event_id));
  if(path)tools.append(readingIcon("locate-fixed","그래프에서 보기",()=>selectConceptClaim(claim.event_id,path.background_event_id)));
  if(candidate.connection)tools.append(readingIcon(unit.source==='base'?'map':'columns-2',unit.source==='base'?'교과서 지식 지도에서 보기':'두 자료에서 이 연결 보기',()=>{
    if(unit.source==='base'){openTextbookKnowledgeUnit(unit,claim,candidate.connection);return;}
    readingState.connection=candidate.connection.id;sourceUI.showSets=true;overlayUI.mode="union";readingCompare.click();
  }));
  if(unit.source==='base'&&!candidate.connection)tools.append(readingIcon('map','교과서 지식 지도에서 보기',()=>openTextbookKnowledgeUnit(unit,claim)));
  tools.append(readingPdfButton(unit));header.append(types,tools);
  const term=unit.frames?.find(f=>f.defined_term)?.defined_term;
  const name=el("button",title,"workspace-background-title");if(term)name.title=term;
  name.onclick=()=>{if(path)selectConceptClaim(claim.event_id,path.background_event_id);else highlightReadingUnit(unit);};
  card.classList.toggle("is-selected",eventUI.activeBackgroundUnit===unit.id);
  card.append(header,name,readingQuote(unit));
  if(candidate.connection){
    const row=candidate.connection.relation,prefix=candidate.connection.role==="reverse_relation"?"핵심 문장 → 배경 · ":"",note=el("small",`${prefix}${candidate.connection.role==="context_only"?"관련 배경 · 설명 관계 미확인":backgroundFunctionLabels[row.function]||"연결"} · ${row.aspect}`,"workspace-relation-note");
    note.title=row.explanation;card.append(note);
  }
  card.append(el("small",`PDF ${unit.pdf_page||"?"}쪽`));return card;
}
const readingQuestionLabels={what:'무엇을 · What',how:'어떻게 · How',where:'어디서 · Where',when:'언제 · When',why:'왜 · Why',who:'대상·주체 · Who'};
const readingQuestionRequests=new Map();
const readingQuestionStages=new Map();
const readingQuestionRequestKey=(question,run=state.run)=>run+'|'+question.id+'|'+(question.review_revision||'');
function readingQuestionProgress(question){
  if(question.mode==='source_location')return 'location';
  const local=readingQuestionRequests.get(readingQuestionRequestKey(question));
  if(['running','busy'].includes(local))return local;
  if(question.document_coverage_status)return question.document_coverage_status==='not_reviewed'?'not_started':'complete';
  const reviewed=question.answers.filter(a=>['direct','partial','related','scope_mismatch','insufficient'].includes(a.status)).length;
  if(question.answers.length&&reviewed===question.answers.length)return 'complete';
  if(reviewed)return 'partial';
  if(local==='failed'||question.analysis?.status==='failed')return 'failed';
  if(question.answers.some(a=>a.status==='definition_lookup'))return 'lookup';
  return question.candidates.length?'not_started':'unavailable';
}
function readingQuestionStateLabel(question){
  const state=readingQuestionProgress(question),labels={location:'위치',complete:'분석 완료',partial:'일부 완료',running:'분석 중',busy:'다른 분석 진행 중',failed:'다시 시도',lookup:'정의 있음',not_started:'미분석',unavailable:'후보 없음'};
  const iconsByState={complete:'circle-check',partial:'circle-alert',running:'loader-circle',failed:'circle-alert',lookup:'book-open',not_started:'scan-search',location:'map-pin',busy:'clock',unavailable:'minus'};
  const label=el('span',undefined,'workspace-question-state'),icon=el('i');label.dataset.state=state;icon.dataset.lucide=iconsByState[state];
  label.append(icon,document.createTextNode(labels[state]));return label;
}
async function requestReadingQuestion(claim,question,retry=false,expand=null){
  const run=state.run,key=readingQuestionRequestKey(question,run);
  if(readingQuestionRequests.get(key)==='running')return;
  readingQuestionRequests.set(key,'running');renderConceptInspector();
  try{
    const sharedGoal=(eventUI.result.reading_questions||eventUI.result.reading_questions_plan)?.goals.find(g=>g.target.id===claim.proposition_id)?.coverage;
    const broaden=question.document_coverage_status?false:expand??(!sharedGoal&&question.purpose==='concept_review'&&(!question.foundation_policy||!question.candidates.length));
    const params=new URLSearchParams({question_id:question.id,retry_failed:String(retry),expand_book:String(broaden)});
    const job=await api(`/api/runs/${run}/reading-questions?${params}`,{method:'POST'});
    if(job.question_id&&job.question_id!==question.id){readingQuestionRequests.set(key,'busy');renderConceptInspector();return;}
    const poll=async()=>{
      if(state.run!==run)return;
      const status=await api(`/api/runs/${run}/reading-questions`);
      if(['queued','running'].includes(status.status)){readingQuestionStages.set(key,status.stage||'');renderConceptInspector();setTimeout(()=>poll().catch(failed),2000);return;}
      if(status.status==='failed'){failed();return;}
      if(status.expanded&&status.resolved_question_id){
        readingState.questionSelections={...(readingState.questionSelections||{}),[claim.event_id]:[status.resolved_question_id]};
      }
      await loadEvents();
      const report=eventUI.result.reading_questions||eventUI.result.reading_questions_plan;
      const q=report?.goals.flatMap(g=>g.questions).find(q=>q.id===(status.resolved_question_id||question.id));
      readingQuestionRequests.set(key,q?.document_coverage_status&&q.document_coverage_status!=='not_reviewed'?'complete':q?.analysis?.status==='partial'?'partial':q?.answers.length&&q.answers.every(a=>['direct','partial','related','scope_mismatch','insufficient'].includes(a.status))?'complete':'failed');renderConceptInspector();
    };
    const failed=()=>{readingQuestionRequests.set(key,'failed');if(state.run===run)renderConceptInspector();};
    await poll();
  }catch(error){readingQuestionRequests.set(key,'failed');if(state.run===run)renderConceptInspector();}
}
async function chooseReadingQuestion(claim,question){
  const selected=readingState.questionSelections?.[claim.event_id]||[];
  const ids=selected.includes(question.id)?[]:[question.id];
  readingState.questionSelections={...(readingState.questionSelections||{}),[claim.event_id]:ids};
  const links=(eventUI.result.background_relations?.links||[]).filter(l=>ids.includes(l.question_id));
  const types=[...new Set(links.flatMap(l=>l.background.frames.filter(f=>l.relation.background_event_ids.includes(f.event_id)).flatMap(f=>f.types)))];
  readingState.backgroundTarget=claim.event_id;readingState.types=types;
  readingState.expansions={...(readingState.expansions||{}),[claim.event_id]:types};readingState.connection='';
  eventUI.activeBackground=null;eventUI.activeBackgroundUnit=null;eventUI.previewBackground=null;
  await loadEvents();
}
function renderQuestionBackground(claim,goal){
  const section=el('section',undefined,'workspace-background-section');section.id='claim-background-explorer';
  section.append(el('h4','더 알아보기'));
  const purpose=readingState.questionPurposes?.[claim.event_id]||(goal.questions.some(q=>q.foundation_policy)?'concept_review':'paper_analysis'),modes=el('div',undefined,'workspace-question-modes');
  modes.setAttribute('role','tablist');modes.setAttribute('aria-label','읽기 목적');
  for(const [id,label,icon] of [['paper_analysis','논문 내용 분석','chart-no-axes-combined'],['concept_review','개념·기초 복습','book-open']]){
    const button=el('button',undefined,'workspace-question-mode'),symbol=el('i');symbol.dataset.lucide=icon;
    button.type='button';button.setAttribute('role','tab');button.setAttribute('aria-selected',String(purpose===id));button.dataset.purpose=id;
    button.append(symbol,document.createTextNode(label));button.onclick=()=>{
      readingState.questionPurposes={...(readingState.questionPurposes||{}),[claim.event_id]:id};
      const active=goal.questions.find(q=>(readingState.questionSelections?.[claim.event_id]||[]).includes(q.id));
      if(active&&active.purpose!==id)chooseReadingQuestion(claim,active);else renderConceptInspector();
    };modes.append(button);
  }
  section.append(modes);
  const selected=readingState.questionSelections?.[claim.event_id]||[],list=el('div',undefined,'workspace-questions');
  const kindOrder=Object.keys(readingQuestionLabels);
  const visibleQuestions=goal.questions.filter(q=>q.purpose===purpose).filter(q=>{
    if(selected.includes(q.id)||q.mode!=='semantic')return true;
    const latest=goal.questions.filter(x=>x.foundation_policy&&x.category===q.category).slice(-1)[0];
    return q.foundation_policy?latest?.id===q.id:!latest;
  });
  for(const q of visibleQuestions.sort((a,b)=>kindOrder.indexOf(a.kind)-kindOrder.indexOf(b.kind))){
    const button=el('button',undefined,'workspace-question');button.type='button';button.dataset.questionId=q.id;button.dataset.kind=q.kind;
    button.setAttribute('aria-expanded',String(selected.includes(q.id)));
    const heading=el('span',undefined,'workspace-question-heading');heading.append(el('small',readingQuestionLabels[q.kind]),readingQuestionStateLabel(q));
    button.append(heading,el('span',q.question));button.onclick=()=>chooseReadingQuestion(claim,q);list.append(button);
  }
  section.append(list);
  const question=goal.questions.find(q=>selected.includes(q.id));
  if(!question)return section;
  const job=readingQuestionProgress(question);
  if(job==='running'){
    const stage=readingQuestionStages.get(readingQuestionRequestKey(question)),labels={loading_existing_D:'기존 지식 확인 중',requirement_query_generation:'기초 개념 검색어 구성 중',sparse_textbook_index:'교과서 색인·참조 페이지 검색 중',selected_textbook_D:'교과서 문단 분석 중',preparing_expanded_questions:'새 배경 지식 연결 준비 중',verifying_explanation_scope:'설명 대상과 적용 범위 검증 중'};
    section.append(el('p',labels[stage]||'선택한 질문을 분석 중입니다.','concept-muted'));
  }
  if(job==='busy')section.append(el('p','다른 질문의 분석이 진행 중입니다. 완료 후 실행해 주세요.','workspace-question-feedback'));
  if(job==='failed'){
    const type=question.analysis?.last_attempt?.error_type||'',validation=question.analysis?.validation_errors?.length;
    const text=/Timeout|Connection|Connect|ReadError/.test(type)?'서버 연결 또는 응답 대기 중 중단됐습니다.':validation?'응답을 받았지만 내용 검증을 통과하지 못했습니다.':'응답을 끝까지 확인하지 못했습니다. 다시 시도할 수 있습니다.';
    section.append(el('p',text,'workspace-question-feedback'));
  }
  if(job==='partial')section.append(el('p',`후보 ${question.answers.length}개 중 ${question.answers.filter(a=>['direct','partial','related','scope_mismatch','insufficient'].includes(a.status)).length}개 검토 완료. 검증되지 않은 결과는 표시하지 않습니다.`,'workspace-question-feedback'));
  if(question.mode==='semantic'&&(question.candidates.length||question.purpose==='concept_review')&&!['running','complete'].includes(job)){
    const retry=['partial','failed'].includes(job),button=readingIcon(retry?'rotate-cw':'scan-search',retry?'배경지식 다시 분석':'배경지식 분석',()=>requestReadingQuestion(claim,question,retry));
    button.classList.add('workspace-question-action');button.dataset.questionAnalyze=question.id;button.append(document.createTextNode(retry?'배경지식 다시 분석':'배경지식 분석'));section.append(button);
  }
  if(!question.document_coverage_status&&question.mode==='semantic'&&question.purpose==='concept_review'&&['complete','partial'].includes(job)){
    const more=readingIcon('book-search','교과서에서 더 찾기',()=>requestReadingQuestion(claim,question,false,true));more.classList.add('workspace-question-action');more.append(document.createTextNode('교과서에서 더 찾기'));section.append(more);
    if(readingQuestionRequests.get(readingQuestionRequestKey(question))==='failed')section.append(el('p','추가 검색이 중단됐습니다. 기존 결과는 유지됩니다.','workspace-question-feedback'));
  }
  const answers=question.answers.filter(a=>['direct','partial','source_location','definition_lookup'].includes(a.status));
  if(!answers.length){
    if(question.document_coverage_status){section.append(el('p',question.document_coverage_status==='not_reviewed'?'문서 단위 배경 검토가 아직 완료되지 않았습니다.':'검토한 교과서 후보에서 이 내용을 설명하는 근거를 확인하지 못했습니다.','concept-muted'));return section;}
    if(job==='running'||job==='failed')return section;
    section.append(el('p',question.mode==='source_location'?'현재 답변으로 연결된 교과서 설명의 위치는 아직 없습니다.':job==='not_started'?'배경지식 분석을 누르면 후보를 검토합니다.':job==='unavailable'?'현재 검색 범위에서 후보를 찾지 못했습니다.':'현재 검토한 후보에서는 질문에 답하는 설명을 확인하지 못했습니다.','concept-muted'));
    return section;
  }
  const preferred=question.preferred_source;
  if(!answers.some(a=>a.unit.source===preferred))section.append(el('p',preferred==='base'?'현재 분석한 교과서 후보에서는 이 질문의 답을 확인하지 못했습니다.':'현재 분석한 논문 후보에서는 이 질문의 답을 확인하지 못했습니다.','concept-muted'));
  for(const source of [preferred,preferred==='base'?'paper':'base']){
    const seen=new Set(),rows=answers.filter(a=>a.unit.source===source).filter(a=>{
      const key=JSON.stringify([a.unit.pdf_page,a.unit.quote,a.review?.function,a.review?.aspect,a.review?.evidence_target,a.review?.evidence_candidate]);
      if(seen.has(key))return false;seen.add(key);return true;
    });if(!rows.length)continue;
    section.append(el('h4',source==='base'?'교과서에서 읽기':'논문에서 읽기'));
    rows.forEach((answer,index)=>{
      const connection=eventUI.result.background_relations?.links.find(l=>l.id===answer.id);
      const card=readingBackgroundCard({...answer,connection},claim,index);card.dataset.questionId=question.id;card.dataset.answerStatus=answer.status;
      if(answer.status==='definition_lookup')card.append(el('small','용어집 정의 · 의미 연결은 아직 분석하지 않음','workspace-relation-note'));
      if(answer.location){
        const heading=answer.location.heading_path.filter(Boolean).join(' > ');
        if(heading)card.prepend(el('p',heading,'workspace-location'));
      }
      if(answer.review?.limitation)card.append(el('small',(answer.status==='partial'?'부분 설명 · ':'설명하지 않는 내용 · ')+answer.review.limitation,'workspace-answer-limitation'));
      if(answer.review?.scope_match){
        card.append(el('small','설명하는 부분 · '+answer.review.evidence_target,'workspace-relation-note'),el('small','적용 범위 · '+answer.review.scope_note,'workspace-relation-note'));
      }
      section.append(card);
    });
  }
  return section;
}
function renderReadingBackground(claim){
  const questions=(eventUI.result.reading_questions||eventUI.result.reading_questions_plan)?.goals.find(g=>g.target.id===claim.proposition_id);
  if(questions){
    const section=renderQuestionBackground(claim,questions),coverage=questions.coverage;
    if(coverage){
      const overview=el('section',undefined,'workspace-coverage');
      for(const [key,title] of [['covered','교과서가 설명하는 부분'],['uncovered','아직 설명을 확인하지 못한 부분']]){
        const rows=coverage[key]||[];if(!rows.length)continue;
        const block=el('div',undefined,'workspace-coverage-block');block.dataset.coverage=key;block.append(el('h4',title));
        for(const row of rows){
          const item=el('article',undefined,'workspace-coverage-item');
          const label=row.target_parts.some(p=>p.role==='assertion_relation')?'핵심 문장 전체':row.target_parts.map(p=>p.text).join(' · ');
          item.append(el('strong',label),el('p',row.explanation));
          if(row.limitation)item.append(el('small','설명하지 않는 내용 · '+row.limitation));
          block.append(item);
        }
        overview.append(block);
      }
      if(coverage.status==='not_reviewed')overview.append(el('small','검토 대기 중이며 교과서에 없다는 뜻은 아닙니다.'));
      else overview.append(el('small','현재 검색·분석한 교과서 후보를 기준으로 검토한 결과입니다.'));
      section.prepend(overview);
    }
    return section;
  }
  const section=el("section",undefined,"workspace-background-section");section.id="claim-background-explorer";
  section.append(el("h4","더 알아보기"));
  const goal=eventUI.result.background_requirements?.goals.find(g=>g.target.id===claim.proposition_id),review=eventUI.result.background_relations;
  if(!goal&&!review){section.append(el("p","이 내용의 배경 연결은 아직 분석되지 않았습니다.","concept-muted"));return section;}
  if(review&&!review.target_ids.includes(claim.proposition_id)){section.append(el("p","이 내용의 배경 관계는 아직 검토되지 않았습니다.","concept-muted"));return section;}
  const candidates=new Map();
  if(review){
    for(const link of review.links.filter(r=>r.paper_id===claim.proposition_id&&["explanatory","context_only","reverse_relation"].includes(r.role))){
      const types=link.status==="legacy_requirement_review"?link.background.types:[...new Set(link.background.frames.filter(f=>link.relation.background_event_ids.includes(f.event_id)).flatMap(f=>f.types))];
      candidates.set(link.background_id,{unit:{...link.background,types},connection:link});
    }
  }else for(const need of goal.requirements)for(const candidate of need.candidates){
      if(candidate.acceptance_status==="explanation_candidate")candidates.set(candidate.unit.id,candidate);
    }
  const choices=el("div",undefined,"workspace-type-choices");
  for(const [type,label] of Object.entries(relationTypeLabels)){
    const matches=[...candidates.values()].filter(c=>c.unit.types.includes(type));if(!matches.length)continue;
    const caption=el("label",undefined,"workspace-type-choice"),input=el("input");input.type="checkbox";input.value=type;
    input.checked=(review?readingState.expansions?.[claim.event_id]||[]:readingState.backgroundTarget===claim.event_id?readingState.types:[]).includes(type);
    input.onchange=()=>{
      readingState.backgroundTarget=claim.event_id;
      readingState.types=[...choices.querySelectorAll("input:checked")].map(n=>n.value);
      readingState.expansions={...(readingState.expansions||{}),[claim.event_id]:readingState.types};
      readingState.connection="";
      eventUI.activeBackground=null;eventUI.activeBackgroundUnit=null;eventUI.previewBackground=null;
      readingDepth.value="1";loadEvents();
    };
    caption.append(input,knowledgeBadge(type));choices.append(caption);
  }
  section.append(choices);
  if(!choices.childElementCount)section.append(el("p",review?.links.some(r=>r.paper_id===claim.proposition_id&&r.status!=="reviewed")?"배경과 이 내용의 관계 검토가 아직 완료되지 않았습니다.":"연결된 배경 설명이 아직 없습니다.","concept-muted"));
  const selected=new Set(review?readingState.expansions?.[claim.event_id]||[]:readingState.backgroundTarget===claim.event_id?readingState.types:[]);
  for(const source of ["base","paper"]){
    const shown=[...candidates.values()].filter(c=>c.unit.source===source&&c.unit.types.some(t=>selected.has(t)));
    if(!shown.length){
      if(source==="base"&&selected.size){section.append(el("h4","교과서에서 복습하기"),el("p","현재 검색 범위와 선택한 유형에서는 연결할 교과서 설명을 확인하지 못했습니다.","concept-muted"));}
      continue;
    }
    section.append(el("h4",source==="base"?"교과서에서 복습하기":"논문 안에서 이어 읽기"));
    shown.forEach((candidate,index)=>section.append(readingBackgroundCard(candidate,claim,index)));
  }
  return section;
}

renderConceptInspector=function(){
  const value=eventUI.result;if(!value)return;
  const scroll=eventDetails.scrollTop;eventDetails.replaceChildren();eventDetails.hidden=false;recordConceptHistory();
  const history=el("nav",undefined,"concept-history");history.setAttribute("aria-label","탐색 이력");
  for(const [delta,icon,label] of [[-1,"arrow-left","이전"],[1,"arrow-right","다음"]]){
    const button=readingIcon(icon,label,()=>navigateConceptHistory(delta));button.dataset.history=delta;
    button.disabled=delta<0?conceptHistory.index<=0:conceptHistory.index>=conceptHistory.entries.length-1;history.append(button);
  }
  eventDetails.append(history);
  const claim=value.claims.find(c=>c.event_id===eventUI.focusClaim),node=value.nodes.find(n=>n.id===eventUI.selectedConcept);
  const head=el("header",undefined,"workspace-panel-title");head.append(el("h3",node?.label||"논문 핵심 문장"));
  if(claim||node)head.append(readingIcon("list","핵심 문장 목록",clearConceptFocus));eventDetails.append(head);
  if(node){
    const definitions=[...(conceptDetailEntry(node).definitions||[]),...(value.definitions[node.id]||[]).map(d=>({text:d.quote,pages:[d.pdf_page]}))];
    if(definitions.length){const definition=el("section",undefined,"workspace-definition");definition.append(knowledgeBadge("definition"),el("p",definitions[0].text));eventDetails.append(definition);}
  }
  if(claim){
    const members=value.events.filter(e=>claim.member_event_ids.includes(e.event_id));
    const unit=readingUnitForEvents(members),selected=el("section",undefined,"workspace-core");selected.id="concept-selected-sentence";
    const header=el("header");header.append(el("h4",`논문 핵심 문장 ${claim.number}`));
    const role=claim.selection_basis?.content_role;if(role)header.append(el("span",role.label,"reading-content-role"));
    const tools=el("div",undefined,"workspace-actions");tools.append(readingPdfButton(unit));header.append(tools);
    selected.append(header,readingQuote(unit));eventDetails.append(selected);
    const compareButton=el("button",undefined,"secondary workspace-compare"),compareIcon=el("i");compareIcon.dataset.lucide="columns-2";
    compareButton.append(compareIcon,document.createTextNode("교과서와 비교"));compareButton.onclick=()=>{sourceUI.showSets=true;overlayUI.mode='textbook';readingCompare.click();};eventDetails.append(compareButton);
  }
  const list=el(claim?"details":"section",undefined,"workspace-core-list");
  list.append(el(claim?"summary":"h4",claim?"다른 핵심 문장":"핵심 문장 선택"));
  let lastRole=null;
  for(const item of value.claims){
    const role=item.selection_basis?.content_role;
    if(role && role.primary!==lastRole){list.append(el('h5',role.label,'reading-role-heading'));lastRole=role.primary;}
    const button=el("button",undefined,"workspace-core-item");button.dataset.claimId=item.event_id;
    button.setAttribute("aria-pressed",String(item.event_id===claim?.event_id));
    button.append(el("span",String(item.number),"workspace-core-number"),el("span",item.quote));
    button.onpointerenter=button.onfocus=()=>{eventUI.previewClaim=item.event_id;eventUI.paintClaimAreas?.();};
    button.onpointerleave=button.onblur=()=>{eventUI.previewClaim=null;eventUI.paintClaimAreas?.();};
    button.onclick=()=>{eventUI.selectedConcept=null;selectConceptClaim(item.event_id);};list.append(button);
  }
  eventDetails.append(list);
  if(node){
    const units=typedKnowledgeUnits().filter(u=>u.concept_ids.includes(node.id)&&(!claim||u.id!==claim.proposition_id));
    const related=el("details",undefined,"workspace-related");related.append(el("summary","관련 내용"));
    for(const unit of units.slice(0,12)){
      const entry=el("article",undefined,"workspace-background"),header=el("header"),badges=el("div",undefined,"reading-type-badges");
      for(const type of unit.types)badges.append(knowledgeBadge(type));header.append(badges,readingPdfButton(unit));
      entry.append(header,readingQuote(unit));related.append(entry);
    }
    if(units.length)eventDetails.append(related);
  }
  eventDetails.scrollTop=scroll;bindReadingMapHover();icons();
};

const selectBeforeWorkspace=selectConceptClaim;
selectConceptClaim=function(id,...args){
  const preserve=Boolean(args[0])&&eventUI.focusClaim===id;
  const scroll={panel:eventDetails.scrollTop,x:window.scrollX,y:window.scrollY};
  eventUI.previewClaim=null;
  eventUI.cy?.elements().removeClass("reading-unit-focus reading-unit-muted");
  const changed=readingState.backgroundTarget&&readingState.backgroundTarget!==id;
  const reload=changed&&readingState.types.length&&!eventUI.result.background_relations;
  if(changed){readingState.types=readingState.expansions?.[id]||[];readingState.backgroundTarget=id;readingState.connection="";}
  selectBeforeWorkspace(id,...args);
  if(eventUI.readingScene?.claim===id&&!preserve){
    const group=eventUI.cy.nodes().filter(n=>eventUI.readingScene.ids.has(n.id()));
    eventUI.cy.fit(group,40);if(eventUI.cy.zoom()>1.35){eventUI.cy.zoom(1.35);eventUI.cy.center(group);}
  }
  if(preserve){eventDetails.scrollTop=scroll.panel;window.scrollTo(scroll.x,scroll.y);}
  if(reload)loadEvents();
};
const clearBeforeWorkspace=clearConceptFocus;
clearConceptFocus=function(){
  eventUI.previewClaim=null;eventUI.cy?.elements().removeClass("reading-unit-focus reading-unit-muted");
  if(eventUI.readingScene){const positions=eventUI.readingScene.positions;eventUI.cy.nodes().forEach(n=>n.position(positions[n.id()]));eventUI.readingScene=null;fitConceptMap();}
  clearBeforeWorkspace();
};

function applyReadingOverview(){
  const cy=eventUI.cy,value=eventUI.result;if(!cy||!value)return;
  eventUI.activeBackgroundUnit=null;eventUI.previewBackground=null;eventUI.backgroundAreaHits=[];
  const coreIds=new Set(value.claims.flatMap(c=>c.member_event_ids));
  const core=cy.nodes().filter(n=>coreIds.has(n.id()));
  const coreGroup=core.union(core.connectedEdges('[kind="argument"]')).union(core.connectedEdges('[kind="argument"]').connectedNodes());
  coreGroup.addClass("focus-paper");
  const background=cy.elements().difference(coreGroup).filter(e=>e.data("kind")==="event"||e.data("kind")==="argument"||e.data("kind")==="concept");
  background.addClass("background-secondary");background.edges().addClass("focus-background");
}

function readingCoreOrderEdges(value){
  if(!value)return [];
  const core=new Set(value.claims.flatMap(c=>c.member_event_ids)),edges=[];
  for(const link of value.background_relations?.links||[]){
    const row=link.relation;
    if(link.status!=='reviewed'||!row||row.comparability!=='compatible'||row.content!=='different_claim'||
      !['defines_term','explains_mechanism','describes_method'].includes(row.function)||row.direction==='none')continue;
    for(const a of row.background_event_ids||[])for(const b of row.paper_event_ids||[]){
      const [source,target]=row.direction==='right_to_left'?[b,a]:[a,b];
      if(source!==target&&core.has(source)&&core.has(target))edges.push({id:link.id+'|'+source+'|'+target,source,target});
    }
  }
  return edges;
}

function readingLayoutKey(cy,value){
  return ['shared-directed-v9',value.paper_relations?.revision||value.paper_relations?.source_key||'',state.run,value.claims.map(c=>c.proposition_id+':'+(c.selection_basis?.content_role?.primary||'')).join(','),'paper-only-layout-v1',readingCoreOrderEdges(value).map(e=>e.id).sort().join(','),Math.round(cy.width()/60),Math.round(cy.height()/60)].join('|');
}
function arrangeReadingSources(cy,value){
  eventUI.readingScene=null;
  const coreIds=new Set(value.claims.flatMap(c=>c.member_event_ids));
  let paper=cy.nodes().filter(n=>coreIds.has(n.id()));paper=paper.union(paper.connectedEdges('[kind="argument"]').connectedNodes());
  if(!paper.length)return;
  const key=readingLayoutKey(cy,value);
  if(eventUI.localLayout?.key!==key){
    eventUI.clusterPacking=GraphAnchorReadingOverlay.packClusters(cy,value.claims,value.paper_relations?.relations||[]);
    eventUI.localLayout={key,core:Object.fromEntries(paper.map(n=>[n.id(),{...n.position()}])),background:new Map()};
  }
  const cache=eventUI.localLayout;
  paper.forEach(n=>{if(cache.core[n.id()])n.position(cache.core[n.id()]);});
  GraphAnchorReadingOverlay.placeSupportSlots(cy,value.claims);
  const background=cy.nodes().difference(paper).filter(n=>n.data('kind')!=='support-space'),occupied=paper.map(n=>n.boundingBox({includeLabels:true}));
  const backgroundIds=new Set(background.map(n=>n.id()));
  const edges=cy.edges('[kind="argument"]').filter(e=>backgroundIds.has(e.source().id())&&backgroundIds.has(e.target().id()));
  const components=background.union(edges).components().map(c=>c.nodes()).filter(c=>c.length);
  const signature=group=>group.map(n=>n.id()).sort().join('|');
  components.sort((a,b)=>Number(cache.background.has(signature(b)))-Number(cache.background.has(signature(a)))||signature(a).localeCompare(signature(b)));
  const overlap=(a,b)=>Math.max(0,Math.min(a.x2,b.x2)-Math.max(a.x1,b.x1)+14)*Math.max(0,Math.min(a.y2,b.y2)-Math.max(a.y1,b.y1)+14);
  for(const group of components){
    const sig=signature(group),saved=cache.background.get(sig);
    if(saved)group.forEach(n=>n.position(saved[n.id()]));
    else{
      const links=value.paths.filter(p=>group.some(n=>n.id()===p.background_event_id));
      const focusedLinks=links.filter(p=>p.p_event_id===readingState.backgroundTarget);
      const placementLinks=focusedLinks.length?focusedLinks:links;
      let anchors=[...new Set(placementLinks.map(p=>p.explained_event_id))].map(id=>cy.getElementById(id)).filter(n=>n.length);
      if(!anchors.length)anchors=[paper.first()];
      const center={x:anchors.reduce((s,n)=>s+n.position('x'),0)/anchors.length,y:anchors.reduce((s,n)=>s+n.position('y'),0)/anchors.length};
      const box=group.boundingBox({includeLabels:true}),cx=(box.x1+box.x2)/2,cyy=(box.y1+box.y2)/2;
      // These are reading-layout preferences, not inferred prerequisite edges.
      const relation=placementLinks.map(p=>value.background_relations?.links.find(l=>l.id===p.relation_id)).find(Boolean);
      const row=relation?.relation;
      const preferred=row?.direction==='right_to_left'?0:
        relation?.role==='context_only'||row?.direction==='none'?-Math.PI/2:
        ['defines_term','explains_mechanism','describes_method','elaborates'].includes(row?.function)?Math.PI:Math.PI/2;
      let best;
      for(let ring=0;ring<6;ring++)for(let index=0;index<16;index++){
        const angle=-Math.PI/2+index*Math.PI/8,radius=Math.max(140,Math.hypot(box.w,box.h)/2+70)+ring*90;
        const dx=center.x+Math.cos(angle)*radius-cx,dy=center.y+Math.sin(angle)*radius-cyy;
        const moved={x1:box.x1+dx,x2:box.x2+dx,y1:box.y1+dy,y2:box.y2+dy};
        const turn=1-Math.cos(angle-preferred);
        const cost=radius+turn*100+occupied.reduce((sum,b)=>sum+overlap(moved,b)*30,0);
        if(!best||cost<best.cost)best={dx,dy,cost};
      }
      group.positions(n=>({x:n.position('x')+best.dx,y:n.position('y')+best.dy}));
      cache.background.set(sig,Object.fromEntries(group.map(n=>[n.id(),{...n.position()}])));
    }
    occupied.push(...group.map(n=>n.boundingBox({includeLabels:true})));
  }
  const persist=()=>{
    paper.forEach(n=>{cache.core[n.id()]={...n.position()};});
    for(const group of components)cache.background.set(signature(group),Object.fromEntries(group.map(n=>[n.id(),{...n.position()}])));
    if(eventUI.readingScene)eventUI.readingScene.positions=Object.fromEntries(cy.nodes().map(n=>[n.id(),{...n.position()}]));
  };
  cy.scratch('persistReadingLayout',persist);cy.on('free','node',persist);
  eventUI.sourcePlacement={policy:'relation_direction_sectors_outward_expansion',fixed_core_ids:paper.map(n=>n.id())};
  const claim=value.claims.find(c=>c.event_id===readingState.backgroundTarget);
  if(claim){
    const ids=new Set(claim.focus_node_ids);eventUI.readingScene={claim:claim.event_id,ids,positions:Object.fromEntries(cy.nodes().map(n=>[n.id(),{...n.position()}]))};
  }
}

const claimAreaToggle=el("label",undefined,"workspace-area-toggle"),claimAreaInput=el("input");
claimAreaInput.type="checkbox";claimAreaInput.id="claim-area-toggle";claimAreaInput.checked=true;
claimAreaToggle.append(claimAreaInput,document.createTextNode("선택한 내용 강조"));eventControls.append(claimAreaToggle);
claimAreaInput.onchange=()=>eventUI.paintClaimAreas?.();
function readingEventGroup(cy,ids){
  const nodes=cy.nodes().filter(n=>ids.includes(n.id()));
  const edges=nodes.connectedEdges('[kind="argument"]');return nodes.union(edges).union(edges.connectedNodes()).union(cy.nodes().filter(n=>n.data('kind')==='support-space'&&ids.includes(n.data('support_claim'))));
}
function selectReadingBackgroundArea(point){
  if(!point)return false;
  const support=(eventUI.supportAreaHits||[]).find(h=>point.x>=h.box.x1&&point.x<=h.box.x2&&point.y>=h.box.y1&&point.y<=h.box.y2);
  if(support){if(typeof openReadingSupportLocation==='function'&&openReadingSupportLocation(support.part,support.claim))return true;selectConceptClaim(support.claim);
    if(support.part.preparationId){const item=[...document.querySelectorAll('[data-preparation-id]')].find(n=>n.dataset.preparationId===support.part.preparationId);const extra=item?.closest('.readiness-more-questions');if(extra)extra.open=true;item?.scrollIntoView({block:'nearest'});}
    return true;}
  if(typeof selectPaperRelationAt==='function'&&selectPaperRelationAt(point))return true;
  const label=eventUI.claimLabelHits?.find(h=>point.x>=h.x1&&point.x<=h.x2&&point.y>=h.y1&&point.y<=h.y2);if(label){selectConceptClaim(label.claim);return true;}
  const hit=(eventUI.backgroundAreaHits||[]).filter(h=>point.x>=h.box.x1&&point.x<=h.box.x2&&point.y>=h.box.y1&&point.y<=h.box.y2)
    .sort((a,b)=>a.box.w*a.box.h-b.box.w*b.box.h)[0];
  if(hit){selectConceptClaim(hit.claim,hit.events[0]);return true;}
  const contains=(poly,p)=>{let yes=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){
    const a=poly[i],b=poly[j];if((a.y>p.y)!==(b.y>p.y)&&p.x<(b.x-a.x)*(p.y-a.y)/(b.y-a.y)+a.x)yes=!yes;
  }return yes;};
  const core=(eventUI.claimAreaRegions||[]).filter(r=>contains(r.points,point)).sort((a,b)=>a.area-b.area)[0];
  if(!core)return false;eventUI.selectedConcept=null;selectConceptClaim(core.claim);return true;
}
// Pick one pair of excerpts for orientation. Only show unresolved questions
// attached to reviewed sentences. These cues do not estimate student ability.
function readingOverviewPair(value,projection,saved){
  const backgrounds=[],questions=[];
  for(const claim of value.claims){
    const role=claim.selection_basis?.content_role?.primary;
    const parts=projection.parts.filter(p=>p.claim===claim.event_id);
    if(role==='background'){
      for(const part of parts){
        const phrase=part.targetSpan?.trim();
        if(!phrase||phrase.length>44||!claim.quote.toLowerCase().includes(phrase.toLowerCase()))continue;
        const exact=part.conceptIds.some(id=>value.nodes.find(n=>n.id===id)?.label?.toLowerCase()===phrase.toLowerCase());
        if(!exact&&part.scopeKind!=='claim-detail')continue;
        backgrounds.push({claim,phrase,color:GraphAnchorBookLayers.colors(part)[0],
          rank:Math.min(3,new Set(parts.map(p=>p.targetSpan)).size)});
      }
    }
    if(!['method','result','contribution','conclusion'].includes(role))continue;
    const unit=saved.knowledge.find(u=>u.id===claim.proposition_id&&u.quote===claim.quote);
    const pending=unit?.preparation?.some(r=>r.status==='needs_review'&&r.question&&!r.not_for_preparation);
    if(!pending)continue;
    const candidates=[
      ['모형과 관측값 비교',/\b\d[\d,]*\s+(?:randomi[sz]ed|simulated|permuted)\s+[\w-]+/i],
      ['분석 방법',/\b(?:regression tree analysis|linear mixed models?|principal component analysis|logistic regression|phylogenetic analysis|Bayesian inference)\b/i],
      ['관찰 시간 조건',/\b(?:within|after|before|for)\s+\d+(?:\.\d+)?\s*(?:h|hours?|days?|min|minutes?|seconds?)\b/i],
      ['결과 비교',/\b(?:significantly\s+)?(?:greater|lower|higher|fewer|smaller)\s+[\w-]+/i]
    ];
    for(const [rank,[label,pattern]] of candidates.entries()){
      if(rank===0&&!/compar|observed/i.test(claim.quote))continue;
      if(rank===3&&role!=='result')continue;
      const phrase=claim.quote.match(pattern)?.[0];
      if(!phrase||parts.some(p=>p.whole||p.graphSpans?.some(span=>typeof span==='string'&&span.toLowerCase().includes(phrase.toLowerCase()))))continue;
      const controlComparison=rank===3&&/\bcontrol(s| group)?\b/i.test(claim.quote);
      const context=rank===2?claim.quote.slice(0,claim.quote.indexOf(phrase)).match(/\b(?:reached|arrived|grew|developed|occurred|measured|observed|recorded)\b(?:\s+[\w-]+){0,3}\s*$/i):null;
      questions.push({claim,phrase:context?context[0]+phrase:phrase,
        label:controlComparison?'대조군과 결과 비교':label,rank:controlComparison?1.5:rank});
    }
  }
  const background=backgrounds.sort((a,b)=>b.rank-a.rank)[0];
  const question=questions.sort((a,b)=>a.rank-b.rank)[0];
  return background&&question?[background,question]:[];
}

function installReadingOverviewPair(value){
  eventCanvas.querySelector('.reading-pair')?.remove();
  const strip=el('div',undefined,'reading-pair');
  eventCanvas.append(strip);
  let lastParts,lastValue,pair=[];
  return (visible)=>{
    if(typeof readingSupport==='undefined')return [];
    const saved=readingSupport.value,parts=readingSupport.projection?.parts;
    strip.hidden=!visible||!readingSupport.overlay||!parts?.length||!saved||readingSupport.run!==state.run;
    if(strip.hidden)return [];
    if(lastParts!==parts||lastValue!==saved){
      lastParts=parts;lastValue=saved;
      pair=readingOverviewPair(value,readingSupport.projection,saved);
      strip.replaceChildren();
      for(const item of pair){
        const number=String(item.claim.number).padStart(2,'0');
        const button=el('button');
        button.type='button';
        button.style.setProperty('--cue',item.color||'#4d5663');
        const label=item.label?'논문에서 확인 · '+item.label:'교재로 복습 · 배경 개념';
        button.append(el('small',number+'  '+label),el('strong',item.phrase));
        button.title=item.claim.quote;
        button.onclick=()=>selectConceptClaim(item.claim.event_id);
        strip.append(button);
      }
    }
    strip.hidden=!pair.length;
    return pair;
  };
}

function installClaimHighlights(cy,value){
  const updatePair=installReadingOverviewPair(value);
  eventUI.previewClaim=null;
  eventCanvas.querySelectorAll(".claim-area-canvas").forEach(n=>n.remove());
  const canvas=document.createElement("canvas");canvas.className="claim-area-canvas";eventCanvas.prepend(canvas);
  const handles=typeof installReadingGroupHandles==='function'?installReadingGroupHandles(cy):null;
  const paint=()=>{
    if(cy.destroyed())return;
    const w=eventCanvas.clientWidth,h=eventCanvas.clientHeight,ratio=devicePixelRatio||1;
    canvas.width=w*ratio;canvas.height=h*ratio;canvas.style.width=w+"px";canvas.style.height=h+"px";
    const context=canvas.getContext("2d");context.scale(ratio,ratio);context.clearRect(0,0,w,h);
    eventUI.backgroundAreaHits=[];eventUI.activeGroupConnection=null;
    handles?.begin();
    cy.edges().removeClass("group-connection-replaced");cy.elements().removeClass("background-preview");
    const active=eventUI.previewClaim||eventUI.focusClaim;
    const showDetails=typeof readingMapDetailsVisible==='function'?readingMapDetailsVisible(cy):true;
    const pair=updatePair(!showDetails&&claimAreaInput.checked);
    eventUI.claimAreaRegions=[];eventUI.claimLabelHits=[];
    if(!claimAreaInput.checked){handles?.end();return;}
    if(typeof GraphAnchorReadingOverlay!=='undefined'){
      const pad=28*cy.zoom(),all=[];
      for(const claim of value.claims){
        const group=readingEventGroup(cy,claim.member_event_ids).nodes().filter(n=>n.data('kind')!=='support-space');if(!group.length)continue;
        const points=GraphAnchorReadingOverlay.region(group.map(n=>{const b=n.renderedBoundingBox({includeLabels:true});return [
          {x:b.x1,y:b.y1},{x:b.x2,y:b.y1},{x:b.x2,y:b.y2},{x:b.x1,y:b.y2}];}).flat(),pad);
        all.push(...points);const peer=typeof paperRelationUI!=='undefined'&&value.paper_relations?.relations.find(r=>r.id===paperRelationUI.selected);
        const hovered=claim.event_id===active||peer&&[peer.left,peer.right].includes(claim.proposition_id);
        const muted=eventUI.focusClaim&&claim.event_id!==eventUI.focusClaim&&!hovered;
        GraphAnchorReadingOverlay.outline(context,points);context.fillStyle=muted?'rgba(190,87,100,.012)':hovered?'rgba(190,87,100,.12)':'rgba(190,87,100,.055)';
        context.strokeStyle=muted?'rgba(183,95,112,.16)':hovered?'#b75f70':'rgba(183,95,112,.72)';context.lineWidth=hovered?2.2:1.35;context.fill();context.stroke();
        const box=group.renderedBoundingBox({includeLabels:true});
        context.font='600 14px Segoe UI, Malgun Gothic, sans-serif';context.fillStyle='#965260';
        const title=String(claim.number).padStart(2,'0')+(claim.selection_basis?.content_role?' · '+claim.selection_basis.content_role.label:'');
        const evidence=typeof readingSupport!=='undefined'&&readingSupport.overlay&&!showDetails
          ?(readingSupport.projection?.parts||[]).filter(part=>part.claim===claim.event_id):[];
        const evidenceColors=[...new Set(evidence.flatMap(part=>GraphAnchorBookLayers.colors(part)))];
        const badgeWidth=evidenceColors.length&&!pair.some(item=>item.claim===claim)?16:0;
        const width=context.measureText(title).width+10+badgeWidth;
        const cx=points.reduce((s,p)=>s+p.x,0)/points.length,top=Math.min(...points.map(p=>p.y));
        const representative=cy.getElementById(claim.event_id);
        const sentence=(representative.length?representative:cy.nodes().filter(n=>claim.member_event_ids.includes(n.id()))).renderedBoundingBox({includeLabels:true});
        const sx=(sentence.x1+sentence.x2)/2;
        // A shared concept can stretch an enclosure into another stage. Anchor
        // its role label at the sentence itself so the reading order stays visible.
        const choices=claim.selection_basis?.content_role?
          [{x:sx-width/2,y:sentence.y1-27},{x:sentence.x2+7,y:sentence.y1-8},{x:sentence.x1-width-7,y:sentence.y1-8},{x:sx-width/2,y:sentence.y2+5}]:
          [{x:cx-width/2,y:top-19},{x:box.x1-5,y:box.y1-22},{x:cx-width/2,y:top+4},{x:box.x2-width,y:box.y2+4}];
        const nodeBoxes=cy.nodes().filter(n=>n.data('kind')!=='support-space').map(n=>n.renderedBoundingBox({includeLabels:true}));
        const overlap=(a,b)=>Math.max(0,Math.min(a.x2,b.x2)-Math.max(a.x1,b.x1))*Math.max(0,Math.min(a.y2,b.y2)-Math.max(a.y1,b.y1));
        const candidates=choices.map(p=>({x1:p.x,y1:p.y,x2:p.x+width,y2:p.y+23})).filter(p=>p.x1>=3&&p.y1>=3&&p.x2<=w-3&&p.y2<=h-3);
        const label=candidates.sort((a,b)=>[...eventUI.claimLabelHits,...nodeBoxes].reduce((s,o)=>s+overlap(a,o)-overlap(b,o),0))[0];
        if(label&&!muted){
          const cue=pair.find(item=>item.claim===claim);
          context.fillStyle=cue?(cue.color||'#4d5663'):'#fffafb';context.beginPath();context.roundRect(label.x1,label.y1,width,23,6);context.fill();
          if(evidenceColors.length&&!cue){
            const x=label.x1+10,y=label.y1+11.5,radius=5;
            const partial=evidence.every(part=>part.partialScope);
            context.save();context.beginPath();context.arc(x,y,radius,0,Math.PI*2);context.clip();
            context.globalAlpha=partial ? .24 : 1;
            evidenceColors.forEach((color,i)=>{context.fillStyle=color;context.fillRect(x-radius+i*10/evidenceColors.length,y-radius,10/evidenceColors.length+1,10);});
            context.restore();context.beginPath();context.arc(x,y,radius,0,Math.PI*2);context.strokeStyle=evidenceColors[0];context.lineWidth=1.35;context.stroke();
          }
          context.fillStyle=cue?'white':'#965260';context.fillText(title,label.x1+5+badgeWidth,label.y1+16);
          eventUI.claimLabelHits.push({...label,claim:claim.event_id,evidence:evidenceColors.length>0});
        }
        eventUI.claimAreaRegions.push({claim:claim.event_id,points,nodeIds:group.map(n=>n.id()),area:box.w*box.h});
      }
      if(all.length&&!eventUI.focusClaim){
        const outer=GraphAnchorReadingOverlay.hull(all.flatMap(p=>[{x:p.x-30,y:p.y-30},{x:p.x+30,y:p.y+30}]));
        GraphAnchorReadingOverlay.outline(context,outer);context.strokeStyle='rgba(125,108,107,.5)';context.lineWidth=1;context.setLineDash([6,6]);context.stroke();context.setLineDash([]);
      }
      eventUI.supportAreaHits=[];
      if(typeof readingSupport!=='undefined'&&readingSupport.overlay&&readingSupport.projection){
        const seen=new Set();
        const labels={definition:'정의',property:'속성',mechanism:'작동 원리',procedure:'절차',observation:'관찰',comparison:'비교',model_principle:'원리',recommendation:'제안'};
        const displayParts=[],patches=new Map();
        for(const original of readingSupport.projection.parts){
          if(!original.conceptIds?.length||original.whole){
            displayParts.push(original);continue;
          }
          const key=[original.claim,original.scopeKind||'',...original.conceptIds.slice().sort()].join('|');
          const previous=patches.get(key);
          if(previous){
            previous.types=[...new Set([...previous.types,...original.types])];
            previous.relatedPreparationIds=[...new Set([...previous.relatedPreparationIds,...original.relatedPreparationIds])];
            previous.contributions.push(...GraphAnchorBookLayers.entries(original));
            previous.graphSpans=[...new Set([...(previous.graphSpans||[]),...(original.graphSpans||[])])];
            previous.partialScope=previous.partialScope&&original.partialScope;
            continue;
          }
          const part={...original,types:[...original.types],contributions:[...GraphAnchorBookLayers.entries(original)],
            relatedPreparationIds:[...(original.relatedPreparationIds||[original.preparationId])]};
          patches.set(key,part);displayParts.push(part);
        }
        for(const part of displayParts){
          if(eventUI.focusClaim&&part.claim!==eventUI.focusClaim)continue;
          const key=part.claim+'|'+part.event+'|'+part.text+'|'+part.function+'|'+part.conceptIds.join(',');if(seen.has(key))continue;seen.add(key);
          const selection=readingSupport.selected;
          const selected=selection?.run===state.run&&selection.claim===part.claim&&
            (selection.preparationId===part.preparationId||part.relatedPreparationIds?.includes(selection.preparationId));
          const ids=part.whole?readingEventGroup(cy,[part.event]).nodes().map(n=>n.id()):part.conceptIds;
          const nodes=cy.nodes().filter(n=>ids.includes(n.id()));
          let box;
          if(nodes.length){
            // Overview labels are hidden: their invisible bounds and a fixed
            // screen padding must not exaggerate a small explanatory aspect.
            const padding=Math.max(2,Math.min(10,10*cy.zoom()));
            const includeLabel=n=>showDetails&&!part.facet&&(!n.data('reading_label')||n.data('reading_label')===n.data('label'));
            const boxes=nodes.map(n=>n.renderedBoundingBox({includeLabels:includeLabel(n)}));
            const b={x1:Math.min(...boxes.map(q=>q.x1)),y1:Math.min(...boxes.map(q=>q.y1)),x2:Math.max(...boxes.map(q=>q.x2)),y2:Math.max(...boxes.map(q=>q.y2))};
            b.w=b.x2-b.x1;b.h=b.y2-b.y1;
            box={x1:b.x1-padding,y1:b.y1-padding,x2:b.x2+padding,y2:b.y2+padding,w:b.w+2*padding,h:b.h+2*padding};
            // A participant patch surrounds its own node/label, never its predicate.
            GraphAnchorReadingOverlay.outline(context,GraphAnchorReadingOverlay.hull(nodes.map(n=>{
              const q=n.renderedBoundingBox({includeLabels:includeLabel(n)});return [{x:q.x1-padding,y:q.y1-padding},{x:q.x2+padding,y:q.y1-padding},{x:q.x2+padding,y:q.y2+padding},{x:q.x1-padding,y:q.y2+padding}];}).flat()));
            GraphAnchorBookLayers.paint(context,part,box,part.partialScope ? .24 : .36);context.strokeStyle=GraphAnchorBookLayers.colors(part)[0];context.lineWidth=selected?2.4:1.3;context.setLineDash(part.partialScope?[3,3]:[]);context.stroke();context.setLineDash([]);
          }else{
            const n=cy.getElementById(part.slotId);if(!n.length)continue;
            const center=n.renderedPosition(),focused=!eventUI.focusClaim||part.claim===eventUI.focusClaim;
            const detailed=showDetails&&focused;
            const width=detailed?Math.min(205,Math.max(155,215*cy.zoom())):Math.max(12,70*cy.zoom()),height=detailed?62:Math.max(7,22*cy.zoom());
            const x=center.x-width/2,y=center.y-height/2;
            const anchor=cy.getElementById(part.anchorEvent??part.event);const a=anchor.length?anchor.renderedPosition():center;
            if(detailed&&part.anchorEvent!==null){context.beginPath();context.moveTo(a.x,a.y);context.lineTo(center.x,center.y);context.strokeStyle='rgba(51,122,169,.6)';context.lineWidth=1;context.setLineDash([4,4]);context.stroke();context.setLineDash([]);}
            context.beginPath();context.roundRect(x,y,width,height,detailed?8:4);GraphAnchorBookLayers.paint(context,part,{x1:x,y1:y,x2:x+width,y2:y+height},detailed ? .13 : .35);context.strokeStyle=GraphAnchorBookLayers.colors(part)[0];context.lineWidth=selected?2.4:1.2;context.setLineDash(part.partialScope?[3,3]:[]);context.stroke();context.setLineDash([]);
            if(detailed&&x>=0&&x+width<=w&&y>=0&&y+height<=h){
              const topic=part.text||'교재 배경';context.font='600 12px Segoe UI, Malgun Gothic, sans-serif';context.textAlign='center';context.fillStyle='#235e89';
              const words=topic.split(/\s+/);let lines=[''];for(const word of words){let last=lines.at(-1);if(context.measureText((last+' '+word).trim()).width>width-14&&last)lines.push(word);else lines[lines.length-1]=(last+' '+word).trim();}
              lines=lines.slice(0,2);if(lines.length===2&&words.join(' ').length>lines.join(' ').length)lines[1]+='…';
              lines.forEach((line,i)=>context.fillText(line,center.x,center.y-13+i*15));context.font='10px Segoe UI, Malgun Gothic, sans-serif';context.fillStyle='#567688';context.fillText((part.scopeKind==='condition'?'조건 설명':part.types.filter(t=>labels[t]).map(t=>labels[t]).join(' · ')||'배경')+' · 교재 근거',center.x,center.y+22);context.textAlign='left';
            }
            eventUI.supportAreaHits.push({claim:part.claim,part,box:{x1:x,y1:y,x2:x+width,y2:y+height},filled:true,branch:true});
            continue;
          }
          eventUI.supportAreaHits.push({claim:part.claim,part,box,filled:true,patch:true});

        }
      }
      if(typeof drawPaperRelations==='function')drawPaperRelations(context,cy,value,eventUI.claimAreaRegions,active);
    }
    if(!active){handles?.end();return;}
    const outline=(box,title,color,strong=false)=>{
      const palette=readingGroupColors[color];
      context.fillStyle=`rgba(${palette.rgb},0.035)`;
      context.strokeStyle=strong?palette.ink:`rgba(${palette.rgb},0.35)`;
      context.lineWidth=strong?2:1;context.beginPath();context.roundRect(box.x1,box.y1,box.w,box.h,12);context.fill();context.stroke();
      context.fillStyle=palette.ink;context.font="12px Segoe UI, Malgun Gothic, sans-serif";
      let heading=title;while(context.measureText(heading).width>Math.max(40,box.w-50)&&heading.length>4)heading=heading.slice(0,-2)+"…";
      if(showDetails&&box.x1>=0&&box.y1>=0&&box.x1+context.measureText(heading).width+10<=w&&box.y1+20<=h)context.fillText(heading,box.x1+10,box.y1+15);
    };
    const bounds=group=>{const b=group.nodes().renderedBoundingBox({includeLabels:true});return {x1:b.x1-14,y1:b.y1-24,x2:b.x2+14,y2:b.y2+14,w:b.w+28,h:b.h+38};};
    for(const claim of value.claims){
      if(claim.event_id!==active)continue;
      const group=readingEventGroup(cy,claim.member_event_ids);if(!group.length)continue;
      const coreBox=bounds(group);
      if(claim.event_id===eventUI.focusClaim)handles?.show('core:'+claim.event_id,coreBox,group.nodes(),`논문 핵심 문장 ${claim.number} 묶음 이동`);
      const units=new Map();
      for(const path of value.paths.filter(p=>p.p_event_id===claim.event_id)){
        const event=value.events.find(e=>e.event_id===path.background_event_id);if(!event)continue;
        if(!units.has(event.proposition_id))units.set(event.proposition_id,{source:event.source,events:[],paths:[]});
        const unit=units.get(event.proposition_id);if(!unit.events.includes(event.event_id))unit.events.push(event.event_id);unit.paths.push(path);
      }
      const counters={base:0,paper:0};
      for(const [pid,unit] of units){
        counters[unit.source]++;
        if(eventUI.activeBackgroundUnit!==pid)continue;
        const members=readingEventGroup(cy,unit.events).nodes().difference(group.nodes());if(!members.length)continue;
        const box=bounds(members),title=eventUI.backgroundLabels?.get(`${claim.event_id}|${pid}`)||`${unit.source==="base"?"교과서":"논문"} 배경 ${counters[unit.source]}`;
        const selected=true;
        outline(box,title,unit.source,selected);eventUI.backgroundAreaHits.push({id:pid,claim:claim.event_id,events:unit.events,box,label:title,selected});
        handles?.show('background:'+pid,box,readingEventGroup(cy,unit.events).nodes(),title+' 묶음 이동');
        if(!selected)continue;
        const path=unit.paths[0],link=value.background_relations?.links.find(l=>l.id===path.relation_id);
        if(!link)continue;
        const row=link.relation,kind=link.role==="context_only"?"관련 참고":row.function==="elaborates"&&link.background.types.includes("property")?"속성·구조":backgroundFunctionLabels[row.function]||"연결";
        const frames=link.background.frames.filter(f=>row.background_event_ids.includes(f.event_id));
        const term=row.function==="defines_term"?frames.find(f=>f.defined_term)?.defined_term:null;
        const scopeType=kind==="속성·구조"?"property":row.function==="defines_term"?"definition":null;
        const aboutIds=frames.flatMap(f=>(f.type_scopes||[]).filter(s=>s.type===scopeType&&s.status==="resolved").flatMap(s=>(s.about||[]).flatMap(i=>f.roles[i]?.concept_ids||[])));
        const about=[...new Set(aboutIds.map(id=>value.nodes.find(n=>n.id===id)?.label).filter(Boolean))];
        const label=`${kind} · ${term||about.join(", ")||row.aspect}`;
        const center=b=>({x:(b.x1+b.x2)/2,y:(b.y1+b.y2)/2});
        const edgePoint=(b,t)=>{const c=center(b),dx=t.x-c.x,dy=t.y-c.y,k=Math.min(b.w/2/Math.max(Math.abs(dx),.01),b.h/2/Math.max(Math.abs(dy),.01));return {x:c.x+dx*k,y:c.y+dy*k};};
        const explained=readingEventGroup(cy,row.paper_event_ids||[]).nodes();
        const targetBox=explained.length?bounds(explained):coreBox;
        let start=edgePoint(box,center(targetBox)),end=edgePoint(targetBox,center(box));
        const area=(a,b)=>Math.max(0,Math.min(a.x2,b.x2)-Math.max(a.x1,b.x1))*Math.max(0,Math.min(a.y2,b.y2)-Math.max(a.y1,b.y1));
        if(area(box,targetBox)>0){
          const left=Math.min(box.x1,targetBox.x1),right=w-Math.max(box.x2,targetBox.x2),side=left>=right?'x1':'x2';
          start={x:box[side],y:center(box).y};end={x:targetBox[side],y:center(targetBox).y};
        }
        if(row.direction==="right_to_left")[start,end]=[end,start];
        context.strokeStyle="#7fa6c4";context.fillStyle="#7fa6c4";context.lineWidth=1.8;context.setLineDash(row.direction==="none"?[2,4]:[6,4]);
        context.beginPath();context.moveTo(start.x,start.y);context.lineTo(end.x,end.y);context.stroke();context.setLineDash([]);
        if(row.direction!=="none"){
          const angle=Math.atan2(end.y-start.y,end.x-start.x);context.beginPath();context.moveTo(end.x,end.y);
          context.lineTo(end.x-9*Math.cos(angle-.4),end.y-9*Math.sin(angle-.4));context.lineTo(end.x-9*Math.cos(angle+.4),end.y-9*Math.sin(angle+.4));context.closePath();context.fill();
        }
        let text=label;while(context.measureText(text).width>240&&text.length>4)text=text.slice(0,-2)+"…";
        const width=context.measureText(text).width+12,mx=(start.x+end.x)/2,my=(start.y+end.y)/2;
        const length=Math.max(1,Math.hypot(end.x-start.x,end.y-start.y)),px=-(end.y-start.y)/length,py=(end.x-start.x)/length;
        let placement;
        for(const offset of [0,-30,30,-70,70,-120,120,-180,180]){
          const x=Math.max(6,Math.min(w-width-6,mx+px*offset-width/2)),y=Math.max(22,Math.min(h-12,my+py*offset));
          const labelBox={x1:x,x2:x+width,y1:y-16,y2:y+6};
          const cost=(area(labelBox,box)+area(labelBox,coreBox))*100+Math.abs(offset);
          if(!placement||cost<placement.cost)placement={x,y,cost};
        }
        const {x,y}=placement;
        context.fillStyle="#f9fcfa";context.fillRect(x,y-16,width,22);context.fillStyle="#35678d";context.fillText(text,x+6,y);
        const relationIds=new Set(unit.paths.map(p=>p.relation_id));
        cy.edges().filter(e=>relationIds.has(e.data("relation_id"))&&e.data("p_event_id")===claim.event_id).addClass("group-connection-replaced");
        eventUI.activeGroupConnection={relation_id:link.id,label,direction:row.direction,background:pid,claim:claim.event_id,about_concepts:about,target_event_ids:row.paper_event_ids,target_box:targetBox};
      }
    }
    handles?.end();
  };
  let frame;const schedule=()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(paint);};
  eventUI.paintClaimAreas=schedule;cy.on("pan zoom position resize",schedule);schedule();
}
const beforeWorkspaceSelect=renderConceptInspector;
renderConceptInspector=function(){beforeWorkspaceSelect();eventUI.paintClaimAreas?.();};

// Keep analysis controls in code, but out of the student's reading workflow.
readingControls.hidden=true;eventScope.hidden=true;eventAudit.hidden=true;eventGenerate.hidden=true;
eventOverview.hidden=true;readingCompare.hidden=true;focusedStatus.hidden=true;eventStatus.classList.add("workspace-status");
readingAll.hidden=true;
const loadBeforeWorkspace=loadEvents;
loadEvents=async function(){
  await loadBeforeWorkspace();
  let changed=false;
  for(const [core,ids] of Object.entries(readingState.questionSelections||{})){
    const links=(eventUI.result?.background_relations?.links||[]).filter(l=>ids.includes(l.question_id));
    const types=[...new Set(links.flatMap(l=>l.background.frames.filter(f=>l.relation.background_event_ids.includes(f.event_id)).flatMap(f=>f.types)))].sort();
    if(JSON.stringify(types)!==JSON.stringify([...(readingState.expansions?.[core]||[])].sort())){
      readingState.expansions={...(readingState.expansions||{}),[core]:types};
      if(readingState.backgroundTarget===core)readingState.types=types;
      changed=true;
    }
  }
  if(changed)await loadBeforeWorkspace();
  if(eventUI.pendingBackgroundConnection&&eventUI.result){
    const pending=eventUI.pendingBackgroundConnection,claim=eventUI.result.claims.find(c=>c.proposition_id===pending.paper_id);
    if(claim){const path=eventUI.result.paths.find(p=>p.relation_id===pending.id&&p.p_event_id===claim.event_id);eventUI.pendingBackgroundConnection=null;selectConceptClaim(claim.event_id,path?.background_event_id||null);}
  }
  if(eventUI.result){const v=eventUI.result;eventStatus.textContent=`핵심 문장 ${v.claims.length}개 · 배경 연결 ${new Set(v.paths.map(p=>p.relation_id||p.path_id)).size}개`;}
};
