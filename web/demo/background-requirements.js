"use strict";

function renderBackgroundRequirements(){
  const value=eventUI.result,report=value?.background_requirements;
  if(!report)return;
  const section=el("section",undefined,"background-needs");section.id="background-needs";
  section.append(el("h4","읽기 전에 필요한 배경"));
  section.append(el("small","지식 유형·참여 역할에서 제안한 요구 지식 가설입니다. 학생의 이해도나 필수 선수지식을 판정한 결과는 아닙니다."));
  const selected=value.claims.find(c=>c.event_id===eventUI.focusClaim),cid=eventUI.selectedConcept;
  const scope=value.reading_scope;
  const goals=report.goals.filter(g=>selected?g.target.id===selected.proposition_id:cid?g.target.concept_ids.includes(cid):value.claims.some(c=>c.proposition_id===g.target.id));
  if(!goals.length)section.append(el("p","이 선택의 배경 요구는 아직 검토하지 않았습니다.","concept-muted"));
  for(const goal of goals){
    const heading=el("button","논문 핵심 문장 "+goal.number,"concept-claim-option");
    heading.onclick=()=>selectConceptClaim(goal.event_id);section.append(heading);
    if(!selected&&!cid){
      const base=goal.requirements.filter(n=>n.explanation_sources.includes("base")).length;
      const paper=goal.requirements.filter(n=>n.explanation_sources.includes("paper")).length;
      const unknown=goal.requirements.filter(n=>!n.explanation_sources.length).length;
      section.append(el("small",`요구 지식 ${goal.requirements.length}종 · 교과서 후보 ${base} · 논문 내부 후보 ${paper} · 미확립 ${unknown}`,"background-need-status"));
      continue;
    }
    if(!goal.requirements.length)section.append(el("p","D 유형 분류가 부족하여 필요한 지식을 임의로 정하지 않았습니다."));
    for(const need of goal.requirements){
      const block=el("article",undefined,"background-need");block.dataset.requirement=need.id;
      const badge=el("span",need.label,"reading-type-badge");block.append(badge,el("p",need.question));
      const accepted=need.candidates.filter(c=>c.acceptance_status==="explanation_candidate");
      const status=need.coverage_status==="both_sources_candidate"?"교과서와 논문 양쪽에서 설명 후보 발견":need.coverage_status==="textbook_candidate"?"교과서에서 설명 후보 발견":need.coverage_status==="paper_background_candidate"?"논문 내부에서 설명 후보 발견":need.review_complete?"검토한 자료에서 설명을 확립하지 못함":"검토 미완료 · 지식 부재가 아님";
      block.append(el("small",status,"background-need-status"));
      const typeButtons=el("div",undefined,"background-type-actions");
      const availableTypes=(scope?.knowledge_types||[]).filter(t=>need.candidates.some(c=>c.acceptance_status==="explanation_candidate"&&c.unit.types.includes(t.id)));
      for(const type of availableTypes){
        const button=el("button",undefined,"secondary"),icon=el("i");icon.dataset.lucide="network";
        button.append(icon,document.createTextNode(`${type.label} 펼치기`));button.dataset.backgroundType=type.id;
        button.onclick=()=>{readingState.backgroundTarget=goal.event_id;readingState.types=[type.id];loadEvents();};typeButtons.append(button);
      }
      if(availableTypes.length)block.append(typeButtons);
      for(const source of ["base","paper"]){
        const mapped=c=>value.paths.some(p=>p.p_event_id===goal.event_id&&value.events.find(e=>e.event_id===p.background_event_id)?.proposition_id===c.unit.id);
        const c=accepted.find(c=>c.unit.source===source&&mapped(c))||accepted.find(c=>c.unit.source===source);if(!c)continue;
        const line=el("div",undefined,"background-answer");
        line.append(el("strong",(source==="base"?"교과서":"논문 내부 배경")+" · "+(c.review.relation==="direct_explanation"?"직접 설명 후보":"부분 배경 후보")),el("p",c.review.explanation));
        const proof=el("details");proof.append(el("summary","원문 근거·해석의 한계"),el("blockquote",c.review.evidence_candidate),el("p",c.review.limitation||"설명 관계는 모델의 검토 후보입니다."));line.append(proof);
        const path=value.paths.find(p=>value.events.find(e=>e.event_id===p.background_event_id)?.proposition_id===c.unit.id&&p.p_event_id===goal.event_id);
        if(path){
          const focus=el("button",undefined,"icon-button"),icon=el("i");icon.dataset.lucide="locate-fixed";focus.append(icon);focus.title="지도에서 설명 연결 보기";focus.setAttribute("aria-label",focus.title);focus.dataset.backgroundFocus=path.background_event_id;focus.onclick=()=>selectConceptClaim(goal.event_id,path.background_event_id);line.append(focus);
        }
        line.append(typedSourceButton(c.unit));block.append(line);
      }
      if(!accepted.length)block.append(el("p","기존 추출 범위·검색·모델 검토의 한계일 수 있습니다. 교과서에 없거나 학습자가 모른다는 뜻은 아닙니다.","concept-muted"));
      const audit=el("details");audit.append(el("summary","요구 대상과 후보 검토"),el("p",need.focus.join(" · ")));
      for(const c of need.candidates){
        const label={related_only:"주제 관련·반복에 그침",scope_mismatch:"맥락·역할 불일치",undetermined:"판단 보류",direct_explanation:"직접 설명 후보",partial_background:"부분 배경 후보"}[c.review?.relation]||"검토 실패·미분석";
        const typed=c.review&&["direct_explanation","partial_background"].includes(c.review.relation)&&c.acceptance_status!=="explanation_candidate"?" · 요구와 D 유형의 대응 미확인: 지도 연결에서 제외":"";
        audit.append(el("p",(c.unit.source==="base"?"교과서":"논문")+" p. "+(c.unit.pdf_page||"?")+" · "+label+typed+(c.review?" · "+c.review.explanation:"")));
      }
      block.append(audit);section.append(block);
    }
  }
  const anchor=eventDetails.querySelector("#concept-selected-sentence");
  if(anchor)anchor.after(section);else eventDetails.querySelector(".concept-panel-heading")?.after(section);
  icons();
}

const beforeBackgroundInspector=renderConceptInspector;
renderConceptInspector=function(){beforeBackgroundInspector();renderBackgroundRequirements();};

let backgroundNeedsPoll;
const beforeBackgroundLoad=loadEvents;
loadEvents=async function(){
  await beforeBackgroundLoad();clearTimeout(backgroundNeedsPoll);
  if(eventUI.active&&["queued","running"].includes(eventUI.result?.background_requirements_status?.status)){
    eventStatus.textContent+=" · 배경 요구·설명 대응 검토 중";
    const run=state.run;backgroundNeedsPoll=setTimeout(()=>{if(state.run===run&&eventUI.active)loadEvents();},12000);
  }
};
