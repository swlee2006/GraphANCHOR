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

## Reproducible evidence evaluation

`python scripts/run_analysis.py --paper PAPER.pdf --textbook BOOK.pdf --output-dir outputs/RUN_ID/analysis --cache-policy off` runs the same pipeline as uploads. Use the configured connection wrapper when credentials are in the OS vault.

Every run saves `analysis/execution_protocol.json`: source hashes, requested model ID, prompt hashes, code hashes, generation settings and cache policy. The served model is checked per request. The provider may change weights behind an unchanged model ID; these records cannot establish a weight-level revision.

`compare_textbooks.py --manifest INPUT.json --paper-run PAPER_RUN --output-root outputs/comparison/web_fixture --cache-policy off` holds one paper extraction and selection fixed while freshly analyzing the chosen books. The manifest contains `paper_title`, a `books` mapping of `{path,title,course}`, and `cases` containing `{name,books,scenario}`. This explicit frozen dependency is recorded separately from inference caches. Deterministic PDF catalogs/indexes can be reused with matching source identity.

`evaluate_reading_evidence.py prepare --manifest RUNS.json --output EVIDENCE.json` accepts an array of `{name,run}` records (optional `snapshot` path for an immutable previous report). It audits positive citations, target locators and saved sentence indices and groups exact duplicate records.

`evaluate_reading_evidence.py judge --input EVIDENCE.json --output JUDGMENTS.json` records fresh content judgments, three judgments on a deterministic sample, Cohen’s κ and a same-model direct-answer comparison using identical excerpts. The two presentation orders must agree for a consistent preference. These are diagnostics with model-family bias, not expert gold or student outcomes.

Optional `factcg --input EVIDENCE.json --judgments JUDGMENTS.json --model-path LOCAL_CHECKPOINT --output FACTS.json` uses FactCG in an isolated environment with PyTorch and Transformers. Pin the model revision separately. Its English entailment score evaluates a logged translation of the explanation; it cannot measure learning usefulness or validate the blue locator. Inspect disagreement and translation errors rather than reporting the thresholded score as accuracy. Research evaluators are never invoked in normal browsing.

Retrieval recall requires independently judged relevance labels. Candidate retention, citation matches and number of explanations are not recall, reading readiness, or evidence of learning benefit. User testing remains necessary.

`refine_background.py --run RUN --phase gaps --cache-policy off` revisits unanswered foundations without rerunning paper extraction. `--phase all` reruns textbook preparation. Prior reports and the paper dependency remain recorded. `recover_native_D.py --run RUN` can publish a separate revision when a stored response's source facts validate after withholding an invalid type mapping; it does not call a model or invent scientific spans.

The direct-answer comparison must supply the same paper context as the structured explanation. `evaluate_reading_evidence.py compare-context --input EVIDENCE.json --previous JUDGMENTS.json --output COMPARISON.json` reruns the identical earlier sample with matched context; the earlier context-omitting comparison is superseded. Each textbook comparison batch is also archived under `comparison_batches/`; root-level manifests/results describe only the latest batch.
