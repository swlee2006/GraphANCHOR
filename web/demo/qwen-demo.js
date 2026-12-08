"use strict";
// An isolated entry point uses the same graph controls and renderer as the baseline.
const modelLabel=document.querySelector(".workspace-label");
modelLabel.textContent="QWEN · D";
const qwenStatus=document.createElement("span");
qwenStatus.className="connection";qwenStatus.id="qwen-state";
const qwenImport=document.createElement("button");
const qwenDownload=document.createElement("button");qwenDownload.className="icon-button";
qwenDownload.title="D 추론 입력 다운로드";qwenDownload.setAttribute("aria-label",qwenDownload.title);
qwenDownload.innerHTML='<i data-lucide="package"></i>';
qwenImport.className="icon-button";qwenImport.title="서버 결과 불러오기";
qwenImport.setAttribute("aria-label",qwenImport.title);
qwenImport.innerHTML='<i data-lucide="refresh-cw"></i>';
document.querySelector(".header-actions").prepend(qwenStatus,qwenDownload,qwenImport);
lucide.createIcons();
let qwenReadyRun="";
async function qwenRefresh(){
  if(!state.run){qwenStatus.textContent="Qwen D";return;}
  try{
    const value=await api(`/api/runs/${state.run}/qwen`);
    const preview=value.scope?.preview||value.counts?.preview;
    if(preview)modelLabel.textContent="QWEN · D · 3문장 미리보기";
    const responseStates=value.counts?.source_statuses;
    const validity=responseStates?` · ${responseStates.predicted||0}/${value.counts.source_pool} 유효`:"";
    qwenStatus.textContent=value.status==="complete"?"Qwen D · 완료"+validity:value.status==="running"?"KG 구성 중":value.status==="failed"?"불러오기 실패":`추론 대기 · ${value.saved_responses||0}/${value.total||0}`;
    qwenStatus.title=value.error||"Qwen3.8-Flash-Next-NVFP4";
    qwenImport.disabled=value.status==="running";
    if(value.status==="running")qwenReadyRun="";
    if(value.status==="complete"&&qwenReadyRun!==state.run){
      qwenReadyRun=state.run;sourceUI.cache.clear();
      if(eventUI.active)await loadEvents();else if(!propositionUI.active)await loadSourceComparison();
    }
  }catch(error){qwenStatus.textContent=error.message;}
}
qwenImport.onclick=async()=>{
  if(!state.run)return;
  try{await api(`/api/runs/${state.run}/qwen/import`,{method:"POST"});await qwenRefresh();}
  catch(error){qwenStatus.textContent=error.message;}
};
qwenDownload.onclick=async()=>{
  if(!state.run)return;
  try{await api(`/api/runs/${state.run}/qwen/prepare`,{method:"POST"});location.href=`/api/runs/${state.run}/qwen/package`;await qwenRefresh();}
  catch(error){qwenStatus.textContent=error.message;}
};
eventGenerate.title="D 추론 입력 다운로드";
eventGenerate.innerHTML='<i data-lucide="package"></i>입력 다운로드';
eventGenerate.onclick=qwenDownload.onclick;
const baselineEventAudit=renderEventAudit;
renderEventAudit=function(){
  const value=eventUI.result,m=value.manifest;
  if(m.component!=="qwen_D_replacement")return baselineEventAudit();
  eventAuditBody.replaceChildren(el("p",m.models.model+" · SciClaim schema"));
  for(const message of m.limitations)eventAuditBody.append(el("p",message));
  const audit=el("details");audit.append(el("summary","추출·투영·선정 기록"),el("pre",JSON.stringify({counts:m.counts,selection:value.selection_summary,inference:m.models},null,2)));eventAuditBody.append(audit);
  for(const name of ["manifest.json","events.json","concepts.json","event_relations.json","audit.json","explanation_plan.json"]){
    const a=el("a",name);a.href=`/api/runs/${state.run}/event-graph/files/${name}`;a.download=name;eventAuditBody.append(a);
  }
};
lucide.createIcons();
setInterval(qwenRefresh,2500);qwenRefresh();
