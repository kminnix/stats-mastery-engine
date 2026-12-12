"""Unified assignment progression normalization and live block-based score calculation.

Supports:
- Practice (`all_hints`): persistent retries with hints ON until `count` correct solves (100%).
- Guided -> Independent (`scaffold`, plus legacy `mastery`):
  1. Guided Warm-Up (Hints ON): must solve 1 guided problem correctly before unlocking solo.
  2. Independent Solves (Hints OFF): cumulative `X` (`required_solo_solves`) correct solves.
  3. On Independent Miss: keeps earned solo passes; either auto-enables hints (`auto_hints`)
     or lets the student choose Hints On vs. Retry Solo (`student_choice`).
  4. Guided Warm-Up Credit: teacher-configurable (`percent`, `equal_share` = 1/(X+1), or `none`).
  5. Safety Net / Attempt Cap: optional auto-100% after N solo attempts (default 2 for Guided
     Practice preset, None for Mastery preset), plus optional hard `max_attempts` cap
     (default None = unlimited).
- Assessment Mode (`no_hints`): fixed count of unassisted questions.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


GUIDED_PRACTICE_PRESET: Dict[str, Any] = {
    "mode": "scaffold",
    "required_solo_solves": 1,
    "guided_credit_mode": "percent",
    "guided_credit_pct": 50,
    "on_solo_miss": "auto_hints",
    "safety_net_solo_attempts": 2,
    "max_attempts": None,
    "guidance_mode": "walkthrough",
    "setup_help_mode": "off",
}

MASTERY_PRESET: Dict[str, Any] = {
    "mode": "scaffold",
    "required_solo_solves": 2,
    "guided_credit_mode": "equal_share",
    "guided_credit_pct": 33,
    "on_solo_miss": "student_choice",
    "safety_net_solo_attempts": None,
    "max_attempts": None,
    "guidance_mode": "walkthrough",
    "setup_help_mode": "off",
}


PRACTICE_PRESET: Dict[str, Any] = {
    "mode": "all_hints",
    "required_solo_solves": 1,
    "guided_credit_mode": "percent",
    "guided_credit_pct": 50,
    "on_solo_miss": "auto_hints",
    "safety_net_solo_attempts": None,
    "max_attempts": None,
    "guidance_mode": "walkthrough",
    "setup_help_mode": "off",
}

PRACTICE_NO_HINTS_PRESET: Dict[str, Any] = {
    "mode": "no_hints",
    "required_solo_solves": 1,
    "guided_credit_mode": "percent",
    "guided_credit_pct": 50,
    "on_solo_miss": "auto_hints",
    "safety_net_solo_attempts": None,
    "max_attempts": None,
    "guidance_mode": "independent",
    "setup_help_mode": "off",
}

DEFAULT_ASSIGNMENT_PRESETS: Dict[str, Dict[str, Any]] = {
    "guided_practice": dict(GUIDED_PRACTICE_PRESET),
    "mastery": dict(MASTERY_PRESET),
    "practice": dict(PRACTICE_PRESET),
    "practice_no_hints": dict(PRACTICE_NO_HINTS_PRESET),
}


def _int_or_none(value: Any, low: int, high: int) -> Optional[int]:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return max(low, min(high, parsed))


def _clamp_int(value: Any, default: int, low: int, high: int) -> int:
    parsed = _int_or_none(value, low, high)
    return default if parsed is None else parsed


def resolve_assignment_defaults(
    tool_policy: Optional[Dict[str, Any]] = None,
    assignment_defaults: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Resolves effective assignment progression defaults from class tool_policy and assignment overrides."""
    policy = tool_policy if isinstance(tool_policy, dict) else {}
    overrides = assignment_defaults if isinstance(assignment_defaults, dict) else {}

    raw_mode = overrides.get("mode", policy.get("default_assignment_mode", "scaffold"))
    if raw_mode == "mastery":
        base = dict(MASTERY_PRESET)
        mode = "scaffold"
    elif raw_mode in ("all_hints", "scaffold", "no_hints"):
        base = dict(GUIDED_PRACTICE_PRESET)
        mode = raw_mode
    else:
        base = dict(GUIDED_PRACTICE_PRESET)
        mode = "scaffold"

    required_solo = _clamp_int(
        overrides.get(
            "required_solo_solves",
            overrides.get(
                "required_passes",
                policy.get("default_guided_required_solo", base["required_solo_solves"]),
            ),
        ),
        base["required_solo_solves"],
        1,
        50,
    )

    credit_mode = overrides.get(
        "guided_credit_mode",
        policy.get("default_guided_credit_mode", base["guided_credit_mode"]),
    )
    if credit_mode not in ("percent", "equal_share", "none"):
        credit_mode = base["guided_credit_mode"]

    credit_pct = _clamp_int(
        overrides.get(
            "guided_credit_pct",
            policy.get("default_guided_credit_pct", base["guided_credit_pct"]),
        ),
        base["guided_credit_pct"],
        0,
        100,
    )

    on_solo_miss = overrides.get(
        "on_solo_miss",
        policy.get("default_guided_on_solo_miss", base["on_solo_miss"]),
    )
    if on_solo_miss not in ("auto_hints", "student_choice"):
        on_solo_miss = base["on_solo_miss"]

    if "safety_net_solo_attempts" in overrides:
        safety_net = _int_or_none(overrides.get("safety_net_solo_attempts"), 1, 50)
    elif "default_guided_safety_net" in policy:
        safety_net = _int_or_none(policy.get("default_guided_safety_net"), 1, 50)
    else:
        safety_net = base["safety_net_solo_attempts"]

    if "max_attempts" in overrides:
        max_attempts = _int_or_none(overrides.get("max_attempts"), 1, 100)
    elif "default_guided_max_attempts" in policy:
        max_attempts = _int_or_none(policy.get("default_guided_max_attempts"), 1, 100)
    else:
        max_attempts = base["max_attempts"]

    guidance_mode = overrides.get(
        "guidance_mode",
        policy.get("default_assignment_guidance_mode", base["guidance_mode"]),
    )
    if guidance_mode not in ("walkthrough", "fading", "independent", "error_blueprint"):
        guidance_mode = "walkthrough"

    setup_help_mode = overrides.get(
        "setup_help_mode",
        policy.get("default_setup_help_mode", base.get("setup_help_mode", "off")),
    )
    if setup_help_mode not in ("off", "after_miss", "always"):
        setup_help_mode = "off"

    return {
        "mode": mode,
        "required_solo_solves": required_solo,
        "guided_credit_mode": credit_mode,
        "guided_credit_pct": credit_pct,
        "on_solo_miss": on_solo_miss,
        "safety_net_solo_attempts": safety_net,
        "max_attempts": max_attempts,
        "guidance_mode": guidance_mode,
        "setup_help_mode": setup_help_mode,
    }


