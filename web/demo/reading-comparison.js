"use strict";

const comparisonSummary=el("section",undefined,"comparison-summary");comparisonSummary.id="comparison-summary";
compare.before(comparisonSummary);
const comparisonCache=new Map();
let comparisonRequest=0;

function highlightCorrespondence(item){
  const ids=new Set([...item.base_ids,...item.paper_ids]);let visible=0;
  for(const cy of focusKG.graphs.values()){
    cy.elements().removeClass("faded");
    const nodes=cy.nodes().filter(n=>ids.has(n.id()));
    if(!nodes.length)continue;
    visible+=nodes.length;cy.elements().addClass("faded");nodes.closedNeighborhood().removeClass("faded");
  }
  document.querySelector("#comparison-focus-status").textContent=visible?
    item.label+" · 현재 화면의 대응 노드 "+visible+"개 강조":
    item.label+" · 전체 분석에는 있지만 현재 표시 개념 범위 밖입니다.";
}

function renderComparisonSummary(value){
  comparisonSummary.replaceChildren();
  const heading=el("header");heading.append(el("h2","교과서와 논문 사이의 연결"));
  const controls=el("div",undefined,"segmented");
  for(const [mode,label] of [["compare","독립 KG"],["integrated","통합 연결"]]){
    const button=el("button",label);button.dataset.comparisonMode=mode;
    button.setAttribute("aria-pressed",String(focusKG.mode===mode));
    button.classList.toggle("active",focusKG.mode===mode);
    button.onclick=()=>{focusKG.mode=mode;$("inspector").hidden=true;refreshView();};controls.append(button);
  }
  heading.append(controls);comparisonSummary.append(heading);
  const metrics=el("dl",undefined,"comparison-metrics");
  const percentage=value.paper_shared_ratio===null?"산출 불가":(value.paper_shared_ratio*100).toFixed(1)+"%";
  for(const [label,number,note] of [
    ["교과서 분석 범위",value.base_count,"고유 개념 표기"],
    ["공통 표기",value.common_count,"양쪽에서 추출된 동일 정규화 표기"],
    ["논문 개념",value.paper_count,"교과서 대응 미확인 "+value.paper_only_count+"개"],
    ["논문 표기 중 교과서와 공통",percentage,"분모: 논문 고유 표기 "+value.paper_count+"개"]]){
    const group=el("div");group.append(el("dt",label),el("dd",String(number)),el("small",note));metrics.append(group);
  }
  comparisonSummary.append(metrics);
  const overlap=el("div",undefined,"comparison-overlap");overlap.setAttribute("aria-label","공통 표기와 교과서 대응 미확인 표기 비율");
  const shared=el("span");shared.style.width=(100*(value.paper_shared_ratio||0))+"%";overlap.append(shared);comparisonSummary.append(overlap);
  comparisonSummary.append(el("p","선택된 교과서 범위와 분석한 논문의 표기를 비교합니다. 공통 표기는 의미 일치나 학습 완료를, 미대응은 교과서 전체의 부재를 뜻하지 않습니다.","comparison-caution"));
  const details=el("details");details.append(el("summary","공통 표기와 복습·확인 후보"));
  const terms=el("div",undefined,"comparison-terms");
  for(const item of value.common.slice(0,16)){
    const button=el("button",item.label,"comparison-term");button.onclick=()=>highlightCorrespondence(item);terms.append(button);
  }
  if(!value.common.length)terms.append(el("p","분석된 두 범위에서 공통 표기를 찾지 못했습니다."));
  const focusStatus=el("p",undefined,"comparison-caution");focusStatus.id="comparison-focus-status";
  details.append(terms,focusStatus,el("h3","논문에 있지만 교과서 분석 범위에서 대응하지 않은 표기"),
    el("p",value.paper_only.slice(0,16).map(n=>n.label).join(" · ")||"없음"),
    el("small","목록은 원문 언급 수 기준 일부 표시이며, 중요도나 novelty 판정은 아닙니다."));comparisonSummary.append(details);
  const flow=el("ol",undefined,"comparison-process");
  for(const [title,text] of [
    ["자료별 분석","교과서 범위와 논문을 각각 분석하고 출처별 노드·관계를 보존"],
    ["출처 대응","같은 표기와 관계 후보로 연결하되 출처 ID와 근거는 분리 유지"],
    ["원문 문장 구조화","각 원문 문장에서 술어·참여 역할을 분석하고 사건별로 개념 연결"]]){
    const step=el("li");step.append(el("strong",title),el("span",text));flow.append(step);
  }
  const open=el("button",undefined,"secondary"),icon=el("i");icon.dataset.lucide="git-branch";
  open.append(icon,document.createTextNode("읽기 지도에서 연결 확인"));open.id="comparison-open-map";open.onclick=()=>eventTab.click();
  comparisonSummary.append(flow,open,
    el("p","읽기 가능 여부는 아직 판정하지 않습니다. 공통 용어의 정의를 확인하고, 논문 문장과 연결된 배경 후보를 따라가며 복습 범위를 검토하세요.","comparison-caution"));icons();
}

const beforeComparisonRefresh=refreshView;
refreshView=async function(){
  const request=++comparisonRequest;
  await beforeComparisonRefresh();
  if(!state.run||eventUI.active||propositionUI.active||request!==comparisonRequest)return;
  const run=state.run;
  try{
    if(!comparisonCache.has(run))comparisonCache.set(run,await api(`/api/runs/${run}/comparison`));
    if(run===state.run&&request===comparisonRequest&&!eventUI.active&&!propositionUI.active)renderComparisonSummary(comparisonCache.get(run));
  }catch(error){if(request===comparisonRequest)comparisonSummary.replaceChildren(el("p","출처 비교를 불러오지 못했습니다: "+error.message));}
};
