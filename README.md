# GraphANCHOR

Explore how textbook background explains a research paper—and where that explanation stops.

교과서를 공부한 학부생이 심화 논문을 읽기 전에 **무엇을 복습하고, 무엇을 논문에서 새로 배워야 하는지** 탐색하는 연구 프로토타입입니다. 논문의 전체 흐름에 교과서의 설명 범위를 겹쳐 보여주고, 선택한 내용의 배경과 PDF 원문을 확인할 수 있습니다.

## Features

- 배운 교재를 책장에 등록하고 논문을 선택합니다. LLM 호출 전 교재별 검색 후보를 확인하고, 함께 분석할 책을 고릅니다.
- 같은 논문 질문을 교재별로 독립 검색·검토합니다. 한 질문에 여러 책의 근거를 보존합니다.
- 표지에서 가져온 교재색과 교재별 슬라이드 스위치로 설명 기여를 겹쳐 보거나 숨깁니다. 색을 꺼도 논문 지도 배치는 유지됩니다.
- 논문의 핵심 문장과 내용 영역을 하나의 지도에서 탐색합니다.
- 문단에서 추출한 지식 조각 사이의 관계와 교과서의 설명 기여를 검토합니다.
- 의미·이유·과정·조건·비교 질문으로 교과서를 탐색합니다.
- 교과서 배경 지식이 제공하는 기반, 논문과의 연결·차이, 남은 부분을 구분합니다.
- 필요한 배경을 펼치고 교과서 목차와 논문·교과서 PDF 위치로 이동합니다.
- 실험 설계·측정·관찰을 담은 논문 속 뒷받침 문장을 탐색합니다.
- 그림·표의 캡션과 본문 참조를 핵심 문장에 연결하고 같은 PDF 창에서 확인합니다.

지식 조각 분석은 내부 방법입니다. 단어가 같다는 이유만으로 설명 관계를 만들거나, 연결 개수를 학생의 준비도 점수로 환산하지 않습니다.

## Integrated reading map

![단백질 표현 학습 논문의 실제 읽기 지도](docs/assets/reading-map-protein.png)

실제 실행 사례: **Clustering for Protein Representation Learning (CVPR 2024)** × **Campbell Biology, 12th ed.** 붉은 영역은 핵심 문장별 내용이며, 같은 개념을 공유하는 영역은 겹칩니다. 파란 구역은 검토된 교과서 설명의 위치입니다. 색칠된 면적은 준비도 점수가 아닙니다.

<details>
<summary>핵심 문장을 선택한 확대 지도</summary>

![공유 개념과 교과서 설명 유형을 보여주는 확대 지도](docs/assets/reading-detail-protein.png)

확대하면 문장 내부의 개념·관계와 교과서 설명 유형을 확인할 수 있습니다. 왼쪽 위 작은 지도는 전체 중 현재 위치를 보여줍니다. 이 이미지는 실제 화면의 지도 부분을 잘라낸 것으로, 교과서 원문 인용 패널은 공개 이미지에서 제외했습니다. 실행 화면에서는 오른쪽에서 배경 질문·근거 위치를 확인하고 원문 강조로 이동합니다.

</details>

