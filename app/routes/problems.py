"""Stateless problem generation, verification, and conclusion/FRQ evaluation routes."""

import math
import re
import traceback
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.engine.chi_square import generate_chi_problem
from app.engine.confidence_intervals import generate_ci_problem
from app.engine.foundations import generate_foundations_problem
from app.engine.frq_inference import evaluate_full_frq, generate_frq_problem
from app.engine.hypothesis_testing import generate_ht_problem
from app.engine.inference_drills import (
    generate_condition_check_mean,
    generate_condition_check_proportion,
    generate_conclusion_drill_mean,
    generate_conclusion_drill_proportion,
    generate_hypothesis_drill_mean,
    generate_hypothesis_drill_proportion,
    generate_procedure_name_drill,
    generate_standard_error_drill_mean,
    generate_standard_error_drill_proportion,
    generate_test_stat_drill_mean,
    generate_test_stat_drill_proportion,
)
from app.engine.input_types import tag_problem_input_types
from app.engine.linear_regression import generate_regression_problem
from app.engine.normal_dist import generate_normal_problem, verify_normal_answer
from app.engine.probability_sampling import generate_prob_sampling_problem
from app.engine.reading_difficulty import apply_reading_difficulty
from app.engine.seeded_rng import seeded_problem_request
from app.engine.step_slicer import SINGLE_STEP_TOPICS, generate_single_step
from app.engine.study_design import generate_study_design_problem

router = APIRouter()


class VerifyPayload(BaseModel):
    user_answer: float
    expected_answers: List[float]
    tolerance: float = 0.005


class ConclusionEvaluationRequest(BaseModel):
    student_text: str
    p_val: float
    student_p_val: Any = None
    alpha: float
    decision: str
    direction: str
    context_keywords: List[str]
    alternative_statement: Optional[str] = None


