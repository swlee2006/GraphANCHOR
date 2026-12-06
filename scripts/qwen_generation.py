"""Explicit serving controls, shared by D, context resolution and E."""
import os

def generation_options(effort="low",mode=None):
    mode=mode or os.environ.get("GRAPHANCHOR_QWEN_THINKING","server_default")
    if mode not in {"server_default","disabled"}:raise ValueError("Unknown thinking policy")
    if mode=="disabled":
        return dict(reasoning_effort="none",extra_body={"chat_template_kwargs":{"enable_thinking":False}})
    return dict(reasoning_effort=effort)

def policy_key(legacy,mode=None):
    mode=mode or os.environ.get("GRAPHANCHOR_QWEN_THINKING","server_default")
    if mode=="disabled":return dict(legacy=legacy,generation=generation_options(mode=mode))
    return legacy
