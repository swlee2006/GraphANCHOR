"use strict";
const learningState={run:null,data:null,objective:null,timer:null,sequence:0,enabled:true};
const knowledgeLabels={factual:"사실적",conceptual:"개념적",procedural:"절차적",metacognitive:"메타인지적",unclassified:"미분류"};
const processLabels={remember:"식별·기억",understand:"이해·설명",apply:"적용",analyze:"분석·비교",evaluate:"평가",create:"창안"};
const coverageLabels={uncertain:"대응 미검토",not_found_in_current_scope:"현재 범위 미발견",model_supported_candidate:"LLM 제공 판단 후보",model_partial_candidate:"LLM 부분 제공 후보"};
function resetLearning(){clearTimeout(learningState.timer);learningState.sequence++;learningState.run=state.run;learningState.data=null;learningState.objective=null;$("learning-content").hidden=true;$("objective-detail").replaceChildren();$("learning-badge").textContent="확인 중";$("learning-type").value="";$("learning-process").value="";}
async function loadLearning(){
  const run=state.run;if(!run||!learningState.enabled)return;
  try{const data=await api(`/api/runs/${run}/learning`);if(run!==state.run)return;
    if(data.status==="complete"){
      clearTimeout(learningState.timer);learningState.data=data;$("learning-content").hidden=false;$("generate-learning").disabled=false;
      $("learning-badge").textContent=`${data.objectives.length}개 목표 후보`;
      $("learning-status").textContent=data.manifest.provider==="llm"?"LLM 분석 · 독립 검토 전":"추출형 후보 · 필요성·제공 여부 미판정";
      $("generate-learning").title="새 버전으로 재분석";$("learning-audit").replaceChildren();
      $("learning-audit").append(el("p",`CommonKADS: 도메인 → 추론 → 읽기 과제 / Competence: 요구 지식 ↔ 제공 후보 / Novak: 근거 있는 문장 / Anderson: 지식 차원 × 인지 과정`));
      $("learning-audit").append(el("p",data.manifest.provider==="llm"?"학과 LLM의 구조화 응답과 원문 인용을 검사했습니다. 필요성과 제공 판정은 검증된 정답이 아닌 모델 후보입니다.":"현재 모드는 PURE 관계와 원문 문맥을 재구성합니다. 저자의 핵심 주장이나 교육적 필수 지식을 자동 확정하지 않습니다. 분류·인지 과정은 내용/목표 템플릿의 제안입니다."));
      $("learning-audit").append(el("p","같은 용어가 나와도 같은 지식을 제공하는 것은 아닙니다. 이 화면은 학생의 숙련도나 논문의 읽기 가능 여부를 진단하지 않습니다."));
      populateObjectives();
      for(const filename of [...Object.keys(data.manifest.files),"learning_manifest.json"]){
        const id="learning-download-"+filename;if($(id))continue;
        const a=el("a",filename);a.id=id;a.href=`/api/runs/${run}/learning/files/${filename}`;a.download=filename;$("downloads").append(a);
      }
    }else if(["running","queued"].includes(data.status)){
      $("learning-badge").textContent="분석 중";$("learning-status").textContent="지식 레이어를 분석하고 있습니다.";$("generate-learning").disabled=true;
      learningState.timer=setTimeout(loadLearning,1500);
    }else{
      $("generate-learning").disabled=false;$("learning-badge").textContent=data.status==="not_generated"?"미분석":"분석 중단";
      $("learning-status").textContent=data.error||"";
    }
  }catch(err){if(run===state.run){$("learning-status").textContent=err.message;$("generate-learning").disabled=false;}}
}
function populateObjectives(){
  const data=learningState.data;if(!data)return;
  const select=$("learning-objective"),previous=learningState.objective;
  select.replaceChildren();const all=el("option","전체 개념 그래프");all.value="";select.append(all);
  for(const obj of data.objectives){if($("learning-type").value&&obj.knowledge_type!==$("learning-type").value)continue;if($("learning-process").value&&obj.cognitive_process!==$("learning-process").value)continue;
    const option=el("option",`[${knowledgeLabels[obj.knowledge_type]} / ${processLabels[obj.cognitive_process]}] ${obj.objective_text}`);option.value=obj.objective_id;select.append(option);}
  select.value=[...select.options].some(o=>o.value===previous)?previous||"":"";
  if(previous&&select.value!==previous){learningState.objective=null;$("objective-detail").replaceChildren();refreshView();}
}
async function chooseObjective(){
  learningState.objective=$("learning-objective").value||null;const token=++learningState.sequence;const run=state.run;
  state.target=null;$("clear-target").hidden=true;$("objective-detail").replaceChildren();refreshView();
  if(!learningState.objective)return;
  try{const data=await api(`/api/runs/${run}/learning/objectives/${learningState.objective}`);if(token!==learningState.sequence||run!==state.run)return;
    const box=$("objective-detail"),obj=data.objective,statements=new Map(data.statements.map(s=>[s.statement_id,s]));
    box.append(el("h2",obj.objective_text),el("p",`${knowledgeLabels[obj.knowledge_type]} 지식 · ${processLabels[obj.cognitive_process]} · 목표 후보 / 미검토`,"learning-meta"));
    const claim=statements.get(obj.paper_claim_id);if(claim){const button=el("button","목표의 원문 근거","secondary");button.onclick=()=>showLearningEvidence(data,obj.paper_claim_id,claim.text);box.append(button);}
    const table=el("table",undefined,"learning-table"),head=el("thead"),row=el("tr");for(const title of ["요구 지식 후보","교과서 제공 후보","판정 상태"])row.append(el("th",title));head.append(row);table.append(head);const body=el("tbody");
    const pageSize=3;let page=0;const wrapper=el("div",undefined,"learning-table-wrap"),nav=el("div",undefined,"evidence-pagination");wrapper.append(table);box.append(wrapper,nav);
    function render(){body.replaceChildren();nav.replaceChildren();
      for(const req of data.requirements.slice(page*pageSize,(page+1)*pageSize)){
        const tr=el("tr"),needed=statements.get(req.required_statement_id),hits=data.coverage.filter(c=>c.requirement_id===req.requirement_id),left=el("td"),right=el("td"),status=el("td");
        const reqButton=el("button",needed.text,"statement-button");reqButton.onclick=()=>showLearningEvidence(data,needed.statement_id,needed.text);left.append(reqButton,el("small",req.rationale));
        for(const hit of hits){if(hit.provided_statement_id){const s=statements.get(hit.provided_statement_id),button=el("button",s.text,"statement-button");button.onclick=()=>showLearningEvidence(data,s.statement_id,s.text);right.append(button,el("small",hit.rationale));}
          status.append(el("p",coverageLabels[hit.coverage_status]||hit.coverage_status));}
        if(!hits.some(c=>c.provided_statement_id))right.append(el("p","선택 범위에서 설명 후보를 찾지 못했습니다."));
        left.append(el("small",{uncertain:"필요성 미판정",necessary_candidate:"LLM 필수 후보",helpful_candidate:"LLM 보조 후보"}[req.dependency_kind]));tr.append(left,right,status);body.append(tr);
      }
      if(!data.requirements.length){const tr=el("tr"),td=el("td","근거 있는 요구 지식 후보가 없습니다. 선행 지식이 필요 없다는 뜻은 아닙니다.");td.colSpan=3;tr.append(td);body.append(tr);}
      if(data.requirements.length>pageSize){const prev=el("button","이전","secondary"),next=el("button","다음","secondary");prev.disabled=page===0;next.disabled=(page+1)*pageSize>=data.requirements.length;prev.onclick=()=>{page--;render();};next.onclick=()=>{page++;render();};nav.append(prev,el("span",`${page+1} / ${Math.ceil(data.requirements.length/pageSize)}`),next);}}
    table.append(body);render();box.append(el("p","이 목표와 후보 배경에 연결된 개념만 아래 그래프에 표시합니다. 기존 KG의 관계 의미는 바꾸지 않습니다.","learning-meta"));
  }catch(err){if(token===learningState.sequence)$("objective-detail").append(el("p",err.message,"error"));}
}
function showLearningEvidence(data,id,title){
  state.selection++;$("inspector").hidden=false;$("inspector-kind").textContent="KNOWLEDGE EVIDENCE";const body=$("inspector-body");body.replaceChildren(el("h2",title));
  const records=data.evidence.filter(e=>e.subject_id===id);for(const e of records.slice(0,12)){const entry=el("div",undefined,"evidence-item");entry.append(el("small",`${e.source==="base"?"교과서":"논문"} · ${e.pdf_page?"PDF p. "+e.pdf_page:"페이지 미기록"}`),el("p",e.text));body.append(entry);}
  if(records.length>12)body.append(el("p",`전체 ${records.length}개 근거는 CSV에서 확인할 수 있습니다.`));
  $("inspector").scrollIntoView({block:"nearest",behavior:"smooth"});
}
$("learning-objective").onchange=chooseObjective;$("learning-type").onchange=populateObjectives;$("learning-process").onchange=populateObjectives;
$("generate-learning").onclick=async()=>{if(!state.run)return;$("generate-learning").disabled=true;$("learning-status").textContent="분석 요청 중";
  try{await api(`/api/runs/${state.run}/learning?provider=${$("learning-provider").value}&force=true`,{method:"POST"});learningState.objective=null;$("objective-detail").replaceChildren();await loadLearning();}
  catch(err){$("learning-status").textContent=err.message;$("generate-learning").disabled=false;}};
