"""Validation, safe parameterization, compilation, and grading for teacher-created custom questions."""

from __future__ import annotations

import ast
import base64
import binascii
import html
import math
import re
from typing import Any, Callable, Dict, List, Optional

from scipy.stats import binom, norm

from .seeded_rng import make_module_rng, seeded_generation

random = make_module_rng()

CUSTOM_TOPIC_PREFIX = "custom_"
VALID_CUSTOM_QUESTION_TYPES = ("numeric", "multiple_choice", "multi_step", "free_response")
VALID_CHART_TYPES = ("boxplot", "histogram", "dotplot", "scatterplot")
MAX_IMAGE_BYTES = 450_000

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,80}$")
_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,19}$")
_TEMPLATE_EXPR_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_BOLD_RE = re.compile(r"\*\*([^*\n]+?)\*\*")
_IMAGE_DATA_URL_RE = re.compile(r"^data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=\s]+)$", re.IGNORECASE)

def _safe_round(value: float, ndigits: Optional[float] = None) -> float:
    if ndigits is None:
        return float(round(value))
    if not math.isfinite(ndigits) or abs(ndigits - round(ndigits)) > 1e-12:
        raise ValueError("round() second argument must be an integer.")
    n_int = int(round(ndigits))
    if not (-6 <= n_int <= 12):
        raise ValueError("round() digits must be between -6 and 12.")
    return float(round(value, n_int))


_SAFE_FUNCS: Dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt,
    "abs": abs,
    "round": _safe_round,
    "min": min,
    "max": max,
    "pow": pow,
    "norm_cdf": lambda x, loc=0.0, scale=1.0: float(norm.cdf(x, loc=loc, scale=scale)),
    "norm_ppf": lambda q, loc=0.0, scale=1.0: float(norm.ppf(q, loc=loc, scale=scale)),
    "binom_pmf": lambda k, n, p: float(binom.pmf(k, n, p)),
    "binom_cdf": lambda k, n, p: float(binom.cdf(k, n, p)),
}


def is_custom_topic(topic: Any) -> bool:
    return isinstance(topic, str) and topic.startswith(CUSTOM_TOPIC_PREFIX)


def extract_custom_question_id(topic: Any) -> Optional[str]:
    if not is_custom_topic(topic):
        return None
    raw_id = topic[len(CUSTOM_TOPIC_PREFIX):].strip()
    if not _SAFE_ID_RE.fullmatch(raw_id):
        return None
    return raw_id


def _format_number(val: float) -> str:
    if not math.isfinite(val):
        raise ValueError("Formula evaluated to a non-finite number.")
    if abs(val - round(val)) < 1e-12:
        return str(int(round(val)))
    return f"{val:.6f}".rstrip("0").rstrip(".")


def _eval_formula(expr: str, env: Dict[str, float]) -> float:
    text = str(expr or "").strip()
    if not text:
        raise ValueError("Empty formula expression.")
    if len(text) > 240:
        raise ValueError("Formula expression is too long.")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid formula syntax: {text}") from exc

    def _eval(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in env:
                return float(env[node.id])
            raise ValueError(f"Unknown variable '{node.id}' in formula '{text}'.")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            operand = _eval(node.operand)
            return operand if isinstance(node.op, ast.UAdd) else -operand
        if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow)
        ):
            left = _eval(node.left)
            right = _eval(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise ValueError(f"Division by zero in formula '{text}'.")
                return left / right
            if isinstance(node.op, ast.Pow):
                if abs(right) > 100:
                    raise ValueError("Exponent magnitude must be at most 100.")
                return float(left ** right)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _SAFE_FUNCS
            and not node.keywords
        ):
            args = [_eval(arg) for arg in node.args]
            fn = _SAFE_FUNCS[node.func.id]
            try:
                out = fn(*args)
            except Exception as exc:
                raise ValueError(f"Error evaluating {node.func.id}(...) in '{text}': {exc}") from exc
            if isinstance(out, bool) or not isinstance(out, (int, float)):
                raise ValueError(f"Function {node.func.id} did not return a number.")
            return float(out)
        raise ValueError(f"Unsupported syntax in formula '{text}'.")

    try:
        result = float(_eval(tree))
    except ZeroDivisionError as exc:
        raise ValueError(f"Division by zero in formula '{text}'.") from exc
    except OverflowError as exc:
        raise ValueError(f"Overflow evaluating formula '{text}'.") from exc
    if not math.isfinite(result):
        raise ValueError(f"Formula '{text}' evaluated to a non-finite number.")
    return result


def _interpolate_text(text: Any, env: Dict[str, float]) -> str:
    raw = str(text if text is not None else "")
    if not raw or "{{" not in raw:
        return raw

    def _replace(match: re.Match[str]) -> str:
        expr = match.group(1)
        val = _eval_formula(expr, env)
        return _format_number(val)

    return _TEMPLATE_EXPR_RE.sub(_replace, raw)


