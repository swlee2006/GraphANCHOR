# Configuration

## Operating-system credentials

`scripts/department_connection.py`는 macOS Keychain과 Windows Credential Manager를 명시적으로 사용합니다. Linux에서는 이 저장 도구 대신 환경변수를 설정합니다. 평문 keyring으로 자동 전환하지 않습니다.

연결 설정은 `outputs/department_connection/connection.json`에 URL·모델 ID·자격증명 항목 식별자로 저장됩니다. 실제 키는 OS 저장소에 남으며, `run --`으로 실행한 하위 프로세스에 환경변수로 전달됩니다. 로컬 설정과 probe 결과는 Git 제외 대상입니다.

```bash
python scripts/department_connection.py status
python scripts/department_connection.py configure
python scripts/department_connection.py probe
```

API 주소에 키나 비밀번호를 넣지 않습니다. HTTPS를 사용하는 제공자 주소를 입력하세요. HTTP 주소는 도구에서 별도 확인을 요구합니다.

## Environment variables

| 변수 | 역할 |
| --- | --- |
| `OPENAI_BASE_URL` | 사용할 OpenAI 호환 서버의 base URL |
| `OPENAI_API_KEY` | 해당 서버의 키 |
| `OPENAI_MODEL` | 서버가 실제로 제공하는 채팅 모델 ID |
| `GRAPHANCHOR_LLM_BASE_URL` | GraphANCHOR 내부 경로가 읽는 URL 별칭 |
| `GRAPHANCHOR_LLM_API_KEY` | 키 별칭 |
| `GRAPHANCHOR_LLM_MODEL` | 의도한 모델 ID 별칭 |
| `GRAPHANCHOR_QWEN_THINKING` | `server_default` 또는 `disabled` |

OS 연결 도구는 두 이름 계열을 함께 설정합니다. 환경변수로 직접 실행할 때도 같은 값을 맞춥니다. 아래 주소와 모델은 실제 서비스가 아닌 자리표시자입니다.

```bash
export OPENAI_BASE_URL="https://your-model-host.example/v1"
export OPENAI_MODEL="your-chat-model-id"
read -s OPENAI_API_KEY
export OPENAI_API_KEY
export GRAPHANCHOR_LLM_BASE_URL="$OPENAI_BASE_URL"
export GRAPHANCHOR_LLM_MODEL="$OPENAI_MODEL"
export GRAPHANCHOR_LLM_API_KEY="$OPENAI_API_KEY"
export GRAPHANCHOR_QWEN_THINKING="disabled"
python scripts/demo_api.py --port 8765 --proposition-provider topdown --semantic-provider off --thinking-mode disabled
```

`read -s`에서 키를 입력하고 Enter를 누릅니다. 키 자체를 셸 명령이나 Git에 적지 않습니다. 앱이 `.env` 파일을 자동으로 읽는다고 가정하지 마세요.

## Local storage and cache

기본 API 실행 폴더는 `outputs/demo_api_runs/`입니다. 각 실행은 `inputs/`, `analysis/`, `job.json` 등으로 구분됩니다. 문서 흐름·지식 추출·교과서 검토는 별도의 저장 결과와 revision pointer를 사용합니다.

원문·모델·프롬프트·추론 옵션이 달라지면 같은 요청으로 취급하지 않습니다. 모델이 바뀐 전후의 시간과 결과를 통제된 비교로 보고하지 마세요. 성공한 캐시와 원래 응답을 보존하고, 검증되지 않은 근거를 색칠하지 않는 것이 기본 원칙입니다.

## Controlled inference

`--cache-policy off` disables saved inference responses, pair reviews and stage-level report reuse. `exact` permits matching source/model/prompt requests. In both modes deterministic PDF catalogs remain source-bound and reusable. `analysis/execution_protocol.json` records source, code and prompt hashes; original failed attempts remain available. Controlled textbook comparisons separately record their frozen paper-analysis dependency.