이 사례에는 원문에 근거한 개발자 검토·교정이 포함되어 있습니다. 실제 학생의 학습 효과나 분석 정확도를 입증하는 평가 결과는 아닙니다. [논문과 자료 범위](docs/reading-map.md#실제-화면의-사례)를 참고하세요.

1. 읽기 지도에 핵심 문장별 내용을 둥근 영역으로 표시하고, 직접 공유 노드가 없는 영역은 겹치지 않도록 배치합니다. 초기 배경 검토 후 교과서가 설명하는 위치를 교재별 색으로 겹칩니다. 정의·속성·절차·기전 등 교과서 설명의 유형을 구분합니다. 지도에 직접 대응하는 개념이 없는 설명은 연결선을 가진 교재 배경 카드로 표시합니다.
2. 전체 보기에는 핵심 문장 라벨만 표시합니다. 문장에 마우스를 올리거나 키보드로 초점을 주면 해당 영역이 강조됩니다. 확대하면 개념·설명 유형·문장 관계 글자가 나타나고, 왼쪽 위 작은 지도에서 전체 중 현재 위치를 확인하고 이동합니다.
3. 문장을 클릭하면 같은 지도가 확대되고, 옆 패널에서 질문·교과서 원문·목차·페이지를 먼저 확인합니다. 아이콘으로 같은 화면에서 원문을 강조하고, 긴 설명·한계는 추가 정보로 펼칩니다.
4. 실험·측정 내용을 담은 뒷받침 문장과 연결된 그림·표를 확인합니다.
5. Base/Paper 비교의 오른쪽은 읽기 지도의 동일한 그래프와 배치를 사용합니다. 교재별 설명 표시를 켜고 끄며 논문 내용을 선택하면 왼쪽에서 근거별 교과서 챕터·절·지식 지도와 원문 강조를 확인합니다. 같은 핵심 문장으로 돌아올 수 있습니다.

읽기 지도는 **분야 배경 → 연구 방법 → 실험·관찰 결과 → 새로운 기여·결론**에서 중요한 원문 문장을 골라 구성합니다. 관계 화살표는 검토한 문장 관계를 따르며, 배치는 이 흐름을 보조합니다. 한 종류에 여러 문장이 올 수 있으며, 해당 내용이 없으면 억지로 채우지 않습니다. LLM이 본문 전체 분석 후보에서 역할을 분류한 뒤 중복·단편·연구 목적과 기여의 혼동을 재검토합니다. 초록 밖의 실험 설계·대조 조건·결과도 포함합니다. 새로운 기여는 저자가 제시하는 내용이며 외부 검증된 신규성 판정이 아닙니다.

문장 사이 관계도 E로 검토합니다. 방법 설명·뒷받침·구체화·조건·대조가 배치와 초록색 연결에 반영되며, 연결을 선택하면 양쪽 원문을 확인할 수 있습니다. 공유 개념은 하나로 유지하고 영역 겹침을 보정합니다. 거리·면적은 난이도나 설명 정도의 수치가 아닙니다.

Figure는 핵심 문장의 순위 가중치로 쓰지 않습니다. 선택 문장 또는 검토된 뒷받침 문장의 명시적 그림 참조가 있을 때만 부연 자료로 연결합니다. 이미지를 판독해 관련성을 확정하는 기능은 아닙니다.

교재별 색은 선택된 내용에서 설명이 확인된 범위입니다. 역할 분류와 교과서의 설명 유형(정의·원리·기전 등)은 별개입니다. 핵심 내용을 고르는 방식이 개선되어도 교과서 연결이 자동으로 정확해지는 것은 아니므로, 새 문장에는 별도의 배경 질문·원문 검토가 필요합니다. 미검토·실패는 지식 부족을 뜻하지 않습니다. [시각화의 의미와 한계](docs/reading-map.md)를 참고하세요.

## Quick start

Python 3.11을 기준으로 설치합니다. Python 3.10은 기존 실험 환경 재현용으로 지원합니다. Node.js나 프런트엔드 빌드 단계는 필요하지 않습니다.

```bash
git clone https://github.com/swlee2006/GraphANCHOR.git
cd GraphANCHOR
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Windows에서는 `py -3.11 -m venv .venv`와 `.venv\Scripts\Activate.ps1`을 사용합니다.

macOS·Windows에서 OpenAI 호환 모델 서버를 설정합니다. API 주소와 정확한 모델 ID는 사용하는 서버 제공자에게 확인합니다.

```bash
python scripts/department_connection.py configure
python scripts/department_connection.py probe
python scripts/department_connection.py run -- scripts/demo_api.py --port 8765 --proposition-provider topdown --semantic-provider off --thinking-mode disabled
```

[http://127.0.0.1:8765/kg](http://127.0.0.1:8765/kg)에 접속해 논문 PDF와 교과서 PDF를 업로드합니다. 분석에는 모델 서버가 필요하며, 처리 시간과 성공률은 서버·문서에 따라 달라집니다. 키는 macOS Keychain 또는 Windows Credential Manager에 저장됩니다.

Linux 환경변수 설정, 기존 결과 열기와 문제 해결은 [시작 안내](docs/getting-started.md)와 [설정](docs/configuration.md)을 참고하세요.

## How it works

```mermaid
flowchart LR
    P[논문 PDF] --> S[본문·그림 캡션 구조]
    S --> D[지식 조각 추출]
    D --> Q[배경 요구 구성]
    T[교과서 PDF] --> R[목차·색인·용어·본문 검색]
    Q --> R
    R --> E[설명 기여·한계 검토]
    D --> G[핵심 문장 지도]
    E --> G
    G --> V[배경 펼치기·교과서 지도·PDF]
```

FastAPI가 분석과 저장 결과 API를 제공하며, 프런트엔드는 JavaScript와 Cytoscape.js를 사용합니다. 책장 업로드 경로는 `book_relevance.py`에서 LLM 없이 교재별 예비 검색을 수행합니다. 관련성 미확인은 교재 전체의 무관함을 뜻하지 않으며 자동 제외하지 않습니다. `book_background.py`는 논문만으로 질문을 한 번 구성하고, 교재별 독립 색인에서 후보를 검색·검토합니다. 한 질문의 복수 교재 답변을 출처별로 보존하며, 표지의 주된 색조를 지도와 표시 스위치에 사용합니다. 무채색 표지는 안정적인 대체 색을 사용합니다. 직접 교재 PDF를 올린 과거 실행의 분석·표시는 호환 경로로 유지합니다. what·why·how·when·compare 의도를 보존해 검색하고 설명 관계를 검토합니다. 명확한 답변은 재사용하고 의미·범위가 불확실한 후보만 정밀 검토합니다. `reading_foundations.py`는 검색어를 교과서의 기초 개념으로 확장하고 여러 구절의 공동 설명을 검토합니다. `paper_support.py`는 본문·그림 캡션의 뒷받침 문장을 검토합니다. 추가 질문·설명 검토에는 제한된 low 추론을 요청하며, 최초 D와 빠른 후보 추출은 기존 설정을 유지합니다. 원문 문장에 대한 기존 D/E 분석과 전체 흐름 분석은 별도로 유지합니다. [구조와 실행 경로](docs/architecture.md)를 참고하세요.

## Development

```bash
python -m unittest discover -s tests -p 'test_*.py'
python scripts/audit_publication.py
```

공개 소스에 포함된 테스트는 가상 PDF·모델 응답으로 실행되며 실제 API 키나 원문 교과서가 필요하지 않습니다. 별도의 유료 추론 없이 근거 참조, 상태 구분, 저장·재개와 API 동작을 검사합니다. [개발·테스트 안내](docs/development.md)에 검증 범위를 정리했습니다.

## Examples and evaluation

현재는 같은 Cas9 논문을 생물학·임상간호학·물리학 교재의 일곱 조합으로 진단했습니다. 임상 교재의 유효한 배경을 최종 연결에서 놓치는 문제가 남아 있으며, 색칠 면적·개수로 준비도를 판정하지 않습니다. Test-Enhanced Learning, Cas9, 학습 후 카페인과 기억 연구의 과거 실행 기록도 구분해 보존했습니다. [사례 안내](docs/demo-cases.md)와 [집계 결과](examples/evaluation-summary.json)에는 분석 범위와 실패·미검토 한계를 함께 기록했습니다.

추가 독립 분석에서는 같은 15개 질문에 대해 생물학 단독과 세 교재 조건의 생물학 후보 입력이 동일함을 확인했습니다. 반복 LLM 검토의 최종 채택 결과는 달라졌으며, 교재별 후보 분리와 설명 판정의 재현성은 별개의 문제입니다. 교재색·표시 스위치와 목차·PDF 연결을 검증했지만 학생 효과나 충분한 설명 포착 성능을 입증한 결과는 아닙니다.

원문 PDF, 전체 추출 텍스트, API 원응답과 개인 실행 폴더는 배포하지 않습니다. 각자가 적법하게 확보한 파일로 실행해야 합니다. [자료 범위](docs/data-and-privacy.md)를 확인하세요.

[학부생 시나리오 평가](examples/scenario-evaluation.json)에는 개선된 배치와 여전히 해결되지 않은 복습 과제를 함께 기록했습니다.

## Limitations

- 교과서는 배경지식의 대리 자료입니다. 학생이 실제로 알고 있는지는 측정하지 않습니다.
- 용어 정의나 일반 원리가 논문의 구체적 결과·기전을 설명하는 것은 아닙니다.
- 미검색·미검토·분석 실패와 설명 미확인은 서로 다릅니다. 교과서에 지식이 없다는 증거로 합치지 않습니다.
- PDF 구조화와 모델의 의미 판단에는 오류가 있으며, 현재 사례에는 검토 후 교정이 포함됩니다.
- 검증된 개인 준비도·난이도 점수나 실제 학습 효과를 제공하는 단계는 아닙니다.

## Documentation

| 문서 | 내용 |
| --- | --- |
| [Getting started](docs/getting-started.md) | 설치, 실행, 결과 열기, 문제 해결 |
| [Configuration](docs/configuration.md) | 모델 연결, 자격증명, 저장 위치 |
| [Reading map](docs/reading-map.md) | 내용 영역·문장 호버·설명 범위와 검증 한계 |
| [Architecture](docs/architecture.md) | 분석·API·화면의 연결 |
| [Development](docs/development.md) | 테스트와 변경 절차 |
| [Demo cases](docs/demo-cases.md) | 실제 사례와 평가 한계 |
| [Data and privacy](docs/data-and-privacy.md) | 공개 자료와 로컬 자료의 경계 |
| [Deployment](docs/deployment.md) | 로컬 실행과 서비스 배포 범위 |

## License

프로젝트 자체 코드의 라이선스는 아직 선택하지 않았습니다. MIT 등의 재사용 허용 라이선스를 부여한 상태로 간주하지 마세요. 외부 라이브러리는 [별도 고지](THIRD_PARTY_NOTICES.md)와 각 라이선스를 따릅니다. 기여와 보안 안내는 [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md)에 있습니다.
