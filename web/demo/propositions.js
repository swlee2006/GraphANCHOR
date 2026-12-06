"use strict";

const propositionUI={active:false,run:null,result:null,paper:null,base:null,page:0,basePage:0,request:0,poll:null,contextRequest:0};
const propTab=el("button","원문 명제");propTab.id="proposition-tab";propTab.setAttribute("aria-pressed","false");modes.append(propTab);
const propSection=el("section",undefined,"proposition-workspace");propSection.id="proposition-workspace";propSection.hidden=true;
const propToolbar=el("div",undefined,"proposition-toolbar");
const propStatus=el("span","", "proposition-status"), propGenerate=el("button",undefined,"secondary");
const propIcon=el("i");propIcon.dataset.lucide="refresh-cw";propGenerate.append(propIcon,document.createTextNode("명제 추출"));
const propProvider=el("select");propProvider.setAttribute("aria-label","명제 분석 방식");
const syntaxOption=el("option","구문 분석 · 로컬");syntaxOption.value="syntax";propProvider.append(syntaxOption);
const llmOption=el("option","원문 기반 LLM · 학과 서버");llmOption.value="llm";llmOption.disabled=true;propProvider.append(llmOption);
const propSearch=el("input");propSearch.type="search";propSearch.placeholder="교과서·논문 원문 검색";propSearch.setAttribute("aria-label","교과서·논문 원문 검색");
propSearch.oninput=()=>{propositionUI.page=0;propositionUI.basePage=0;renderPropositions();};
propToolbar.append(propStatus,propSearch,propProvider,propGenerate);
const propCaution=el("p","명제는 원문에서 추출한 검토 전 후보입니다. 어휘 검색으로 대응한 문장은 같은 의미나 필수 배경지식으로 확정되지 않았습니다.","proposition-caution");
const propColumns=el("div",undefined,"proposition-columns"),baseColumn=el("section"),paperColumn=el("section");
baseColumn.append(el("h2","교과서 원문 · 페이지순"));paperColumn.append(el("h2","논문 원문 · 페이지순"));
const baseList=el("div",undefined,"proposition-list"),paperList=el("div",undefined,"proposition-list");baseList.id="base-propositions";paperList.id="paper-propositions";
const propPager=el("div",undefined,"evidence-pagination"),basePager=el("div",undefined,"evidence-pagination");
baseColumn.append(baseList,basePager);paperColumn.append(paperList,propPager);propColumns.append(baseColumn,paperColumn);
const propContext=el("section",undefined,"proposition-context"),contextHeading=el("header");
contextHeading.append(el("h2","선택 명제와 기존 개념·관계"));
const contextFit=el("button",undefined,"icon-button"),contextFitIcon=el("i");contextFitIcon.dataset.lucide="scan";contextFit.append(contextFitIcon);contextFit.title="연결 그래프 전체 보기";
contextFit.onclick=()=>focusKG.graphs.get("proposition")?.fit(undefined,40);contextHeading.append(contextFit);
const contextCanvas=el("div",undefined,"proposition-canvas");contextCanvas.id="focus-proposition";
const contextStatus=el("p","", "proposition-caution");
propContext.append(contextHeading,contextCanvas,contextStatus);
const propMethod=el("details",undefined,"proposition-method");propMethod.append(el("summary","추출 방법·한계·분석 파일"));
const propMethodBody=el("div");propMethod.append(propMethodBody);
propSection.append(propToolbar,propCaution,propColumns,propMethod);
document.querySelector(".graph-stage").before(propSection);
relationNames.PROPOSITION_CONTEXT="같은 명제에 참여";

