# Architecture

## Supported path

공개 데모의 기본 경로는 `topdown` 문단 분석과 Qwen 기반 지식 추출입니다. `semantic-provider off`로 이전 NLI 경로를 분리합니다. PURE·SRL 등 이전 연구 경로의 호환 부품 일부는 남아 있지만, 모델 환경·원문 코퍼스·과거 실행 결과를 배포하지 않으며 기본 실행 조건에 포함하지 않습니다.

| 계층 | 주요 파일 | 역할 |
| --- | --- | --- |
| API | `scripts/demo_api.py` | 업로드, 작업 상태, 저장 결과와 PDF 제공 |
| 전체 문서 실행 | `scripts/native_document_pipeline.py` | 웹·사례 CLI에서 문서 구조, 논문 D, 준비 배경 실행 |
| PDF 구조 | `scripts/paper_structure.py`, `scripts/proposition_pipeline.py` | 제목·초록·본문과 출처 위치 구성 |
| 지식 추출 | `scripts/kg_native_demo_build.py`, `scripts/run_kg_native_pilot.py` | 문단의 사건·역할·유형·조건과 근거 검사 |
| 준비 배경 | `scripts/prepared_background.py` | 초기 지도 질문, 검색·짧은 검토·불확실 후보 정밀 검토·후보별 캐시 |
| 기존 교과서 배경 | `scripts/shared_textbook_background.py`, `scripts/run_textbook_requirement_retrieval.py` | 배경 요구 공유, 후보 검색, 중복 D 감소, 설명 범위 E 검토 |
| 전체 흐름 | `scripts/document_flow.py` | 명시적 추가 분석용 문단 내용 정리·문단 관계. 통합 지도 진입에는 호출하지 않음 |
| 읽기 모델 | `scripts/paper_readiness.py` | 출처와 저장 revision에 맞는 보수적 화면 데이터 생성 |
| 프런트엔드 | `web/demo/paper-readiness-map.js`, `web/demo/paper-readiness.js`, `web/demo/paper-readiness.css` | 통합 명제 지도 위 설명 범위 투영, 선택 패널과 원문 연결 |

## Data contract

추출의 기본 단위는 인식된 초록·본문 문단입니다. 한 문단에서 여러 지식 조각을 추출하며, 역할·조건과 원문 구간을 연결합니다. 지식 조각은 문장 요약이나 개념 키워드와 동일하지 않습니다.

색은 검토된 교과서 설명에 근거합니다. 용어 정의만 연결됐을 때는 이를 명시합니다. 부분 설명은 대응 참여 구절에만 파란 표시를 부여하며, 명제 전체를 비율로 채우지 않습니다. 새 연구 결과는 자동으로 읽기 전 지식 부족이 되지 않습니다. 노드 간 거리는 난이도나 선행학습 거리를 나타내지 않습니다.

| 상태 | 해석 |
| --- | --- |
| 설명 확인·일부 설명 | 범위와 출처가 확인된 설명 기여가 있음 |
| 검토 후보로 설명 미확인 | 이번에 검토한 후보에서 설명을 확인하지 못함 |
| 미검토 | 충분한 검토가 아직 없음 |
| 분석 실패 | 추출·생성·검증에 실패하여 판단을 보류함 |

## API and inference boundary

현재 코드에서 `GET /api/runs/{run_id}/paper-readiness`는 저장된 분석을 투영합니다. 새 모델 분석은 명시적인 `POST /api/runs/{run_id}/paper-readiness` 동작으로 시작합니다. 화면 선택·펼치기·색 표시 전환만으로 새 추론을 시작하지 않습니다. 업로드는 별도의 분석 작업을 생성합니다.

문단 관계와 그 관계에 대한 교과서 설명은 별도로 검토합니다. 양쪽 내용의 용어가 각각 설명되더라도 연결 자체를 파란색으로 승격하지 않습니다. 인용은 PDF의 표기 차이를 원문으로 대응시키되, 다른 단어·수치·부정 표현을 근거로 받아들이지 않습니다.

## Repository layout

