"use strict";
// Frozen comparison revisions must never be overwritten by the legacy SRL job.
eventGenerate.hidden = true;
const comparisonAudit = renderEventAudit;
renderEventAudit = function () {
  const value = eventUI.result, m = value.manifest;
  if (m.component !== "qwen_D_replacement") return comparisonAudit();
  eventAuditBody.replaceChildren(el("p", m.models.model + " · SciClaim schema"));
  for (const message of m.limitations) eventAuditBody.append(el("p", message));
  const details = el("details");
  details.append(el("summary", "추출 및 비교 기록"), el("pre", JSON.stringify({scope:m.comparison_scope, counts:m.counts, selection:value.selection_summary}, null, 2)));
  eventAuditBody.append(details);
};
const modelSwitcher = document.createElement("a");
modelSwitcher.className = "icon-button";
modelSwitcher.title = "다른 부품의 동일 입력 지도";
modelSwitcher.setAttribute("aria-label", modelSwitcher.title);
const currentModel = new URLSearchParams(location.search).get("run");
const srlRun = "11111111-1111-4111-8111-111111111111";
const qwenRun = "22222222-2222-4222-8222-222222222222";
modelSwitcher.href = `/kg?run=${currentModel===qwenRun?srlRun:qwenRun}&view=events`;
modelSwitcher.innerHTML = '<i data-lucide="git-compare-arrows"></i>';
document.querySelector(".header-actions").prepend(modelSwitcher);
document.querySelector(".workspace-label").textContent = currentModel===qwenRun?"QWEN D · 동일 입력 비교":"SRL · 동일 입력 비교";
lucide.createIcons();
