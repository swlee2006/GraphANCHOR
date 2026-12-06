"""Structure-first textbook scope retrieval; no full-text embeddings or NER.

PDF layout parsing is a Campbell 12e adapter, not a universal PDF parser.
All matches and definition references are candidates, not prerequisites.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from retrieve_textbook_scope import build_bm25_index, bm25_scores, clean_text, sha256, useful_block, write_jsonl


def key(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def identifier(label):
    return "tb_concept_" + hashlib.sha256(key(label).encode()).hexdigest()[:16]


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def csv_rows(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: json.dumps(row[name], ensure_ascii=False) if isinstance(row.get(name), (list, dict))
                             else row.get(name, "") for name in fields})


def body_lines(page):
    """Retain the publisher's serif content, excluding navigation and footers."""
    lines = []
    import fitz
    for block in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            if line["dir"] != (1.0, 0.0) or line["bbox"][1] > page.rect.height * .93:
                continue
            spans = line["spans"]
            if not any("StoneSerif" in span["font"] for span in spans):
                continue
            text = "".join(span["text"] for span in spans)
            lines.append(dict(text=text, x=line["bbox"][0], y=line["bbox"][1],
                              spans=spans, column=min(2, max(0, round((line["bbox"][0] - 42) / 187)))))
    return sorted(lines, key=lambda row: (row["column"], row["y"], row["x"]))