function showPropositionScreen(active){
  propositionUI.active=active;propSection.hidden=!active;propTab.classList.toggle("active",active);propTab.setAttribute("aria-pressed",String(active));
  document.body.classList.toggle("proposition-active",active);
  if(active){compare.hidden=true;document.querySelector(".graph-stage").hidden=true;legend.hidden=true;scopeLabel.hidden=true;toolbar.querySelector(".canvas-search").hidden=true;
    modes.querySelectorAll("[data-focus-view]").forEach(b=>{b.classList.remove("active");b.setAttribute("aria-pressed","false");});
  }else{legend.hidden=false;scopeLabel.hidden=false;toolbar.querySelector(".canvas-search").hidden=false;}
}
propTab.onclick=()=>{showPropositionScreen(true);$("inspector").hidden=true;loadPropositions();};
modes.addEventListener("click",event=>{if(event.target.closest("[data-focus-view]"))showPropositionScreen(false);},true);
const conceptRefresh=refreshView;
refreshView=async function(){
  if(propositionUI.active){showPropositionScreen(true);await loadPropositions();return;}
  await conceptRefresh();
  if(propositionUI.run!==state.run){propositionUI.result=null;propositionUI.run=state.run;propositionUI.paper=null;propositionUI.base=null;propositionUI.page=0;propSearch.value="";}
  if(state.run&&propositionUI.initialViewRun!==state.run&&new URL(location.href).searchParams.get("view")==="propositions"){
    propositionUI.initialViewRun=state.run;showPropositionScreen(true);await loadPropositions();
  }
};
async function loadPropositions(){
  if(!state.run)return;const run=state.run,token=++propositionUI.request;
  clearTimeout(propositionUI.poll);
  if(propositionUI.run!==run){propositionUI.result=null;propositionUI.paper=null;propositionUI.base=null;propositionUI.page=0;propositionUI.run=run;propSearch.value="";}
  try{
    const result=await api(`/api/runs/${run}/propositions`);if(run!==state.run||token!==propositionUI.request)return;
    if(result.status==="complete"){
      propositionUI.result=result;propGenerate.disabled=false;propGenerate.lastChild.textContent="다시 추출";
      propStatus.textContent=`교과서 ${result.manifest.counts.base} · 논문 ${result.manifest.counts.paper} 명제 후보`;
      renderPropositions();renderPropositionMethod();return;
    }
    const pending=["running","queued"].includes(result.status);propGenerate.disabled=pending;
    propStatus.textContent=pending?"원문 명제를 추출하고 있습니다…":result.error||"아직 추출된 명제가 없습니다.";
    if(pending&&propositionUI.active)propositionUI.poll=setTimeout(loadPropositions,1500);
  }catch(error){if(token===propositionUI.request){propStatus.textContent=error.message;propGenerate.disabled=false;}}
}
propGenerate.onclick=async()=>{
  if(!state.run)return;propGenerate.disabled=true;
  try{await api(`/api/runs/${state.run}/propositions?provider=${propProvider.value}`,{method:"POST"});await loadPropositions();}
  catch(error){propStatus.textContent=error.message;propGenerate.disabled=false;}
};
api("/api/learning-capabilities").then(value=>{llmOption.disabled=!value.llm_configured;}).catch(()=>{});

