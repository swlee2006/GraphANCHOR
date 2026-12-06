#!/usr/bin/env python
"""
Build a lightweight knowledge-graph input from one textbook text and one paper text.

This script stops at the "before drawing the graph" stage:
1. suggest candidate concepts (keywords)
2. assign source tags: textbook / paper / both
3. compute sentence-level and paragraph-level co-occurrence
4. compute heading-based hierarchical relations from Markdown headings
5. export node and edge tables as JSON/CSV

Designed for a vibe-coded MVP:
- no third-party packages required
- works best with English Markdown/plain-text input
- headings use Markdown style: #, ##, ### ...

Example:
    python scripts/build_knowledge_graph.py ^
      --textbook data/textbook_ch1.md ^
      --paper data/ears_paper.md ^
      --output-dir outputs/ears_demo

Optional:
    python scripts/build_knowledge_graph.py ^
      --textbook data/textbook_ch1.md ^
      --paper data/ears_paper.md ^
      --concepts data/concepts.txt ^
      --output-dir outputs/manual_concepts
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Set, Tuple


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "because", "been", "but", "by",
    "can", "could", "do", "does", "for", "from", "had", "has", "have", "how",
    "if", "in", "into", "is", "it", "its", "may", "more", "most", "not", "of",
    "on", "or", "our", "out", "over", "should", "such", "than", "that", "the",
    "their", "there", "these", "this", "those", "to", "under", "use", "used",
    "using", "we", "what", "when", "where", "which", "while", "who", "why",
    "will", "with", "within", "would", "you", "your", "chapter", "section",
    "introduction", "conclusion", "summary", "results", "discussion", "method",
    "methods", "background", "related", "work", "paper", "textbook",
}

GENERIC_TOKENS = {
    "system", "systems", "model", "models", "method", "methods", "problem",
    "problems", "data", "information", "example", "examples", "result",
    "results", "different", "various", "other", "many", "also", "based",
    "approach", "approaches", "analysis", "applications", "application",
    "service", "services", "technology", "technologies", "process",
    "processes", "framework", "frameworks",
}

BAD_TOKENS = {"et", "al"}
BAD_START_TOKENS = {"make", "used", "using", "improves", "predicts", "increase", "increasing"}
BAD_END_TOKENS = {"user", "users", "item", "items", "behavior", "variety", "research", "idea"}
PHRASE_BLACKLIST = {
    "et al",
    "user s",
    "wide variety",
    "make recommendations",
    "target user",
    "basic idea",
    "all types",
    "recent years",
    "future research",
    "traditional recommender",
    "provide feedback",
    "being recommended",
    "ai magazine",
    "amazon com",
    "international conference",
    "new york",
    "computing machinery",
    "preprint arxiv",
    "arxiv preprint",
    "arxiv preprint arxiv",
    "gmail com",
    "particularly useful",
    "items they",
    "although some",
    "interaction between",
    "making recommendations",
    "similarities between",
    "deep neural",
    "collaborative ltering",
    "factors change",
    "contextual factors change",
    "rec ommendation",
    "recom mender",
}

LEADING_TRASH_PATTERNS = [
    re.compile(r"\[[0-9,\-\s]+\]"),
    re.compile(r"https?://\S+"),
    re.compile(r"\bdoi\b\s*\S*", re.IGNORECASE),
    re.compile(r"\bchapter\s+\d+\b", re.IGNORECASE),
]


HEADING_RE = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

DEFINITION_PATTERNS = [
    " is a ",
    " are ",
    "is defined as",
    "can be defined as",
    "refers to",
    "is known as",
    "is a type of",
    "called",
    "known as",
    "referred to as",
    "consists of",
    "composed of",
]

METHOD_PATTERNS = [
    " use ",
    " uses ",
    " using ",
    "used for",
    "used to",
    "applied to",
    "based on",
    "improves",
    "predicts",
    "directs",
    "directed by",
    "guided by",
    "programmed with",
    "requires",
    "required for",
    "capable of",
    "engineered",
    "to cleave",
    "to edit",
    "to target",
]

HIERARCHICAL_PATTERNS = [
    "type of",
    "types of",
    "family of",
    "subset of",
    "part of",
    "consists of",
    "composed of",
    "including",
    "includes",
    "such as",
]


@dataclass
class TextBlock:
    source: str
    heading_path: List[str]
    text: str


@dataclass
class CandidateInfo:
    score: float = 0.0
    heading_hits: int = 0
    textbook_paragraph_hits: int = 0
    paper_paragraph_hits: int = 0
    textbook_sentence_hits: int = 0
    paper_sentence_hits: int = 0


# 이 함수는 입력 파일을 UTF-8 텍스트로 읽어 전체 문자열로 반환한다.
def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# 이 함수는 여러 공백과 줄바꿈을 하나의 공백으로 정리해 비교하기 쉬운 문자열로 만든다.
def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


# 이 함수는 개념 표현을 소문자와 토큰 기준으로 정규화해 같은 개념을 하나로 맞춘다.
def canonicalize_concept(label: str) -> str:
    tokens = TOKEN_RE.findall(label.lower())
    return " ".join(tokens)


# 이 함수는 인용 숫자, URL, DOI 같은 잡음을 지워 규칙 기반 개념 추출 품질을 높인다.
def clean_extraction_text(text: str) -> str:
    cleaned = text
    for pattern in LEADING_TRASH_PATTERNS:
        cleaned = pattern.sub(" ", cleaned)
    cleaned = cleaned.replace("& quot;", " ")
    cleaned = cleaned.replace("& apos;", " ")
    cleaned = re.sub(r"[^A-Za-z0-9#\-\.\,\:\;\(\)\[\]\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


# 이 함수는 heading 전체 표현과 괄호·구두점을 덜어낸 변형 표현을 함께 후보로 만든다.
def heading_phrase_variants(heading: str) -> List[str]:
    variants: List[str] = []
    normalized = canonicalize_concept(heading)
    if normalized:
        variants.append(normalized)

    stripped = re.sub(r"\([^)]*\)", " ", heading)
    stripped = re.sub(r"[:;,/]", " ", stripped)
    stripped_normalized = canonicalize_concept(stripped)
    if stripped_normalized and stripped_normalized not in variants:
        variants.append(stripped_normalized)
    return variants


# 이 함수는 너무 일반적이거나 불안정한 문자열을 규칙 기반 개념 후보에서 제외한다.
def is_valid_candidate(phrase: str) -> bool:
    tokens = phrase.split()
    if len(tokens) < 2 or len(tokens) > 4:
        return False
    if any(token in STOPWORDS for token in tokens):
        return False
    if any(token in BAD_TOKENS for token in tokens):
        return False
    if any(len(token) == 1 for token in tokens):
        return False
    if tokens[0] in GENERIC_TOKENS or tokens[-1] in GENERIC_TOKENS:
        return False
    if tokens[0] in BAD_START_TOKENS or tokens[-1] in BAD_END_TOKENS:
        return False
    if all(token in GENERIC_TOKENS for token in tokens):
        return False
    if len(set(tokens)) == 1:
        return False
    if any(re.fullmatch(r"[a-z]\d+", token) for token in tokens):
        return False
    if any(re.fullmatch(r"[a-z]{1,2}\d*[a-z]?", token) for token in tokens) and sum(bool(re.fullmatch(r"[a-z]\d+", token)) for token in tokens) >= 1:
        return False
    if all(any(char.isdigit() for char in token) for token in tokens):
        return False
    if any(token in {"ruic", "users", "items", "contexts", "ratings"} for token in tokens) and any(re.fullmatch(r"[a-z]\d+", token) for token in tokens):
        return False
    if phrase in PHRASE_BLACKLIST:
        return False
    return True


# 이 함수는 사용자가 직접 만든 개념 목록 파일에서 실제 개념 줄만 읽어 리스트로 만든다.
def load_manual_concepts(path: Path) -> List[str]:
    concepts: List[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        concepts.append(text)
    return concepts


# 이 함수는 Markdown 또는 일반 텍스트를 heading 경로가 붙은 문단 블록 리스트로 나눈다.
def parse_blocks(text: str, source: str) -> List[TextBlock]:
    blocks: List[TextBlock] = []
    heading_stack: List[Tuple[int, str]] = []
    paragraph_lines: List[str] = []

    # 이 함수는 현재까지 모은 문단을 하나의 TextBlock으로 저장하고 버퍼를 비운다.
    def flush_paragraph() -> None:
        nonlocal paragraph_lines
        paragraph = normalize_space(" ".join(paragraph_lines))
        if paragraph:
            blocks.append(
                TextBlock(
                    source=source,
                    heading_path=[label for _, label in heading_stack],
                    text=paragraph,
                )
            )
        paragraph_lines = []

    for line in text.splitlines():
        stripped = line.strip()
        heading_match = HEADING_RE.match(stripped)
        if heading_match:
            flush_paragraph()
            level = len(heading_match.group(1))
            label = heading_match.group(2).strip()
            while heading_stack and heading_stack[-1][0] >= level:
                heading_stack.pop()
            heading_stack.append((level, label))
            continue

        if not stripped:
            flush_paragraph()
            continue

        paragraph_lines.append(stripped)

    flush_paragraph()
    return blocks


# 이 함수는 텍스트를 문장 단위로 나눠 공출현 계산에 사용할 수 있는 리스트로 만든다.
def split_sentences(text: str) -> List[str]:
    parts = [normalize_space(x) for x in SENTENCE_SPLIT_RE.split(text)]
    return [x for x in parts if x]


# 이 함수는 텍스트에서 영문 토큰만 추출해 n-gram 후보 생성에 쓰기 좋은 형태로 만든다.
def tokenize(text: str) -> List[str]:
    return TOKEN_RE.findall(text.lower())


# 이 함수는 Markdown heading에 나온 표현을 개념 후보로 수집하고 heading 가중치를 더한다.
def collect_heading_candidates(blocks: Sequence[TextBlock]) -> Counter:
    counter: Counter = Counter()
    for block in blocks:
        for heading in block.heading_path:
            for variant in heading_phrase_variants(heading):
                if is_valid_candidate(variant):
                    counter[variant] += 4
    return counter


# 이 함수는 문서의 제목·키워드처럼 앞부분에 집중된 강한 개념 신호를 별도 보너스로 수집한다.
def collect_front_matter_candidates(text: str) -> Counter:
    counter: Counter = Counter()
    lines = [line.strip() for line in text.splitlines() if line.strip()][:10]
    front_text = " ".join(lines)
    chunks = re.split(r"keywords?:", front_text, flags=re.IGNORECASE)

    for chunk in chunks:
        words = tokenize(clean_extraction_text(chunk))
        for n in range(2, 5):
            for i in range(len(words) - n + 1):
                phrase = " ".join(words[i : i + n])
                if not is_valid_candidate(phrase):
                    continue
                counter[phrase] += 3

    return counter


# 이 함수는 본문에서 2~4단어 구를 세어 자주 나오는 개념 후보를 n-gram 형태로 모은다.
def collect_ngram_candidates(texts: Sequence[str], min_n: int = 2, max_n: int = 4) -> Counter:
    counter: Counter = Counter()
    for text in texts:
        words = tokenize(clean_extraction_text(text))
        for n in range(min_n, max_n + 1):
            for i in range(len(words) - n + 1):
                gram_tokens = words[i : i + n]
                phrase = " ".join(gram_tokens)
                if not is_valid_candidate(phrase):
                    continue
                counter[phrase] += 1
    return counter


# 이 함수는 후보 개념이 교과서와 논문 어디에 얼마나 퍼져 있는지 문단·문장 단위로 센다.
def collect_candidate_presence(
    candidates: Sequence[str],
    textbook_blocks: Sequence[TextBlock],
    paper_blocks: Sequence[TextBlock],
) -> Dict[str, CandidateInfo]:
    info_map: Dict[str, CandidateInfo] = {candidate: CandidateInfo() for candidate in candidates}
    patterns = concept_patterns(candidates)

    for block in textbook_blocks:
        for candidate in find_concepts(block.text, candidates, patterns):
            info_map[candidate].textbook_paragraph_hits += 1
        for sentence in split_sentences(block.text):
            for candidate in find_concepts(sentence, candidates, patterns):
                info_map[candidate].textbook_sentence_hits += 1

    for block in paper_blocks:
        for candidate in find_concepts(block.text, candidates, patterns):
            info_map[candidate].paper_paragraph_hits += 1
        for sentence in split_sentences(block.text):
            for candidate in find_concepts(sentence, candidates, patterns):
                info_map[candidate].paper_sentence_hits += 1

    return info_map


# 이 함수는 heading, 빈도, 문단 퍼짐, 문서 간 균형을 합쳐 후보 개념의 규칙 기반 점수를 계산한다.
def score_candidates(
    heading_scores: Counter,
    front_matter_scores: Counter,
    ngram_scores: Counter,
    textbook_blocks: Sequence[TextBlock],
    paper_blocks: Sequence[TextBlock],
) -> Dict[str, CandidateInfo]:
    merged_candidates = sorted(set(heading_scores.keys()) | set(front_matter_scores.keys()) | set(ngram_scores.keys()))
    info_map = collect_candidate_presence(merged_candidates, textbook_blocks, paper_blocks)

    for candidate in merged_candidates:
        info = info_map[candidate]
        info.heading_hits = heading_scores.get(candidate, 0)

        token_count = len(candidate.split())
        paragraph_hits = info.textbook_paragraph_hits + info.paper_paragraph_hits
        sentence_hits = info.textbook_sentence_hits + info.paper_sentence_hits
        source_coverage = int(info.textbook_paragraph_hits > 0) + int(info.paper_paragraph_hits > 0)

        info.score = (
            info.heading_hits * 1.5
            + front_matter_scores.get(candidate, 0) * 1.2
            + ngram_scores.get(candidate, 0) * 1.0
            + min(paragraph_hits, 6) * 0.8
            + min(sentence_hits, 10) * 0.25
            + (1.5 if source_coverage == 2 else 0.0)
            + (1.0 if token_count == 2 else 0.6 if token_count == 3 else 0.2)
        )

        if candidate.split()[0] in GENERIC_TOKENS:
            info.score -= 1.5
        if candidate.split()[-1] in GENERIC_TOKENS:
            info.score -= 1.5

    return info_map


# 이 함수는 규칙 기반 점수와 포섭 관계를 사용해 최종 상위 개념 후보만 남긴다.
def select_top_candidates(candidate_info: Dict[str, CandidateInfo], top_k: int) -> List[str]:
    ranked = sorted(
        candidate_info.items(),
        key=lambda item: (-item[1].score, -len(item[0]), item[0]),
    )
    selected: List[str] = []

    for phrase, info in ranked:
        if info.score < 3.0:
            continue

        contained = False
        for existing in selected:
            if phrase == existing:
                contained = True
                break
            if f" {phrase} " in f" {existing} " and len(existing.split()) > len(phrase.split()):
                contained = True
                break
        if contained:
            continue

        selected.append(phrase)
        if len(selected) >= top_k:
            break

    return selected


# 이 함수는 LLM에게 넘길 후보 개념 목록과 간단한 근거 정보를 JSON 친화 형태로 정리한다.
def build_llm_candidate_payload(
    candidate_info: Dict[str, CandidateInfo],
    max_candidates: int,
) -> List[dict]:
    ranked = sorted(
        candidate_info.items(),
        key=lambda item: (-item[1].score, -len(item[0]), item[0]),
    )[:max_candidates]

    rows: List[dict] = []
    for label, info in ranked:
        rows.append(
            {
                "label": label,
                "score": round(info.score, 3),
                "heading_hits": info.heading_hits,
                "textbook_paragraph_hits": info.textbook_paragraph_hits,
                "paper_paragraph_hits": info.paper_paragraph_hits,
                "textbook_sentence_hits": info.textbook_sentence_hits,
                "paper_sentence_hits": info.paper_sentence_hits,
            }
        )
    return rows


# 이 함수는 rule-based 후보를 정제하도록 요청하는 LLM 프롬프트를 만든다.
def build_llm_refinement_prompt(candidate_rows: Sequence[dict], target_count: int) -> str:
    candidate_json = json.dumps(candidate_rows, indent=2, ensure_ascii=False)
    return f"""
