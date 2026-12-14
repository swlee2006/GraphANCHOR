# Demo cases and evaluation scope

## Current textbook scenarios

The current diagnostic holds eight Cas9 paper sentences fixed and compares Campbell Biology, a clinical nursing textbook and a physics textbook, individually and in all combinations. A separate refined demo restores a mutant-versus-wild-type result after withholding an invalid internal type mapping.

| Selected textbooks | Verified question answers (clear or partial) |
| --- | ---: |
| Campbell Biology | 7 |
| Medical-Surgical Nursing | 0 |
| College Physics | 0 |
| Biology + clinical | 4 |
| Biology + physics | 5 |
| Clinical + physics | 0 |
| All three | 7 |

Counts describe generated reading questions, not distinct knowledge units or readiness. Query generation varies by available books; this is a diagnostic rather than an isolated causal comparison. The clinical zero is a remaining failure: useful immune-category and mutation/protein material is present and retrieved, but compound or overly specific needs can be rejected during intent/scope review. Adding books can also introduce candidate competition. Normal exact-cache mode retains source-bound verified single-book evidence; cache-off experiments disable that reuse.

The refined Cas9 source analysis has 18 nonempty valid paragraphs, three empty-but-structurally-valid responses and one unresolved paragraph (22 total). These are source-structure checks, not scientific accuracy. Original failed responses and revisions remain available locally.

## Evaluation interpretation

A context-matched six-item same-model answer comparison preferred direct answers in five items and was order-sensitive in one; it does not establish better structured explanation text. It also does not test retrieval or the reading map. Earlier comparisons that omitted the paper context are superseded. FactCG was run independently on 23 translated explanations, but its default threshold was not adopted as accuracy because calibration controls and model disagreement were problematic. Nimble/Granite were unavailable on the configured endpoint; UMBRELA software was not executed. Ranx metrics use model-judged candidate pools, not expert gold or exhaustive textbook recall.

Browser tasks covered all seven book combinations: the same 43 core nodes kept identical model-space coordinates. Direct blue-region navigation, original-source highlighting and textbook TOC wheel scrolling were checked. These are developer walkthroughs, not participant outcomes.

[Aggregate results](../examples/evaluation-summary.json) retain conditions and limitations.

## Historical cases

| 사례 | 논문 | 교과서 | 점검 질문 |
| --- | --- | --- | --- |
| 학습 후 시험과 재학습 | [Roediger & Karpicke, 2006](https://learninglab.psych.purdue.edu/downloads/2006/2006_Roediger_Karpicke_PsychSci.pdf) | [OpenStax Psychology 2e](https://openstax.org/details/books/psychology-2e) | 회상·장기 기억의 일반 배경과 지연 시간별 시험 효과를 구별하는가? |
| Cas9 | [Jinek et al., 2012](https://pmc.ncbi.nlm.nih.gov/articles/PMC6286148/) | [OpenStax Biology 2e](https://openstax.org/details/books/biology-2e) | DNA·RNA·효소의 기본 개념과 이중 RNA·PAM·가닥별 절단을 구별하는가? |
| 학습 후 카페인과 기억 | [Borota et al., 2014](https://pubmed.ncbi.nlm.nih.gov/24413697/) | OpenStax Psychology 2e | 학습 후 투여, 다음 날 유사 항목 구별과 일반적인 카페인 작용을 구별하는가? |

## Historical recorded scope

검토한 실행의 집계는 [evaluation-summary.json](../examples/evaluation-summary.json)에 있습니다. 모든 수치는 분석 범위·실행 상태이며 학생의 준비도 점수가 아닙니다.

| 사례 | 인식된 문단·내용 정리 | 내용 묶음 | D 실패 문단 |
| --- | --- | --- | --- |
| Test-Enhanced Learning | 32 | 9 | 0 |
| Cas9 | 16 | 7 | 6 |
| 학습 후 카페인 | 22 | 9 | 5 |

카페인의 관계 후보 1건은 인용을 원문에 대응시키지 못해 제외했습니다. PDF의 인식된 본문 범위에는 출처별 구조 검토가 적용되어 있으며, 그림·표 전체를 해석한 결과는 아닙니다.

이번 검토는 실제 입력에 대한 추론, 저장 결과의 브라우저 점검, 설명 후보의 원문 대조와 교정을 포함합니다. 생성된 오연결·과도한 구절 범위·오역을 검토 후 수정했습니다. 자동 무검토 결과의 정확도나 실제 학생 대상 사용성·학습 효과 연구로 간주하지 않습니다.

실행 도중 제공 서버가 Qwen3.8에서 Qwen4로 변경됐고 성공한 이전 결과는 재사용했습니다. 모델·캐시 조건이 달라 처리 시간을 통제된 모델 비교로 보고할 수 없습니다. 확인된 연결은 정의·일반 원리에 치우쳐 있어 개인 준비도를 확정할 근거가 충분하지 않습니다.

## Reproducing locally

이 저장소는 원문과 원응답을 배포하지 않습니다. 사례 전용 실행 설정은 제거했습니다. 적법하게 확보한 PDF와 명시적인 교재 조합 manifest로 동일한 파이프라인을 실행합니다. 원문을 Git 이력에서 복구하거나 자동 배포하지 않습니다.

```bash
python scripts/department_connection.py run -- scripts/run_analysis.py --paper /path/paper.pdf --textbook /path/textbook.pdf --output-dir outputs/YOUR_RUN_ID/analysis --cache-policy off
```

준비 단계는 원문 제공자가 허용하는 공개 다운로드와 OpenStax 메타데이터를 이용합니다. 접근 제한이나 라이선스를 우회하지 않습니다. 추론 단계에는 본인의 모델 접근 권한과 사용량이 필요합니다. 불완전한 실행을 이어갈 때는 원문과 폴더를 보존한 뒤 `--resume`을 명시합니다.

모델·프롬프트·자료가 바뀌면 집계와 교정도 다시 확인해야 합니다. 포함된 집계는 이 저장소를 새로 실행하면 같은 결과가 보장된다는 의미가 아닙니다.
