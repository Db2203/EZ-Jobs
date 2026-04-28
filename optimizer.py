"""LLM-powered CV rewriter.

Calls the Anthropic API with prompt caching on the system message so that
repeated runs on the same JD are cheap.
"""

from __future__ import annotations

import json
import os
import re

from anthropic import Anthropic

from prompts import SYSTEM_PROMPT, build_user_message

DEFAULT_MODEL = "claude-sonnet-4-6"
FAST_MODEL = "claude-haiku-4-5-20251001"


class OptimizerError(RuntimeError):
    pass


def _client() -> Anthropic:
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        raise OptimizerError("ANTHROPIC_API_KEY is not set. Add it to .env or your environment.")
    return Anthropic(api_key=key)


def _extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise OptimizerError(f"Model did not return valid JSON: {e}") from e
        return json.loads(match.group(0))


def optimize(
    cv: dict,
    jd: dict,
    score_report: dict,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 4096,
) -> tuple[dict, dict]:
    """Returns (optimized_cv, raw_response_dict).

    The optimized CV preserves the source contact block and meta unchanged.
    """
    client = _client()
    user_msg = build_user_message(cv, jd, score_report)

    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=[
            {
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": user_msg}],
    )

    raw_text = "".join(block.text for block in response.content if block.type == "text")
    payload = _extract_json(raw_text)

    optimized = dict(cv)
    optimized["contact"] = cv.get("contact", {})
    optimized["_meta"] = dict(cv.get("_meta", {}))
    optimized["_meta"]["optimized"] = True
    optimized["_meta"]["model"] = model
    optimized["_meta"]["section_order"] = payload.get(
        "section_order",
        ["summary", "skills", "experience", "projects", "education"],
    )
    optimized["_meta"]["changes_summary"] = payload.get("changes_summary", [])
    optimized["_meta"]["unsupported_skills"] = payload.get("unsupported_skills", [])

    optimized["summary"] = payload.get("summary", cv.get("summary", ""))
    optimized["experience"] = payload.get("experience", cv.get("experience", []))
    optimized["education"] = payload.get("education", cv.get("education", []))
    optimized["skills"] = payload.get("skills", cv.get("skills", []))
    optimized["projects"] = payload.get("projects", cv.get("projects", []))

    usage = getattr(response, "usage", None)
    debug = {
        "model": model,
        "input_tokens": getattr(usage, "input_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
        "cache_creation_input_tokens": getattr(usage, "cache_creation_input_tokens", None),
        "cache_read_input_tokens": getattr(usage, "cache_read_input_tokens", None),
        "stop_reason": getattr(response, "stop_reason", None),
    }
    return optimized, debug
