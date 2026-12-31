"""Server-side problem sanitization and grading for live Assessments (taskType == 'test')."""

from __future__ import annotations

import ast
import math
import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple


_STRIPPED_PROBLEM_KEYS = (
    "expected",
    "expected_answers",
    "answer",
    "solution",
    "exemplar",
    "model_conclusion",
    "tolerance",
)

_SAFE_METADATA_KEYS = (
    "alpha",
    "n",
    "n1",
    "n2",
    "sample_sizes",
    "conf_level",
    "confidence",
    "frq_conclusion_eligible",
    "notation_style",
    "custom_question_id",
    "custom_question_type",
    "has_variables",
)

_SAFE_DATA_KEYS = (
    "topic",
    "is_test",
    "frq_kind",
    "parameter_symbol",
    "is_custom_frq",
    "grading_mode",
    "komorebi_hint",
)


def sanitize_problem_for_student_test(problem: Any) -> Any:
    """Return a deep copy of a locked Assessment problem with all answer keys and solutions stripped."""
    if not isinstance(problem, dict):
        return problem
    sanitized = deepcopy(problem)
    for key in _STRIPPED_PROBLEM_KEYS:
        sanitized.pop(key, None)

    steps = sanitized.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if not isinstance(step, dict):
                continue
            for key in _STRIPPED_PROBLEM_KEYS:
                step.pop(key, None)
            for list_key in ("components", "inputs", "fields"):
                items = step.get(list_key)
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict):
                            for key in _STRIPPED_PROBLEM_KEYS:
                                item.pop(key, None)

    metadata = sanitized.get("metadata")
    if isinstance(metadata, dict):
        frq_eligible = bool(metadata.get("alternative") and metadata.get("parameter_description"))
        safe_meta = {k: metadata[k] for k in _SAFE_METADATA_KEYS if k in metadata}
        if "alpha" not in safe_meta and metadata.get("expected_alpha") is not None:
            safe_meta["alpha"] = metadata["expected_alpha"]
        if frq_eligible:
            safe_meta["frq_conclusion_eligible"] = True
        sanitized["metadata"] = safe_meta

    data = sanitized.get("data")
    if isinstance(data, dict):
        sanitized["data"] = {k: data[k] for k in _SAFE_DATA_KEYS if k in data}

    venn = sanitized.get("venn_diagram")
    if isinstance(venn, dict):
        sanitized["venn_diagram"] = {k: venn[k] for k in ("label_a", "label_b") if k in venn}

    sanitized["_server_graded"] = True
    return sanitized