function propositionCard(p,selected,onSelect,alignment){
  const article=el("article",undefined,"proposition-item"+(selected?" selected":""));
  const button=el("button",p.statement,"proposition-select");button.setAttribute("aria-pressed",String(selected));button.onclick=onSelect;article.append(button);
  const origin=el("small",`${p.source==="base"?"교과서":"논문"} · PDF p. ${p.pdf_page||"미기록"} · ${p.discourse_role==="publisher_definition"?"Glossary":"미검토 명제 후보"}`);article.append(origin);
  const cues=[];if(p.cues.negation.length)cues.push("부정 표현: "+p.cues.negation.join(", "));if(p.cues.modality.length)cues.push("가능성·양태: "+p.cues.modality.join(", "));if(p.cues.conditional_markers.length)cues.push("조건 표현: "+p.cues.conditional_markers.join(", "));
  if(cues.length)article.append(el("p",cues.join(" · "),"proposition-cues"));
  if(alignment){article.append(el("p",alignment.relation==="retrieval_candidate"?"어휘 검색 대응 후보":alignment.rationale,"proposition-cues"));}
  const detail=el("details");detail.append(el("summary","원문·구조·대응 근거"));
  detail.append(el("blockquote",p.quote));
  for(const frame of p.frames)detail.append(el("p",`${frame.subject.text} / ${frame.predicate.text} / ${frame.object.text}`,"proposition-frame"));
  if(!p.frames.length)detail.append(el("p","원문 문장 단위 후보이며, 완전한 주어–술어–목적어 구조는 추출되지 않았습니다."));
  if(p.llm_conditions?.length)detail.append(el("p","조건 후보: "+p.llm_conditions.join(" / ")));
  if(alignment)detail.append(el("p",`검색 점수 ${alignment.score.toFixed(4)} · ${alignment.score_kind}`),el("p",alignment.rationale));
  detail.append(el("small",`추출: ${p.extraction_mode} · 검토: ${p.review_status} · 의미 검증: ${p.semantic_validation}`));
  article.append(detail);return article;
}

