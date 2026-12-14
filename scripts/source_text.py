"""Generic source-text validity checks; no inference backend."""
import re

def fragment_reason(text):
    if any(text.count(a)!=text.count(b) for a,b in (("(",")"),("[","]"))):return "unbalanced_source_brackets"
    if re.match(r"^(?:[Ss]?\d+[A-H]\.\s*)?\([A-H]\)|^Fig\.?\s*\d",text):return "figure_panel_not_standalone_claim"
    return None
