"use strict";

// The overview uses the full saved inventories, never the small display budget.

renderSourceSummary=function(){
  const value=sourceUI.result,sets=value.knowledge_sets;
  sourceSummary.replaceChildren();sourceUI.mode="sources";renderIntersectionGraph();
  const heading=el("header");heading.append(el("h2","교과서와 논문"));
  const toggle=el("button",sourceUI.showSets?"나란히 보기":"겹쳐 보기","secondary");toggle.id="knowledge-set-toggle";
  toggle.setAttribute("aria-expanded",String(!!sourceUI.showSets));
  toggle.onclick=()=>{sourceUI.showSets=!sourceUI.showSets;renderSourceSummary();};heading.append(toggle);sourceSummary.append(heading);
  if(!sets){sourceSummary.append(el("p","전체 집합을 계산하려면 서버를 다시 시작해 주세요."));return;}
  sourceSummary.append(el("p",`분석된 명제의 참여 개념: 교과서 ${sets.base_count}개 · 논문 ${sets.paper_count}개 · 공통 ${sets.shared_count}개`,"comparison-caution"));
  if(sourceUI.showSets){
    const panel=el("section",undefined,"knowledge-set-panel");panel.id="knowledge-set-panel";
    const diagram=el("div",undefined,"knowledge-set-diagram");
    for(const [key,title] of [["base_only","Base에만 등장"],["shared","Base ∩ Paper"],["paper_only","Paper에만 등장"]]){
      const region=el("section",undefined,"knowledge-set-region "+key);region.dataset.region=key;
      const count=sets.regions[key].length;region.append(el("h3",title),el("strong",String(count)),el("small","서로 다른 참여 개념"));
      const examples=el("p",sets.regions[key].slice(0,6).map(c=>c.label).join(" · ")||"해당 개념 없음");region.append(examples);
      diagram.append(region);
    }
    panel.append(diagram);
    for(const source of ["base","paper"]){
      const count=sets[source+"_count"],percentage=count?100*sets.shared_count/count:0;
      const row=el("div",undefined,"knowledge-coverage");row.append(el("span",`${source==="base"?"교과서":"논문"} 개념 중 공통 ${sets.shared_count}/${count} · ${percentage.toFixed(1)}%`));
      const meter=el("meter");meter.min=0;meter.max=Math.max(count,1);meter.value=sets.shared_count;meter.setAttribute("aria-label",source+" 공통 참여 개념 비율");row.append(meter);panel.append(row);
    }
    panel.append(el("p","영역의 면적은 비례하지 않습니다. 같은 참여 개념 ID의 겹침이며, 명제의 의미 일치·배경 설명의 충분성·학생의 이해도를 뜻하지 않습니다. Base는 선택된 교과서 범위이며, 미등장이 교과서 전체의 부재를 뜻하지 않습니다.","comparison-caution"));
    const locations=el("div",undefined,"knowledge-locations");
    for(const source of ["base","paper"]){
      const col=el("section");col.append(el("h3",(source==="base"?"교과서":"논문")+" · 공통 지식의 위치"));
      const pages=sets.pages[source].filter(p=>p.shared_concepts);
      for(const page of pages){
        const row=el("div",undefined,"knowledge-page");row.append(el("strong","PDF p. "+(page.page??"미기록")),el("span",`${page.shared_concepts}/${page.concepts}개 공통`));
        row.append(el("p",page.shared_labels.join(" · ")));col.append(row);
      }
      if(!pages.length)col.append(el("p","이 범위에서 공통 참여 개념을 찾지 못했습니다."));locations.append(col);
    }
    const locationsFold=el("details");locationsFold.append(el("summary","공통 개념이 나오는 페이지"),locations);panel.append(locationsFold);
    const inventory=el("details");inventory.append(el("summary","집합별 전체 개념 목록"));
    for(const [key,title] of [["base_only","교과서에만 등장"],["shared","공통"],["paper_only","논문에만 등장"]])inventory.append(el("h3",title),el("p",sets.regions[key].map(c=>c.label).join(" · ")||"없음"));panel.append(inventory);sourceSummary.append(panel);
  }
  const s=value.summary,linked=new Set(value.anchors.map(a=>a.base_proposition_id)).size;
  const detail=el("details");detail.append(el("summary","명제 수준의 배경 연결 범위"),el("p",`교과서 ${s.base_sentences}개 중 ${linked}개, 논문 ${s.paper_sentences}개 중 ${s.anchored_paper_sentences}개 명제에 배경 연결 후보가 있습니다.`),el("p",`${s.anchor_pairs}개 문장 쌍은 연결 후보 수입니다. 집합의 교집합 크기나 검증된 의미 일치 수가 아닙니다.`));sourceSummary.append(detail);
  const audit=el("details");audit.append(el("summary","집합과 표시 기준"),el("p","집합은 두 자료의 전체 분석 대상 명제에 참여한 개념 ID를 각각 중복 제거해 계산합니다. 아래 그래프는 페이지 분산 기준의 일부 명제를 보여주며 중요도 순위가 아닙니다. 앵커링은 논문 명제에 대응할 교과서 배경 명제를 찾는 후보 연결을 뜻합니다."));sourceSummary.append(audit);
  for(const cy of sourceUI.graphs.values())cy.elements().removeClass("source-dim source-selected");
  icons();
};

// Raw inventories are independent and in PDF order, not retrieval-score order.
renderPropositions=function(){
  const result=propositionUI.result;if(!result)return;
  const query=propSearch.value.trim().toLocaleLowerCase();
  if(propositionUI.orderedRun!==state.run){propositionUI.orderedRun=state.run;propositionUI.basePage=0;}
  for(const [source,list,pager,key] of [["base",baseList,basePager,"basePage"],["paper",paperList,propPager,"page"]]){
    const rows=result.propositions.map((p,index)=>({p,index})).filter(({p})=>p.source===source&&(!query||p.statement.toLocaleLowerCase().includes(query))).sort((a,b)=>(Number(a.p.pdf_page)||Infinity)-(Number(b.p.pdf_page)||Infinity)||a.index-b.index).map(r=>r.p);
    const size=8,last=Math.max(0,Math.ceil(rows.length/size)-1);propositionUI[key]=Math.min(propositionUI[key]||0,last);
    list.replaceChildren();pager.replaceChildren();
    for(const p of rows.slice(propositionUI[key]*size,(propositionUI[key]+1)*size)){
      const card=propositionCard(p,false,()=>{},null),button=card.querySelector(".proposition-select");
      const text=el("p",p.statement,"proposition-statement");button.replaceWith(text);list.append(card);
    }
    if(!rows.length)list.append(el("p","해당 원문 명제가 없습니다."));
    if(rows.length>size){
      const prev=el("button","이전","secondary"),next=el("button","다음","secondary");prev.disabled=propositionUI[key]===0;next.disabled=propositionUI[key]===last;
      prev.onclick=()=>{propositionUI[key]--;renderPropositions();};next.onclick=()=>{propositionUI[key]++;renderPropositions();};
      pager.append(prev,el("span",`${propositionUI[key]+1} / ${last+1} · ${rows.length}개`),next);
    }
  }
};
