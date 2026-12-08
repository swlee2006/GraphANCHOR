"use strict";
const readingControls=el("details",undefined,"reading-scope-controls");
readingControls.open=true;readingControls.append(el("summary","배경지식 펼치기"));
const readingTypes=el("div",undefined,"reading-type-options");
const readingBackgroundTarget=el("select");readingBackgroundTarget.id="reading-background-target";
const readingTargetLabel=el("label","대상");readingTargetLabel.append(readingBackgroundTarget);
const readingAdvanced=el("details");readingAdvanced.append(el("summary","범위·추가 분석"));
const readingDepth=el("select");readingDepth.id="reading-depth";
for(const [value,label] of [[0,"핵심 문장만"],[1,"검토된 배경 설명"],[2,"배경 설명 + 관련 개념 한 단계"]]){
  const option=el("option",label);option.value=value;readingDepth.append(option);
}
readingDepth.value="1";
const readingDepthLabel=el("label","연결 범위");readingDepthLabel.append(readingDepth);
const readingCount=el("input");readingCount.type="range";readingCount.min=0;readingCount.max=1;readingCount.value=0;readingCount.id="reading-background-limit";
const readingCountValue=el("output","전체"),readingCountLabel=el("label","배경 표시 수");readingCountLabel.append(readingCount,readingCountValue);
const readingNotice=el("p",undefined,"reading-scope-status");readingNotice.setAttribute("role","status");
readingAdvanced.append(readingDepthLabel,readingCountLabel);
readingControls.append(readingTargetLabel,readingTypes,readingNotice,readingAdvanced);eventControls.after(readingControls);
const readingState={run:null,types:[],backgroundTarget:"",backgroundLimit:0};
function addReadingParams(params){
  if(readingState.run!==state.run){readingState.run=state.run;readingState.types=[];readingState.expansions={};readingState.questionSelections={};readingState.questionPurposes={};readingState.connection="";readingState.backgroundTarget="";readingState.backgroundLimit=0;readingDepth.value="1";}
  params.set("depth",readingDepth.value);params.set("background_limit",readingState.backgroundLimit);
  params.set("knowledge_types",readingState.types.join(",")||"none");
  params.set("background_target",readingState.backgroundTarget);
  if(eventUI.result?.background_relations)params.set("expansions",JSON.stringify(readingState.expansions||{}));
  if(eventUI.result?.reading_questions||eventUI.result?.reading_questions_plan)params.set('question_expansions',JSON.stringify(readingState.questionSelections||{}));
}
function updateReadingControls(value){
  const scope=value.reading_scope;if(!scope)return;
  readingBackgroundTarget.replaceChildren();
  for(const [id,label] of [["","표시된 핵심 문장 전체"],...value.claims.map(c=>[c.event_id,`논문 핵심 문장 ${c.number}`])]){
    const option=el("option",label);option.value=id;readingBackgroundTarget.append(option);
  }
  if(value.claims.some(c=>c.event_id===readingState.backgroundTarget))readingBackgroundTarget.value=readingState.backgroundTarget;
  else readingState.backgroundTarget="";
  readingTypes.replaceChildren();
  for(const category of scope.knowledge_types||[]){
    const input=el("input");input.type="checkbox";input.checked=category.selected;input.value=category.id;
    input.onchange=()=>{readingState.types=[...readingTypes.querySelectorAll("input:checked")].map(n=>n.value);loadEvents();};
    const label=el("label");label.append(input,document.createTextNode(`${category.label} (${category.available_units})`));readingTypes.append(label);
  }
  readingCount.max=Math.max(1,Object.values(scope.analyzed_source_counts).reduce((a,b)=>a+b,0));
  readingCount.value=scope.background_limit;readingCountValue.value=scope.background_limit||"전체";
  readingNotice.textContent=`검토된 배경 ${scope.reviewed_background_events}개 · 추가 관련 내용 ${scope.related_context_events}개`;
  if(scope.unreviewed_claims.length)readingNotice.textContent+=` · 배경 설명 미검토 핵심 문장 ${scope.unreviewed_claims.length}개`;
  if(scope.depth===2)readingNotice.textContent+=" · 개념 공유만으로 연결된 내용은 설명 관계로 판정하지 않음";
}
readingBackgroundTarget.onchange=()=>{readingState.backgroundTarget=readingBackgroundTarget.value;loadEvents();};
const readingCollapse=el("button",undefined,"icon-button"),readingCollapseIcon=el("i");readingCollapseIcon.dataset.lucide="fold-vertical";
readingCollapse.append(readingCollapseIcon);readingCollapse.title="모든 배경 접기";readingCollapse.setAttribute("aria-label",readingCollapse.title);
readingTargetLabel.append(readingCollapse);readingCollapse.onclick=()=>{readingState.types=[];loadEvents();};
readingDepth.onchange=()=>loadEvents();
readingCount.oninput=()=>{readingState.backgroundLimit=Number(readingCount.value);readingCountValue.value=readingCount.value==="0"?"전체":readingCount.value;clearTimeout(eventDebounce);eventDebounce=setTimeout(loadEvents,200);};
const readingCompare=el("button",undefined,"secondary");
const readingCompareIcon=el("i");readingCompareIcon.dataset.lucide="columns-2";
readingCompare.append(readingCompareIcon,document.createTextNode("이 범위로 Base/Paper 비교"));readingCompare.id="reading-compare";eventControls.append(readingCompare);
function rememberReadingComparison(){
  const params=new URLSearchParams();addReadingParams(params);
  params.set("core_limit",eventUI.coreLimit??0);params.set("target",eventUI.target||"");
  if(eventUI.selectedConcept)params.set("concept",eventUI.selectedConcept);
  if(eventUI.focusClaim)params.set("target",eventUI.focusClaim);
  if(readingState.connection)params.set("connection",readingState.connection);
  if(readingState.bookUnit?.run===state.run&&readingState.bookUnit?.core===eventUI.focusClaim)params.set('book_unit',readingState.bookUnit.id);
  sourceUI.reading={run:state.run,params:Object.fromEntries(params)};sourceUI.cache.clear();
}
readingCompare.onclick=()=>{
  rememberReadingComparison();
  modes.querySelector('[data-focus-view="compare"]')?.click();
};
document.addEventListener("click",event=>{
  if(eventUI.active&&event.target.closest('[data-focus-view="compare"]'))rememberReadingComparison();
},true);
const readingAll=el("button","분석된 전체 범위 보기","secondary");readingAll.id="reading-show-all";
sourceNotice.after(readingAll);readingAll.onclick=()=>{sourceUI.reading=null;sourceUI.cache.clear();loadSourceComparison();};
const readingAnalyze=el("button",undefined,"secondary"),readingAnalyzeIcon=el("i");readingAnalyzeIcon.dataset.lucide="scan-search";
readingAnalyze.append(readingAnalyzeIcon,document.createTextNode("이 범위의 배경 추가 분석"));readingAnalyze.id="reading-analyze";
const readingBudget=el("input");readingBudget.type="number";readingBudget.min=0;readingBudget.max=100;readingBudget.value=0;readingBudget.id="reading-analysis-budget";
const readingBudgetLabel=el("label","추가 분석 문단 예산 (0: 요구별 자동)");readingBudgetLabel.append(readingBudget);
readingAdvanced.append(readingBudgetLabel,readingAnalyze);
readingAnalyze.onclick=async()=>{
  if(!readingBudget.reportValidity())return;
  if(!confirm("현재 선택 범위의 교과서 배경을 Qwen으로 추가 분석합니다. 0은 요구별 최상위 후보 수를 사용하며, 전체 교과서 분석을 뜻하지 않습니다. 실행할까요?"))return;
  const run=state.run,params=new URLSearchParams({core_limit:eventUI.coreLimit??0,target:eventUI.target||eventUI.focusClaim||"",paragraph_budget:readingBudget.value});
  readingAnalyze.disabled=true;
  try{
    await api(`/api/runs/${run}/reading-expansion?${params}`,{method:"POST"});
    const poll=async()=>{
      if(state.run!==run){readingAnalyze.disabled=false;return;}
      try{
        const status=await api(`/api/runs/${run}/reading-expansion`);
        if(["queued","running"].includes(status.status)){readingNotice.textContent="추가 배경 분석 중 · 기존 결과는 계속 탐색 가능";setTimeout(poll,2000);}
        else{readingAnalyze.disabled=false;sourceUI.cache.clear();await loadEvents();if(status.status==="failed")readingNotice.textContent="추가 분석 실패 · 기존 결과는 보존됨";}
      }catch(error){readingAnalyze.disabled=false;readingNotice.textContent=error.message;}
    };poll();
  }catch(error){readingAnalyze.disabled=false;readingNotice.textContent=error.message;}
};
