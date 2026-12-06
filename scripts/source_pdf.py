"""Read-only PDF page rendering and exact source-text localization."""
import re
import unicodedata

import fitz


def tokens(text):
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


def locate_quote(page, quote):
    if not quote.strip():
        return [], "no_quote"
    rectangles = page.search_for(quote)
    if rectangles:
        return rectangles, "pdf_text_search"
    # An exact token sequence tolerates PDF whitespace and ligatures, never
    # replaces the requested sentence with a merely similar passage.
    wanted = tokens(quote)
    if len(wanted) < 4:
        return [], "not_found"
    for sort in (False, True):
        words = page.get_text("words", sort=sort)
        stream = [(token, fitz.Rect(word[:4])) for word in words for token in tokens(word[4])]
        values = [item[0] for item in stream]
        for start in range(len(values)-len(wanted)+1):
            if values[start:start+len(wanted)] == wanted:
                return [item[1] for item in stream[start:start+len(wanted)]], "exact_normalized_token_sequence"
    return [], "not_found"


def page_metadata(path, page_number, quote=""):
    with fitz.open(path) as doc:
        if not 1 <= page_number <= len(doc):
            raise ValueError("PDF page is out of range")
        page = doc[page_number-1]
        rects, method = locate_quote(page, quote)
        bounds = page.rect
        highlights = []
        for rect in rects:
            box = (rect * page.rotation_matrix) & bounds
            if box.is_empty:
                continue
            highlights.append(dict(x=(box.x0-bounds.x0)/bounds.width,
                y=(box.y0-bounds.y0)/bounds.height, width=box.width/bounds.width,
                height=box.height/bounds.height))
        return dict(page=page_number, page_count=len(doc), width=bounds.width,
            height=bounds.height, highlights=highlights, match_method=method,
            match_status="matched" if highlights else "not_found" if quote else "page_only")


def render_page(path, page_number):
    with fitz.open(path) as doc:
        if not 1 <= page_number <= len(doc):
            raise ValueError("PDF page is out of range")
        page = doc[page_number-1]
        # Bound memory even for unusually large uploaded page dimensions.
        scale = min(1.6, 1800/max(page.rect.width, page.rect.height))
        return page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False).tobytes("png")
