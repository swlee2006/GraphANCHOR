# Development and testing

## Local checks

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -p 'test_*.py'
python scripts/audit_publication.py
git diff --check
```

공개 소스의 테스트는 전체 문단 포함, 근거 구절·참조 검사, 설명 범위, 실패와 미검토 구분, API, 캐시·재개와 자격증명 처리 등을 다룹니다. 실제 키·논문·교과서를 CI에 제공하지 않습니다. 유료 추론도 실행하지 않습니다.

이 저장소에는 제품 경로에 필요한 테스트를 포함합니다. 과거 비공개 코퍼스·실행 결과가 있어야 동작하는 연구 테스트는 공개 테스트 모음에 포함하지 않습니다. 원본 연구 저장소 전체 테스트가 통과했다는 뜻은 아닙니다.

## Browser checks

브라우저 점검은 선택 사항입니다.

```bash
python -m pip install -r requirements-dev.txt
python tests/verify_paper_readiness_browser.py --url "http://127.0.0.1:8765/kg?run=YOUR_LOCAL_RUN_ID" --chrome "/path/to/your/chrome"
```

이 스크립트는 명제 지도와 설명 범위 API 응답을 명시적 가상 데이터로 대체해 문장 호버·클릭·확대, 공유 개념의 색 전파 방지와 모바일 표시를 확인합니다. 실제 문서 분석이나 학습 효과 평가가 아닙니다. `--chrome`에는 본인의 Chrome 실행 파일 경로를 지정합니다.

`scripts/inspect_readiness_real_cases.py`는 준비된 실제 사례의 저장 결과에서 원문·목차 이동을 확인하는 별도 도구입니다. 필요한 로컬 입력과 실행 폴더가 있어야 합니다. 프로그램이 특정 ID를 알고 선택하므로 초보 사용자의 발견 가능성을 측정한 실험으로 보고하지 않습니다.

## Model or retrieval changes

모델·프롬프트·검색·표시 규칙을 바꾸면 다음을 구분해 기록합니다.

- 정확성: 출처 구간과 조건, 부정·불확실성, 설명 범위가 유지되는가.
- 교과서 연결: 용어 일치가 아닌 실제 설명 기여가 있는가.
- 학부생 활용성: 흐름 확인, 필요한 복습, 원문 확인을 지원하는가.
- 시간: 최초 추론, 재시도, 캐시 재사용, 저장 결과 열기를 구분했는가.

직접 교정한 예시에는 교정 사실과 원래 모델 결과를 함께 남깁니다. 성공한 사례만으로 자동 정확도나 개인 준비도를 주장하지 않습니다.

## CI

GitHub Actions는 Python 3.10·3.11에서 설치와 공개 테스트를 실행하고 비밀정보 패턴을 검사합니다. API 키를 워크플로에 등록할 필요가 없습니다. 브라우저 실사례·유료 추론·실제 학생 평가는 CI 범위 밖입니다.

저장된 실사례의 검색을 비교할 때는 원본을 다른 폴더로 복제하는 `scripts/refine_map_retrieval.py`를 사용합니다. `--source-root`와 별도의 `--output-root`가 필요하며 본인 모델 서버 연결이 있어야 합니다. `scripts/evaluate_reading_scenarios.py --before-url ... --after-url ...`는 문장의 실제 표시 텍스트로 선택해 이전/변경 화면, 근거 도달과 12개 확장 지도까지 기록합니다. 실제 학생의 수행 성공률로 보고하지 마세요.
