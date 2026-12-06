"use strict";

const inlinePDF={run:null,ranking:null,request:0,count:5,panes:{}};
const pdfWorkspace=el("section",undefined,"inline-pdf-workspace");pdfWorkspace.id="inline-pdf-workspace";
const inlineControls=el("div",undefined,"overlay-toolbar"),inlineCount=el("input"),inlineCountValue=el("output","5");
inlineCount.type="range";inlineCount.min=0;inlineCount.max=20;inlineCount.value=5;inlineCount.id="inline-highlight-count";
inlineCount.disabled=true;
const inlineLabel=el("label","출처별 중요 명제 후보 수 ");inlineLabel.append(inlineCount,inlineCountValue);
const inlineBasis=el("details");inlineBasis.append(el("summary","하이라이트 선정 기준"),el("p","논문은 명제 지도에서 역할 분석이 가능한 동일 후보 집합을 사용합니다. 두 화면 모두 개념 공유 그래프의 PageRank 중심성과 중복을 줄이는 MMR 순위(중심성 0.75, 다양성 0.25)를 따릅니다. 기본 지도 3개는 PDF 후보 5개의 앞 3개입니다. 핵심 기여·교육적 중요도를 검증한 순위는 아닙니다. 강조되지 않은 명제도 아래 원문 목록에 보존합니다."));
inlineControls.append(inlineLabel);pdfWorkspace.append(inlineControls,inlineBasis);
const pdfColumns=el("div",undefined,"inline-pdf-columns");pdfWorkspace.append(pdfColumns);propColumns.before(pdfWorkspace);
for(const source of ["base","paper"]){
  const section=el("section",undefined,"inline-pdf-pane");section.dataset.source=source;
  const header=el("header"),heading=el("h3",source==="base"?"교과서 PDF":"논문 PDF"),controls=el("div",undefined,"inline-pdf-controls");
  const tool=(icon,title,action)=>{const b=el("button",undefined,"icon-button"),i=el("i");i.dataset.lucide=icon;b.append(i);b.title=title;b.setAttribute("aria-label",title);b.onclick=action;return b;};
  const number=el("input");number.type="number";number.min=1;number.setAttribute("aria-label",(source==="base"?"교과서":"논문")+" PDF 페이지");
  const total=el("span"),jump=el("select");jump.setAttribute("aria-label",(source==="base"?"교과서":"논문")+" 강조 페이지");
  const original=el("a","PDF 열기");original.target="_blank";original.rel="noopener";
  const previous=tool("chevron-left","이전 "+source+" 페이지",()=>loadInlinePage(source,inlinePDF.panes[source].page-1));
  const next=tool("chevron-right","다음 "+source+" 페이지",()=>loadInlinePage(source,inlinePDF.panes[source].page+1));
  previous.disabled=true;next.disabled=true;number.disabled=true;jump.disabled=true;
  controls.append(previous,number,total,next,jump,original);header.append(heading,controls);
  const status=el("p",undefined,"comparison-caution"),viewport=el("div",undefined,"inline-pdf-viewport"),sheet=el("div",undefined,"source-pdf-sheet"),image=el("img");image.alt=(source==="base"?"교과서":"논문")+" PDF 원문 페이지";
  sheet.append(image);viewport.append(sheet);section.append(header,status,viewport);pdfColumns.append(section);
  inlinePDF.panes[source]={section,number,total,jump,original,status,viewport,sheet,image,previous,next,page:1,pages:0,request:0};
  number.onchange=()=>loadInlinePage(source,Number(number.value));jump.onchange=()=>loadInlinePage(source,Number(jump.value));
}

function inlineSelection(source){return (inlinePDF.ranking?.sources[source]||[]).slice(0,inlinePDF.count);}
function updateInlineSelection(){
  if(!inlinePDF.run||inlinePDF.run!==state.run||!inlinePDF.ranking)return;
  for(const source of ["base","paper"]){
    const pane=inlinePDF.panes[source],selected=inlineSelection(source),pages=[...new Set(selected.map(p=>p.pdf_page))].sort((a,b)=>a-b);
    pane.jump.replaceChildren();const prompt=el("option",pages.length?"강조 페이지로 이동":"강조된 페이지 없음");prompt.value="";pane.jump.append(prompt);
    for(const page of pages){const option=el("option",`p. ${page} · ${selected.filter(p=>p.pdf_page===page).length}개`);option.value=page;pane.jump.append(option);}
    pane.jump.disabled=!pages.length;
    loadInlinePage(source,pages.includes(pane.page)?pane.page:pages[0]||pane.page||1);
  }
}
let inlineTimer;
inlineCount.oninput=()=>{inlinePDF.count=Number(inlineCount.value);inlineCountValue.value=inlineCount.value;for(const pane of Object.values(inlinePDF.panes)){pane.request++;pane.sheet.hidden=true;}clearTimeout(inlineTimer);inlineTimer=setTimeout(updateInlineSelection,180);};