def _format_safe_html(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    escaped = html.escape(raw)
    escaped = _BOLD_RE.sub(r"<strong>\1</strong>", escaped)
    paragraphs = re.split(r"\r?\n\s*\r?\n", escaped)
    rendered = []
    for para in paragraphs:
        cleaned = para.strip()
        if not cleaned:
            continue
        cleaned = re.sub(r"\r?\n", "<br>", cleaned)
        rendered.append(f"<p>{cleaned}</p>")
    return "".join(rendered)


def _sample_variables(variables: List[Dict[str, Any]]) -> Dict[str, float]:
    env: Dict[str, float] = {}
    for var in variables:
        if not isinstance(var, dict):
            continue
        name = str(var.get("name") or "").strip()
        kind = str(var.get("kind") or "int").strip()
        if not name:
            continue
        if kind == "int":
            lo = int(var.get("min", 1))
            hi = int(var.get("max", 10))
            step = max(1, int(var.get("step", 1)))
            if hi < lo:
                raise ValueError(f"Variable '{name}': max must be >= min.")
            val = float(random.randrange(lo, hi + 1, step))
        elif kind == "float":
            lo = float(var.get("min", 0.0))
            hi = float(var.get("max", 1.0))
            decimals = max(0, min(6, int(var.get("decimals", 2))))
            if hi < lo:
                raise ValueError(f"Variable '{name}': max must be >= min.")
            val = float(round(random.uniform(lo, hi), decimals))
        elif kind == "choice":
            choices = [float(x) for x in (var.get("choices") or [])]
            if not choices:
                raise ValueError(f"Variable '{name}': choice list cannot be empty.")
            val = float(random.choice(choices))
        else:
            raise ValueError(f"Unsupported variable kind '{kind}' for '{name}'.")
        env[name] = val
    return env


def _normalize_variables(raw_vars: Any) -> List[Dict[str, Any]]:
    if raw_vars is None:
        return []
    if not isinstance(raw_vars, list):
        raise ValueError("Variables must be a list.")
    if len(raw_vars) > 8:
        raise ValueError("At most 8 dynamic variables are allowed.")
    seen: set[str] = set()
    out: List[Dict[str, Any]] = []
    for item in raw_vars:
        if not isinstance(item, dict):
            raise ValueError("Each variable must be an object.")
        name = str(item.get("name") or "").strip()
        if not _VAR_NAME_RE.fullmatch(name):
            raise ValueError(
                f"Invalid variable name '{name}'. Use letters, digits, and underscores starting with a letter."
            )
        if name in _SAFE_FUNCS:
            raise ValueError(f"Variable name '{name}' is reserved for a built-in function.")
        if name in seen:
            raise ValueError(f"Duplicate variable name '{name}'.")
        seen.add(name)
        kind = str(item.get("kind") or "int").strip()
        if kind == "int":
            try:
                lo = int(item.get("min"))
                hi = int(item.get("max"))
                step = int(item.get("step", 1) or 1)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Variable '{name}': min, max, and step must be integers.") from exc
            if step < 1:
                raise ValueError(f"Variable '{name}': step must be at least 1.")
            if hi < lo:
                raise ValueError(f"Variable '{name}': max must be >= min.")
            out.append({"name": name, "kind": "int", "min": lo, "max": hi, "step": step})
        elif kind == "float":
            try:
                lo = float(item.get("min"))
                hi = float(item.get("max"))
                decimals = int(item.get("decimals", 2))
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Variable '{name}': min, max, and decimals must be numeric.") from exc
            if not (math.isfinite(lo) and math.isfinite(hi)) or hi < lo:
                raise ValueError(f"Variable '{name}': max must be a finite number >= min.")
            if not (0 <= decimals <= 6):
                raise ValueError(f"Variable '{name}': decimals must be between 0 and 6.")
            out.append({"name": name, "kind": "float", "min": lo, "max": hi, "decimals": decimals})
        elif kind == "choice":
            raw_choices = item.get("choices")
            if isinstance(raw_choices, str):
                parts = [p.strip() for p in raw_choices.split(",") if p.strip()]
            elif isinstance(raw_choices, list):
                parts = [str(p).strip() for p in raw_choices if str(p).strip()]
            else:
                parts = []
            if not parts:
                raise ValueError(f"Variable '{name}': provide at least one numeric choice.")
            choices: List[float] = []
            for p in parts:
                try:
                    val = float(p)
                except ValueError as exc:
                    raise ValueError(f"Variable '{name}': choice '{p}' must be numeric.") from exc
                if not math.isfinite(val):
                    raise ValueError(f"Variable '{name}': choice '{p}' must be finite.")
                choices.append(int(val) if val.is_integer() else val)
            if len(choices) > 30:
                raise ValueError(f"Variable '{name}': at most 30 choices are allowed.")
            out.append({"name": name, "kind": "choice", "choices": choices})
        else:
            raise ValueError(f"Variable '{name}': unsupported kind '{kind}'.")
    return out


def _normalize_table_data(raw_table: Any) -> Optional[Dict[str, Any]]:
    if raw_table is None:
        return None
    if not isinstance(raw_table, dict):
        raise ValueError("table_data must be an object with headers and rows.")
    headers = [str(h if h is not None else "").strip() for h in (raw_table.get("headers") or [])]
    raw_rows = raw_table.get("rows") or []
    if not any(headers) and not raw_rows:
        return None
    if not (1 <= len(headers) <= 12) or not any(headers):
        raise ValueError("Data table must have between 1 and 12 column headers (at least one non-empty).")
    if not isinstance(raw_rows, list) or len(raw_rows) > 30:
        raise ValueError("Data table can have at most 30 rows.")
    rows: List[List[str]] = []
    for r_idx, row in enumerate(raw_rows):
        if not isinstance(row, list):
            raise ValueError(f"Data table row {r_idx + 1} must be a list.")
        cells = [str(c if c is not None else "").strip() for c in row]
        if len(cells) != len(headers):
            raise ValueError(
                f"Data table row {r_idx + 1} has {len(cells)} cell(s), expected {len(headers)}."
            )
        rows.append(cells)
    return {"headers": headers, "rows": rows}


def _normalize_numeric_expected(raw_expected: Any, context: str = "Expected answer") -> List[Any]:
    if isinstance(raw_expected, str):
        items = [part.strip() for part in raw_expected.split(",") if part.strip()]
    elif isinstance(raw_expected, list):
        items = raw_expected
    elif raw_expected is not None:
        items = [raw_expected]
    else:
        items = []
    if not items:
        raise ValueError(f"{context}: provide at least one numeric value or {{{{formula}}}}.")
    if len(items) > 6:
        raise ValueError(f"{context}: at most 6 accepted answers are allowed.")
    out: List[Any] = []
    for item in items:
        if isinstance(item, bool):
            raise ValueError(f"{context}: boolean values are not valid numeric answers.")
        if isinstance(item, (int, float)):
            if not math.isfinite(float(item)):
                raise ValueError(f"{context}: values must be finite.")
            out.append(float(item))
        else:
            s = str(item).strip()
            if not s:
                continue
            if _TEMPLATE_EXPR_RE.search(s):
                out.append(s)
            else:
                try:
                    val = float(s)
                except ValueError:
                    # Also allow bare formula expressions without braces if wrapped later?
                    # Require explicit {{expr}} or numeric literal for clarity.
                    raise ValueError(
                        f"{context}: '{s}' must be a number or a formula like {{{{x / n}}}}."
                    )
                if not math.isfinite(val):
                    raise ValueError(f"{context}: '{s}' must be finite.")
                out.append(val)
    if not out:
        raise ValueError(f"{context}: provide at least one valid numeric value or {{{{formula}}}}.")
    return out


def _normalize_tolerance(raw_tol: Any, default: float = 0.005) -> float:
    if raw_tol in (None, ""):
        return default
    try:
        tol = float(raw_tol)
    except (TypeError, ValueError) as exc:
        raise ValueError("Tolerance must be a non-negative number.") from exc
    if not math.isfinite(tol) or tol < 0:
        raise ValueError("Tolerance must be a non-negative finite number.")
    return tol


def _normalize_mc_fields(defn: Dict[str, Any], context: str = "Multiple choice") -> Dict[str, Any]:
    raw_opts = defn.get("options")
    if not isinstance(raw_opts, list):
        raise ValueError(f"{context}: options must be a list.")
    options = [str(o).strip() for o in raw_opts if str(o).strip()]
    if not (2 <= len(options) <= 8):
        raise ValueError(f"{context}: provide between 2 and 8 non-empty options.")
    try:
        correct_index = int(defn.get("correct_index"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{context}: select which option is correct.") from exc
    if not (0 <= correct_index < len(options)):
        raise ValueError(f"{context}: correct option index is out of range.")
    return {
        "options": options,
        "correct_index": correct_index,
        "shuffle_options": bool(defn.get("shuffle_options", False)),
    }


def _normalize_short_text_expected(raw_expected: Any, context: str = "Short text") -> List[str]:
    if isinstance(raw_expected, str):
        items = [part.strip() for part in raw_expected.split(",") if part.strip()]
    elif isinstance(raw_expected, list):
        items = [str(x).strip() for x in raw_expected if str(x).strip()]
    else:
        items = []
    if not (1 <= len(items) <= 8):
        raise ValueError(f"{context}: provide between 1 and 8 accepted text answers.")
    return items


def _normalize_image(raw_image: Any) -> Optional[Dict[str, str]]:
    if raw_image in (None, "", False):
        return None
    if not isinstance(raw_image, dict):
        raise ValueError("Image must be an object with data_url and optional alt text.")
    data_url = str(raw_image.get("data_url") or "").strip()
    if not data_url:
        return None
    match = _IMAGE_DATA_URL_RE.fullmatch(data_url)
    if not match:
        raise ValueError("Image must be a base64-encoded PNG, JPEG, or WebP data URL.")
    fmt = match.group(1).lower()
    raw_b64 = re.sub(r"\s+", "", match.group(2))
    try:
        decoded = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Image base64 data is invalid.") from exc
    if not decoded:
        raise ValueError("Image data cannot be empty.")
    if len(decoded) > MAX_IMAGE_BYTES:
        raise ValueError(
            f"Image is too large ({len(decoded) // 1024} KB). Maximum size is {MAX_IMAGE_BYTES // 1000} KB after compression."
        )
    alt = str(raw_image.get("alt") or "").strip()[:200]
    return {"data_url": f"data:image/{fmt};base64,{raw_b64}", "alt": alt}


def _normalize_chart_spec(raw_spec: Any) -> Optional[Dict[str, Any]]:
    if raw_spec in (None, "", False):
        return None
    if not isinstance(raw_spec, dict):
        raise ValueError("Chart specification must be an object.")
    chart_type = str(raw_spec.get("chart_type") or "").strip().lower()
    if not chart_type:
        return None
    if chart_type not in VALID_CHART_TYPES:
        raise ValueError(f"Chart type must be one of: {', '.join(VALID_CHART_TYPES)}.")
    title = str(raw_spec.get("title") or "").strip()[:120]
    x_label = str(raw_spec.get("x_label") or "").strip()[:80]
    y_label = str(raw_spec.get("y_label") or "").strip()[:80]

    if chart_type == "scatterplot":
        raw_pts = raw_spec.get("points")
        if raw_pts is None:
            raw_pts = raw_spec.get("values")
        if not isinstance(raw_pts, list) or not (3 <= len(raw_pts) <= 100):
            raise ValueError("Scatterplot requires between 3 and 100 (x, y) coordinate pairs.")
        points: List[List[float]] = []
        for idx, pt in enumerate(raw_pts):
            if not isinstance(pt, (list, tuple)) or len(pt) != 2:
                raise ValueError(f"Scatterplot point {idx + 1} must have [x, y] values.")
            try:
                xv = float(pt[0])
                yv = float(pt[1])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Scatterplot point {idx + 1} must be numeric.") from exc
            if isinstance(pt[0], bool) or isinstance(pt[1], bool) or not (math.isfinite(xv) and math.isfinite(yv)):
                raise ValueError(f"Scatterplot point {idx + 1} must contain finite numbers.")
            points.append([xv, yv])
        return {
            "chart_type": "scatterplot",
            "title": title,
            "x_label": x_label,
            "y_label": y_label,
            "points": points,
        }

    raw_vals = raw_spec.get("values")
    if not isinstance(raw_vals, list) or not (3 <= len(raw_vals) <= 100):
        raise ValueError(f"{chart_type.title()} requires between 3 and 100 numeric values.")
    values: List[float] = []
    for idx, v in enumerate(raw_vals):
        if isinstance(v, bool):
            raise ValueError(f"Chart value {idx + 1} must be numeric.")
        try:
            fv = float(v)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Chart value {idx + 1} must be numeric.") from exc
        if not math.isfinite(fv):
            raise ValueError(f"Chart value {idx + 1} must be finite.")
        values.append(fv)
    return {
        "chart_type": chart_type,
        "title": title,
        "x_label": x_label,
        "y_label": y_label,
        "values": values,
    }


def _quantile(sorted_vals: List[float], q: float) -> float:
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def _fmt_tick(val: float) -> str:
    if abs(val - round(val)) < 1e-9:
        return str(int(round(val)))
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _render_custom_chart_svg(chart_spec: Dict[str, Any]) -> str:
    w, h = 520, 260
    ml, mr, mt, mb = 58, 24, 34, 46
    pw = w - ml - mr
    ph = h - mt - mb
    ctype = str(chart_spec.get("chart_type") or "")
    title = html.escape(str(chart_spec.get("title") or ""))
    x_label = html.escape(str(chart_spec.get("x_label") or ""))
    y_label = html.escape(str(chart_spec.get("y_label") or ""))
    aria_label = html.escape(
        f"{ctype.title()} chart" + (f": {chart_spec.get('title')}" if chart_spec.get("title") else "")
    )
    parts: List[str] = [
        f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{aria_label}" '
        f'style="max-width:100%;height:auto;display:block;background:#ffffff;border:1px solid #cbd5e1;border-radius:8px;font-family:system-ui,-apple-system,sans-serif;">'
    ]
    if title:
        parts.append(
            f'<text x="{w / 2:.1f}" y="20" text-anchor="middle" font-size="13" font-weight="700" fill="#0f172a">{title}</text>'
        )

    if ctype == "scatterplot":
        pts = chart_spec.get("points") or []
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        x_span = x_max - x_min if x_max > x_min else 2.0
        y_span = y_max - y_min if y_max > y_min else 2.0
        x_lo, x_hi = x_min - 0.08 * x_span, x_max + 0.08 * x_span
        y_lo, y_hi = y_min - 0.08 * y_span, y_max + 0.08 * y_span

        def sx(val: float) -> float:
            return ml + ((val - x_lo) / (x_hi - x_lo)) * pw

        def sy(val: float) -> float:
            return mt + ph - ((val - y_lo) / (y_hi - y_lo)) * ph

        # Axes
        parts.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#334155" stroke-width="1.5"/>')
        parts.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#334155" stroke-width="1.5"/>')
        for i in range(5):
            xv = x_lo + (x_hi - x_lo) * (i / 4.0)
            yv = y_lo + (y_hi - y_lo) * (i / 4.0)
            xp, yp = sx(xv), sy(yv)
            parts.append(f'<line x1="{xp:.1f}" y1="{mt + ph}" x2="{xp:.1f}" y2="{mt + ph + 5}" stroke="#334155"/>')
            parts.append(f'<text x="{xp:.1f}" y="{mt + ph + 18}" text-anchor="middle" font-size="10.5" fill="#475569">{_fmt_tick(xv)}</text>')
            parts.append(f'<line x1="{ml - 5}" y1="{yp:.1f}" x2="{ml}" y2="{yp:.1f}" stroke="#334155"/>')
            parts.append(f'<text x="{ml - 8}" y="{yp + 3.5:.1f}" text-anchor="end" font-size="10.5" fill="#475569">{_fmt_tick(yv)}</text>')
        for xv, yv in pts:
            parts.append(f'<circle cx="{sx(float(xv)):.1f}" cy="{sy(float(yv)):.1f}" r="4.5" fill="#2563eb" fill-opacity="0.85" stroke="#1e40af" stroke-width="1"/>')
        if x_label:
            parts.append(f'<text x="{ml + pw / 2:.1f}" y="{h - 8}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">{x_label}</text>')
        if y_label:
            parts.append(f'<text transform="rotate(-90 16 {mt + ph / 2:.1f})" x="16" y="{mt + ph / 2:.1f}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">{y_label}</text>')
    else:
        vals = sorted(float(v) for v in (chart_spec.get("values") or []))
        v_min, v_max = vals[0], vals[-1]
        span = v_max - v_min if v_max > v_min else 2.0
        lo = v_min - 0.08 * span
        hi = v_max + 0.08 * span

        def sx(val: float) -> float:
            return ml + ((val - lo) / (hi - lo)) * pw

        parts.append(f'<line x1="{ml}" y1="{mt + ph}" x2="{ml + pw}" y2="{mt + ph}" stroke="#334155" stroke-width="1.5"/>')
        for i in range(6):
            tv = lo + (hi - lo) * (i / 5.0)
            xp = sx(tv)
            parts.append(f'<line x1="{xp:.1f}" y1="{mt + ph}" x2="{xp:.1f}" y2="{mt + ph + 5}" stroke="#334155"/>')
            parts.append(f'<text x="{xp:.1f}" y="{mt + ph + 18}" text-anchor="middle" font-size="10.5" fill="#475569">{_fmt_tick(tv)}</text>')

        if ctype == "boxplot":
            q1 = _quantile(vals, 0.25)
            med = _quantile(vals, 0.5)
            q3 = _quantile(vals, 0.75)
            cy = mt + ph * 0.48
            bh = 56.0
            parts.append(f'<line x1="{sx(v_min):.1f}" y1="{cy:.1f}" x2="{sx(q1):.1f}" y2="{cy:.1f}" stroke="#1e293b" stroke-width="2"/>')
            parts.append(f'<line x1="{sx(q3):.1f}" y1="{cy:.1f}" x2="{sx(v_max):.1f}" y2="{cy:.1f}" stroke="#1e293b" stroke-width="2"/>')
            parts.append(f'<line x1="{sx(v_min):.1f}" y1="{cy - 14:.1f}" x2="{sx(v_min):.1f}" y2="{cy + 14:.1f}" stroke="#1e293b" stroke-width="2"/>')
            parts.append(f'<line x1="{sx(v_max):.1f}" y1="{cy - 14:.1f}" x2="{sx(v_max):.1f}" y2="{cy + 14:.1f}" stroke="#1e293b" stroke-width="2"/>')
            bx = sx(q1)
            bw = max(2.0, sx(q3) - bx)
            parts.append(f'<rect x="{bx:.1f}" y="{cy - bh / 2:.1f}" width="{bw:.1f}" height="{bh:.1f}" fill="#dbeafe" stroke="#1d4ed8" stroke-width="2" rx="3"/>')
            parts.append(f'<line x1="{sx(med):.1f}" y1="{cy - bh / 2:.1f}" x2="{sx(med):.1f}" y2="{cy + bh / 2:.1f}" stroke="#1e3a8a" stroke-width="2.5"/>')
            for lbl, val_x in (("Min", v_min), ("Q1", q1), ("Med", med), ("Q3", q3), ("Max", v_max)):
                parts.append(f'<text x="{sx(val_x):.1f}" y="{cy - bh / 2 - 8:.1f}" text-anchor="middle" font-size="9.5" fill="#475569">{lbl}</text>')
        elif ctype == "histogram":
            bins = max(4, min(10, int(round(math.sqrt(len(vals)))) or 4))
            b_lo = v_min
            b_hi = v_max if v_max > v_min else v_min + 1.0
            b_w = (b_hi - b_lo) / bins
            counts = [0] * bins
            for v in vals:
                b_idx = min(bins - 1, max(0, int((v - b_lo) / b_w)))
                counts[b_idx] += 1
            max_c = max(counts) or 1
            parts.append(f'<line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt + ph}" stroke="#334155" stroke-width="1.5"/>')
            for c_tick in sorted({0, max(1, max_c // 2), max_c}):
                yp = mt + ph - (c_tick / max_c) * ph
                parts.append(f'<line x1="{ml - 5}" y1="{yp:.1f}" x2="{ml}" y2="{yp:.1f}" stroke="#334155"/>')
                parts.append(f'<text x="{ml - 8}" y="{yp + 3.5:.1f}" text-anchor="end" font-size="10.5" fill="#475569">{c_tick}</text>')
            for b_idx, cnt in enumerate(counts):
                x0 = sx(b_lo + b_idx * b_w)
                x1 = sx(b_lo + (b_idx + 1) * b_w)
                bar_h = (cnt / max_c) * ph
                parts.append(
                    f'<rect x="{x0:.1f}" y="{mt + ph - bar_h:.1f}" width="{max(1.0, x1 - x0 - 1):.1f}" height="{bar_h:.1f}" fill="#3b82f6" fill-opacity="0.82" stroke="#1e40af" stroke-width="1"/>'
                )
            y_lbl_txt = y_label or "Frequency"
            parts.append(f'<text transform="rotate(-90 16 {mt + ph / 2:.1f})" x="16" y="{mt + ph / 2:.1f}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">{y_lbl_txt}</text>')
        elif ctype == "dotplot":
            # Bucket nearly-equal values into 28 visual columns so dots never overflow viewBox
            bucket_w = (hi - lo) / 28.0
            stacks: Dict[int, List[float]] = {}
            for v in vals:
                b = min(27, max(0, int((v - lo) / bucket_w)))
                stacks.setdefault(b, []).append(v)
            max_stack = max((len(s) for s in stacks.values()), default=1)
            dot_step = min(13.0, max(5.0, (ph - 16.0) / max_stack))
            radius = min(5.0, max(2.4, dot_step * 0.42))
            for b, b_vals in stacks.items():
                cx = ml + (b + 0.5) * (pw / 28.0)
                for level in range(len(b_vals)):
                    cy = mt + ph - 8.0 - level * dot_step
                    parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.1f}" fill="#2563eb" stroke="#1e40af" stroke-width="0.8"/>')

        if x_label:
            parts.append(f'<text x="{ml + pw / 2:.1f}" y="{h - 8}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#334155">{x_label}</text>')

    parts.append("</svg>")
    return "".join(parts)


def normalize_custom_question_payload(
    title: str,
    category: str,
    question_type: str,
    definition: Dict[str, Any],
) -> Dict[str, Any]:
    """Validate and normalize a teacher-created question payload, dry-running compilation."""
    clean_title = str(title or "").strip()
    if not (1 <= len(clean_title) <= 180):
        raise ValueError("Title must be between 1 and 180 characters.")

    clean_category = str(category or "").strip() or "Teacher Created"
    if len(clean_category) > 80:
        raise ValueError("Category must be at most 80 characters.")

    q_type = str(question_type or "").strip()
    if q_type not in VALID_CUSTOM_QUESTION_TYPES:
        raise ValueError(f"Question type must be one of: {', '.join(VALID_CUSTOM_QUESTION_TYPES)}.")

    if not isinstance(definition, dict):
        raise ValueError("Question definition must be an object.")

    prompt = str(definition.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("Question prompt is required.")
    if len(prompt) > 8000:
        raise ValueError("Question prompt must be at most 8000 characters.")

    variables = _normalize_variables(definition.get("variables"))
    table_data = _normalize_table_data(definition.get("table_data"))
    image = _normalize_image(definition.get("image"))
    chart_spec = _normalize_chart_spec(definition.get("chart_spec"))
    solution = str(definition.get("solution") or "").strip()
    if len(solution) > 8000:
        raise ValueError("Worked solution must be at most 8000 characters.")
    hint = str(definition.get("hint") or "").strip()
    if len(hint) > 1000:
        raise ValueError("Hint must be at most 1000 characters.")

    normalized_def: Dict[str, Any] = {
        "prompt": prompt,
        "variables": variables,
        "table_data": table_data,
        "solution": solution,
        "hint": hint,
    }
    if image is not None:
        normalized_def["image"] = image
    if chart_spec is not None:
        normalized_def["chart_spec"] = chart_spec

    if q_type == "numeric":
        expected = _normalize_numeric_expected(definition.get("expected"), "Numeric answer")
        input_mode = str(definition.get("input_mode") or "number").strip()
        if input_mode not in ("number", "math"):
            input_mode = "number"
        normalized_def.update({
            "expected": expected,
            "tolerance": _normalize_tolerance(definition.get("tolerance"), 0.005),
            "input_label": str(definition.get("input_label") or "Answer:").strip()[:120] or "Answer:",
            "placeholder": str(definition.get("placeholder") or "").strip()[:120],
            "input_mode": input_mode,
        })
    elif q_type == "multiple_choice":
        mc = _normalize_mc_fields(definition, "Multiple choice")
        normalized_def.update({
            **mc,
            "input_label": str(definition.get("input_label") or "Select the best answer:").strip()[:120]
            or "Select the best answer:",
        })
    elif q_type == "multi_step":
        raw_steps = definition.get("steps")
        if not isinstance(raw_steps, list) or not (1 <= len(raw_steps) <= 10):
            raise ValueError("Multi-step questions must have between 1 and 10 steps.")
        clean_steps: List[Dict[str, Any]] = []
        for idx, step in enumerate(raw_steps):
            if not isinstance(step, dict):
                raise ValueError(f"Step {idx + 1} must be an object.")
            label = str(step.get("label") or "").strip()
            if not label:
                raise ValueError(f"Step {idx + 1}: label is required.")
            if len(label) > 300:
                raise ValueError(f"Step {idx + 1}: label must be at most 300 characters.")
            step_type = str(step.get("step_type") or "numeric").strip()
            step_hint = str(step.get("hint") or "").strip()[:600]
            placeholder = str(step.get("placeholder") or "").strip()[:120]
            if step_type == "numeric":
                input_mode = str(step.get("input_mode") or "number").strip()
                if input_mode not in ("number", "math"):
                    input_mode = "number"
                clean_steps.append({
                    "label": label,
                    "step_type": "numeric",
                    "expected": _normalize_numeric_expected(step.get("expected"), f"Step {idx + 1}"),
                    "tolerance": _normalize_tolerance(step.get("tolerance"), 0.005),
                    "input_mode": input_mode,
                    "placeholder": placeholder,
                    "hint": step_hint,
                })
            elif step_type == "multiple_choice":
                mc = _normalize_mc_fields(step, f"Step {idx + 1}")
                clean_steps.append({
                    "label": label,
                    "step_type": "multiple_choice",
                    **mc,
                    "hint": step_hint,
                })
            elif step_type == "short_text":
                clean_steps.append({
                    "label": label,
                    "step_type": "short_text",
                    "expected": _normalize_short_text_expected(step.get("expected"), f"Step {idx + 1}"),
                    "placeholder": placeholder,
                    "hint": step_hint,
                })
            else:
                raise ValueError(f"Step {idx + 1}: unsupported step type '{step_type}'.")
        normalized_def["steps"] = clean_steps
    elif q_type == "free_response":
        grading_mode = str(definition.get("grading_mode") or "teacher_review").strip()
        if grading_mode not in ("teacher_review", "rubric_keywords"):
            raise ValueError("Free-response grading mode must be 'teacher_review' or 'rubric_keywords'.")
        exemplar = str(definition.get("exemplar") or "").strip()
        if len(exemplar) > 8000:
            raise ValueError("Model exemplar must be at most 8000 characters.")
        rubric_criteria: List[Dict[str, Any]] = []
        if grading_mode == "rubric_keywords":
            raw_criteria = definition.get("rubric_criteria")
            if not isinstance(raw_criteria, list) or not (1 <= len(raw_criteria) <= 6):
                raise ValueError("Keyword rubric mode requires between 1 and 6 rubric criteria.")
            for c_idx, crit in enumerate(raw_criteria):
                if not isinstance(crit, dict):
                    raise ValueError(f"Rubric criterion {c_idx + 1} must be an object.")
                c_label = str(crit.get("label") or "").strip()
                if not c_label:
                    raise ValueError(f"Rubric criterion {c_idx + 1}: label is required.")
                raw_kw = crit.get("keywords")
                if isinstance(raw_kw, str):
                    keywords = [k.strip() for k in raw_kw.split(",") if k.strip()]
                elif isinstance(raw_kw, list):
                    keywords = [str(k).strip() for k in raw_kw if str(k).strip()]
                else:
                    keywords = []
                if not (1 <= len(keywords) <= 12):
                    raise ValueError(
                        f"Rubric criterion '{c_label}': provide between 1 and 12 keywords or values."
                    )
                try:
                    min_matches = max(1, min(len(keywords), int(crit.get("min_matches", 1))))
                except (TypeError, ValueError) as exc:
                    raise ValueError(
                        f"Rubric criterion '{c_label}': min_matches must be an integer."
                    ) from exc
                rubric_criteria.append({
                    "label": c_label[:160],
                    "keywords": keywords,
                    "min_matches": min_matches,
                })
        normalized_def.update({
            "grading_mode": grading_mode,
            "exemplar": exemplar,
            "rubric_criteria": rubric_criteria,
        })

    normalized = {
        "title": clean_title,
        "category": clean_category,
        "question_type": q_type,
        "definition": normalized_def,
    }

    # Dry-run compilation to catch invalid formulas or variable references before saving.
    with seeded_generation("same_prompt_same_numbers", prompt_seed=12345, number_seed=12345):
        compile_custom_question({
            "id": "dryrun01",
            **normalized,
        })

    return normalized


def _resolve_numeric_expected_list(raw_expected: List[Any], env: Dict[str, float]) -> List[float]:
    out: List[float] = []
    for item in raw_expected:
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            val = float(item)
        else:
            rendered = _interpolate_text(str(item), env).strip()
            val = _eval_formula(rendered, env)
        if not math.isfinite(val):
            raise ValueError("Expected answer evaluated to a non-finite number.")
        out.append(round(val, 6) if abs(val) > 1e-12 else 0.0)
    return out


def _compile_mc_options(step_def: Dict[str, Any], env: Dict[str, float]) -> tuple[List[Dict[str, str]], List[str]]:
    raw_opts = [_interpolate_text(opt, env) for opt in (step_def.get("options") or [])]
    correct_idx = int(step_def.get("correct_index", 0))
    if not raw_opts or not (0 <= correct_idx < len(raw_opts)):
        raise ValueError("Invalid multiple-choice options or correct_index.")
    correct_val = raw_opts[correct_idx]
    display_opts = list(raw_opts)
    if step_def.get("shuffle_options"):
        random.shuffle(display_opts)
    return [{"value": opt, "label": opt} for opt in display_opts], [correct_val]


def compile_custom_question(row: Dict[str, Any]) -> Dict[str, Any]:
    """Compile a custom_questions database row into the platform's canonical problem dict."""
    q_id = str(row.get("id") or "").strip()
    if not q_id:
        raise ValueError("Custom question is missing an id.")
    q_type = str(row.get("question_type") or "").strip()
    if q_type not in VALID_CUSTOM_QUESTION_TYPES:
        raise ValueError(f"Unsupported custom question type: {q_type}")
    defn = row.get("definition") if isinstance(row.get("definition"), dict) else {}
    variables = defn.get("variables") if isinstance(defn.get("variables"), list) else []
    env = _sample_variables(variables)

    prompt_html = _format_safe_html(_interpolate_text(defn.get("prompt") or "", env))
    figure_parts: List[str] = []
    raw_image = defn.get("image")
    if isinstance(raw_image, dict) and raw_image.get("data_url"):
        img_url = str(raw_image.get("data_url") or "")
        if _IMAGE_DATA_URL_RE.fullmatch(img_url):
            alt_text = html.escape(str(raw_image.get("alt") or "Question diagram"))
            figure_parts.append(
                f'<img src="{html.escape(img_url, quote=True)}" alt="{alt_text}" '
                f'style="max-width:100%;height:auto;border-radius:6px;border:1px solid #cbd5e1;display:block;">'
            )
    raw_chart = defn.get("chart_spec")
    if isinstance(raw_chart, dict) and raw_chart.get("chart_type") in VALID_CHART_TYPES:
        figure_parts.append(_render_custom_chart_svg(raw_chart))
    if figure_parts:
        prompt_html += (
            '<figure class="custom-question-figure" style="margin:12px 0;display:flex;flex-direction:column;gap:8px;">'
            + "".join(figure_parts)
            + "</figure>"
        )
    solution_raw = _interpolate_text(defn.get("solution") or "", env).strip()
    solution_html = _format_safe_html(solution_raw) if solution_raw else ""

    table_data = None
    raw_table = defn.get("table_data")
    if isinstance(raw_table, dict) and raw_table.get("headers"):
        table_data = {
            "headers": [_interpolate_text(h, env) for h in (raw_table.get("headers") or [])],
            "rows": [
                [_interpolate_text(c, env) for c in row_vals]
                for row_vals in (raw_table.get("rows") or [])
                if isinstance(row_vals, list)
            ],
        }

    topic_id = f"{CUSTOM_TOPIC_PREFIX}{q_id}"
    title = str(row.get("title") or "Custom Question").strip()
    category = str(row.get("category") or "Teacher Created").strip()

    problem: Dict[str, Any] = {
        "topic_id": topic_id,
        "title": title,
        "prompt": prompt_html,
        "table_data": table_data,
        "solution": solution_html,
        "metadata": {
            "custom_question_id": q_id,
            "custom_question_type": q_type,
            "category": category,
            "has_variables": bool(variables),
            "sampled_variables": env,
        },
    }

    if q_type == "numeric":
        expected = _resolve_numeric_expected_list(defn.get("expected") or [], env)
        tol = float(defn.get("tolerance") if defn.get("tolerance") is not None else 0.005)
        input_mode = "math" if defn.get("input_mode") == "math" else "number"
        step: Dict[str, Any] = {
            "step_num": 1,
            "label": _interpolate_text(defn.get("input_label") or "Answer:", env),
            "input_type": input_mode,
            "placeholder": _interpolate_text(defn.get("placeholder") or "", env),
            "expected": expected,
            "tolerance": tol,
            "hint": _interpolate_text(defn.get("hint") or "", env),
        }
        if input_mode == "math":
            step["math_symbols"] = ["sqrt", "frac", "pow", "parens"]
        problem["type"] = "custom_numeric"
        problem["steps"] = [step]
        return problem

    if q_type == "multiple_choice":
        opts, expected = _compile_mc_options(defn, env)
        problem["type"] = "custom_multiple_choice"
        problem["steps"] = [{
            "step_num": 1,
            "label": _interpolate_text(defn.get("input_label") or "Select the best answer:", env),
            "input_type": "select",
            "options": opts,
            "expected": expected,
            "hint": _interpolate_text(defn.get("hint") or "", env),
        }]
        return problem

    if q_type == "multi_step":
        steps_out: List[Dict[str, Any]] = []
        for idx, st in enumerate(defn.get("steps") or []):
            if not isinstance(st, dict):
                continue
            step_type = str(st.get("step_type") or "numeric")
            label = _interpolate_text(st.get("label") or f"Step {idx + 1}", env)
            hint = _interpolate_text(st.get("hint") or "", env)
            placeholder = _interpolate_text(st.get("placeholder") or "", env)
            if step_type == "numeric":
                input_mode = "math" if st.get("input_mode") == "math" else "number"
                entry: Dict[str, Any] = {
                    "step_num": idx + 1,
                    "label": label,
                    "input_type": input_mode,
                    "placeholder": placeholder,
                    "expected": _resolve_numeric_expected_list(st.get("expected") or [], env),
                    "tolerance": float(st.get("tolerance") if st.get("tolerance") is not None else 0.005),
                    "hint": hint,
                }
                if input_mode == "math":
                    entry["math_symbols"] = ["sqrt", "frac", "pow", "parens"]
                steps_out.append(entry)
            elif step_type == "multiple_choice":
                opts, expected = _compile_mc_options(st, env)
                steps_out.append({
                    "step_num": idx + 1,
                    "label": label,
                    "input_type": "select",
                    "options": opts,
                    "expected": expected,
                    "hint": hint,
                })
            elif step_type == "short_text":
                steps_out.append({
                    "step_num": idx + 1,
                    "label": label,
                    "input_type": "text",
                    "placeholder": placeholder,
                    "expected": [_interpolate_text(x, env).strip() for x in (st.get("expected") or [])],
                    "hint": hint,
                })
        problem["type"] = "custom_multi_step"
        problem["steps"] = steps_out
        return problem

    # free_response
    grading_mode = str(defn.get("grading_mode") or "teacher_review")
    exemplar_text = _interpolate_text(defn.get("exemplar") or "", env).strip()
    hint_text = _interpolate_text(defn.get("hint") or "", env).strip()
    interpolated_criteria: List[Dict[str, Any]] = []
    for crit in (defn.get("rubric_criteria") or []):
        if not isinstance(crit, dict):
            continue
        keywords = [_interpolate_text(k, env).strip() for k in (crit.get("keywords") or []) if str(k).strip()]
        if not keywords:
            continue
        interpolated_criteria.append({
            "label": _interpolate_text(crit.get("label") or "Criterion", env).strip(),
            "keywords": keywords,
            "min_matches": max(1, min(len(keywords), int(crit.get("min_matches", 1)))),
        })

    problem["type"] = "custom_frq"
    problem["problem_mode"] = "full_frq"
    if exemplar_text:
        problem["exemplar"] = {"response": exemplar_text}
    problem["data"] = {
        "topic": topic_id,
        "is_custom_frq": True,
        "grading_mode": grading_mode,
        "rubric_criteria": interpolated_criteria,
        "komorebi_hint": hint_text,
    }
    return problem


_NUMBER_IN_TEXT_RE = re.compile(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+")


def _keyword_matches_text(keyword: str, normalized_text: str, numbers_in_text: List[float]) -> bool:
    kw_norm = re.sub(r"\s+", " ", keyword.strip()).casefold()
    if not kw_norm:
        return False
    if kw_norm in normalized_text:
        return True
    try:
        target = float(kw_norm.replace(",", ""))
    except ValueError:
        return False
    if math.isfinite(target):
        return any(abs(num - target) <= 0.005 for num in numbers_in_text)
    return False


def evaluate_custom_frq(
    problem: Dict[str, Any],
    response_text: str,
    *,
    is_test: bool = False,
) -> Dict[str, Any]:
    """Evaluate a teacher-created free-response question."""
    text = str(response_text or "").strip()
    if not text:
        raise ValueError("Enter a response before submitting.")

    data = problem.get("data") if isinstance(problem.get("data"), dict) else {}
    grading_mode = str(data.get("grading_mode") or "teacher_review")
    criteria = data.get("rubric_criteria") if isinstance(data.get("rubric_criteria"), list) else []
    exemplar = problem.get("exemplar") if isinstance(problem.get("exemplar"), dict) else {}

    if grading_mode == "rubric_keywords" and criteria:
        normalized_text = re.sub(r"\s+", " ", text).casefold()
        numbers_in_text: List[float] = []
        for match in _NUMBER_IN_TEXT_RE.findall(text):
            try:
                val = float(match.replace(",", ""))
                if math.isfinite(val):
                    numbers_in_text.append(val)
            except ValueError:
                continue

        sections: Dict[str, Dict[str, Any]] = {}
        earned = 0.0
        for idx, crit in enumerate(criteria):
            if not isinstance(crit, dict):
                continue
            label = str(crit.get("label") or f"Criterion {idx + 1}")
            keywords = [str(k) for k in (crit.get("keywords") or []) if str(k).strip()]
            min_matches = max(1, min(len(keywords) or 1, int(crit.get("min_matches", 1))))
            matched = [kw for kw in keywords if _keyword_matches_text(kw, normalized_text, numbers_in_text)]
            if len(matched) >= min_matches:
                code, score_label, pts = "E", "Essentially Correct", 1.0
                feedback = f"Met criterion ({len(matched)}/{min_matches} required elements found)."
            elif len(matched) >= 1:
                code, score_label, pts = "P", "Partially Correct", 0.5
                feedback = f"Partially met ({len(matched)}/{min_matches} required elements found)."
            else:
                code, score_label, pts = "I", "Incorrect / Missing", 0.0
                feedback = f"Missing key elements for {label}."
            earned += pts
            sections[f"criterion_{idx + 1}"] = {
                "label": label,
                "score_code": code,
                "score_label": score_label,
                "feedback": feedback,
            }

        denom = len(sections) or 1
        score = round(earned / denom, 6)
        passed = score >= 0.75 - 1e-9
        overall_code = "E" if score >= 1.0 - 1e-9 else ("P" if score >= 0.5 - 1e-9 else "I")
        return {
            "passed": passed,
            "score": score,
            "score_code": overall_code,
            "sections": sections,
            "exemplar": {} if is_test else exemplar,
        }

    # Default: teacher_review (or rubric_keywords without criteria)
    if is_test:
        return {
            "passed": False,
            "score": 0.0,
            "score_code": "Pending",
            "pending_teacher_grade": True,
            "sections": {
                "response": {
                    "label": "Teacher Review",
                    "score_code": "P",
                    "score_label": "Submitted — Awaiting Teacher Grading",
                    "feedback": "Your response was recorded for your teacher to score.",
                }
            },
            "exemplar": {},
        }

    has_exemplar = bool(isinstance(exemplar, dict) and str(exemplar.get("response") or "").strip())
    if has_exemplar:
        return {
            "passed": True,
            "score": 1.0,
            "score_code": "E",
            "pending_teacher_grade": True,
            "sections": {
                "response": {
                    "label": "Self-Check & Teacher Review",
                    "score_code": "E",
                    "score_label": "Recorded — Compare with Model Response",
                    "feedback": "Your response was recorded. Compare it with the model response below.",
                }
            },
            "exemplar": exemplar,
        }

    return {
        "passed": True,
        "score": 1.0,
        "score_code": "E",
        "pending_teacher_grade": True,
        "sections": {
            "response": {
                "label": "Teacher Review",
                "score_code": "E",
                "score_label": "Recorded for Teacher Review",
                "feedback": "Your response was recorded for your teacher to review.",
            }
        },
        "exemplar": exemplar,
    }