@router.get("/api/problem/normal")
async def get_normal_problem(
    topic: str = "random", problem_type: str = "random",
    reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        selected = topic if topic != "random" else problem_type
        problem = generate_normal_problem(selected, reading_difficulty)
        return apply_reading_difficulty(problem, reading_difficulty)

@router.get("/api/problem/targeted-step")
async def get_targeted_step(
    topic: str, notation: str = "ab",
    reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    if not topic.startswith("step__") or topic not in SINGLE_STEP_TOPICS:
        raise HTTPException(status_code=404, detail="Unknown targeted step topic")
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        return generate_single_step(topic, notation, reading_difficulty)

@router.get("/api/problem/ci")
async def get_ci_problem(
    topic: str = "mean_t", problem_type: str = "mean_t",
    reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        selected = topic if topic != "mean_t" else problem_type
        if selected in SINGLE_STEP_TOPICS:
            return generate_single_step(selected, reading_difficulty=reading_difficulty)
        return tag_problem_input_types(generate_ci_problem(selected, reading_difficulty))

@router.get("/api/problem/ht")
async def get_ht_problem(
    topic: str = "ht_prop_z",
    reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    try:
        with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
            if topic in SINGLE_STEP_TOPICS:
                return generate_single_step(topic, reading_difficulty=reading_difficulty)
            return tag_problem_input_types(generate_ht_problem(topic or "ht_prop_z", reading_difficulty))
    except Exception as e:
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Unable to generate hypothesis-testing problem: {e}",
        ) from e

@router.get("/api/problem/chi")
async def get_chi_problem(
    topic: str = "random",
    reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        if topic in SINGLE_STEP_TOPICS:
            return generate_single_step(topic, reading_difficulty=reading_difficulty)
        return tag_problem_input_types(generate_chi_problem(topic or "random", reading_difficulty))

@router.get("/api/problem/regression")
async def get_regression_problem(
    topic: str = "reg_lsrl", notation: str = "ab",
    reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        if topic in SINGLE_STEP_TOPICS:
            return generate_single_step(topic, notation, reading_difficulty)
        return tag_problem_input_types(generate_regression_problem(topic or "reg_lsrl", notation, reading_difficulty))

@router.get("/api/problem/prob_sampling")
async def get_prob_sampling_problem(
    topic: str, reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        if topic in SINGLE_STEP_TOPICS:
            return generate_single_step(topic, reading_difficulty=reading_difficulty)
        return tag_problem_input_types(apply_reading_difficulty(
            generate_prob_sampling_problem(topic, reading_difficulty), reading_difficulty
        ))

@router.get("/api/problem/foundations")
async def get_foundations_problem(
    topic: str, reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    try:
        with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
            if topic in SINGLE_STEP_TOPICS:
                return generate_single_step(topic, reading_difficulty=reading_difficulty)
            problem = (
                generate_study_design_problem(topic, reading_difficulty)
                if topic == "study_design"
                else generate_foundations_problem(
                    "prob_venn" if topic == "prob_venn_full" else topic,
                    reading_difficulty,
                )
            )
            return tag_problem_input_types(apply_reading_difficulty(problem, reading_difficulty))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

@router.get("/api/problem/study_design")
async def get_study_design_problem(
    topic: str, reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    try:
        with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
            if topic in SINGLE_STEP_TOPICS:
                return generate_single_step(topic, reading_difficulty=reading_difficulty)
            problem = generate_study_design_problem(
                "study_design" if topic == "study_design_full" else topic,
                reading_difficulty,
            )
            return tag_problem_input_types(apply_reading_difficulty(problem, reading_difficulty))
    except Exception as error:
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"Unable to generate study-design problem: {error}",
        ) from error

@router.get("/api/problem/drill")
async def get_inference_drill(
    topic: str, reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
        if topic in {"drill_graph_shape", "drill_graph_stats", "drill_graph_compare"}:
            return tag_problem_input_types(apply_reading_difficulty(
                generate_foundations_problem(topic, reading_difficulty), reading_difficulty
            ))
        generators = {
            "drill_proc_ci_prop": lambda: generate_procedure_name_drill("ci_prop"),
            "drill_proc_ci_mean": lambda: generate_procedure_name_drill("ci_mean"),
            "drill_proc_ht_prop": lambda: generate_procedure_name_drill("ht_prop"),
            "drill_proc_ht_mean": lambda: generate_procedure_name_drill("ht_mean"),
            "drill_proc_matched_pairs": lambda: generate_procedure_name_drill("matched_pairs"),
            "drill_proc_chi_square": lambda: generate_procedure_name_drill("chi_square"),
            "drill_proc_slope": lambda: generate_procedure_name_drill("regression_slope"),
            "drill_proc_mixed": lambda: generate_procedure_name_drill("mixed"),
            "cond_check_prop": generate_condition_check_proportion,
            "drill_se_prop": generate_standard_error_drill_proportion,
            "drill_hypo_prop": generate_hypothesis_drill_proportion,
            "drill_stat_prop": generate_test_stat_drill_proportion,
            "drill_conclusion_prop": generate_conclusion_drill_proportion,
            "cond_check_mean": generate_condition_check_mean,
            "drill_se_mean": generate_standard_error_drill_mean,
            "drill_hypo_mean": generate_hypothesis_drill_mean,
            "drill_stat_mean": generate_test_stat_drill_mean,
            "drill_conclusion_mean": generate_conclusion_drill_mean,
        }
        generator = generators.get(topic)
        if generator is None:
            raise HTTPException(status_code=404, detail=f"Unknown inference drill topic: {topic}")
        return tag_problem_input_types(apply_reading_difficulty(generator(), reading_difficulty))


@router.get("/api/problem/frq")
async def get_frq_problem(
    topic: str, reading_difficulty: Literal["standard", "advanced", "challenge"] = "standard",
    variation_mode: Optional[str] = None,
    problem_seed: Optional[int] = None,
    number_seed: Optional[int] = None,
    slot: int = 0,
):
    try:
        with seeded_problem_request(variation_mode, problem_seed, number_seed, slot):
            problem = generate_frq_problem(topic, reading_difficulty)
            problem.pop("exemplar", None)
            problem.pop("solution", None)
            return problem
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/api/evaluate/frq")
async def evaluate_frq(payload: Dict[str, Any]):
    try:
        problem = payload.get("problem") if isinstance(payload, dict) else None
        if isinstance(problem, dict) and problem.get("type") == "custom_frq":
            from app.engine.custom_questions import evaluate_custom_frq

            return evaluate_custom_frq(
                problem,
                str(payload.get("response_text") or ""),
                is_test=False,
            )
        return evaluate_full_frq(payload)
    except (TypeError, ValueError, KeyError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

@router.post("/api/verify")
async def check_answer(payload: VerifyPayload):
    is_correct = verify_normal_answer(
        payload.user_answer,
        payload.expected_answers,
        payload.tolerance
    )
    return {"correct": is_correct}

@router.post("/api/evaluate/conclusion")
async def evaluate_conclusion(req: ConclusionEvaluationRequest):
    if not (0 <= req.p_val <= 1 and 0 <= req.alpha <= 1):
        raise HTTPException(status_code=422, detail="P-value and alpha must be between 0 and 1.")
    directions = {
        "<": "less", "less": "less", "less than": "less",
        ">": "greater", "greater": "greater", "greater than": "greater",
        "!=": "different", "≠": "different", "different": "different",
        "different from": "different", "differ": "different", "differs": "different",
        "differs from": "different", "not equal": "different", "not equal to": "different",
    }
    direction = directions.get(req.direction.strip().lower())
    keywords = [word.strip() for word in req.context_keywords if word.strip()]
    if not direction or not keywords:
        raise HTTPException(status_code=422, detail="A valid direction and context keyword are required.")
    official_reject = req.p_val <= req.alpha
    supplied_decision = req.decision.lower().replace("₀", "0").strip()
    try:
        student_p_val = float(req.student_p_val) if req.student_p_val is not None else req.p_val
    except (TypeError, ValueError, OverflowError):
        student_p_val = req.p_val
    effective_p_val = student_p_val if math.isfinite(student_p_val) else req.p_val
    reject = effective_p_val <= req.alpha
    supplied_failure = "fail" in supplied_decision or "not reject" in supplied_decision
    if "reject" not in supplied_decision or supplied_failure not in (not official_reject, not reject):
        raise HTTPException(status_code=422, detail="Decision does not match P-value and alpha.")
    expected_decision = "reject" if reject else "fail to reject"
    text = req.student_text.lower().replace("₀", "0").replace("α", "alpha").replace("−", "-").replace("’", "'")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\bho\b", "h0", text)
    text = re.sub(r"\bp\s*(?:-\s*|\s*)value\b|\bpval\b", "pvalue", text)
    null = r"(?:the\s+)?(?:h\s*_?\s*0|null(?: hypothesis)?)"
    failed_reject = bool(re.search(rf"\b(?:fail(?:ed|ing)?(?: to)?|do(?:es)? not|don't|cannot|can't|not)\s+reject\w*\s+{null}\b", text))
    rejected = bool(re.search(rf"\breject\w*\s+{null}", text)) and not failed_reject
    forbidden = bool(re.search(
        rf"\b(?:accept\w*|prov\w*)\s+{null}\b|"
        rf"\b{null}\s+(?:(?:is|was)\s+)?(?:accepted|proven|proved|true)\b",
        text,
    ))
    p_match = re.search(r"\bpvalue\b|\bp\s*(?=[<>=≤≥])", text)
    comparison = text[p_match.start():p_match.start() + 120] if p_match else ""
    comparison = re.split(r"[!?]|\.(?!\d)", comparison, maxsplit=1)[0]
    comparison = re.split(r"\b(?:we|therefore|so)\b", comparison, maxsplit=1)[0]
    smaller = bool(re.search(r"≤|<=|<(?![=])|\b(?:less than|smaller than|lower than|below|at most)\b", comparison))
    larger = bool(re.search(r"≥|>=|(?<!<)>(?!=)|\b(?:greater than|larger than|bigger than|higher than|above|exceeds)\b", comparison))
    equal = bool(re.search(r"≤|<=|\b(?:equal to|at most)\b", comparison))
    number = r"(?:\d+(?:\.\d+)?|\.\d+)"
    has_alpha = bool(re.search(r"\balpha\b", comparison)) or any(
        abs(float(value) - req.alpha) <= 0.005 + 1e-12 for value in re.findall(number, comparison)
    )
    relation_ok = (
        equal and not larger if effective_p_val == req.alpha
        else smaller and not larger if reject
        else larger and not smaller
    )
    if re.search(r"\b(?:not|never)\s+(?:less|smaller|lower|below|greater|larger|bigger|higher|above|equal)", comparison):
        relation_ok = False
    numeric_pattern = (
        rf"(?<![\w.])({number})\s*(?:is\s+)?"
        rf"(<=|>=|≤|≥|<|>|=|less than|smaller than|lower than|below|at most|"
        rf"greater than|larger than|bigger than|higher than|above|exceeds|equal to)"
        rf"\s*({number})(?!\w|\.\d)"
    )
    local_comparisons = list(re.finditer(numeric_pattern, comparison)) if p_match else []
    numeric_comparisons = local_comparisons or list(re.finditer(numeric_pattern, text))
    numeric_ok = False
    for numeric_comparison in numeric_comparisons:
        left, operator, right = numeric_comparison.groups()
        left, right = float(left), float(right)
        less_ops = {"<", "less than", "smaller than", "lower than", "below"}
        greater_ops = {">", "greater than", "larger than", "bigger than", "higher than", "above", "exceeds"}
        at_most_ops = {"<=", "≤", "at most"}
        at_least_ops = {">=", "≥"}
        relation_is_true = (
            (operator in less_ops and left < right)
            or (operator in greater_ops and left > right)
            or (operator in at_most_ops and left <= right)
            or (operator in at_least_ops and left >= right)
            or (operator in {"=", "equal to"} and left == right)
        )
        matches_forward = abs(left - effective_p_val) <= 0.01 + 1e-12 and abs(right - req.alpha) <= 0.005 + 1e-12
        matches_reverse = abs(right - effective_p_val) <= 0.01 + 1e-12 and abs(left - req.alpha) <= 0.005 + 1e-12
        numeric_ok = relation_is_true and (
            (matches_forward and (left <= right) == reject)
            or (matches_reverse and (right <= left) == reject)
        )
        if numeric_ok:
            break
    stated_p = re.search(rf"\bpvalue\s*(?:(?:is|of)\s*|[=:]\s*)?({number})(?!\w|\.\d)", comparison)
    stated_alpha = re.search(rf"\balpha\s*(?:(?:is|of)\s*|[=:]\s*)?({number})(?!\w|\.\d)", comparison)
    stated_values_ok = (
        (not stated_p or abs(float(stated_p.group(1)) - effective_p_val) <= 0.01 + 1e-12)
        and (not stated_alpha or abs(float(stated_alpha.group(1)) - req.alpha) <= 0.005 + 1e-12)
    )
    comparison_ok = bool(stated_values_ok and (
        numeric_ok if local_comparisons else numeric_ok or (p_match and has_alpha and relation_ok)
    ))
    decision_ok = comparison_ok and not forbidden and (rejected if reject else failed_reject)

    evidence_wording = r"(?:statistically\s+)?(?:convincing|sufficient|strong|enough|statistical)(?:\s+statistical)?\s+evidence"
    negation = r"(?:not|no|don't|do not|isn't|is not|insufficient|lack(?: of)?)"
    insufficient = bool(re.search(
        rf"\b{negation}\s+(?:have\s+)?(?:any\s+)?(?:{evidence_wording}|evidence)\b", text
    )) or bool(re.search(
        r"\bevidence\b[^.!?]*\b(?:is not|isn't|not)\s+(?:convincing|sufficient|strong|enough)\b",
        text,
    ))
    convincing = bool(re.search(rf"\b{evidence_wording}\b", text))
    evidence_ok = (convincing and not insufficient) if reject else insufficient
    direction_patterns = {
        "less": r"\b(?:less|lower|smaller)\s+than\b|<",
        "greater": r"\b(?:greater|higher|larger)\s+than\b|(?<!<)>(?!=)",
        "different": r"\b(?:differ(?:s|ent)?(?:\s+from)?|not\s+equal)\b|≠|!=",
    }
    evidence_clause = text.rsplit("evidence", 1)[-1] if "evidence" in text else (
        text[:p_match.start()] + text[p_match.start() + len(comparison):] if p_match else text
    )
    direction_match = re.search(direction_patterns[direction], evidence_clause)
    direction_ok = bool(direction_match and not re.search(
        r"\b(?:not|no)\s*$",
        evidence_clause[max(0, direction_match.start() - 12):direction_match.start()]
    ))
    direction_ok = direction_ok and not any(
        re.search(pattern, evidence_clause)
        for name, pattern in direction_patterns.items() if name != direction
    )
    context_ok = any(
        re.search(
            r"(?<!\w)" + re.escape(re.sub(
                r"\s+", " ", keyword.lower().replace("₀", "0").replace("α", "alpha").replace("−", "-").replace("’", "'")
            )) + r"(?!\w)",
            text,
        )
        for keyword in keywords
    )
    context_direction_ok = context_ok and direction_ok
    checks = [decision_ok, evidence_ok, context_direction_ok]
    score = sum(checks)
    feedback = " ".join(
        message for ok, message in zip(checks, [
            "Compare the P-value with alpha and state the correct decision about H0 without accepting or proving it.",
            "Use the appropriate convincing or insufficient evidence wording.",
            "Include the scenario context and the direction of the alternative hypothesis.",
        ]) if not ok
    ) or "All three rubric components are present."
    statement = req.alternative_statement or (
        f"the population parameter for {keywords[0]} is "
        + {"less": "less than", "greater": "greater than", "different": "different from"}[direction]
        + " the null value"
    )
    model = (
        f"Because the P-value {effective_p_val:.5g} is {'less than or equal to' if reject else 'greater than'} "
        f"alpha {req.alpha:g}, we {expected_decision} H0. There is "
        f"{'convincing' if reject else 'insufficient'} evidence that {statement}."
    )
    return {
        "score_code": "E" if score == 3 else "P" if score == 2 else "I",
        "passed": score == 3,
        "feedback": feedback,
        "model_conclusion": model,
        "decision_ok": decision_ok,
        "evidence_ok": evidence_ok,
        "context_ok": context_direction_ok,
        "rubric": [
            {"part": part, "passed": passed}
            for part, passed in zip(("Decision & comparison", "Evidence", "Context & direction"), checks)
        ],
    }