```text
GraphANCHOR/
  scripts/              # 데모 및 분석 경로와 필요한 호환 부품
  web/demo/             # 정적 UI와 라이선스가 포함된 브라우저 라이브러리
  configs/              # 출처 구조·사례·기계적 정규화 설정
  tests/                # 원문·API 키 없이 실행되는 공개 제품 테스트
  examples/             # 출처 링크와 비식별 집계 예시
  docs/                 # 현재 개발 문서
  .github/              # 자동 검사와 기여 템플릿
  outputs/              # 로컬 실행 시 생성, Git 제외
  data/                 # 로컬 자료, Git 제외
```

통합 명제 지도와 선택 패널의 표시 규칙은 [Reading map](reading-map.md)에 있습니다. `paper-readiness-map.js`는 현재 명제 지도와 저장된 근거를 정확한 ID·원문·역할로 대응하며 검색이나 모델 분석을 하지 않습니다.

## Search and layout refinement

`shared_textbook_background.initial_search_plan`은 실제 초기 지도 대상 중 최대 여섯 내용에 대해 교과서 용어에 근거한 검색 의도를 구성합니다. `textbook_requirement_retrieval.vocabulary_anchors`는 표제어의 괄호 약어와 짧은 기본 개념을 별도 검색 채널로 사용합니다. 어휘 점수는 검색 후보 생성에만 쓰며, 불용어를 제거합니다. 초기 E 후보는 각 참여 역할·조건별로 다양하게 선정하고 개수를 제한합니다. 문맥은 지시 대상 확인에 사용하며, 설명 판정과 색칠 범위를 원문 전체로 확대하지 않습니다.

`GraphAnchorReadingOverlay.packClusters`는 공유 노드 구조를 유지하며 독립 영역을 분리합니다. 그래프의 source ID·관계는 유지하고 표시 좌표만 바꿉니다. 사용자가 선택한 문장은 같은 지도에서 확대합니다. 많은 명제를 표시할 때의 작은 글자와 미해결 복습 경로는 평가의 제한으로 기록합니다.

## Prepared background storage

`analysis/prepared_background/report.json`은 준비 질문의 설명 여부를 저장합니다. 기존 `document_background/report.json`의 명제 주장 설명 판정을 덮어쓰지 않습니다. 두 정보는 `paper_readiness.snapshot`에서 정확한 원문·출처로 연결합니다. 준비 배경을 지도에 직접 대응시키지 못하면 `support-space` 표시 위치를 확보하고, 원문 노드나 의미 관계를 새로 만들지 않습니다.

`candidate_pairs.json`과 질문별 검색 추적, 모델 원응답은 로컬 실행 폴더에만 저장합니다. 교과서 문장 번호가 실제 입력 범위 내이고 연속 구간인지 검사하며, 설명 질문의 관련성·답변·생물학적 범위를 분리해 검토합니다. 단어 일치는 후보 생성에만 사용합니다.

배치는 실제 영역 윤곽의 최소 분리 방향으로 제한된 거리만 이동합니다. 파란 원의 빈 공간을 확보할 때에도 다른 영역과 노드 라벨을 가리지 않도록 검사합니다. 노드 간 거리에는 난이도 의미를 부여하지 않습니다.

## Intent-specific explanation

`prepared_background.py`는 D 역할·조건과 출판사 본문을 사용합니다. 질문 유형 표기만 정규화하며 내용을 정의 문장으로 치환하지 않습니다. intent, source knowledge type, relation, exact target span, answered subquestion, bridge와 limit를 분리합니다.

`prepared_background_bundles.py`는 비교에 상보적인 교과서 구절을 재사용합니다. source별 문장 번호·인용·페이지를 검증하고 문단들을 가짜 원문 하나로 합치지 않습니다. 보조 단계 실패는 기존 검토를 무효화하지 않습니다.

프런트엔드는 확인된 목표 구간과 해당 명제 안의 개념 이름을 대응합니다. 긴 참여 구절 안의 개념도 위치를 찾으며, 일부 기반이 확인된 노드는 옅은 파랑·점선으로 표시합니다. 새로운 술어나 다른 미검토 사용까지 칠하지 않습니다.
