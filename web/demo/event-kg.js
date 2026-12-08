"use strict";
const eventUI={active:false,result:null,cy:null,request:0,run:null,target:"",mode:"concepts",poll:null};
const eventTab=el("button","읽기 지도");eventTab.id="event-tab";eventTab.setAttribute("aria-pressed","false");modes.insertBefore(eventTab,propTab);
const eventScreen=el("section",undefined,"event-workspace");eventScreen.id="event-workspace";eventScreen.hidden=true;
const eventControls=el("div",undefined,"event-controls");
const eventGoal=el("select");eventGoal.id="event-goal";eventGoal.setAttribute("aria-label","목표 문장");
const eventGoalLabel=el("label","논문 문장");eventGoalLabel.append(eventGoal);
const eventLimit=el("input");eventLimit.type="range";eventLimit.min=1;eventLimit.max=1;eventLimit.value=1;eventLimit.id="event-limit";
const eventLimitLabel=el("label","표시할 핵심 문장"),eventLimitValue=el("output","자동");eventLimitLabel.append(eventLimit,eventLimitValue);
const eventGenerate=el("button",undefined,"secondary"),eventGenerateIcon=el("i");eventGenerateIcon.dataset.lucide="refresh-cw";eventGenerate.append(eventGenerateIcon,document.createTextNode("역할 분석"));eventGenerate.id="event-generate";
const eventFit=el("button",undefined,"icon-button"),eventFitIcon=el("i");eventFitIcon.dataset.lucide="scan";eventFit.append(eventFitIcon);eventFit.title="전체 관계 보기";
const eventStatus=el("div",undefined,"event-status");eventStatus.setAttribute("role","status");
const eventOverview=el("button","논문–배경 연결 개요","secondary");eventOverview.id="event-overview";
eventOverview.onclick=()=>{eventUI.target="";eventUI.coreLimit=0;loadEvents();};
eventControls.append(eventOverview,eventLimitLabel,eventGenerate,eventFit);
const eventLegend=el("div",undefined,"event-legend");
for(const [color,label] of [["#5188bb","교과서 근거 B"],["#d87a8a","논문 문장 P"],["#e3ba50","배경 문장 후보 K"]]){
  const span=el("span"),mark=el("b");mark.style.backgroundColor=color;span.append(mark,document.createTextNode(label));eventLegend.append(span);
}
const eventCanvas=el("div",undefined,"event-canvas");eventCanvas.id="event-graph";
const eventDetails=el("section",undefined,"event-inspector");eventDetails.id="event-inspector";eventDetails.hidden=true;
const eventAudit=el("details",undefined,"event-audit");eventAudit.append(el("summary","추출 범위와 검증 상태"));const eventAuditBody=el("div");eventAudit.append(eventAuditBody);
const eventScope=el("details",undefined,"event-audit");eventScope.append(el("summary","Qwen 분석 범위"));
const eventBudgets={};
for(const [source,label,value,max] of [["paper","논문 입력 상한",12,500],["base","교과서 입력 상한",18,500]]){
  const field=el("input");field.type="number";field.min=source==="paper"?1:0;field.max=max;field.value=value;
  field.id=`qwen-${source}-budget`;field.style.width="72px";
  field.dataset.defaultBudget=String(value);
  const caption=el("label",label);caption.append(field);eventScope.append(caption);eventBudgets[source]=field;
}
const eventBody=el("div",undefined,"event-body");eventBody.append(eventCanvas,eventDetails);
eventScreen.append(eventControls,eventScope,eventStatus,eventLegend,eventBody,eventAudit);propSection.before(eventScreen);
eventGoal.onchange=()=>{eventUI.target=eventGoal.value;loadEvents();};
let eventDebounce;eventLimit.oninput=()=>{eventUI.coreLimit=Number(eventLimit.value);eventUI.target="";eventLimitValue.value=eventLimit.value;clearTimeout(eventDebounce);eventDebounce=setTimeout(loadEvents,200);};
function showEvents(active){
  if(active&&state.run)eventUI.initialRun=state.run;
  eventUI.active=active;eventScreen.hidden=!active;eventTab.classList.toggle("active",active);eventTab.setAttribute("aria-pressed",String(active));document.body.classList.toggle("events-active",active);
  if(active){showPropositionScreen(false);compare.hidden=true;document.querySelector(".graph-stage").hidden=true;legend.hidden=true;scopeLabel.hidden=true;toolbar.querySelector(".canvas-search").hidden=true;$("inspector").hidden=true;
    modes.querySelectorAll("[data-focus-view]").forEach(b=>{b.classList.remove("active");b.setAttribute("aria-pressed","false");});}
}
eventTab.onclick=()=>{showEvents(true);loadEvents();};
modes.addEventListener("click",event=>{if(event.target.closest("[data-focus-view],#proposition-tab"))showEvents(false);},true);
const preEventRefresh=refreshView;
refreshView=async function(){
  if(eventUI.active){await loadEvents();return;}
  const requestedView=new URL(location.href).searchParams.get("view");
  const retiredView=["semantic","integrated","overview","pkb"].includes(requestedView);
  if(state.run&&eventUI.initialRun!==state.run&&(!requestedView||requestedView==="events"||retiredView)){
    eventUI.initialRun=state.run;showEvents(true);await loadEvents();
    return;
  }
  await preEventRefresh();
};
async function loadEvents(){
  if(!state.run)return;const run=state.run,request=++eventUI.request;clearTimeout(eventUI.poll);
  if(eventUI.run!==run){eventUI.run=run;eventUI.target="";eventUI.result=null;eventUI.coreLimit=0;eventUI.selectedConcept=null;eventUI.focusClaim=null;eventUI.cy?.destroy();eventUI.cy=null;eventDetails.hidden=true;}
  if(eventUI.pendingTarget){eventUI.target=eventUI.pendingTarget;eventUI.pendingTarget=null;}
  const params=new URLSearchParams({target:eventUI.target,mode:eventUI.mode,limit:eventUI.coreLimit??0});
  if(typeof addReadingParams==="function")addReadingParams(params);
  try{
    const value=await api(`/api/runs/${run}/event-graph?${params}`);
    if(request!==eventUI.request||run!==state.run)return;
    if(value.status==="complete"){
      eventUI.result=value;eventUI.target=value.target;eventGenerate.disabled=false;
      eventLimit.max=Math.max(1,value.selection_summary?.available_sentences||value.claims.length);
      eventLimit.value=eventUI.coreLimit||value.reading_scope?.default_core_limit||1;
      eventLimitValue.value=`${value.claims.length} / ${eventLimit.max}`;
      if(typeof updateReadingControls==="function")updateReadingControls(value);
      eventOverview.disabled=!value.target&&!eventUI.coreLimit;
      const c=value.manifest?.counts, scope=c?.selected_counts;
      if(eventUI.budgetRun!==run){
        eventUI.budgetRun=run;
        for(const source of ["paper","base"]){
          const requested=Number(value.background_analysis?.requested?.[source]??value.manifest.selection?.[`${source}_limit`]??0);
          eventBudgets[source].value=value.manifest.D_contract?.input_unit==="paragraph"?requested:Math.max(Number(eventBudgets[source].dataset.defaultBudget),requested);
        }
      }
      const failures=c?.source_statuses?Object.entries(c.source_statuses).filter(([key])=>key!=="valid").reduce((sum,[,count])=>sum+count,0):0;
      const timing=value.manifest.inference?.reused_responses?`원 사건 추출 ${value.manifest.inference.original_run_seconds}초 · ${value.manifest.context_resolution?.requests?"문맥 결과 반영·재투영":"재투영"} ${value.manifest.seconds}초`:`${value.manifest.seconds}초`;
      const inputUnit=value.manifest.D_contract?.input_unit==="paragraph"?"문단":"문장";
      const coverage=scope?` · ${inputUnit} 분석 · Qwen 요청 논문 ${scope.paper||0}/${c.candidate_counts?.paper||0} · 교과서 ${scope.base||0}/${c.candidate_counts?.base||0}${inputUnit} · 실패 ${failures} · ${timing}`:"";
      eventStatus.textContent=`개념 ${value.nodes.filter(n=>n.kind==="concept").length}개 · 논문 문장 ${value.claims.length}개 · 표시된 배경 연결 ${value.paths.length}개 · 현재 범위에서 연결 없는 내용 ${value.gap_count}개${coverage}`;
      const extra=value.manifest.supplemental_textbook;
      if(extra)eventStatus.textContent+=` · ${extra.prior_evidence_retained?"최근 ":""}교과서 추가 검색 ${extra.selected_paragraphs}문단 · 출판사 정의 ${extra.publisher_definitions}개${extra.prior_evidence_retained?` · 기존 사건 근거 ${extra.prior_evidence_retained}개 유지`:""}`;
      if(value.manifest.selection?.base_limit===0)eventStatus.textContent+=" · 교과서 입력 없음: 배경 연결 미평가";
      const scoped=value.manifest.type_scope_enrichment;
      if(scoped)eventStatus.textContent+=` · 유형 대상 보완 ${scoped.valid}/${scoped.events}사건 · 추가 ${scoped.seconds}초`;
      drawEvents();renderEventAudit();return;
    }
    const running=["queued","running"].includes(value.status);eventGenerate.disabled=running;
    const progress=value.progress, amount=Number.isInteger(progress?.done)?` · 입력 ${progress.done}/${progress.total}개`:"";
    const outcomes=Number.isInteger(progress?.valid)?` · 성공 ${progress.valid} · 실패 ${progress.failed} · 대기 ${progress.pending}`:"";
    const phaseNames={qwen_extraction:"1/3 지식·유형 추출",qwen_context_resolution:"2/3 대명사·문맥 대응",qwen_core_relations:"3/3 핵심 지식 간 관계 비교"};
    eventStatus.textContent=running?`${phaseNames[progress?.stage]||"Qwen 분석"} 중${amount}${outcomes} · 초기 분석 완료 후 지도를 표시합니다.`:value.error||(value.status==="not_generated"?"관계 분석 결과가 아직 생성되지 않았습니다. 지식에 관계가 없다는 뜻은 아닙니다.":"구조화 결과를 확인할 수 없습니다. 분석 상태를 확인해 주세요.");
    if(running&&eventUI.active)eventUI.poll=setTimeout(loadEvents,1500);
  }catch(error){if(request===eventUI.request){eventStatus.textContent=error.message;eventGenerate.disabled=false;}}
}
eventGenerate.onclick=async()=>{
  if(!Object.values(eventBudgets).every(field=>field.reportValidity()))return;
  const params=new URLSearchParams({paper_limit:eventBudgets.paper.value,base_limit:eventBudgets.base.value});
  if(Number(eventBudgets.paper.value)+Number(eventBudgets.base.value)>30&&!confirm("입력 30개 이상 분석은 오래 걸릴 수 있습니다. 실행할까요?"))return;
  eventGenerate.disabled=true;try{await api(`/api/runs/${state.run}/event-graph?${params}`,{method:"POST"});await loadEvents();}catch(error){eventStatus.textContent=error.message;eventGenerate.disabled=false;}
};
eventFit.onclick=()=>fitConceptMap();
const eventRelationNames={defines_participant:"용어 정의",embedded_content:"내용으로 포함",same_role_structure_candidate:"동일 역할 구조 후보",shared_participant:"참여 개념 공유",shared_term:"용어 공유",explicit_contrast:"명시적 대조",explicit_reason:"이유 제시",explicit_condition_or_time:"조건·시간"};
function drawEvents(){
  eventScreen.classList.add("concept-map-active");
  drawConceptMap();
}
function renderEventAudit(){
  const m=eventUI.result.manifest;
  eventAuditBody.replaceChildren(el("p",m.models.model+" · "+m.models.archive_sha256.slice(0,12)+" · 원문 토큰 범위 형식 검사 (의미 정확도와 다름)"));
  for(const text of [...m.limitations,...eventUI.result.explanation_plan.limitations])eventAuditBody.append(el("p",text));
  const selection=el("details");selection.append(el("summary","표시 문장 선정 근거"));
  if(m.quality_diagnostics)eventAuditBody.append(el("pre",JSON.stringify(m.quality_diagnostics,null,2)));
  if(m.context_resolution)eventAuditBody.append(el("pre",JSON.stringify(m.context_resolution,null,2)));
  selection.append(el("p",eventUI.result.selection_summary?.method==="abstract_guided_importance_mmr"?"초록 관련성(0.8)과 초록 개인화 그래프 중심성(0.2), MMR 중복 억제로 중요도 후보를 선정합니다. PDF와 같은 순위입니다. 초록 추출 및 중요도는 검토 전 추정입니다.":eventUI.result.selection_summary?.shared_with_pdf?"원문 PDF와 같은 중심성·MMR 순위를 사용합니다. 초록 미확보 시의 대체 기준이며 검증된 학습 중요도는 아닙니다.":"이전 도입 문단·구조 기준 휴리스틱입니다."));
  selection.append(el("pre",JSON.stringify({policy:eventUI.result.selection_summary,claims:eventUI.result.claims.map(c=>({id:c.event_id,...c.selection_basis}))},null,2)));eventAuditBody.append(selection);
  for(const name of ["manifest.json","events.json","concepts.json","event_relations.json","audit.json","explanation_plan.json"]){const a=el("a",name);a.href="/api/runs/"+state.run+"/event-graph/files/"+name;a.download=name;eventAuditBody.append(a);}
}
let conceptResizeTimer;
new ResizeObserver(()=>{
  if(eventUI.active&&!eventUI.cy?.scratch('preserveReadingPositions')&&eventUI.result&&eventUI.layoutMobile!==(innerWidth<=650)){drawEvents();return;}
  eventUI.cy?.resize();
  if(eventUI.resizingPanels){eventUI.layoutWidth=eventUI.cy?.width();eventUI.layoutHeight=eventUI.cy?.height();return;}
  if(eventUI.active&&eventUI.settled){
    clearTimeout(conceptResizeTimer);conceptResizeTimer=setTimeout(()=>{
      const cy=eventUI.cy;if(!cy||cy.destroyed()||!eventUI.active)return;
      if(!cy.scratch('preserveReadingPositions')&&(Math.abs(cy.width()-(eventUI.layoutWidth||0))>70||Math.abs(cy.height()-(eventUI.layoutHeight||0))>70))arrangeViewportConcepts(cy);
      fitConceptMap();
    },180);
  }
}).observe(eventCanvas);
icons();
