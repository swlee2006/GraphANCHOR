# Getting started

## Requirements

- Python 3.11. 기존 실험 환경은 Python 3.10으로 재현할 수 있습니다.
- 본인이 이용할 수 있는 OpenAI 호환 채팅 모델 서버와 자격증명.
- 적법하게 확보한 텍스트 기반 논문 PDF와 교과서 PDF.

PDF 그림·표·수식이나 스캔 문서의 의미를 완전히 읽는 OCR 파이프라인은 아닙니다. 배운 교재를 책장에 먼저 등록해 두면, 논문을 넣을 때 비교할 교재들을 선택할 수 있습니다. 교재의 수록 내용이 개인의 실제 이해도를 뜻하지는 않습니다.

## Installation

macOS·Linux:

```bash
git clone https://github.com/swlee2006/GraphANCHOR.git
cd GraphANCHOR
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Windows PowerShell:

```powershell
git clone https://github.com/swlee2006/GraphANCHOR.git
cd GraphANCHOR
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

운영체제 사이에서 가상환경을 복사하지 말고 각각 만듭니다. `requirements.txt`가 API·추출·연결 도구의 요구사항을 함께 설치합니다.

## Model connection and server

macOS·Windows에서는 다음 명령을 **본인의 대화형 터미널**에서 실행합니다.

```bash
python scripts/department_connection.py configure
python scripts/department_connection.py probe
python scripts/department_connection.py run -- scripts/demo_api.py --port 8765 --proposition-provider topdown --semantic-provider off --thinking-mode disabled
```

설정 시 실제 API base URL, 숨김 입력으로 키, 서버가 제공하는 정확한 채팅 모델 ID를 입력합니다. 내장된 공용 Qwen 서버나 API 키는 없습니다. `probe`는 짧은 실제 요청을 보내므로 서버의 사용량 정책이 적용됩니다.

브라우저에서 [http://127.0.0.1:8765/kg](http://127.0.0.1:8765/kg)를 엽니다. 새 분석에서 PDF를 업로드하고, 완료되면 흐름의 내용을 선택해 배경과 원문을 확인합니다. 모델 연결 없이 저장 결과의 화면을 여는 것은 가능하지만 새 추론은 할 수 없습니다.

Linux에서는 [환경변수 방식](configuration.md#environment-variables)을 사용합니다.

## Existing runs

저장소에는 개인 실행 결과가 포함되어 있지 않습니다. 로컬에 유효한 결과가 있으면 실행 폴더들이 모인 상위 경로를 지정합니다.

```bash
python scripts/department_connection.py run -- scripts/demo_api.py --port 8765 --run-root outputs/my_runs --proposition-provider topdown --semantic-provider off --thinking-mode disabled
```

결과 복사 시 입력 PDF, 분석 폴더와 revision pointer를 함께 보존합니다. 외부 경로만 남은 부분 복사로는 원문 연결이 동작하지 않을 수 있습니다.

## Troubleshooting

| 증상 | 확인할 내용 |
| --- | --- |
| `No module named uvicorn` | 활성화한 환경에서 `python -m pip install -r requirements.txt` 실행 |
| spaCy 모델을 찾지 못함 | 같은 Python 환경에 요구사항 설치가 완료됐는지 확인 |
| `Model not found` | 서버 모델 목록과 설정된 정확한 ID 대조 후 `configure` 재실행 |
| 게이트웨이 연결 실패 | 키 오류와 추론 서버 장애를 구분하고 제공자에게 서버 상태 확인 |
| 문단·근거가 미확인 | 원문 추출·모델 검증·검토 범위를 확인. 교과서 부재로 해석하지 않음 |
| 원문 링크가 열리지 않음 | 실행 폴더에 원래 PDF가 있고 파일 정체성이 일치하는지 확인 |

오류를 공유할 때 키·인증 헤더·전체 원문 대신 민감한 내용을 제거한 오류 종류와 최소 재현 예시를 사용하세요.
