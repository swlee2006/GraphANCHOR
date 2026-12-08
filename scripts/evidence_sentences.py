"""Conservative scientific sentence splitting that preserves exact source strings."""
import re

ABBREVIATION=re.compile(r'(?:\b(?:figs?|eqs?|refs?|tables?|dr|prof|vs|no|approx|etc)\.|\bet\s+al\.|\be\.g\.|\bi\.e\.)$',re.I)


def split_sentences(text):
    boundaries=[0]
    for match in re.finditer(r'(?<=[.!?])\s+(?=[A-Z0-9("“])',text):
        if not ABBREVIATION.search(text[:match.start()]):boundaries.append(match.end())
    boundaries.append(len(text))
    return [text[a:b].strip() for a,b in zip(boundaries,boundaries[1:]) if text[a:b].strip()]