def sanitize_draft_for_student_test(row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Return a student-safe copy of an assessment_drafts row with all locked answer keys stripped."""
    if not isinstance(row, dict):
        return row
    out = deepcopy(row)
    state = out.get("state")
    if not isinstance(state, dict):
        return out

    # Never expose internal server-side grade ledger, timer fields, or raw answer keys.
    state.pop("_server_grades", None)
    state.pop("_started_at", None)
    state.pop("_extra_time_minutes", None)

    locked = state.get("locked_problems")
    if isinstance(locked, dict):
        for entry in locked.values():
            if isinstance(entry, dict) and isinstance(entry.get("problem"), dict):
                entry["problem"] = sanitize_problem_for_student_test(entry["problem"])

    q_states = state.get("questionsState")
    if isinstance(q_states, list):
        for q_state in q_states:
            if not isinstance(q_state, dict):
                continue
            if isinstance(q_state.get("problem"), dict):
                q_state["problem"] = sanitize_problem_for_student_test(q_state["problem"])
            q_state.pop("solutionHtml", None)
            if "solutionDisplay" in q_state:
                q_state["solutionDisplay"] = "none"

    block_states = state.get("blockStates")
    if isinstance(block_states, list):
        for b_state in block_states:
            if isinstance(b_state, dict) and isinstance(b_state.get("cachedProblem"), dict):
                b_state["cachedProblem"] = sanitize_problem_for_student_test(b_state["cachedProblem"])

    return out


def _convert_simple_latex(expr: str) -> str:
    """Convert common MathLive LaTeX arithmetic expressions into Python-evaluable syntax."""
    s = expr.replace("\\left", "").replace("\\right", "")
    s = s.replace("\\cdot", "*").replace("\\times", "*").replace("\\div", "/")
    s = s.replace("\\,", "").replace("\\ ", "").replace("\\!", "")

    # Expand nested \frac{a}{b} and \sqrt{a} iteratively.
    def _extract_braced(text: str, start: int) -> Optional[Tuple[str, int]]:
        if start >= len(text) or text[start] != "{":
            return None
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    return text[start + 1:i], i + 1
        return None

    for _ in range(12):
        idx = s.find("\\frac")
        if idx < 0:
            break
        pos = idx + 5
        while pos < len(s) and s[pos].isspace():
            pos += 1
        num = _extract_braced(s, pos)
        if not num:
            break
        num_str, next_pos = num
        while next_pos < len(s) and s[next_pos].isspace():
            next_pos += 1
        den = _extract_braced(s, next_pos)
        if not den:
            break
        den_str, end_pos = den
        s = s[:idx] + f"(({num_str})/({den_str}))" + s[end_pos:]

    for _ in range(12):
        idx = s.find("\\sqrt")
        if idx < 0:
            break
        pos = idx + 5
        while pos < len(s) and s[pos].isspace():
            pos += 1
        arg = _extract_braced(s, pos)
        if not arg:
            break
        arg_str, end_pos = arg
        s = s[:idx] + f"sqrt({arg_str})" + s[end_pos:]

    s = s.replace("{", "(").replace("}", ")")
    return s


def evaluate_student_numeric_input(raw: Any) -> Optional[float]:
    """Safely evaluate a numeric answer or arithmetic expression (matching app.js evaluateMathInput)."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        return val if math.isfinite(val) else None
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    percent_count = text.count("%")
    if percent_count:
        if percent_count != 1 or not re.search(r"%\s*$", text):
            return None
        base = evaluate_student_numeric_input(text[:text.rfind("%")].strip())
        return base / 100.0 if base is not None else None

    s = (
        text.replace("−", "-")
        .replace("–", "-")
        .replace("×", "*")
        .replace("·", "*")
        .replace("²", "^2")
        .replace("³", "^3")
    )
    s = re.sub(r"√\s*\(", "sqrt(", s)
    s = re.sub(r"√\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", s)
    if "\\" in s or "{" in s or "}" in s:
        s = _convert_simple_latex(s)
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    s = s.replace("^", "**")

    if not re.fullmatch(r"[\d\s.+\-*/()a-zA-Z]+", s):
        return None
    words = re.findall(r"[a-zA-Z]+", s)
    if any(w.lower() != "sqrt" for w in words):
        return None
    s = re.sub(r"\bsqrt\b", "sqrt", s, flags=re.IGNORECASE)
    # Support implicit multiplication like 2(3+4) or (2)(3) or 2sqrt(4).
    s = re.sub(r"(\d|\))\s*(\(|sqrt\()", r"\1*\2", s)

    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError:
        return None

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            v = _eval(node.operand)
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)):
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Pow):
                if abs(right) > 100:
                    raise ValueError("Exponent too large")
                return left ** right
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "sqrt"
            and len(node.args) == 1
            and not node.keywords
        ):
            arg_val = _eval(node.args[0])
            if arg_val < 0:
                raise ValueError("sqrt of negative number")
            return math.sqrt(arg_val)
        raise ValueError("Unsupported expression")

    try:
        out = _eval(tree)
        return out if math.isfinite(out) else None
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def is_select_definition(definition: Dict[str, Any]) -> bool:
    return (not definition.get("venn_region")) and (
        definition.get("type") == "select" or definition.get("input_type") == "select"
    )


def is_text_definition(definition: Dict[str, Any]) -> bool:
    return (not definition.get("venn_region")) and (
        definition.get("type") == "text" or definition.get("input_type") == "text"
    )


