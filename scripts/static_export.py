"""Freeze a finished run's reading map into one static graph.json; reads saved analysis only, never calls a model.

Adapter over the same functions GET /api/runs/{id}/event-graph?mode=concepts uses. The
ranking, reviewed relations and background layer are written as node/edge attributes so a
viewer only draws and filters; it needs no server, engine or source PDF.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORMAT = "graphanchor-static-graph"
FORMAT_VERSION = 1


def _revision(analysis, pointer, fallback):
    # Same pointer rules as demo_api.event_folder/proposition_folder.
    file = analysis/pointer
    if not file.is_file():
        return analysis/fallback
    folder = (analysis/json.loads(file.read_text(encoding="utf-8"))["directory"]).resolve()
    if not folder.is_relative_to(analysis.resolve()):
        raise ValueError(f"Invalid revision in {pointer}")
    return folder


def load(run):
    """Read a finished run folder (outputs/demo_api_runs/<run_id>) into projection inputs."""
    from event_graph import read_events
    from proposition_pipeline import read_result
    from proposition_highlights import rank_for_views
    from paper_abstract import extract_abstract
    from background_requirements import read_report as read_background
    from reading_questions import read_report as read_questions
    from background_claim_relations import effective_review, reviewed_result
    from paper_claim_relations import read_report as read_paper_relations
    from prepared_background import read_prepared

    run = Path(run).resolve()
    analysis = run/"analysis"
    status = analysis/"pipeline_status.json"
    if not status.is_file() or json.loads(status.read_text(encoding="utf-8"))["status"] != "complete":
        raise ValueError("KG generation is not complete")
    bundle = analysis/"bundle"
    events = _revision(analysis, "events_current.json", "events")
    claims = events/"claim_propositions"
    propositions = claims if (analysis/"events_current.json").is_file() and (claims/"manifest.json").is_file() \
        else _revision(analysis, "propositions_current.json", "propositions")
    if not (events/"manifest.json").is_file():
        raise ValueError("Event analysis has not been generated")
    paper = run/"inputs/paper.pdf"
    if not paper.is_file():
        raise ValueError("inputs/paper.pdf is needed once to rank core sentences")

    result = read_events(bundle, propositions, events)
    ranking = rank_for_views(read_result(bundle, propositions)["propositions"], result,
                             extract_abstract(paper), paper_path=paper)
    background = read_background(analysis, result)
    relations = effective_review(analysis, result, background)
    if relations:
        result = reviewed_result(result, relations)
    return dict(result=result, ranking=ranking, background=background, relations=relations,
                questions=read_questions(analysis, result), paper_relations=read_paper_relations(run),
                prepared=read_prepared(run).get("requirements", []))


def _prepared_evidence(claims, requirements):
    claims_by_id = {claim["proposition_id"]: claim for claim in claims}
    evidence = {}
    for row in requirements:
        if row.get("status") not in {"confirmed", "partial"} or row.get("not_for_preparation"):
            continue
        claim = claims_by_id.get(row.get("target"))
        anchor = row.get("anchor")
        if not claim or not anchor or anchor not in claim["quote"]:
            continue
        spans = row.get("graph_spans") or [row.get("target_span")]
        scopes = [span for span in spans if span and span in claim["quote"]]
        sources = []
        for source in row.get("sources") or [row.get("source")]:
            if not source or not source.get("quote"):
                continue
            book = source.get("textbook") or {}
            sources.append(dict(quote=source["quote"], book=book.get("title"),
                                page=book.get("page") or source.get("pdf_page"),
                                heading=source.get("heading_path") or []))
        if sources:
            evidence.setdefault(claim["event_id"], []).append(
                dict(question=row.get("question"), status=row["status"], spans=scopes, sources=sources))
    return evidence


def freeze(result, ranking, background=None, relations=None, questions=None, paper_relations=None, meta=None, prepared=None):
    """Project once at the default scope and once with all reviewed background open; mark layers."""
    from reading_scope import project_reading
    from paper_claim_relations import project as project_paper_relations

    core = project_reading(result, ranking, background, depth=0, relation_review=relations)
    full = project_reading(result, ranking, background, depth=1, relation_review=relations)
    if [c["event_id"] for c in core["claims"]] != [c["event_id"] for c in full["claims"]]:
        raise ValueError("Core sentences differ between scopes; the frozen graph would be inconsistent")
    shown = {x["id"] for x in core["nodes"] + core["edges"]}
    claim_of = {eid: c["number"] for c in full["claims"] for eid in c["member_event_ids"]}

    def mark(item):
        return dict(item, layer="core" if item["id"] in shown else "background",
                    **({"claim_number": claim_of[item["id"]]} if item["id"] in claim_of else {}))

    return dict(format=FORMAT, format_version=FORMAT_VERSION, meta=meta or {},
                nodes=[mark(n) for n in full["nodes"]], edges=[mark(e) for e in full["edges"]],
                claims=full["claims"], background_paths=full["paths"],
                paper_relations=project_paper_relations(paper_relations or {}, full["claims"]),
                reading_questions=questions or None,
                textbook_evidence=_prepared_evidence(full["claims"], prepared or []))


def _meta(run):
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    job = Path(run)/"job.json"
    job = json.loads(job.read_text(encoding="utf-8")) if job.is_file() else {}
    return dict(run_id=job.get("run_id", Path(run).name), paper_name=job.get("paper_name"),
                textbook_name=job.get("textbook_name"), code_commit=commit or None,
                exported_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                policy="frozen display projection; no model call; colored area is not a readiness score")


def verify(run, graph):
    """Compare frozen core sentences with the live API handler on the same run."""
    from fastapi.testclient import TestClient
    from demo_api import create_app
    run = Path(run).resolve()
    response = TestClient(create_app(run.parent)).get(
        f"/api/runs/{run.name}/event-graph", params=dict(mode="concepts", depth=0))
    response.raise_for_status()
    live = [c["event_id"] for c in response.json()["claims"]]
    frozen = [c["event_id"] for c in graph["claims"]]
    if live != frozen:
        raise SystemExit(f"Mismatch with API: live {live} vs frozen {frozen}")
    print(f"verified: {len(frozen)} core sentences match the API")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="finished run folder, e.g. outputs/demo_api_runs/<run_id>")
    parser.add_argument("--out", type=Path, required=True, help="folder for graph.json and the static viewer, e.g. outputs/static/<name> (git-ignored)")
    parser.add_argument("--verify", action="store_true", help="also compare with the API handler (needs fastapi)")
    args = parser.parse_args()
    try:
        graph = freeze(**load(args.run), meta=_meta(args.run))
    except ValueError as exc:
        raise SystemExit(f"cannot export {args.run}: {exc}")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out/"graph.json").write_text(json.dumps(graph, ensure_ascii=False), encoding="utf-8")
    shutil.copy2(ROOT/"web/static/index.html", args.out/"index.html")
    (args.out/"vendor").mkdir(exist_ok=True)
    # Redistribution keeps each library's license notice next to it.
    for name in ("cytoscape.min.js", "cytoscape.LICENSE", "dagre.min.js", "dagre.LICENSE", "dagre.min.js.LEGAL.txt"):
        shutil.copy2(ROOT/"web/demo/vendor"/name, args.out/"vendor"/name)
    print(f"wrote {args.out/'graph.json'}: {len(graph['nodes'])} nodes, {len(graph['edges'])} edges, "
          f"{len(graph['claims'])} core sentences")
    if args.verify:
        verify(args.run, graph)


if __name__ == "__main__":
    main()