def compute_guided_credit_pct(block_state: Dict[str, Any]) -> float:
    """Returns the percentage (0..100) awarded for completing the Guided Warm-Up (Hint ON)."""
    required_solo = _clamp_int(
        block_state.get("requiredSoloSolves", block_state.get("requiredPasses", block_state.get("required_solo_solves", 1))),
        1,
        1,
        50,
    )
    credit_mode = block_state.get("guidedCreditMode", block_state.get("guided_credit_mode"))
    if credit_mode == "none":
        return 0.0
    if credit_mode == "equal_share":
        return 100.0 / float(required_solo + 1)
    if credit_mode == "percent":
        raw_pct = block_state.get("guidedCreditPct", block_state.get("guided_credit_pct", 50))
        try:
            pct = float(raw_pct)
        except (TypeError, ValueError):
            pct = 50.0
        return max(0.0, min(100.0, pct))
    # Legacy fallback: old mastery blocks default to equal share; old scaffold defaults to 50%
    if block_state.get("mode") == "mastery":
        return 100.0 / float(required_solo + 1)
    return 50.0


def compute_block_score_fraction(block_state: Dict[str, Any]) -> float:
    """Computes a block's earned credit as a fraction in [0.0, 1.0]."""
    if not isinstance(block_state, dict):
        return 0.0
    mode = block_state.get("mode", "scaffold")

    if mode in ("scaffold", "mastery"):
        completed = bool(block_state.get("completed"))
        max_reached = bool(block_state.get("maxAttemptsReached", block_state.get("max_attempts_reached")))
        if completed and not max_reached:
            return 1.0
        first_guided = bool(
            block_state.get(
                "firstGuidedPassed",
                block_state.get("guidedPassed", False),
            )
        )
        clean_passes = max(0, _clamp_int(block_state.get("cleanPassesCount", 0), 0, 0, 100))
        if not first_guided and clean_passes == 0:
            return 0.0
        required_solo = _clamp_int(
            block_state.get("requiredSoloSolves", block_state.get("requiredPasses", 1)),
            1,
            1,
            50,
        )
        guided_frac = compute_guided_credit_pct(block_state) / 100.0
        solo_frac = min(1.0, float(clean_passes) / float(required_solo))
        return max(0.0, min(1.0, guided_frac + (1.0 - guided_frac) * solo_frac))

    count = max(1, _clamp_int(block_state.get("count", 1), 1, 1, 50))
    if mode == "all_hints":
        if block_state.get("completed"):
            return 1.0
        correct = max(0, _clamp_int(block_state.get("correctCount", block_state.get("completedCount", 0)), 0, 0, 50))
        return max(0.0, min(1.0, float(correct) / float(count)))

    # Assessment mode (`no_hints`) or other fixed-count block
    earned = block_state.get("earnedPoints")
    if isinstance(earned, (int, float)):
        return max(0.0, min(1.0, float(earned) / float(count)))
    correct = max(0, _clamp_int(block_state.get("correctCount", 0), 0, 0, 50))
    return max(0.0, min(1.0, float(correct) / float(count)))