def _normalize_short_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip()).casefold()


def get_step_input_definitions(problem: Dict[str, Any], step: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Mirror app.js getStageInputDefinitions(step) for server-side step grading."""
    components = step.get("components")
    if isinstance(components, list) and components:
        result = []
        meta = problem.get("metadata") if isinstance(problem.get("metadata"), dict) else {}
        for comp in components:
            if not isinstance(comp, dict):
                continue
            item = dict(comp)
            if not item.get("input_type"):
                item["input_type"] = (
                    "select" if item.get("type") == "select"
                    else ("text" if item.get("type") == "text" else "number")
                )
            if item.get("id") == "stage-pval" and "expected_pval" in meta:
                item["expected"] = [meta["expected_pval"]]
            result.append(item)
        return result

    if step.get("input_type") == "compound":
        fields = step.get("inputs") or step.get("fields") or []
        result = []
        for field in fields:
            if not isinstance(field, dict):
                continue
            item = dict(field)
            if not item.get("input_type"):
                item["input_type"] = (
                    "select" if item.get("type") == "select"
                    else ("text" if item.get("type") == "text" else "number")
                )
            result.append(item)
        return result

    step_input_type = step.get("input_type")
    if step_input_type == "select":
        resolved_type, resolved_input_type = "select", "select"
    elif step_input_type == "text":
        resolved_type, resolved_input_type = "text", "text"
    elif step_input_type == "math":
        resolved_type, resolved_input_type = "number", "math"
    else:
        resolved_type, resolved_input_type = "number", "number"
    return [{
        "id": None,
        "type": resolved_type,
        "input_type": resolved_input_type,
        "options": step.get("options"),
        "placeholder": step.get("placeholder"),
        "expected": step.get("expected"),
        "tolerance": step.get("tolerance"),
    }]


def get_allowed_step_attempts(
    problem: Dict[str, Any],
    step: Dict[str, Any],
    block_config: Optional[Dict[str, Any]] = None,
    extra_attempts: int = 0,
) -> int:
    """Mirror app.js getAllowedStepAttempts(step)."""
    extra = max(0, int(extra_attempts or 0))
    if isinstance(block_config, dict):
        raw_limit = block_config.get("max_step_attempts")
        try:
            configured = int(raw_limit) if raw_limit is not None else None
        except (TypeError, ValueError):
            configured = None
        if configured is not None and 1 <= configured <= 5:
            return configured + extra
    definitions = get_step_input_definitions(problem, step)
    mc_count = sum(1 for d in definitions if is_select_definition(d))
    num_count = len(definitions) - mc_count
    if mc_count and num_count:
        return 3 + extra
    if mc_count:
        return (2 if mc_count >= 3 else 1) + extra
    return 2 + extra


def grade_step_answers(
    problem: Dict[str, Any],
    step: Dict[str, Any],
    answers: List[str],
    *,
    is_whole_question: bool = False,
) -> Tuple[bool, str]:
    """Grade one step's list of answers against the locked problem.

    Returns (step_correct, reveal_expected_text).
    """
    definitions = get_step_input_definitions(problem, step)
    if not definitions:
        return False, ""
    if len(answers) < len(definitions):
        answers = list(answers) + [""] * (len(definitions) - len(answers))

    step_correct = True
    expected_display_parts: List[str] = []

    for idx, definition in enumerate(definitions):
        raw_expected = definition.get("expected")
        if isinstance(raw_expected, list):
            expected_list = raw_expected
        elif raw_expected is not None:
            expected_list = [raw_expected]
        else:
            expected_list = []

        if expected_list:
            expected_display_parts.append(str(expected_list[0]))

        ans = str(answers[idx] if idx < len(answers) else "").strip()
        if is_select_definition(definition):
            if not any(str(exp) == ans for exp in expected_list):
                step_correct = False
        elif is_text_definition(definition):
            norm_ans = _normalize_short_text(ans)
            if not norm_ans or not any(
                _normalize_short_text(exp) == norm_ans
                for exp in expected_list
                if str(exp or "").strip()
            ):
                step_correct = False
        else:
            val = evaluate_student_numeric_input(ans)
            tol = definition.get("tolerance")
            if tol is None:
                tol = step.get("tolerance")
            if tol is None:
                tol = 0.005 if (definition.get("venn_region") or not is_whole_question) else 0.0
            try:
                tol_f = float(tol)
            except (TypeError, ValueError):
                tol_f = 0.005

            matched = False
            if val is not None:
                for exp in expected_list:
                    try:
                        exp_f = float(exp)
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(exp_f) and abs(val - exp_f) <= tol_f:
                        matched = True
                        break
            if not matched:
                step_correct = False

    return step_correct, ", ".join(expected_display_parts)


def compute_server_assessment_score(state: Dict[str, Any], total_questions: int) -> Tuple[int, float]:
    """Compute authoritative 0-100 score and earned points from server-verified grades."""
    if total_questions <= 0:
        return 0, 0.0
    grades = state.get("_server_grades")
    if not isinstance(grades, dict):
        return 0, 0.0
    earned = 0.0
    for q_num in range(1, total_questions + 1):
        entry = grades.get(str(q_num))
        if not isinstance(entry, dict):
            continue
        raw_score = entry.get("score")
        if isinstance(raw_score, (int, float)) and math.isfinite(float(raw_score)):
            earned += max(0.0, min(1.0, float(raw_score)))
        elif entry.get("correct") is True:
            earned += 1.0
    earned = round(earned, 6)
    score_pct = int(round((earned / total_questions) * 100.0))
    score_pct = max(0, min(100, score_pct))
    return score_pct, earned


def _parse_iso_utc(raw: Any) -> Optional[datetime]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_assessment_timer(
    task: Optional[Dict[str, Any]],
    state: Optional[Dict[str, Any]],
    *,
    now: Optional[datetime] = None,
    grace_seconds: int = 15,
) -> Optional[Dict[str, Any]]:
    """Compute server-authoritative countdown state for a timed Assessment (type == 'test')."""
    if not isinstance(task, dict) or task.get("type") != "test":
        return None
    config = task.get("config") if isinstance(task.get("config"), dict) else {}
    raw_limit = config.get("time_limit_minutes")
    if raw_limit is None or raw_limit == "":
        return None
    try:
        base_minutes = int(raw_limit)
    except (TypeError, ValueError):
        return None
    if base_minutes <= 0:
        return None

    now_dt = now.astimezone(timezone.utc) if isinstance(now, datetime) else datetime.now(timezone.utc)
    state_dict = state if isinstance(state, dict) else {}
    try:
        extra_minutes = max(0, int(state_dict.get("_extra_time_minutes") or 0))
    except (TypeError, ValueError):
        extra_minutes = 0
    total_minutes = base_minutes + extra_minutes
    started_dt = _parse_iso_utc(state_dict.get("_started_at"))

    if started_dt is None:
        return {
            "time_limit_minutes": base_minutes,
            "extra_time_minutes": extra_minutes,
            "total_limit_minutes": total_minutes,
            "started_at": None,
            "expires_at": None,
            "remaining_seconds": total_minutes * 60,
            "expired": False,
            "hard_expired": False,
            "server_now": now_dt.isoformat(),
        }

    expires_dt = started_dt + timedelta(minutes=total_minutes)
    delta_seconds = (expires_dt - now_dt).total_seconds()
    remaining_seconds = max(0, int(math.ceil(delta_seconds)))
    return {
        "time_limit_minutes": base_minutes,
        "extra_time_minutes": extra_minutes,
        "total_limit_minutes": total_minutes,
        "started_at": started_dt.isoformat(),
        "expires_at": expires_dt.isoformat(),
        "remaining_seconds": remaining_seconds,
        "expired": delta_seconds <= 0,
        "hard_expired": delta_seconds < -max(0, int(grace_seconds)),
        "server_now": now_dt.isoformat(),
    }