You are refining candidate concepts for a knowledge graph built from one textbook chapter and one research paper.

Goal:
- keep only domain concepts that are useful as graph nodes
- remove generic phrases, weak discourse phrases, and malformed text
- merge near-duplicates by choosing the cleaner canonical label

Selection rules:
1. Prefer technical concepts, methods, tasks, data types, metrics, or named frameworks.
2. Remove generic phrases like "basic idea", "recent years", "all types", or malformed strings.
3. Remove obvious duplicates and keep the cleaner canonical phrase.
4. Prefer 2-4 word noun-like concepts over verbs or sentence fragments.
5. Keep a balance between textbook concepts and paper-extension concepts when possible.

Return JSON only in this exact format:
{{
  "selected_concepts": ["concept 1", "concept 2"],
  "dropped_concepts": [
    {{"label": "bad candidate", "reason": "generic phrase"}}
  ]
}}

Select at most {target_count} concepts.

Candidate concepts:
{candidate_json}
""".strip()


# 이 함수는 Responses API가 돌려준 JSON 텍스트를 읽어 선택된 개념 리스트만 뽑아낸다.
def parse_llm_refinement_response(text: str) -> List[str]:
    text = text.strip()
    if not text:
        return []

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return []
        payload = json.loads(match.group(0))

    selected = payload.get("selected_concepts", [])
    if not isinstance(selected, list):
        return []
    return [canonicalize_concept(item) for item in selected if isinstance(item, str) and canonicalize_concept(item)]


# 이 함수는 OpenAI Responses API를 호출해 가벼운 모델로 개념 후보 정제 결과를 받아온다.
def call_openai_responses_api(prompt: str, model: str, api_key: str) -> str:
    body = {
        "model": model,
        "input": prompt,
    }
    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))

    output_text = payload.get("output_text")
    if isinstance(output_text, str) and output_text.strip():
        return output_text

    text_parts: List[str] = []
    for item in payload.get("output", []):
        if item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if content.get("type") == "output_text":
                text_parts.append(content.get("text", ""))
    return "\n".join(part for part in text_parts if part).strip()


# 이 함수는 rule-based 후보를 LLM으로 한 번 더 정제하되 실패하면 원래 후보를 그대로 유지한다.
def maybe_refine_candidates_with_llm(
    selected_candidates: Sequence[str],
    candidate_info: Dict[str, CandidateInfo],
    output_dir: Path,
    model: str,
    target_count: int,
    max_candidates: int,
    enabled: bool,
) -> Tuple[List[str], str]:
    if not enabled:
        return list(selected_candidates), "rule-based only"

    candidate_rows = build_llm_candidate_payload(candidate_info, max_candidates=max_candidates)
    prompt = build_llm_refinement_prompt(candidate_rows, target_count=target_count)
    (output_dir / "llm_refinement_prompt.txt").write_text(prompt, encoding="utf-8")

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        return list(selected_candidates), "llm skipped: OPENAI_API_KEY not set"

    try:
        response_text = call_openai_responses_api(prompt=prompt, model=model, api_key=api_key)
        (output_dir / "llm_refinement_response.txt").write_text(response_text, encoding="utf-8")
        refined = parse_llm_refinement_response(response_text)
        if not refined:
            return list(selected_candidates), "llm fallback: empty or invalid response"

        allowed = {canonicalize_concept(label) for label in candidate_info.keys()}
        filtered = [label for label in refined if label in allowed]
        if not filtered:
            return list(selected_candidates), "llm fallback: selected concepts not in candidate set"

        deduped: List[str] = []
        seen: Set[str] = set()
        for label in filtered:
            if label not in seen:
                seen.add(label)
                deduped.append(label)
            if len(deduped) >= target_count:
                break
        return deduped, f"llm refined with model={model}"
    except urllib.error.URLError as error:
        return list(selected_candidates), f"llm fallback: request failed ({error})"
    except Exception as error:  # pragma: no cover - defensive fallback for vibe-coded MVP
        return list(selected_candidates), f"llm fallback: unexpected error ({error})"


# 이 함수는 heading 후보와 본문 n-gram 후보를 합쳐 최종 개념 초안 리스트를 만든다.
def suggest_concepts(
    textbook_blocks: Sequence[TextBlock],
    paper_blocks: Sequence[TextBlock],
    top_k: int,
) -> Tuple[List[str], Dict[str, CandidateInfo]]:
    heading_scores = collect_heading_candidates([*textbook_blocks, *paper_blocks])
    front_matter_scores = collect_front_matter_candidates(
        " ".join(block.text for block in textbook_blocks[:3]) + "\n" + " ".join(block.text for block in paper_blocks[:3])
    )
    ngram_scores = collect_ngram_candidates(
        [block.text for block in textbook_blocks] + [block.text for block in paper_blocks]
    )
    candidate_info = score_candidates(
        heading_scores,
        front_matter_scores,
        ngram_scores,
        textbook_blocks,
        paper_blocks,
    )
    return select_top_candidates(candidate_info, top_k=top_k), candidate_info


# 이 함수는 각 개념을 문서에서 정확히 찾기 위한 정규표현식 패턴으로 바꿔 저장한다.
def concept_patterns(concepts: Sequence[str]) -> Dict[str, re.Pattern]:
    patterns: Dict[str, re.Pattern] = {}
    for concept in concepts:
        variants = concept_surface_variants(concept)
        escaped_variants: List[str] = []
        for variant in variants:
            tokens = [re.escape(token) for token in variant.split()]
            if not tokens:
                continue
            tokens[-1] = tokens[-1] + r"s?"
            phrase = r"\s+".join(tokens)
            phrase = phrase.replace(r"\-", r"[- ]")
            escaped_variants.append(phrase)
        pattern = "|".join(sorted(set(escaped_variants), key=len, reverse=True))
        patterns[concept] = re.compile(rf"(?<![A-Za-z0-9])(?:{pattern})(?![A-Za-z0-9])", re.IGNORECASE)
    return patterns


def concept_surface_variants(concept: str) -> List[str]:
    variants = [concept]
    tokens = concept.lower().replace("-", " ").split()
    if len(tokens) >= 2 and tokens[-1] in {"protein", "enzyme", "system", "molecule", "molecules", "sequence"}:
        head = " ".join(tokens[:-1])
        if any(char.isdigit() for char in head) or len(head.split()) > 1:
            variants.append(head)
    if concept.lower() == "rna molecules":
        variants.extend(["rna", "rnas"])
    if concept.lower() == "nucleic acids":
        variants.append("nucleic acid")
    if concept.lower() == "double-stranded dna":
        variants.extend(["dsdna", "double stranded dna"])
    return variants


# 이 함수는 하나의 문장이나 문단 안에서 실제로 등장한 개념 집합을 찾아낸다.
def find_concepts(text: str, concepts: Sequence[str], patterns: Dict[str, re.Pattern]) -> Set[str]:
    found: Set[str] = set()
    for concept in concepts:
        if patterns[concept].search(text):
            found.add(concept)
    return found


# 이 함수는 한 개념이 교과서와 논문 중 어디에서 등장했는지 source 라벨로 바꾼다.
def source_type(in_textbook: bool, in_paper: bool) -> str:
    if in_textbook and in_paper:
        return "both"
    if in_textbook:
        return "textbook"
    if in_paper:
        return "paper"
    return "unknown"


# 이 함수는 개념 쌍의 순서를 고정해 같은 관계가 중복 키로 생기지 않도록 맞춘다.
def pair_key(a: str, b: str) -> Tuple[str, str]:
    return tuple(sorted((a, b)))


# 이 함수는 문장 또는 문단 단위에서 함께 등장한 개념 쌍의 공출현 횟수를 센다.
def count_cooccurrence(
    units: Iterable[Tuple[str, str]],
    concepts: Sequence[str],
    patterns: Dict[str, re.Pattern],
) -> Dict[Tuple[str, str, str], int]:
    counts: Dict[Tuple[str, str, str], int] = defaultdict(int)

    for source, text in units:
        found = sorted(find_concepts(text, concepts, patterns))
        if len(found) < 2:
            continue
        for i in range(len(found)):
            for j in range(i + 1, len(found)):
                a, b = pair_key(found[i], found[j])
                counts[(a, b, source)] += 1

    return counts


# 이 함수는 특정 문장 패턴이 보이는 경우 함께 등장한 개념 쌍을 해당 관계 타입으로 센다.
def count_pattern_relations(
    sentence_units: Iterable[Tuple[str, str]],
    concepts: Sequence[str],
    patterns: Dict[str, re.Pattern],
    trigger_phrases: Sequence[str],
) -> Dict[Tuple[str, str, str], int]:
    counts: Dict[Tuple[str, str, str], int] = defaultdict(int)

    for source, sentence in sentence_units:
        lower_sentence = sentence.lower()
        if not any(phrase in lower_sentence for phrase in trigger_phrases):
            continue

        found = sorted(find_concepts(sentence, concepts, patterns))
        if len(found) < 2:
            continue

        for i in range(len(found)):
            for j in range(i + 1, len(found)):
                a, b = pair_key(found[i], found[j])
                counts[(a, b, source)] += 1

    return counts


# 이 함수는 정의를 나타내는 강한 표현이 있는 문장에서 definition 관계를 센다.
def count_definition_relations(
    sentence_units: Iterable[Tuple[str, str]],
    concepts: Sequence[str],
    patterns: Dict[str, re.Pattern],
) -> Dict[Tuple[str, str, str], int]:
    return count_pattern_relations(
        sentence_units,
        concepts,
        patterns,
        trigger_phrases=DEFINITION_PATTERNS,
    )


# 이 함수는 방법이나 적용을 나타내는 강한 표현이 있는 문장에서 method 관계를 센다.
def count_method_relations(
    sentence_units: Iterable[Tuple[str, str]],
    concepts: Sequence[str],
    patterns: Dict[str, re.Pattern],
) -> Dict[Tuple[str, str, str], int]:
    return count_pattern_relations(
        sentence_units,
        concepts,
        patterns,
        trigger_phrases=METHOD_PATTERNS,
    )


# 이 함수는 Markdown 목차의 부모-자식 heading 경로를 개념 간 계층 관계로 변환해 센다.
def count_hierarchical_relations(
    blocks: Sequence[TextBlock],
    concepts: Sequence[str],
    patterns: Dict[str, re.Pattern],
) -> Dict[Tuple[str, str, str], int]:
    counts: Dict[Tuple[str, str, str], int] = defaultdict(int)

    for block in blocks:
        if len(block.heading_path) < 2:
            continue
        for parent_heading, child_heading in zip(block.heading_path[:-1], block.heading_path[1:]):
            parent_concepts = find_concepts(parent_heading, concepts, patterns)
            child_concepts = find_concepts(child_heading, concepts, patterns)
            for parent in parent_concepts:
                for child in child_concepts:
                    if parent == child:
                        continue
                    a, b = pair_key(parent, child)
                    counts[(a, b, block.source)] += 1

    counts.update(count_lexical_hierarchical_relations(concepts))
    return counts


def count_lexical_hierarchical_relations(concepts: Sequence[str]) -> Dict[Tuple[str, str, str], int]:
    counts: Dict[Tuple[str, str, str], int] = defaultdict(int)
    token_map = {concept: concept.lower().replace("-", " ").split() for concept in concepts}
    for parent in concepts:
        parent_tokens = token_map[parent]
        if not parent_tokens:
            continue
        for child in concepts:
            if parent == child:
                continue
            child_tokens = token_map[child]
            if len(child_tokens) <= len(parent_tokens):
                continue
            for index in range(len(child_tokens) - len(parent_tokens) + 1):
                if child_tokens[index : index + len(parent_tokens)] == parent_tokens:
                    counts[(parent, child, "lexical")] += 1
                    break
    return counts


# 이 함수는 각 개념의 source 정보와 문서 등장 여부를 담은 노드 테이블을 만든다.
def build_node_table(
    concepts: Sequence[str],
    textbook_text: str,
    paper_text: str,
    patterns: Dict[str, re.Pattern],
) -> List[dict]:
    nodes: List[dict] = []
    for concept in concepts:
        in_textbook = bool(patterns[concept].search(textbook_text))
        in_paper = bool(patterns[concept].search(paper_text))
        nodes.append(
            {
                "concept_id": concept.replace(" ", "_"),
                "label": concept,
                "source_type": source_type(in_textbook, in_paper),
                "appears_in_textbook": in_textbook,
                "appears_in_paper": in_paper,
            }
        )
    return nodes


# 이 함수는 공출현과 계층 관계를 합쳐 가중치가 있는 엣지 테이블로 정리한다.
def build_edge_table(
    concepts: Sequence[str],
    sentence_counts: Dict[Tuple[str, str, str], int],
    paragraph_counts: Dict[Tuple[str, str, str], int],
    hierarchy_counts: Dict[Tuple[str, str, str], int],
    definition_counts: Dict[Tuple[str, str, str], int],
    method_counts: Dict[Tuple[str, str, str], int],
) -> List[dict]:
    edge_keys: Set[Tuple[str, str, str]] = set()
    edge_keys.update(sentence_counts.keys())
    edge_keys.update(paragraph_counts.keys())
    edge_keys.update(hierarchy_counts.keys())
    edge_keys.update(definition_counts.keys())
    edge_keys.update(method_counts.keys())

    edges: List[dict] = []
    for a, b, source in sorted(edge_keys):
        sentence_count = sentence_counts.get((a, b, source), 0)
        paragraph_count = paragraph_counts.get((a, b, source), 0)
        hierarchy_count = hierarchy_counts.get((a, b, source), 0)
        definition_count = definition_counts.get((a, b, source), 0)
        method_count = method_counts.get((a, b, source), 0)
        edge_weight = (
            sentence_count * 2
            + paragraph_count * 1
            + hierarchy_count * 3
            + definition_count * 4
            + method_count * 3
        )

        relation_types = []
        if sentence_count:
            relation_types.append("sentence_co_occurrence")
        if paragraph_count:
            relation_types.append("paragraph_co_occurrence")
        if hierarchy_count:
            relation_types.append("hierarchical_relation")
        if definition_count:
            relation_types.append("definition_relation")
        if method_count:
            relation_types.append("method_relation")

        edges.append(
            {
                "source_concept": a,
                "target_concept": b,
                "document_source": source,
                "relation_types": relation_types,
                "sentence_co_occurrence_count": sentence_count,
                "paragraph_co_occurrence_count": paragraph_count,
                "hierarchical_relation_count": hierarchy_count,
                "definition_relation_count": definition_count,
                "method_relation_count": method_count,
                "edge_weight": edge_weight,
            }
        )

    return edges


# 이 함수는 파이썬 객체를 사람이 읽기 쉬운 JSON 파일로 저장한다.
def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


# 이 함수는 딕셔너리 행 목록을 CSV 파일로 저장해 스프레드시트에서 열어볼 수 있게 만든다.
def write_csv(path: Path, rows: Sequence[dict]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# 이 함수는 규칙 기반 개념 추출부터 node, edge, summary 저장까지 전체 파이프라인을 실행한다.
def main() -> None:
    parser = argparse.ArgumentParser(description="Build knowledge-graph inputs from textbook/paper text.")
    parser.add_argument("--textbook", required=True, help="Path to textbook Markdown/plain-text file")
    parser.add_argument("--paper", required=True, help="Path to paper Markdown/plain-text file")
    parser.add_argument("--output-dir", required=True, help="Directory to write outputs")
    parser.add_argument("--concepts", help="Optional path to manual concepts.txt, one concept per line")
    parser.add_argument("--top-k", type=int, default=30, help="Number of suggested concepts if --concepts is not provided")
    parser.add_argument(
        "--refine-with-llm",
        action="store_true",
        help="Optionally refine rule-based concept candidates with a lightweight OpenAI model",
    )
    parser.add_argument(
        "--llm-model",
        default="gpt-5-mini",
        help="OpenAI model name used only for candidate refinement",
    )
    parser.add_argument(
        "--llm-max-candidates",
        type=int,
        default=40,
        help="Maximum number of rule-based candidates to send to the LLM refinement step",
    )
    args = parser.parse_args()

    textbook_path = Path(args.textbook)
    paper_path = Path(args.paper)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    textbook_text = read_text(textbook_path)
    paper_text = read_text(paper_path)

    textbook_blocks = parse_blocks(textbook_text, source="textbook")
    paper_blocks = parse_blocks(paper_text, source="paper")

    candidate_info: Dict[str, CandidateInfo] = {}
    concept_selection_mode = "manual concepts"

    if args.concepts:
        concepts_raw = load_manual_concepts(Path(args.concepts))
    else:
        concepts_raw, candidate_info = suggest_concepts(textbook_blocks, paper_blocks, top_k=args.top_k)
        concepts_raw, concept_selection_mode = maybe_refine_candidates_with_llm(
            selected_candidates=concepts_raw,
            candidate_info=candidate_info,
            output_dir=output_dir,
            model=args.llm_model,
            target_count=args.top_k,
            max_candidates=args.llm_max_candidates,
            enabled=args.refine_with_llm,
        )

    # Normalize, deduplicate, preserve order.
    seen: Set[str] = set()
    concepts: List[str] = []
    for raw in concepts_raw:
        canonical = canonicalize_concept(raw)
        if canonical and canonical not in seen:
            seen.add(canonical)
            concepts.append(canonical)

    patterns = concept_patterns(concepts)

    sentence_units: List[Tuple[str, str]] = []
    paragraph_units: List[Tuple[str, str]] = []

    for block in textbook_blocks:
        paragraph_units.append((block.source, block.text))
        for sentence in split_sentences(block.text):
            sentence_units.append((block.source, sentence))

    for block in paper_blocks:
        paragraph_units.append((block.source, block.text))
        for sentence in split_sentences(block.text):
            sentence_units.append((block.source, sentence))

    sentence_counts = count_cooccurrence(sentence_units, concepts, patterns)
    paragraph_counts = count_cooccurrence(paragraph_units, concepts, patterns)
    hierarchy_counts = count_hierarchical_relations([*textbook_blocks, *paper_blocks], concepts, patterns)
    definition_counts = count_definition_relations(sentence_units, concepts, patterns)
    method_counts = count_method_relations(sentence_units, concepts, patterns)

    nodes = build_node_table(concepts, textbook_text, paper_text, patterns)
    edges = build_edge_table(
        concepts,
        sentence_counts,
        paragraph_counts,
        hierarchy_counts,
        definition_counts,
        method_counts,
    )

    summary = {
        "textbook_path": str(textbook_path),
        "paper_path": str(paper_path),
        "concept_count": len(nodes),
        "edge_count": len(edges),
        "textbook_paragraph_count": len(textbook_blocks),
        "paper_paragraph_count": len(paper_blocks),
        "textbook_sentence_count": sum(len(split_sentences(block.text)) for block in textbook_blocks),
        "paper_sentence_count": sum(len(split_sentences(block.text)) for block in paper_blocks),
        "concept_selection_mode": concept_selection_mode,
    }

    concept_rows = []
    for concept in concepts:
        info = candidate_info.get(concept)
        concept_rows.append(
            {
                "label": concept,
                "score": round(info.score, 3) if info else "",
                "heading_hits": info.heading_hits if info else "",
                "textbook_paragraph_hits": info.textbook_paragraph_hits if info else "",
                "paper_paragraph_hits": info.paper_paragraph_hits if info else "",
                "textbook_sentence_hits": info.textbook_sentence_hits if info else "",
                "paper_sentence_hits": info.paper_sentence_hits if info else "",
            }
        )
    write_json(output_dir / "concept_suggestions.json", concept_rows)
    write_json(output_dir / "nodes.json", nodes)
    write_json(output_dir / "edges.json", edges)
    write_json(output_dir / "summary.json", summary)

    write_csv(output_dir / "concept_suggestions.csv", concept_rows)
    write_csv(output_dir / "nodes.csv", nodes)
    write_csv(output_dir / "edges.csv", edges)

    print("Saved outputs to:", output_dir)
    print("- concept_suggestions.json")
    print("- concept_suggestions.csv")
    print("- nodes.json")
    print("- edges.json")
    print("- summary.json")
    print("- nodes.csv")
    print("- edges.csv")


if __name__ == "__main__":
    main()