async function prepareInlinePDF(){
  const run=state.run;if(!run)return;
  if(inlinePDF.run===run&&inlinePDF.ranking&&inlinePDF.result===propositionUI.result)return;
  const token=++inlinePDF.request;inlinePDF.run=run;inlinePDF.result=propositionUI.result;inlinePDF.ranking=null;
  clearTimeout(inlineTimer);inlineCount.disabled=true;
  for(const pane of Object.values(inlinePDF.panes)){pane.previous.disabled=true;pane.next.disabled=true;pane.number.disabled=true;pane.jump.disabled=true;pane.page=1;pane.pages=0;pane.request++;pane.sheet.hidden=true;pane.status.textContent="원문 및 강조 후보 확인 중…";}
  try{
    const value=await api(`/api/runs/${run}/propositions/highlights`);
    if(token!==inlinePDF.request||state.run!==run)return;
    inlinePDF.ranking=value;inlineCount.disabled=false;updateInlineSelection();
    inlineBasis.replaceChildren(el("summary","중요도 후보 선정 근거"),el("p",value.method==="abstract_guided_importance_mmr"?"논문 초록과의 문장 관련성을 우선하고(0.8), 초록을 기준으로 개인화한 개념 그래프 중심성(0.2)을 결합합니다. MMR로 중복을 줄이며, 명제 지도와 같은 순서를 사용합니다. 교과서 후보는 별도 중심성 순위입니다.":"초록을 찾지 못해 개념 그래프 중심성 기준으로 대체했습니다. 명제 지도와 같은 순서를 사용합니다."),el("p",`초록 추출: ${value.abstract?.basis||"없음"}. 레이아웃 후보이면 자동 검증된 초록 경계가 아닙니다. 중요도 역시 검증 전 추정치입니다.`));
  }catch(error){if(token===inlinePDF.request)for(const pane of Object.values(inlinePDF.panes))pane.status.textContent="강조 후보를 불러오지 못했습니다: "+error.message;}
}

async function loadInlinePage(source,page){
  const pane=inlinePDF.panes[source],run=inlinePDF.run;
  if(!run||run!==state.run||!inlinePDF.ranking){if(state.run)prepareInlinePDF();return;}
  if(!Number.isInteger(page)||page<1||(pane.pages&&page>pane.pages)){pane.number.value=pane.page;return;}
  const request=++pane.request;pane.status.textContent="PDF 원문 확인 중…";pane.sheet.hidden=true;
  const selected=inlineSelection(source).filter(p=>p.pdf_page===page);
  const params=new URLSearchParams({source,page});if(selected.length)params.set("proposition_ids",selected.map(p=>p.proposition_id).join(","));
  try{
    const meta=await api(`/api/runs/${run}/source-page?${params}`);
    if(request!==pane.request||run!==state.run)return;
    pane.page=page;pane.pages=meta.page_count;pane.number.value=page;pane.number.max=meta.page_count;pane.total.textContent="/ "+meta.page_count;
    pane.previous.disabled=page===1;pane.next.disabled=page===meta.page_count;pane.number.disabled=false;pane.jump.value=String(page);
    pane.original.href=`/api/runs/${run}/source-pdf?source=${source}#page=${page}`;
    pane.sheet.querySelectorAll(".source-pdf-highlight").forEach(n=>n.remove());
    const highlights=meta.proposition_highlights||[],matched=highlights.filter(p=>p.match_status==="matched").length;
    for(const entry of highlights)for(const rect of entry.highlights){
      const mark=el("span",undefined,"source-pdf-highlight");mark.title=selected.find(p=>p.proposition_id===entry.proposition_id)?.quote||"";
      Object.assign(mark.style,{left:rect.x*100+"%",top:rect.y*100+"%",width:rect.width*100+"%",height:rect.height*100+"%"});pane.sheet.append(mark);
    }
    pane.status.textContent=`선택 후보 ${inlineSelection(source).length}개 중 이 페이지 ${selected.length}개 · 정확한 원문 위치 확인 ${matched}개`+(matched<selected.length?" · 대응 실패 문장은 강조하지 않았습니다.":"");
    pane.image.onload=()=>{if(request!==pane.request||run!==state.run)return;pane.sheet.hidden=false;pane.sheet.dataset.page=String(page);pane.sheet.dataset.matched=String(matched);requestAnimationFrame(()=>{if(request!==pane.request)return;const first=pane.sheet.querySelector(".source-pdf-highlight");pane.viewport.scrollTop=first?Math.max(0,first.offsetTop-60):0;});};
    pane.image.onerror=()=>{if(request===pane.request)pane.status.textContent="페이지 이미지를 불러오지 못했습니다. PDF 열기로 확인해 주세요.";};
    pane.image.src=`/api/runs/${run}/source-page/image?source=${source}&page=${page}`;
  }catch(error){if(request===pane.request)pane.status.textContent="원문을 열 수 없습니다: "+error.message;}
}
const beforeInlineRender=renderPropositions;
renderPropositions=function(){beforeInlineRender();prepareInlinePDF();icons();};
