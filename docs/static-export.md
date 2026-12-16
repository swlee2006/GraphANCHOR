# Static export

분석이 끝난 실행 결과를 `graph.json` 한 파일과 정적 뷰어로 고정합니다. 서버, 모델 연결, 원본 PDF 없이 읽기 지도를 열 수 있고, 정적 호스팅에 그대로 올릴 수 있습니다.

## 왜 별도 내보내기가 필요한가

분석 결과는 run 폴더에 저장된 뒤 바뀌지 않습니다. 화면에서 문장을 고르거나 배경을 펼쳐도 분석은 다시 실행되지 않습니다. 화면은 저장된 그래프를 걸러서 보여줄 뿐입니다.

그런데 화면에 그리는 읽기 지도는 디스크에 완성된 형태로 저장되어 있지 않습니다. `GET /api/runs/{id}/event-graph?mode=concepts` 핸들러가 요청마다 아래 재료를 조립합니다.

| 재료 | 저장 위치 |
| --- | --- |
| 지식 조각·개념 그래프 | `analysis/events*/events.json`, `concepts.json`, `relations.json` |
| 핵심 문장 순위 | **저장되지 않음**. 요청마다 `rank_for_views`가 `inputs/paper.pdf` 초록을 읽어 계산 |
| 검토된 교과서 배경 연결 | `background_claim_relations` / `reading_questions` 리포트 |
| 논문 문장 사이 관계 | `analysis/paper_claim_relations/report.json` |

`scripts/static_export.py`는 이 조립을 한 번만 실행하고, 그 결과를 노드와 엣지의 속성으로 굳혀 저장합니다. 그래서 뷰어는 그리기와 필터만 하면 됩니다.

- 문장 선택: 핵심 문장 노드에 `claim_number` 속성이 붙습니다.
- 배경 펼치기: 모든 노드·엣지에 `layer`(`core` 또는 `background`) 속성이 붙습니다.
- 주변 노드 골라내기: 뷰어에서 그래프 이웃을 조회합니다.

기존 분석·API·화면 코드는 바꾸지 않습니다. 내보내기는 API 핸들러와 같은 함수를 직접 부르는 어댑터입니다.

## 사용법

```bash
python scripts/static_export.py outputs/demo_api_runs/<run_id> --out outputs/static/<name> --verify
cd outputs/static/<name> && python -m http.server 8000
```

- `<run_id>` 폴더는 분석이 끝난 상태여야 합니다(`analysis/pipeline_status.json`의 status가 `complete`).
- 핵심 문장 순위를 계산하려면 `inputs/paper.pdf`가 **내보낼 때 한 번** 필요합니다. 내보낸 뒤에는 필요 없습니다.
- `--verify`는 같은 run에 대해 API 핸들러가 고른 핵심 문장과 내보낸 결과가 같은지 비교합니다(fastapi 필요).
- 브라우저는 `file://`로 연 페이지의 `fetch`를 막기 때문에 로컬에서는 간단한 HTTP 서버로 엽니다. 정적 호스팅에서는 폴더를 그대로 올리면 됩니다.

출력 폴더:

```
outputs/static/<name>/
  graph.json          # 고정된 읽기 지도
  index.html          # web/static/index.html 사본
  vendor/             # cytoscape, dagre 사본과 라이선스 고지(재배포 시 함께 유지)
```

## graph.json 형식

```jsonc
{
  "format": "graphanchor-static-graph",
  "format_version": 1,
  "meta": { "run_id", "paper_name", "textbook_name", "code_commit", "exported_at", "policy" },
  "nodes": [ { "id", "kind": "event|concept", "label", "source": "paper|base", "layer": "core|background", "claim_number"? , ... } ],
  "edges": [ { "id", "source", "target", "kind", "layer": "core|background", ... } ],
  "claims": [ { "event_id", "number", "quote", "short_label", "member_event_ids", "selection_basis", ... } ],
  "background_paths": [ ... ],     // 검토된 교과서 배경 연결과 교과서 인용(k_text)
  "paper_relations": { ... },      // 핵심 문장 사이 관계
  "reading_questions": { ... },    // 읽기 질문 리포트, 없으면 null
  "textbook_evidence": { ... }      // 핵심 문장별 검토된 교재 근거와 원문 위치
}
```

노드·엣지의 나머지 필드는 API 응답의 필드를 그대로 유지합니다. 노드의 `source`는 엣지 끝점이 아니라 출처(논문 `paper`, 교과서 `base`)입니다.

- `layer: core`는 기본 화면(배경을 펼치지 않은 상태)에 보이는 요소입니다.
- `layer: background`는 모든 검토된 배경을 펼쳤을 때 추가되는 요소입니다.
- 핵심 문장 개수는 앱의 기본값(초록 문장 수 또는 권장 개수)을 따릅니다.

## 한계

- 고정 시점의 결과입니다. 내보낸 뒤 앱에서 질문 분석이나 배경 확장을 추가로 실행했다면 다시 내보내야 합니다.
- 읽기 질문 중 아직 분석하지 않은 질문은 답변 없이 남습니다. 공개 전에 필요한 질문을 앱에서 먼저 분석하세요.
- 핵심 문장을 선택하고 교과서 배경을 켜면, 현재 데모의 검토된 원문 인용과 목차·페이지를 볼 수 있습니다.
- 뷰어는 단순화한 화면입니다. 핵심 문장 영역(canvas), 교재 표지색 오버레이, PDF 원문 강조, Base/Paper 비교는 포함하지 않습니다.
- 순위는 내보낼 때의 코드로 계산됩니다. `meta.code_commit`으로 어떤 코드가 만든 결과인지 확인할 수 있습니다.

## 공개 전 확인

`graph.json`에는 논문 원문 문장과 교과서 원문 인용(`background_paths[].k_text`, `reading_questions`, `textbook_evidence`)이 들어 있습니다. 공개 호스팅에 올리기 전에 [자료 범위](data-and-privacy.md)에 따라 재배포가 가능한지 확인하고, 필요하면 인용을 제거한 뒤 올리세요.
