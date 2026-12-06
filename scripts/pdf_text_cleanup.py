#!/usr/bin/env python
"""
Clean noisy text copied from academic PDFs before concept extraction.

This script focuses on common copy-paste noise:
1. merge line-break hyphenation
2. remove DOI/URL/copyright/received lines
3. trim repeated header/footer style lines
4. cut reference section
5. repair some suspicious split words
6. rebuild cleaner paragraph text

Example:
    python scripts/pdf_text_cleanup.py ^
      --input "data/Context-Aware Recommender Systems.md" ^
      --output "data/Context-Aware Recommender Systems.cleaned.md"
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path
from typing import Iterable, List, Sequence


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "for", "from",
    "had", "has", "have", "if", "in", "into", "is", "it", "its", "of", "on", "or",
    "our", "out", "the", "their", "there", "these", "this", "those", "to", "we",
    "what", "when", "where", "which", "while", "who", "why", "will", "with", "you",
    "your",
}

ACADEMIC_TERMS = {
    "algorithm", "algorithms", "analysis", "attention", "collaborative",
    "collaborativefiltering", "context", "contextaware", "contextual",
    "dataset", "datasets", "embedding", "embeddings", "evaluation",
    "explicit", "factor", "factorization", "feedback", "framework",
    "hybrid", "implicit", "information", "interaction", "language",
    "matrix", "method", "methods", "model", "models", "network",
    "objective", "optimization", "prediction", "pretrained", "probability",
    "recommendation", "recommendations", "recommender", "representation",
    "representations", "retrieval", "score", "selection", "sentiment",
    "social", "system", "systems", "textual", "training", "transformer",
    "user", "users",
}

ACADEMIC_PREFIXES = (
    "algor", "collab", "context", "embed", "evalu", "explicit", "factor",
    "feed", "frame", "hybrid", "implicit", "inter", "lang", "matrix",
    "method", "model", "network", "optim", "pred", "pretrain", "probab",
    "recom", "represent", "retriev", "sent", "social", "system", "text",
    "train", "transform", "user",
)

NOISE_LINE_PATTERNS = [
    re.compile(r"doi\.org", re.IGNORECASE),
    re.compile(r"\bdoi\b", re.IGNORECASE),
    re.compile(r"\barxiv\b", re.IGNORECASE),
    re.compile(r"\breceived\b", re.IGNORECASE),
    re.compile(r"\baccepted\b", re.IGNORECASE),
    re.compile(r"\bavailable online\b", re.IGNORECASE),
    re.compile(r"\bcorresponding author\b", re.IGNORECASE),
    re.compile(r"\be-?mail\b", re.IGNORECASE),
    re.compile(r"\ball rights reserved\b", re.IGNORECASE),
    re.compile(r"\bcopyright\b", re.IGNORECASE),
    re.compile(r"\binternational conference\b", re.IGNORECASE),
    re.compile(r"\bassociation for computing machinery\b", re.IGNORECASE),
    re.compile(r"\bai magazine\b", re.IGNORECASE),
    re.compile(r"\bproceedings of\b", re.IGNORECASE),
    re.compile(r"\bieee xplore\b", re.IGNORECASE),
    re.compile(r"\bauthorized licensed use\b", re.IGNORECASE),
    re.compile(r"\brestrictions apply\b", re.IGNORECASE),
    re.compile(r"\bpermission to copy without fee\b", re.IGNORECASE),
    re.compile(r"\bacm\s+\d{3,}-\d{1,4}", re.IGNORECASE),
    re.compile(r"\bdownloaded on\b", re.IGNORECASE),
    re.compile(r"\bvol\.\b", re.IGNORECASE),
    re.compile(r"\bno\.\b", re.IGNORECASE),
    re.compile(r"https?://", re.IGNORECASE),
]

REFERENCE_HEADING_PATTERNS = [
    re.compile(r"^\s*references\s*$", re.IGNORECASE),
    re.compile(r"^\s*bibliography\s*$", re.IGNORECASE),
    re.compile(r"^\s*reference\s*$", re.IGNORECASE),
]

HEADING_RE = re.compile(r"^\s{0,3}(#{1,6}\s+.*|\d+(\.\d+)*\.?\s+[A-Z].*)$")
PAGE_NUMBER_RE = re.compile(r"^\s*\d+\s*$")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z\-]*")
SENTENCE_BREAK_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")

INLINE_NOISE_PATTERNS = [
    re.compile(r"Copyright.*?ISSN\s+\d{4}-\d{4}", re.IGNORECASE),
    re.compile(r"\b(?:FALL|SPRING|SUMMER|WINTER)\s+\d{4}\s+\d+\b", re.IGNORECASE),
    re.compile(r"\bAI MAGAZINE(?:\s+Articles)?\b", re.IGNORECASE),
    re.compile(r"\bAuthorized licensed use limited to:.*?Restrictions apply\.", re.IGNORECASE),
    re.compile(r"\bPermission to copy without fee.*?(?:\$[\d.]+)?", re.IGNORECASE),
    re.compile(r"\bACM\s+\d{3,}-\d{1,4}/\d{2}/\d{2}.*?(?:\$[\d.]+)?", re.IGNORECASE),
    re.compile(r"\bDownloaded on .*? from IEEE Xplore\..*?Restrictions apply\.", re.IGNORECASE),
    re.compile(r"\bNL LE et al\.\b", re.IGNORECASE),
    re.compile(r"\bEnhancing RSs Using Textual Embeddings from Pre-trained LMs\s+\d+\b", re.IGNORECASE),
]


# 이 함수는 UTF-8 텍스트 파일을 읽어 원본 문자열로 반환한다.
def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# 이 함수는 정리된 문자열을 UTF-8 텍스트 파일로 저장한다.
def write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


# 이 함수는 PDF 복붙 텍스트에서 하이픈 줄바꿈을 먼저 복구한다.
def merge_hyphenated_linebreaks(text: str) -> str:
    return re.sub(r"([A-Za-z])-\s*\n\s*([A-Za-z])", r"\1\2", text)


# 이 함수는 문서 앞쪽에 길게 붙은 제목·저자·저널 메타데이터 블록을 본문 시작점 기준으로 잘라낸다.
def strip_leading_metadata(text: str) -> str:
    abstract_match = re.search(r"\bAbstract\.\s*", text, re.IGNORECASE)
    if abstract_match and abstract_match.start() > 120 and abstract_match.start() < 2500:
        return text[abstract_match.start() :]

    lower_text = text.lower()
    if lower_text.startswith("articles "):
        anchor = lower_text.find("context-aware recommender systems")
        if 0 < anchor < 1500:
            return text[anchor:]

    return text


# 이 함수는 본문 사이에 섞인 계절/저널/쪽수/반복 제목 같은 inline 메타데이터를 제거한다.
def strip_inline_metadata(text: str) -> str:
    cleaned = text
    for pattern in INLINE_NOISE_PATTERNS:
        cleaned = pattern.sub(" ", cleaned)
    return cleaned


# 이 함수는 DOI, 링크, 저작권, 접수일처럼 개념 추출에 방해되는 메타 줄을 판별한다.
def is_noise_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if len(stripped) > 250:
        return False
    alpha_chars = sum(1 for char in stripped if char.isalpha())
    if alpha_chars and stripped.isupper() and alpha_chars >= 8:
        return True
    if PAGE_NUMBER_RE.match(stripped):
        return True
    for pattern in NOISE_LINE_PATTERNS:
        if pattern.search(stripped):
            return True
    if len(stripped) < 4:
        return True
    return False


# 이 함수는 한 줄로 복붙된 PDF 텍스트를 문장과 주요 섹션 기준으로 다시 줄 단위로 나눈다.
def restore_line_structure(text: str) -> List[str]:
    normalized = text
    normalized = re.sub(r"\b(Abstract)\.\s*", r"\n\n\1.\n\n", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\b(References|Bibliography)\b", r"\n\n\1\n\n", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\s+(\d+(\.\d+)*)\s+([A-Z][A-Za-z\-]+)", r"\n\n\1 \3", normalized)
    normalized = SENTENCE_BREAK_RE.sub("\n", normalized)
    return normalized.splitlines()


# 이 함수는 참고문헌 시작 위치를 찾아 그 이후 텍스트를 잘라낼 수 있게 한다.
def find_reference_start(lines: Sequence[str]) -> int | None:
    for index, line in enumerate(lines):
        for pattern in REFERENCE_HEADING_PATTERNS:
            if pattern.match(line.strip()):
                return index
    return None


# 이 함수는 반복적으로 등장하는 짧은 헤더/푸터 줄을 찾아 제거 대상으로 표시한다.
def detect_repeated_header_footer_lines(lines: Sequence[str]) -> set[str]:
    normalized = [normalize_line(line) for line in lines if normalize_line(line)]
    counts = Counter(normalized)
    removable: set[str] = set()
    for line, count in counts.items():
        if count < 2:
            continue
        if len(line) > 120:
            continue
        if "." in line:
            continue
        removable.add(line)
    return removable


# 이 함수는 줄 비교를 위해 공백만 정리한 정규화 문자열을 만든다.
def normalize_line(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


# 이 함수는 줄 단위 노이즈 제거와 참고문헌 절단을 수행한다.
def clean_lines(lines: Sequence[str], keep_references: bool) -> List[str]:
    working = list(lines)
    if not keep_references:
        reference_start = find_reference_start(working)
        if reference_start is not None:
            working = working[:reference_start]

    repeated_lines = detect_repeated_header_footer_lines(working)
    cleaned: List[str] = []
    for line in working:
        normalized = normalize_line(line)
        if not normalized:
            cleaned.append("")
            continue
        if normalized in repeated_lines:
            continue
        if is_noise_line(normalized):
            continue
        cleaned.append(normalized)
    return cleaned


# 이 함수는 줄바꿈으로 잘린 문단을 다시 이어 붙여 개념 추출에 맞는 문단 텍스트로 재구성한다.
def rebuild_paragraphs(lines: Sequence[str]) -> str:
    paragraphs: List[str] = []
    buffer: List[str] = []

    def flush() -> None:
        nonlocal buffer
        if buffer:
            paragraph = " ".join(buffer)
            paragraph = re.sub(r"\s+", " ", paragraph).strip()
            if paragraph:
                paragraphs.append(paragraph)
        buffer = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if HEADING_RE.match(stripped):
            flush()
            paragraphs.append(stripped)
            continue
        buffer.append(stripped)

    flush()
    return "\n\n".join(paragraphs)


# 이 함수는 문서 전체 토큰을 세어 잘린 단어를 붙일 때 참고할 사전 역할의 빈도표를 만든다.
def build_token_counter(text: str) -> Counter:
    return Counter(token.lower() for token in TOKEN_RE.findall(text))


# 이 함수는 띄어쓰기 때문에 잘린 것으로 보이는 단어 쌍을 보수적으로 복구한다.
def repair_split_words(text: str) -> str:
    token_counter = build_token_counter(text)
    split_pattern = re.compile(r"\b([A-Za-z]{2,5})\s+([A-Za-z]{2,10})\b")

    def should_merge(left: str, right: str) -> bool:
        left_lower = left.lower()
        right_lower = right.lower()
        merged = left_lower + right_lower

        if left_lower in STOPWORDS or right_lower in STOPWORDS:
            return False
        if merged in ACADEMIC_TERMS:
            return True
        if token_counter[merged] >= 1:
            return True
        if any(merged.startswith(prefix) for prefix in ACADEMIC_PREFIXES):
            return True
        if left_lower in {
            "re", "rec", "reco", "recom", "con", "contex", "pre", "lang",
            "embed", "inter", "multi", "micro", "hybrid", "parti", "colla",
        }:
            return True
        return False

    previous = None
    repaired = text
    while previous != repaired:
        previous = repaired
        repaired = split_pattern.sub(
            lambda match: (
                match.group(1) + match.group(2)
                if should_merge(match.group(1), match.group(2))
                else match.group(0)
            ),
            repaired,
        )
    return repaired


# 이 함수는 괄호, 특수문자, 과한 공백을 정리해 후속 추출이 안정적으로 돌게 한다.
def normalize_text_surface(text: str) -> str:
    cleaned = text.replace("& quot;", " ").replace("& apos;", " ")
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip() + "\n"


# 이 함수는 PDF 복붙 텍스트에 필요한 전처리 단계를 순서대로 실행한다.
def cleanup_pdf_text(text: str, keep_references: bool) -> str:
    text = strip_leading_metadata(text)
    text = merge_hyphenated_linebreaks(text)
    text = strip_inline_metadata(text)
    lines = text.splitlines()
    if len(lines) <= 3:
        lines = restore_line_structure(text)
    lines = clean_lines(lines, keep_references=keep_references)
    rebuilt = rebuild_paragraphs(lines)
    repaired = repair_split_words(rebuilt)
    return normalize_text_surface(repaired)


# 이 함수는 명령행 인자를 받아 전처리 스크립트 전체 실행을 담당한다.
def main() -> None:
    parser = argparse.ArgumentParser(description="Clean noisy PDF-copied academic text for concept extraction.")
    parser.add_argument("--input", required=True, help="Path to raw copied text/markdown file")
    parser.add_argument("--output", required=True, help="Path to cleaned output file")
    parser.add_argument(
        "--keep-references",
        action="store_true",
        help="Keep the reference section instead of truncating at References/Bibliography",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    raw_text = read_text(input_path)
    cleaned_text = cleanup_pdf_text(raw_text, keep_references=args.keep_references)
    write_text(output_path, cleaned_text)

    print("Saved cleaned text to:", output_path)


if __name__ == "__main__":
    main()