function renderPropositions(){
  const result=propositionUI.result;if(!result)return;
  const query=propSearch.value.trim().toLocaleLowerCase(),nodes=new Map(Object.values(focusKG.views).flatMap(v=>v.nodes.map(n=>[n.node_id,n])));
  const papers=result.propositions.filter(p=>p.source==="paper"&&(!query||p.statement.toLocaleLowerCase().includes(query)));
  papers.sort((a,b)=>b.concept_ids.reduce((s,c)=>s+Number(nodes.get(c)?.importance_score||0),0)-a.concept_ids.reduce((s,c)=>s+Number(nodes.get(c)?.importance_score||0),0)||a.proposition_id.localeCompare(b.proposition_id));
  const size=8;propositionUI.page=Math.min(propositionUI.page,Math.max(0,Math.ceil(papers.length/size)-1));
  if(!papers.slice(propositionUI.page*size,(propositionUI.page+1)*size).some(p=>p.proposition_id===propositionUI.paper))propositionUI.paper=papers[propositionUI.page*size]?.proposition_id;
  paperList.replaceChildren();baseList.replaceChildren();propPager.replaceChildren();
  for(const p of papers.slice(propositionUI.page*size,(propositionUI.page+1)*size))paperList.append(propositionCard(p,p.proposition_id===propositionUI.paper,()=>{propositionUI.paper=p.proposition_id;propositionUI.base=null;renderPropositions();}));
  if(!papers.length){paperList.append(el("p","해당 명제가 없습니다."));contextStatus.textContent="";contextCanvas.hidden=true;return;}
  contextCanvas.hidden=false;
  if(papers.length>size){const prev=el("button","이전","secondary"),next=el("button","다음","secondary");prev.disabled=propositionUI.page===0;next.disabled=(propositionUI.page+1)*size>=papers.length;prev.onclick=()=>{propositionUI.page--;renderPropositions();};next.onclick=()=>{propositionUI.page++;renderPropositions();};propPager.append(prev,el("span",`${propositionUI.page+1} / ${Math.ceil(papers.length/size)}`),next);}
  const pairs=result.alignments.filter(a=>a.paper_proposition_id===propositionUI.paper).sort((a,b)=>a.rank-b.rank);
  const byId=new Map(result.propositions.map(p=>[p.proposition_id,p]));
  if(!pairs.some(a=>a.base_proposition_id===propositionUI.base))propositionUI.base=pairs[0]?.base_proposition_id;
  for(const pair of pairs){const p=byId.get(pair.base_proposition_id);baseList.append(propositionCard(p,p.proposition_id===propositionUI.base,()=>{propositionUI.base=p.proposition_id;renderPropositions();},pair));}
  if(!pairs.length)baseList.append(el("p","선택된 교과서 범위에서 어휘 검색 대응 후보를 찾지 못했습니다. 교과서 전체의 지식 부재를 뜻하지 않습니다."));
  renderPropositionContext();
}
async function renderPropositionContext(){
  const token=++propositionUI.contextRequest,run=state.run,paper=propositionUI.paper,base=propositionUI.base;
  propositionUI.contextSettled=false;
  if(!paper)return;
  try{
    const query=new URLSearchParams({paper_id:paper,base_id:base||""});
    const view=await api(`/api/runs/${run}/propositions/context?${query}`);
    if(token!==propositionUI.contextRequest||run!==state.run||!propositionUI.active)return;
    propositionUI.contextLayout?.stop();propositionUI.contextSettled=false;
    const cy=focusDraw("proposition",view);focusKG.views.proposition=view;
    cy.style().selector('edge[family="proposition"]').style({"line-color":"#b2823d","line-style":"dashed","opacity":.85,"width":2,"target-arrow-shape":"none"}).update();
    cy.edges().removeClass("focus-axis");cy.edges().filter(e=>e.data("family")==="proposition").removeClass("focus-hidden");
    if(cy.nodes().length){
      const columns=Math.ceil(Math.sqrt(cy.nodes().length*2.4));
      cy.nodes().forEach((node,i)=>node.position({x:(i%columns)*210,y:Math.floor(i/columns)*170}));
      propositionUI.contextLayout=cy.layout({name:"cola",animate:false,fit:false,randomize:false,maxSimulationTime:700,avoidOverlap:true,
        nodeDimensionsIncludeLabels:true,nodeSpacing:()=>20,edgeLength:180,
        stop:()=>{if(token!==propositionUI.contextRequest)return;separateLabels(cy);cy.fit(undefined,45);propositionUI.contextSettled=true;}});
      propositionUI.contextLayout.run();
    }else propositionUI.contextSettled=true;
    contextStatus.textContent=cy.nodes().length?`${cy.nodes().length}개 기존 개념 · 녹색: 기존 선행 후보 / 황갈색 점선: 같은 명제 참여(방향·인과 주장 아님)`:
      "명제는 추출됐지만 연결할 PURE 개념이 없습니다. 명제는 그대로 보존됩니다.";
  }catch(error){if(token===propositionUI.contextRequest)contextStatus.textContent=error.message;}
}
function renderPropositionMethod(){
  const manifest=propositionUI.result.manifest;propMethodBody.replaceChildren();
  propMethodBody.append(el("p",`spaCy ${manifest.packages.spacy} · en_core_web_sm ${manifest.packages["en-core-web-sm"]} · textacy ${manifest.packages.textacy} · ${manifest.provider}`));
  for(const note of manifest.limitations)propMethodBody.append(el("p",note));
  for(const name of ["manifest.json","propositions.json","alignments.json","proposition_concepts.csv","concept_edge_propositions.csv"]){const link=el("a",name);link.href=`/api/runs/${state.run}/propositions/files/${name}`;link.download=name;propMethodBody.append(link);}
}
const conceptInspect=inspect;
inspect=async function(item,event){
  const pending=conceptInspect(item,event),token=state.selection,result=propositionUI.result;
  if(result&&propositionUI.run===state.run){
    const ids=item.isNode()?result.propositions.filter(p=>p.concept_ids.includes(item.id())).map(p=>p.proposition_id):result.edge_proposition_links.filter(l=>l.edge_id===item.id()).map(l=>l.proposition_id);
    const selected=result.propositions.filter(p=>ids.includes(p.proposition_id));
    if(selected.length){const section=el("details");section.append(el("summary",`관련 원문 명제 ${selected.length}개`));for(const p of selected.slice(0,8))section.append(el("p",p.statement));$("inspector-body").append(section);}
  }
  await pending;
  if(token===state.selection&&item.data("family")==="proposition"){
    const text=$("inspector-body .caution");if(text)text.textContent="같은 원문 명제에 참여하는 개념입니다. 개념 사이의 선행·인과·방향 관계를 새로 판단한 것이 아닙니다.";
  }
};
icons();
