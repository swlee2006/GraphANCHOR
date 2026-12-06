#!/usr/bin/env python
"""
Extract plaintext from PDFs with best-effort fallbacks.

Priority order:
1. PyMuPDF (`fitz`) when available
2. pypdf when available
3. legacy no-dependency stream scraping fallback

The first two produce substantially better text for academic PDFs than the
previous stream-only heuristic, especially for modern conference papers.
"""

from __future__ import annotations

import argparse
import re
import zlib
from pathlib import Path
from typing import Callable

try:
    import fitz  # type: ignore
except ImportError:  # pragma: no cover - optional dependency
    fitz = None

try:
    from pypdf import PdfReader  # type: ignore
except ImportError:  # pragma: no cover - optional dependency
    PdfReader = None


STREAM_RE = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)
TEXT_OBJECT_RE = re.compile(rb"\(([^()]*)\)")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
SPACED_CAPS_RE = re.compile(r"\b(?:[A-Z]\s+){3,}[A-Z]\b")


def normalize_surface(text: str) -> str:
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = CONTROL_CHARS_RE.sub(" ", cleaned)
    cleaned = cleaned.replace("\u00a0", " ")
    cleaned = cleaned.replace("\uf0b7", " ")
    cleaned = collapse_spaced_caps(cleaned)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip() + "\n"


def collapse_spaced_caps(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        letters = token.split()
        if len(letters) < 4:
            return token
        return "".join(letters)

    return SPACED_CAPS_RE.sub(repl, text)


def extract_with_pymupdf(pdf_path: Path) -> str:
    assert fitz is not None
    doc = fitz.open(pdf_path)
    pages: list[str] = []
    for page in doc:
        page_text = page.get_text("text", sort=True)
        if page_text.strip():
            pages.append(page_text.strip())
    return normalize_surface("\n\n".join(pages))


def extract_with_pypdf(pdf_path: Path) -> str:
    assert PdfReader is not None
    reader = PdfReader(str(pdf_path))
    pages: list[str] = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        if page_text.strip():
            pages.append(page_text.strip())
    return normalize_surface("\n\n".join(pages))


def decode_pdf_literal(raw: bytes) -> str:
    pieces: list[str] = []
    index = 0
    while index < len(raw):
        byte = raw[index]
        if byte == 92:  # backslash
            index += 1
            if index >= len(raw):
                break
            escaped = raw[index]
            if escaped in b"nrtbf":
                mapping = {
                    ord("n"): "\n",
                    ord("r"): "\r",
                    ord("t"): "\t",
                    ord("b"): "\b",
                    ord("f"): "\f",
                }
                pieces.append(mapping.get(escaped, ""))
            elif escaped in b"()\\":
                pieces.append(chr(escaped))
            elif 48 <= escaped <= 55:
                octal_digits = bytes([escaped])
                for _ in range(2):
                    if index + 1 < len(raw) and 48 <= raw[index + 1] <= 55:
                        index += 1
                        octal_digits += bytes([raw[index]])
                    else:
                        break
                pieces.append(chr(int(octal_digits, 8)))
            else:
                pieces.append(chr(escaped))
        else:
            pieces.append(chr(byte))
        index += 1
    return "".join(pieces)


def decompress_stream(stream: bytes) -> bytes:
    try:
        return zlib.decompress(stream)
    except zlib.error:
        return stream


def extract_with_legacy_fallback(pdf_path: Path) -> str:
    data = pdf_path.read_bytes()
    segments: list[str] = []

    for stream in STREAM_RE.findall(data):
        payload = decompress_stream(stream)
        if b"Tj" not in payload and b"TJ" not in payload:
            continue

        for literal in TEXT_OBJECT_RE.findall(payload):
            decoded = decode_pdf_literal(literal).strip()
            if decoded:
                segments.append(decoded)

    return normalize_surface(" ".join(segments))


def pick_extractor() -> tuple[str, Callable[[Path], str]]:
    if fitz is not None:
        return "pymupdf", extract_with_pymupdf
    if PdfReader is not None:
        return "pypdf", extract_with_pypdf
    return "legacy", extract_with_legacy_fallback


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract plaintext from a PDF.")
    parser.add_argument("--input", required=True, help="Path to PDF file")
    parser.add_argument("--output", required=True, help="Path to output text/markdown file")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    method_name, extractor = pick_extractor()
    text = extractor(input_path)
    output_path.write_text(text, encoding="utf-8")
    print(f"Saved extracted text to: {output_path}")
    print(f"Extraction method: {method_name}")


if __name__ == "__main__":
    main()
