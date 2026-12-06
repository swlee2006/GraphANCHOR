# GraphANCHOR

Explore how textbook background explains a research paper—and where that explanation stops.

교과서를 공부한 학부생이 심화 논문을 읽기 전에 **무엇을 복습하고, 무엇을 논문에서 새로 배워야 하는지** 탐색하는 연구 프로토타입입니다. 논문의 전체 흐름에 교과서의 설명 범위를 겹쳐 보여주고, 선택한 내용의 배경과 PDF 원문을 확인할 수 있습니다.

## Features

- 논문 전체의 인식된 초록·본문을 내용 묶음과 문단 지도로 탐색합니다.
- 문단에서 추출한 지식 조각 사이의 관계와 교과서의 설명 기여를 검토합니다.
- 설명된 구절, 남은 부분, 미검토·분석 실패를 구분합니다.
- 필요한 배경을 펼치고 교과서 목차와 논문·교과서 PDF 위치로 이동합니다.

지식 조각 분석은 내부 방법입니다. 단어가 같다는 이유만으로 설명 관계를 만들거나, 연결 개수를 학생의 준비도 점수로 환산하지 않습니다.

## Reading map

![가상 데이터로 표시한 논문 전체 지도](docs/assets/reading-map-synthetic.png)

위 화면은 상태 구분을 보여주기 위한 **가상 데이터**이며 실제 논문 분석 성과가 아닙니다.

1. 붉은 내용 영역에서 논문 전체 흐름과 파란 지식 조각의 위치를 확인합니다.
2. 영역을 선택하면 문단별 지도로 확대되고, 조각을 선택하면 설명된 구절과 남은 부분을 확인합니다.
3. 교과서 근거·목차·PDF로 이동해 읽기 전에 복습할 배경을 살펴봅니다.

파란 점의 붉은 테두리는 **일부 구절만 설명됨**을 뜻합니다. 회색은 미검토·실패 상태로, 지식 부족으로 판정하지 않습니다. 영역 면적·점 개수·거리를 개인 준비도 백분율로 환산하지 않습니다. [시각화의 의미와 한계](docs/reading-map.md)를 참고하세요.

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
    P[논문 PDF] --> S[문서 구조·전체 문단]
    S --> D[지식 조각 추출]
    D --> Q[배경 요구 구성]
    T[교과서 PDF] --> R[목차·색인·용어·본문 검색]
    Q --> R
    R --> E[설명 기여·한계 검토]
    D --> G[논문 전체 흐름]
    E --> G
    G --> V[배경 펼치기·교과서 지도·PDF]
```

FastAPI가 분석과 저장 결과 API를 제공하며, 프런트엔드는 JavaScript와 Cytoscape.js를 사용합니다. 여러 내용의 배경 검색과 교과서 문단 분석은 문서 단위로 공유합니다. [구조와 실행 경로](docs/architecture.md)를 참고하세요.

## Development

```bash
python -m unittest discover -s tests -p 'test_*.py'
python scripts/audit_publication.py
```

공개 소스에 포함된 테스트는 가상 PDF·모델 응답으로 실행되며 실제 API 키나 원문 교과서가 필요하지 않습니다. 별도의 유료 추론 없이 근거 참조, 상태 구분, 저장·재개와 API 동작을 검사합니다. [개발·테스트 안내](docs/development.md)에 검증 범위를 정리했습니다.

## Examples and evaluation

Test-Enhanced Learning, Cas9, 학습 후 카페인과 기억 연구를 실제 사례로 실행했습니다. [사례 안내](docs/demo-cases.md)와 [집계 결과](examples/evaluation-summary.json)에는 분석 범위와 실패·미검토 한계를 함께 기록했습니다.

원문 PDF, 전체 추출 텍스트, API 원응답과 개인 실행 폴더는 배포하지 않습니다. 각자가 적법하게 확보한 파일로 실행해야 합니다. [자료 범위](docs/data-and-privacy.md)를 확인하세요.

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
| [Reading map](docs/reading-map.md) | 색·영역·관계·확대와 검증 한계 |
| [Architecture](docs/architecture.md) | 분석·API·화면의 연결 |
| [Development](docs/development.md) | 테스트와 변경 절차 |
| [Demo cases](docs/demo-cases.md) | 실제 사례와 평가 한계 |
| [Data and privacy](docs/data-and-privacy.md) | 공개 자료와 로컬 자료의 경계 |
| [Deployment](docs/deployment.md) | 로컬 실행과 서비스 배포 범위 |

## License

프로젝트 자체 코드의 라이선스는 아직 선택하지 않았습니다. MIT 등의 재사용 허용 라이선스를 부여한 상태로 간주하지 마세요. 외부 라이브러리는 [별도 고지](THIRD_PARTY_NOTICES.md)와 각 라이선스를 따릅니다. 기여와 보안 안내는 [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md)에 있습니다.