def printed_page(page):
    import fitz
    labels = []
    for block in page.get_text("dict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)["blocks"]:
        if block["type"] != 0:
            continue
        for line in block["lines"]:
            if line["bbox"][1] < page.rect.height * .94:
                continue
            for span in line["spans"]:
                text = span["text"].strip()
                if re.fullmatch(r"\d+", text) and "Black" in span["font"]:
                    labels.append(int(text))
    return labels[0] if len(set(labels)) == 1 else None


def parse_references(text, bold_pages=()):
    """Only parse a trailing page-list, never numbers embedded in a term."""
    before = re.split(r"\.\s*See\b", text, maxsplit=1)[0]
    found = re.search(r",\s*((?:\d+[ft]?(?:\s*[-\u2013]\s*\d+[ft]?)?(?:,\s*)?)+)\s*\.?$", before)
    if not found:
        return before.strip(" ."), []
    references = []
    for part in found[1].split(","):
        match = re.fullmatch(r"\s*(\d+)([ft]?)(?:\s*[-\u2013]\s*(\d+)([ft]?))?\s*", part)
        if not match:
            continue
        start = int(match[1])
        end = int(match[3]) if match[3] else start
        if end < start and match[3]:
            end += (start // 10 ** len(match[3])) * 10 ** len(match[3])
        if end < start or end - start > 100:
            continue
        for page in range(start, end + 1):
            references.append(dict(printed_page=page, kind="figure" if "f" in part else "table" if "t" in part else "text",
                                   defined_here=page in bold_pages))
    return before[:found.start()].strip(" ."), references


def cross_references(text):
    match = re.search(r"\bSee( also)?\s+(.+)$", text)
    if not match:
        return []
    return [dict(label=label.strip(" ."), relation="INDEX_SEE_ALSO" if match[1] else "INDEX_SEE")
            for label in match[2].split(";") if label.strip(" .")]


def extract_index(document, start, end):
    raw, current, parent = [], None, None
    for number in range(start, end + 1):
        lines = body_lines(document[number - 1])
        # Facing pages have different margins; a continued column may contain
        # only indented children, so its minimum x is not the root baseline.
        left = 42 if (number - start) % 2 == 0 else 60
        baselines = {col: left + 187 * col for col in range(3)}
        for line in lines:
            text = line["text"].strip()
            if not text or re.fullmatch("[A-Z]", text):
                continue
            # The introductory note is not a concept entry.
            if number == start and line["column"] == 0 and line["y"] < 180:
                continue
            indent = line["x"] - baselines[line["column"]]
            root = abs(indent) < 3
            child = 10 <= indent <= 13.5
            if root or child:
                if root:
                    parent = None
                current = dict(text=text, parent=parent, pdf_page=number, column=line["column"],
                               bbox=[line["x"], line["y"]], bold_pages=[])
                raw.append(current)
                if root:
                    parent = current
            elif current:
                current["text"] += "\n" + text
            if current:
                current["bold_pages"].extend(int(span["text"]) for span in line["spans"]
                                             if "Bold" in span["font"] and span["text"].isdigit())
    entries = []
    for row in raw:
        label, references = parse_references(clean_text(row["text"]), row["bold_pages"])
        if not label or not (references or cross_references(clean_text(row["text"]))):
            continue
        parent_label = parse_references(clean_text(row["parent"]["text"]))[0] if row["parent"] else None
        entries.append(dict(entry_id=f"index_{len(entries)+1:06d}", label=label, parent_label=parent_label,
                            references=references, cross_references=cross_references(clean_text(row["text"])),
                            source_pdf_page=row["pdf_page"], source_column=row["column"],
                            source_bbox=row["bbox"], raw_text=clean_text(row["text"])))
    return entries


def extract_glossary(document, start, end):
    entries, current = [], None
    for number in range(start, end + 1):
        for line in body_lines(document[number - 1]):
            spans = line["spans"]
            leading = []
            for span in spans:
                if "Bold" not in span["font"] and not (
                    leading and not re.search(r"[A-Za-z0-9]", span["text"]) and
                    len(leading) + 1 < len(spans) and "Bold" in spans[len(leading)+1]["font"]):
                    break
                leading.append(span["text"])
            if leading:
                term = "".join(leading)
                tail = "".join(span["text"] for span in spans[len(leading):])
                if current and not current["definition_parts"]:
                    current["term"] += "\n" + term
                else:
                    current = dict(term=term, definition_parts=[], source_pdf_page=number,
                                   source_column=line["column"], source_bbox=[line["x"], line["y"]])
                    entries.append(current)
                if tail.strip():
                    current["definition_parts"].append(tail)
            elif current:
                current["definition_parts"].append(line["text"])
    return [dict(glossary_id=f"glossary_{i+1:06d}", label=clean_text(row["term"]),
                 definition=clean_text("\n".join(row["definition_parts"])),
                 source_pdf_page=row["source_pdf_page"], source_column=row["source_column"],
                 source_bbox=row["source_bbox"]) for i, row in enumerate(entries)]


def regions(document):
    top = [(clean_text(title), page) for level, title, page in document.get_toc() if level == 1 and page > 0]
    result = {}
    for name in ("Glossary", "Index"):
        starts = [page for title, page in top if title.casefold() == name.casefold()]
        if starts:
            start = starts[0]
            stop = min((page - 1 for title, page in top if page > start), default=len(document))
            result[name.lower()] = (start, stop)
    if "index" not in result:
        raise ValueError("No Index bookmark; this adapter requires an explicitly identified index region")
    return result


def build(args):
    import fitz
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    if (out / "catalog_manifest.json").exists():
        raise ValueError("Catalog exists; choose a new directory")
    document = fitz.open(args.pdf)
    sections = regions(document)
    indexes = extract_index(document, *sections["index"])
    glossaries = extract_glossary(document, *sections["glossary"]) if "glossary" in sections else []
    page_map, page_audit = {}, []
    for i, page in enumerate(document):
        label = printed_page(page)
        if label is not None:
            page_map.setdefault(str(label), []).append(i + 1)
            page_audit.append(dict(printed_page=label, pdf_page=i+1, metadata_label=page.get_label(),
                                   source="printed_footer", metadata_matches=page.get_label() == str(label)))
    outline, stack = [], {}
    for level, title, page in document.get_toc():
        if page < 1 or page >= sections.get("glossary", sections["index"])[0]:
            continue
        title = clean_text(title)
        if title.startswith("Appendix"):
            continue
        parent = stack.get(level - 1)
        section = dict(section_id=f"section_{len(outline)+1:05d}", level=level, title=title,
                       start_pdf_page=page, parent_section_id=parent)
        outline.append(section)
        stack[level] = section["section_id"]
        stack = {depth: value for depth, value in stack.items() if depth <= level}
    for i, section in enumerate(outline):
        section["end_pdf_page"] = min((s["start_pdf_page"]-1 for s in outline[i+1:]
                                         if s["level"] <= section["level"] and s["start_pdf_page"] > section["start_pdf_page"]),
                                        default=sections.get("glossary", sections["index"])[0]-1)
    concepts = {}
    def concept(label):
        normalized = key(label)
        if normalized not in concepts:
            concepts[normalized] = dict(concept_id=identifier(label), label=label, index_entry_ids=[],
                                       references=[], glossary_ids=[], definitions=[], index_cross_references=[])
        return concepts[normalized]
    for row in indexes:
        label = re.sub(r"\s*\(continued\)\s*$", "", row["parent_label"] or row["label"])
        item = concept(label)
        item["index_entry_ids"].append(row["entry_id"])
        item["references"].extend(dict(ref, source_entry_id=row["entry_id"]) for ref in row["references"])
        item["index_cross_references"].extend(row["cross_references"])
    for row in glossaries:
        item = concept(row["label"])
        item["glossary_ids"].append(row["glossary_id"])
        item["definitions"].append(row["definition"])
    for item in concepts.values():
        for ref in item["references"]:
            candidates = page_map.get(str(ref["printed_page"]), [])
            ref["pdf_page"] = candidates[0] if len(candidates) == 1 else None
            ref["mapping_status"] = "verified_footer" if len(candidates) == 1 else "missing_or_ambiguous"
    write_jsonl(out / "index_entries.jsonl", indexes)
    write_jsonl(out / "glossary_entries.jsonl", glossaries)
    write_jsonl(out / "concept_dictionary.jsonl", list(concepts.values()))
    write_jsonl(out / "outline_sections.jsonl", outline)
    dump(out / "printed_page_map.json", page_map)
    csv_rows(out / "page_mapping_audit.csv", page_audit,
             ["printed_page", "pdf_page", "metadata_label", "source", "metadata_matches"])
    refs = [r for item in concepts.values() for r in item["references"]]
    unresolved = [dict(concept=item["label"], **r) for item in concepts.values() for r in item["references"] if r["pdf_page"] is None]
    write_jsonl(out / "unresolved_page_references.jsonl", unresolved)
    manifest = dict(pdf=str(args.pdf.resolve()), pdf_sha256=sha256(args.pdf), regions=sections,
                    index_entries=len(indexes), glossary_entries=len(glossaries), dictionary_concepts=len(concepts),
                    outline_sections=len(outline), page_references=len(refs), mapped_page_references=len(refs)-len(unresolved),
                    defined_here_references=sum(r["defined_here"] for r in refs),
                    metadata_footer_disagreements=sum(not p["metadata_matches"] for p in page_audit),
                    parser="Campbell 12e three-column font/indent adapter; extraction is not a validated gold standard",
                    code_sha256=sha256(Path(__file__)))
    dump(out / "catalog_manifest.json", manifest)
    document.close()
    print(json.dumps(manifest, indent=2))


def load(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def aliases(label):
    result = {key(label)}
    # Parenthetical names are publisher-supplied forms, not inferred synonyms.
    for match in re.finditer(r"\(([^()]+)\)", label):
        result.add(key(match[1]))
    result.add(key(re.sub(r"\([^()]+\)", "", label)))
    return {value for value in result if len(value) > 1}


def dictionary_matcher(concepts):
    owners = defaultdict(set)
    for item in concepts:
        for alias in aliases(item["label"]):
            owners[alias].add(item["concept_id"])
    # Ambiguous aliases remain in the audit, but do not merge concepts.
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in sorted(owners, key=lambda k: (-len(k), k))) + r")(?!\w)")
    def matches(text):
        normalized = key(text)
        return sorted({cid for match in pattern.finditer(normalized) for cid in owners[match[0]]})
    return matches


def retrieve(args):
    import fitz
    manifest = json.loads((args.catalog_dir / "catalog_manifest.json").read_text(encoding="utf-8"))
    pdf = args.pdf or Path(manifest["pdf"])
    if sha256(pdf) != manifest["pdf_sha256"]:
        raise ValueError("PDF differs from catalog source")
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    if (out / "retrieval_manifest.json").exists():
        raise ValueError("Completed retrieval exists; choose a new directory")
    concepts = load(args.catalog_dir / "concept_dictionary.jsonl")
    outlines = load(args.catalog_dir / "outline_sections.jsonl")
    seeds = json.loads(args.seeds.read_text(encoding="utf-8"))["seeds"]
    matcher = dictionary_matcher(concepts)
    by_id = {item["concept_id"]: item for item in concepts}
    documents = [dict(text=" ".join([item["label"]]*3 + item["definitions"]), unit_id=item["concept_id"])
                 for item in concepts]
    lexical = build_bm25_index(documents, include_context=False)
    mapping, chosen, seed_coverage = [], set(), []
    for seed in seeds:
        scores = bm25_scores(seed["label"] + " " + seed["text"], lexical)
        seed_label_key = key(seed["label"])
        label_matches = set(matcher(seed["label"]))
        ranked = sorted(range(len(concepts)), key=lambda i: (
            -(seed_label_key == key(concepts[i]["label"])), -scores[i], concepts[i]["label"]))
        seed_coverage.append(dict(seed_id=seed["seed_id"], paper_label=seed["label"],
                                  label_form_concept_ids=sorted(label_matches),
                                  label_status="dictionary_term_in_label" if label_matches else "no_direct_dictionary_form",
                                  original_context=seed["text"], status="retain_unmapped_paper_term; do_not_force_synonym_merge"))
        selected = 0
        for i in ranked:
            item = concepts[i]
            refs = [ref for ref in item["references"] if ref["pdf_page"]]
            if not refs or scores[i] <= 0:
                continue
            exact = seed_label_key in aliases(item["label"])
            label_hit = item["concept_id"] in label_matches
            row = dict(seed_id=seed["seed_id"], seed_label=seed["label"], concept_id=item["concept_id"],
                       textbook_label=item["label"], rank=selected+1, lexical_score=round(scores[i], 6),
                       match_type="exact_publisher_form" if exact else "term_in_seed_label" if label_hit else "lexical_context_candidate",
                       status="correspondence_candidate_not_equivalence", references=refs)
            mapping.append(row)
            chosen.add(item["concept_id"])
            selected += 1
            if selected == args.top_k_concepts:
                break
        if not selected:
            mapping.append(dict(seed_id=seed["seed_id"], seed_label=seed["label"], concept_id="", textbook_label="",
                                rank=0, lexical_score=0, match_type="unmatched", status="needs_review", references=[]))
    # Expand only an explicit one-hop index cross-reference, retaining its type.
    label_lookup = {key(item["label"]): item for item in concepts}
    expansions = []
    for cid in sorted(chosen):
        for ref in by_id[cid]["index_cross_references"]:
            target = label_lookup.get(key(ref["label"]))
            if target and target["concept_id"] != cid:
                expansions.append(dict(source=cid, target=target["concept_id"], relation=ref["relation"]))
    all_chosen = chosen | {row["target"] for row in expansions}
    pages = defaultdict(list)
    for cid in sorted(all_chosen):
        for ref in by_id[cid]["references"]:
            if ref["pdf_page"]:
                pages[ref["pdf_page"]].append(dict(concept_id=cid, **ref))
    # Outline hits can propose a small section window without indexing the body.
    outline_hits = []
    for seed in seeds:
        for section in outlines:
            hits = set(matcher(section["title"])) & chosen
            if hits and any(row["seed_id"] == seed["seed_id"] and row["concept_id"] in hits for row in mapping):
                outline_hits.append(dict(seed_id=seed["seed_id"], **section, matching_concept_ids=sorted(hits)))
                for p in range(section["start_pdf_page"], min(section["end_pdf_page"], section["start_pdf_page"]+args.section_window-1)+1):
                    pages[p].append(dict(concept_id="", source_entry_id=section["section_id"],
                                         printed_page=None, kind="outline_window", defined_here=False))
    document = fitz.open(pdf)
    body_stop = min(start for start, end in manifest["regions"].values())
    candidates = []
    for number, evidence in sorted(pages.items()):
        if number >= body_stop:
            continue
        page = document[number-1]
        page_label = printed_page(page)
        sections = [s for s in outlines if s["start_pdf_page"] <= number <= s["end_pdf_page"]]
        path = " > ".join(s["title"] for s in sorted(sections, key=lambda s: (s["level"], s["start_pdf_page"])))
        blocks = sorted(page.get_text("blocks"), key=lambda b: (min(2, max(0, round((b[0]-42)/187))), b[1]))
        for block in blocks:
            if block[6] != 0 or block[1] > page.rect.height*.93:
                continue
            text = clean_text(block[4])
            if useful_block(text):
                candidates.append(dict(unit_id=f"structure_p{number:04d}_b{block[5]:02d}", page_1_based=number,
                                       printed_page=page_label, block_ids=[block[5]], toc_path=path,
                                       text=text, word_count=len(text.split()), page_evidence=evidence,
                                       dictionary_concept_ids=matcher(text)))
    if not candidates:
        raise ValueError("No source blocks from matched index pages")
    index = build_bm25_index(candidates)
    best = {}
    for seed in seeds:
        for score, row in zip(bm25_scores(seed["text"], index), candidates):
            if score <= 0:
                continue
            value = dict(row, retrieval_score=score, seed_id=seed["seed_id"], seed_label=seed["label"],
                         definition_page=any(ref["defined_here"] for ref in row["page_evidence"]))
            if row["unit_id"] not in best or score > best[row["unit_id"]]["retrieval_score"]:
                best[row["unit_id"]] = value
    scope = sorted(best.values(), key=lambda row: (-row["retrieval_score"], row["unit_id"]))[:args.scope_units]
    for rank, row in enumerate(scope, 1):
        row.update(scope_rank=rank, selection_policy="index_pages_then_bm25", selection_reason="index/outline page provenance; not a verified prerequisite")
    active = {cid for row in scope for cid in row["dictionary_concept_ids"]} | all_chosen
    active_concepts = [dict(by_id[cid], scope_mentions=sum(cid in row["dictionary_concept_ids"] for row in scope)) for cid in sorted(active)]
    definition_refs = []
    for cid in sorted(active):
        for definition in by_id[cid]["definitions"]:
            for ref in matcher(definition):
                if ref != cid:
                    definition_refs.append(dict(source_concept_id=cid, referenced_concept_id=ref,
                                                relation="DEFINITION_REFERENCES", definition=definition,
                                                glossary_ids=by_id[cid]["glossary_ids"], prerequisite_status="not_inferred"))
    write_jsonl(out / "seed_index_matches.jsonl", mapping)
    write_jsonl(out / "seed_dictionary_coverage.jsonl", seed_coverage)
    csv_rows(out / "seed_index_matches.csv", mapping, ["seed_id", "seed_label", "textbook_label", "match_type", "rank", "lexical_score", "status", "references"])
    write_jsonl(out / "index_cross_references.jsonl", expansions)
    write_jsonl(out / "outline_matches.jsonl", outline_hits)
    write_jsonl(out / "candidate_body_units.jsonl", candidates)
    write_jsonl(out / "selected_scope.jsonl", scope)
    write_jsonl(out / "selected_dictionary_concepts.jsonl", active_concepts)
    write_jsonl(out / "definition_references.jsonl", definition_refs)
    dump(out / "candidate_pages.json", {str(p): evidence for p, evidence in sorted(pages.items())})
    result = dict(catalog_sha256=sha256(args.catalog_dir / "catalog_manifest.json"), pdf_sha256=manifest["pdf_sha256"],
                  seeds_sha256=sha256(args.seeds), seed_count=len(seeds), primary_matched_concepts=len(chosen),
                  index_cross_reference_expansions=len(expansions), candidate_pages=len(pages),
                  candidate_body_units=len(candidates), scope_units=len(scope), dictionary_concepts_in_scope=len(active),
                  definition_reference_candidates=len(definition_refs), parameters=dict(top_k_concepts=args.top_k_concepts,
                      scope_units=args.scope_units, section_window=args.section_window),
                  full_body_embeddings=False, textbook_ner=False, prerequisite_prediction="not_run",
                  query_score_fusion="maximum raw BM25 over seeds; not cross-query calibrated",
                  code_sha256=sha256(Path(__file__)))
    dump(out / "retrieval_manifest.json", result)
    with (out / "base_subgraph_input.md").open("w", encoding="utf-8") as handle:
        handle.write("# Index-guided textbook scope\n\nSource text selected from index/outline candidate pages; no prerequisite claim.\n\n")
        for row in scope:
            handle.write(f"## Scope {row['scope_rank']} | printed {row['printed_page']} | PDF {row['page_1_based']}\n\n{row['toc_path']}\n\n{row['text']}\n\n")
    document.close()
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    catalog = sub.add_parser("build")
    catalog.add_argument("--pdf", type=Path, required=True)
    catalog.add_argument("--output-dir", type=Path, required=True)
    catalog.set_defaults(func=build)
    search = sub.add_parser("retrieve")
    search.add_argument("--catalog-dir", type=Path, required=True)
    search.add_argument("--pdf", type=Path)
    search.add_argument("--seeds", type=Path, required=True)
    search.add_argument("--output-dir", type=Path, required=True)
    search.add_argument("--top-k-concepts", type=int, default=3)
    search.add_argument("--scope-units", type=int, default=20)
    search.add_argument("--section-window", type=int, default=2)
    search.set_defaults(func=retrieve)
    args = parser.parse_args()
    if args.command == "retrieve" and min(args.top_k_concepts, args.scope_units, args.section_window) < 1:
        parser.error("Budgets must be positive")
    args.func(args)


if __name__ == "__main__":
    main()
