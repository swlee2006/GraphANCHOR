"""Whole-paper inventory and conservative projections of reviewed textbook support.

GET projections never call a model. Generated flow labels are a separate, source-bound
layer; a missing extraction, missing relation or stale review is never textbook absence.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path

from kg_bundle import digest, uid
from stable_qwen import fingerprint

VERSION = "paper_readiness_v1"
STATUSES = {"covered": "설명 확인", "partial": "일부 설명", "unconfirmed": "설명 미확인",
            "pending": "미검토", "failed": "분석 실패"}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def revision(analysis, pointer, default):
    analysis = Path(analysis).resolve()
    path = analysis / pointer
    target = (analysis / (read(path)["directory"] if path.is_file() else default)).resolve()
    if not target.is_relative_to(analysis) or target == analysis:
        raise ValueError("Invalid analysis revision")
    return target


@lru_cache(maxsize=6)
def _structure(path, sha256):
    from paper_structure import structure_paper
    from run_demo_pipeline import extract_blocks
    blocks, blank = extract_blocks(Path(path))
    return dict(structure_paper(Path(path), blocks), blank_pages=blank)


def inventory(run):
    """Account for every recognized abstract/body paragraph, including unselected D."""
    from background_requirements import units_from_D
    from event_graph import read_events
    run = Path(run).resolve()
    analysis = run / "analysis"
    pdf = run / "inputs/paper.pdf"
    if not pdf.is_file() or not pdf.resolve().is_relative_to(run):
        raise ValueError("Paper PDF is unavailable")
    pdf_hash = digest(pdf)
    structure = _structure(str(pdf), pdf_hash)
    from paper_figures import inventory as figure_inventory
    figures=figure_inventory(structure,pdf_hash)
    result = dict(events=[], concepts=[], relations=[])
    raw = revision(analysis, "propositions_current.json", "propositions")
    folder = revision(analysis, "events_current.json", "events")
    bundle = analysis / "bundle"
    metadata = read(bundle / "run_manifest.json").get("metadata", {}) if (bundle / "run_manifest.json").is_file() else {}
    textbook = run / "inputs/textbook.pdf"
    textbook_valid = (textbook.is_file() and textbook.resolve().is_relative_to(run)
                      and (not metadata.get("textbook_sha256") or metadata["textbook_sha256"] == digest(textbook)))
    original = read(raw / "propositions.json") if (raw / "propositions.json").is_file() else []
    if original and (raw / "manifest.json").is_file():
        expected_units = read(raw / "manifest.json").get("files", {}).get("propositions.json")
        if expected_units and digest(raw / "propositions.json") != expected_units:
            raise ValueError("Corrupt source paragraph inventory")
    if (folder / "manifest.json").is_file():
        expected = metadata.get("paper_sha256")
        if expected and expected != pdf_hash:
            raise ValueError("Paper PDF differs from the analyzed source")
        event_raw = folder / "claim_propositions" if (folder / "claim_propositions/manifest.json").is_file() else raw
        result = read_events(bundle, event_raw, folder)
    all_units = units_from_D(result)
    units = {k: v for k, v in all_units.items() if v["source"] == "paper"}
    originals = {p["proposition_id"]: p for p in original if p["source"] == "paper"}
    records = read(folder / "inputs.json") if (folder / "inputs.json").is_file() else []
    records = {p["id"]: p for p in records if p["source"] == "paper"}
    audits = read(folder / "audit.json") if (folder / "audit.json").is_file() else []
    audit = {p["proposition_id"]: p["status"] for p in audits}
    event_lookup = {e["event_id"]: e for e in result["events"]}
    by_block = defaultdict(list)
    for unit in units.values():
        parent = originals.get(unit["parent_id"], records.get(unit["parent_id"], {}))
        block = parent.get("unit_id")
        if not block:
            first = event_lookup[unit["event_ids"][0]]
            block = first.get("unit_id")
        by_block[block].append(unit["id"])
    paragraphs, sections, seen_units = [], [], set()
    current_path = None
    for block in structure["paragraphs"]:
        if block.get("section_role") not in {"body", "abstract"}:
            continue
        path = ["초록"] if block["section_role"] == "abstract" else block.get("heading_path") or ["본문"]
        if path != current_path:
            current_path = path
            sections.append(dict(id=uid("readiness_section", pdf_hash, len(sections), path),
                                 title=" → ".join(path), paragraph_ids=[]))
        members = sorted(by_block.get(block["unit_id"], []), key=lambda k: (
            event_lookup[units[k]["event_ids"][0]].get("parent_start_char", 0), k))
        seen_units.update(members)
        parent_ids = [p["proposition_id"] for p in originals.values() if p.get("unit_id") == block["unit_id"]]
        parent_ids += [k for k, p in records.items() if p.get("unit_id") == block["unit_id"]]
        statuses = [audit[k] for k in set(parent_ids) if k in audit]
        extraction = "analyzed" if members else "no_units" if statuses and all(s in {"valid", "valid_empty"} for s in statuses) else "failed" if statuses else "pending"
        paragraph = dict(id=uid("readiness_paragraph", pdf_hash, block["unit_id"]),
                         unit_id=block["unit_id"], section_id=sections[-1]["id"],
                         pdf_page=block["page_1_based"] , quote=block["text"],
                         knowledge_ids=members, extraction=extraction, order=len(paragraphs))
        paragraphs.append(paragraph)
        sections[-1]["paragraph_ids"].append(paragraph["id"])
    # Unmatched D is visible, not silently discarded or attached by keyword overlap.
    unmatched = set(units) - seen_units
    if unmatched:
        section = dict(id=uid("readiness_section", pdf_hash, "unmapped"), title="문단 위치 미확인", paragraph_ids=[])
        sections.append(section)
        for k in sorted(unmatched):
            u = units[k]
            p = dict(id=uid("readiness_paragraph", pdf_hash, k), unit_id=None,
                     section_id=section["id"], pdf_page=u.get("pdf_page"), quote=u["quote"],
                     knowledge_ids=[k], extraction="analyzed", order=len(paragraphs), location_status="unmapped")
            paragraphs.append(p)
            section["paragraph_ids"].append(p["id"])
    source_key = fingerprint(dict(version=VERSION, pdf=pdf_hash, paragraphs=paragraphs, units=units))
    return dict(version=VERSION, source_key=source_key, title=structure["title"] or pdf.stem,
                sections=sections, paragraphs=paragraphs, units=units, result=result,
                blank_pages=structure["blank_pages"], textbook_valid=textbook_valid,figures=figures,
                excluded_roles=dict(Counter(b.get("section_role", "unknown") for b in structure["paragraphs"]
                                            if b.get("section_role") not in {"body", "abstract"})))


def aggregate(statuses):
    """All descendants contribute. Never turn a partly reviewed group solid blue."""
    values = list(statuses)
    if not values:
        return "pending"
    if all(s == "covered" for s in values):
        return "covered"
    if any(s in {"covered", "partial"} for s in values):
        return "partial"
    if "failed" in values:
        return "failed"
    if "pending" in values:
        return "pending"
    return "unconfirmed"


def coverage_for(unit, goal):
    """Positive color requires scoped, source-grounded evidence, not saved labels."""
    coverage = (goal or {}).get("coverage")
    if not coverage or coverage.get("status") == "not_reviewed":
        return dict(status="pending", covered=[], uncovered=[], answers=[])
    covered, uncovered = deepcopy(coverage.get("covered", [])), deepcopy(coverage.get("uncovered", []))
    for row in covered + uncovered:
        if any(not part.get("text") or part["text"] not in unit["quote"] for part in row.get("target_parts", [])):
            return dict(status="pending", covered=[], uncovered=[], answers=[], reason="stale_target_parts")
    valid = []
    answers = [a for q in (goal or {}).get("questions", []) for a in q.get("answers", [])]
    for row in covered:
        answer = next((a for a in answers if a.get("unit", {}).get("id") == row.get("unit_id")
                       and a["unit"].get("source") == "base"), None)
        frame_ids = {f["event_id"] for f in (answer or {}).get("unit", {}).get("frames", [])}
        if (row.get("scope") in {"same_scope", "general_principle"} and row.get("target_parts")
                and row.get("background_event_ids") and set(row["background_event_ids"]) <= frame_ids):
            valid.append(row)
    unknown = any(r.get("reason") in {"not_assessed", "insufficient_context"} for r in uncovered)
    # A definition of an argument never covers an assertion's relation as a whole.
    fully_explained = valid and not uncovered and not any(r.get("limitation") for r in valid)
    relation_explained=False
    for row in valid:
        if not any(p.get('role')=='assertion_relation' for p in row['target_parts']):continue
        answer=next((a for a in answers if a.get('unit',{}).get('id')==row['unit_id']),{})
        selected=[f for f in answer.get('unit',{}).get('frames',[]) if f['event_id'] in row['background_event_ids']]
        selected_types={t for f in selected for t in f.get('types',[])}
        if row.get('function')!='defines_term' and selected_types-{'definition'}:relation_explained=True
        if row.get('function')=='defines_term' and set(unit.get('types',[]))=={'definition'} and 'definition' in selected_types:
            relation_explained=True
    status = ("covered" if fully_explained and relation_explained else "partial") if valid else "pending" if unknown or coverage.get("status") != "unanswered" else "unconfirmed"
    return dict(status=status, covered=valid, uncovered=uncovered,
                answers=[a for a in answers if a.get("unit", {}).get("source") == "base"])


def retrieval_review_state(run):
    for name in ['retrieval_refinement_v3','retrieval_refinement']:
        path=Path(run)/'analysis'/name/'complete.json'
        if not path.is_file():continue
        summary=read(path);coverage=(summary.get('retrieval') or {}).get('coverage',{})
        statuses=coverage.get('D_statuses',{});failed=sum(v for k,v in statuses.items() if k!='valid')
        pending=len(summary.get('incomplete_supplement_targets',[]))
        return dict(status='partial' if failed or pending or summary.get('E_validation_errors') else 'complete',
                    failed_new_passages=failed,pending_extra_reviews=pending,
                    policy='supplemental failures are uncertainty, not textbook absence')
    return None


def snapshot(run):
    from shared_textbook_background import read_report
    from document_flow import read_flow
    inv = inventory(run)
    report = read_report(Path(run) / "analysis", inv["result"]) if inv.get("textbook_valid", True) else None
    goals = {g["target"]["id"]: g for g in (report or {}).get("goals", [])}
    flow, flow_state = read_flow(run, inv)
    summaries = {p["id"]: p for p in flow.get("paragraphs", [])}
    allowed = set(inv["result"].get("explanation_plan", {}).get("paper_event_ids", []))
    eligible = {e["event_id"] for e in inv["result"]["events"] if e.get("display_eligible")
                and (not allowed or e["event_id"] in allowed)}
    knowledge = [dict(u, coverage=coverage_for(u, goals.get(k)),
                      background_review_completed=bool(goals.get(k) and (goals[k]["coverage"]["status"]!="not_reviewed" or goals[k]["coverage"].get("review_completed"))),
                      explorer_event_id=next((eid for eid in u["event_ids"] if eid in eligible), None))
                 for k, u in inv["units"].items()]
    from prepared_background import read_prepared
    prepared = read_prepared(run) if inv.get("textbook_valid", False) else {}
    from paper_support import read_support
    supporting = read_support(run, inv)
    for unit in knowledge:
        unit["preparation"] = [r for r in prepared.get("requirements", []) if r["target"] == unit["id"]]
        unit["supporting_sentences"] = [r for r in supporting.get("links", []) if r["target"] == unit["id"]]
    from paper_figures import attach as attach_figures
    figures=attach_figures(inv.get('figures',[]),knowledge)
    by_id = {u["id"]: u for u in knowledge}
    paragraphs = []
    for p in inv["paragraphs"]:
        members = [by_id[k] for k in p["knowledge_ids"]]
        status = "failed" if p["extraction"] == "failed" else aggregate(u["coverage"]["status"] for u in members)
        label = summaries.get(p["id"], {})
        paragraphs.append(dict(p, title=label.get("title") or f"문단 {p['order'] + 1}",
                               summary=label.get("summary"), summary_status="generated" if label else "pending",
                               coverage_status=status, status_counts=dict(Counter(u["coverage"]["status"] for u in members))))
    nodes = {p["id"]: p for p in paragraphs}
    section_labels = {s["id"]: s for s in flow.get("sections", [])}
    groups=flow.get("groups",[])
    expected=[p["id"] for p in paragraphs]
    if groups and [pid for g in groups for pid in g["paragraph_ids"]]!=expected:
        raise ValueError("Flow grouping does not cover the source inventory")
    source_sections={s["id"]:s["title"] for s in inv["sections"]}
    if groups:
        sections=[dict(g,source_title=" · ".join(dict.fromkeys(source_sections[nodes[pid]["section_id"]] for pid in g["paragraph_ids"])),
                       coverage_status=aggregate(nodes[k]["coverage_status"] for k in g["paragraph_ids"]),
                       status_counts=dict(Counter(nodes[k]["coverage_status"] for k in g["paragraph_ids"]))) for g in groups]
        for g in groups:
            for pid in g["paragraph_ids"]:nodes[pid]["section_id"]=g["id"]
    else:
        sections = [dict(s, source_title=s["title"], title=section_labels.get(s["id"], {}).get("title", s["title"]),
                     summary=section_labels.get(s["id"], {}).get("summary"),
                     coverage_status=aggregate(nodes[k]["coverage_status"] for k in s["paragraph_ids"]),
                     status_counts=dict(Counter(nodes[k]["coverage_status"] for k in s["paragraph_ids"]))) for s in inv["sections"]]
    edge_reviews = flow.get("edge_reviews", {}) if inv.get("textbook_valid", True) else {}
    relations = [dict(e, coverage=edge_reviews.get(e["id"], dict(status="pending", explanations=[])))
                 for e in flow.get("relations", [])]
    return dict(version=VERSION, status="complete" if flow_state == "complete" else "partial" if flow else "outline",
                source_key=inv["source_key"], title=inv["title"], sections=sections, paragraphs=paragraphs,
                knowledge=knowledge, figures=figures,preparation=dict(counts=prepared.get("counts", {}), policy=prepared.get("policy")), relations=relations, flow_status=flow_state,retrieval_review=retrieval_review_state(run),
                analysis=dict(paragraphs=len(paragraphs), extraction=dict(Counter(p["extraction"] for p in paragraphs)),
                              summarized=len(summaries), knowledge_units=len(knowledge),
                              background_reviewed=sum(u["coverage"]["status"] not in {"pending", "failed"} for u in knowledge),
                              background_states=dict(Counter(u["coverage"]["status"] for u in knowledge)),
                              textbook_source_verified=inv.get("textbook_valid", False),
                              blank_pages=inv["blank_pages"], excluded_roles=inv["excluded_roles"]),
                policy=dict(whole_scope="all_recognized_abstract_and_body_paragraphs_no_top_k",
                            color="reviewed_textbook_explanation_not_term_overlap_or_mastery",
                            order="source_order_is_not_causal_or_prerequisite",
                            novelty="new_results_are_not_readiness_deficits",
                            partial_fill="categorical_not_a_percentage"))


def source_unit(run,knowledge_id,source,page):
    """Resolve a saved source-bound quote for the existing PDF highlighter."""
    value=snapshot(run)
    candidates=[]
    candidates.extend(f['source'] for f in value.get('figures',[]))
    for unit in value['knowledge']:
        candidates.append(unit)
        candidates.extend(r['source'] for r in unit.get('supporting_sentences',[]))
        candidates.extend(a['unit'] for a in unit['coverage'].get('answers',[]) if a.get('unit'))
        for requirement in unit.get('preparation',[]):
            if requirement['status'] not in {'confirmed','partial'}:continue
            candidates.extend(requirement.get('sources') or ([requirement['source']] if requirement.get('source') else []))
    matches=[u for u in candidates if u['id']==knowledge_id]
    if not matches:raise KeyError('Unknown saved knowledge source')
    matching=[u for u in matches if u.get('source')==source and str(u.get('pdf_page'))==str(page)]
    if not matching:raise ValueError('Knowledge source/page mismatch')
    if len({u['quote']for u in matching})!=1:raise ValueError('Ambiguous saved source quote')
    return matching[0]