def _block_weight(block_state: Dict[str, Any]) -> float:
    mode = block_state.get("mode", "scaffold")
    if mode in ("scaffold", "mastery"):
        return 1.0
    return float(max(1, _clamp_int(block_state.get("count", 1), 1, 1, 50)))


def compute_draft_live_progress(
    task: Optional[Dict[str, Any]],
    state: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Computes live percentage (0..100) and per-block summaries for an in-progress draft."""
    state = state if isinstance(state, dict) else {}
    block_states = state.get("blockStates")
    blocks_meta = state.get("blocks") if isinstance(state.get("blocks"), list) else []
    config_blocks = ((task or {}).get("config") or {}).get("blocks") or []

    if isinstance(block_states, list) and len(block_states) > 0:
        total_weight = 0.0
        earned_weight = 0.0
        completed_blocks = 0
        summaries: List[Dict[str, Any]] = []
        for idx, b_state in enumerate(block_states):
            if not isinstance(b_state, dict):
                continue
            meta = blocks_meta[idx] if idx < len(blocks_meta) and isinstance(blocks_meta[idx], dict) else (
                config_blocks[idx] if idx < len(config_blocks) and isinstance(config_blocks[idx], dict) else {}
            )
            weight = _block_weight(b_state)
            frac = compute_block_score_fraction(b_state)
            total_weight += weight
            earned_weight += weight * frac
            is_complete = bool(b_state.get("completed"))
            if is_complete:
                completed_blocks += 1
            mode = b_state.get("mode", "scaffold")
            required_solo = _clamp_int(
                b_state.get("requiredSoloSolves", b_state.get("requiredPasses", 1)),
                1,
                1,
                50,
            )
            summaries.append({
                "index": idx + 1,
                "id": b_state.get("id") or meta.get("id") or f"blk_{idx + 1}",
                "topic": meta.get("topic") or b_state.get("topic") or "",
                "title": meta.get("title") or meta.get("topic") or f"Block {idx + 1}",
                "mode": mode,
                "phase": b_state.get("phase") or ("independent" if mode == "no_hints" else "guided"),
                "score_pct": int(round(frac * 100)),
                "completed": is_complete,
                "max_attempts_reached": bool(b_state.get("maxAttemptsReached")),
                "first_guided_passed": bool(b_state.get("firstGuidedPassed", b_state.get("guidedPassed", False))),
                "clean_passes": max(0, _clamp_int(b_state.get("cleanPassesCount", 0), 0, 0, 100)),
                "required_solo": required_solo,
                "solo_attempts": max(0, _clamp_int(b_state.get("soloAttemptsCount", b_state.get("attemptsCount", 0)), 0, 0, 500)),
                "safety_net_solo_attempts": _int_or_none(b_state.get("safetyNetSoloAttempts"), 1, 50),
                "max_attempts": _int_or_none(b_state.get("maxAttempts"), 1, 100),
                "correct_count": max(0, _clamp_int(b_state.get("correctCount", 0), 0, 0, 50)),
                "count": max(1, _clamp_int(b_state.get("count", 1), 1, 1, 50)),
            })
        live_score = int(round((earned_weight / total_weight) * 100)) if total_weight > 0 else 0
        live_score = max(0, min(100, live_score))
        return {
            "live_score": live_score,
            "earned_weight": round(earned_weight, 4),
            "total_weight": round(total_weight, 4),
            "completed_blocks": completed_blocks,
            "total_blocks": len(summaries),
            "block_summaries": summaries,
        }

    # Fallback for non-block tasks (legacy questions/skills drafts)
    if isinstance(state.get("liveScore"), (int, float)):
        score = max(0, min(100, int(round(float(state["liveScore"])))))
    else:
        responses = [r for r in (state.get("responses") or []) if isinstance(r, dict)]
        total_q = max(
            len(state.get("questionQueue") or []),
            int(state.get("totalQuestions") or 0),
            len(responses),
        )
        earned = sum(
            float(r["score"]) if isinstance(r.get("score"), (int, float)) else (1.0 if r.get("correct") else 0.0)
            for r in responses
        )
        score = max(0, min(100, int(round((earned / total_q) * 100)))) if total_q > 0 else 0
    return {
        "live_score": score,
        "earned_weight": 0.0,
        "total_weight": 0.0,
        "completed_blocks": 0,
        "total_blocks": 0,
        "block_summaries": [],
    }
