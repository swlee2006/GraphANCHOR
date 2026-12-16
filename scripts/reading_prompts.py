"""One domain-independent, versioned protocol for every paper and textbook."""

from prompt_store import prompt_text
POLICY_VERSION='reading-grounding-2026-12-v1'

PLAN=prompt_text("reading_prompts", "PLAN")

DISCOVER=prompt_text("reading_prompts", "DISCOVER")

TRIAGE=prompt_text("reading_prompts", "TRIAGE")

REVIEW=prompt_text("reading_prompts", "REVIEW")

ADJUDICATE=prompt_text("reading_prompts", "ADJUDICATE")

PRECISION=ADJUDICATE+prompt_text("reading_prompts", "PRECISION_suffix")

GAP_PLAN=prompt_text("reading_prompts", "GAP_PLAN")

ADAPT=prompt_text("reading_prompts", "ADAPT")
