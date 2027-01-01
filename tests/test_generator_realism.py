"""Seeded statistical realism and rendering-hygiene regression tests for core generators."""

from __future__ import annotations

import math
import random
import re
from typing import Any, Dict, List

import pytest

from app.engine.chi_square import (
    generate_chi_problem,
    generate_chi_square_gof,
    generate_chi_square_homogeneity,
    generate_chi_square_independence,
)
from app.engine.confidence_intervals import (
    generate_ci_problem,
    generate_proportion_z_interval,
)
from app.engine.hypothesis_testing import (
    generate_ht_problem,
    generate_matched_pairs_t_test,
    generate_one_sample_mean_t_test,
    generate_one_sample_prop_z_test,
    generate_two_sample_mean_t_test,
    generate_two_sample_prop_z_test,
)
from app.engine.linear_regression import (
    _influence_scatter_svg,
    _slope_table,
    generate_lsrl_equation_problem,
    generate_prediction_residual_problem,
    generate_reg_corr_estimate_problem,
    generate_regression_problem,
    generate_slope_significance_test,
)
from app.engine.reading_difficulty import _join_english_list
from app.engine.seeded_rng import seeded_generation

DIFFICULTIES = ("standard", "advanced", "challenge")
CI_TOPICS = ("mean_t", "prop_z", "mean_t_2samp", "prop_z_2samp", "matched_pairs_t")
HT_TOPICS = ("ht_prop_z", "ht_mean_t", "ht_mean_t_2samp", "ht_prop_z_2samp", "ht_matched_pairs_t")
CHI_TOPICS = ("chi_gof", "chi_independence", "chi_homogeneity")
REG_TOPICS = ("reg_comp_output", "reg_raw_data", "reg_slope_ci", "reg_slope_test")

_BAD_TOKEN_RE = re.compile(r"\b(?:None|NaN|nan|inf|-inf)\b")
_VAGUE_RANDOM_RE = re.compile(r"\brandom\s+(?:has|have)\b", re.IGNORECASE)
_OF_N_FROM_RE = re.compile(r"\bof\s+\d+\s+from\s+(?!(?:a|the)\s+population\b)", re.IGNORECASE)
_SVG_TAG_RE = re.compile(r"<svg\b[^>]*viewBox=[\"']([^\"']+)[\"'][^>]*>(.*?)</svg>", re.DOTALL | re.IGNORECASE)
_CIRCLE_RE = re.compile(r"<circle\b([^>]*)>", re.IGNORECASE)
_ATTR_RE = re.compile(r"\b(cx|cy|r)=[\"']([-+]?\d*\.?\d+)[\"']")


def _collect_steps(problem: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [s for s in (problem.get("steps") or []) if isinstance(s, dict)]


def _check_common_hygiene(problem: Dict[str, Any], label: str) -> None:
    prompt = str(problem.get("prompt") or "")
    solution = str(problem.get("solution") or "")
    combined = f"{prompt}\n{solution}"

    assert not _BAD_TOKEN_RE.search(combined), f"{label}: found bad numeric/null token in {combined!r}"
    assert not _VAGUE_RANDOM_RE.search(prompt), f"{label}: vague 'random has/have' in {prompt!r}"
    assert not _OF_N_FROM_RE.search(prompt), f"{label}: awkward 'of <n> from' wording in {prompt!r}"

    # Check balanced inline LaTeX delimiters
    assert prompt.count(r"\(") == prompt.count(r"\)"), f"{label}: unbalanced \\( \\) in prompt"
    assert solution.count(r"\(") == solution.count(r"\)"), f"{label}: unbalanced \\( \\) in solution"

    # Check p-value metadata bounds when present
    meta = problem.get("metadata") or {}
    for p_key in ("p_value", "pvalue", "slope_p"):
        if p_key in meta and meta[p_key] is not None:
            pv = float(meta[p_key])
            assert math.isfinite(pv) and 0.0 <= pv <= 1.0, f"{label}: invalid {p_key}={pv}"

    # Check steps: finite expected values and no duplicate dropdown options
    for step in _collect_steps(problem):
        expected = step.get("expected")
        if isinstance(expected, list):
            for val in expected:
                if isinstance(val, (int, float)) and not isinstance(val, bool):
                    assert math.isfinite(float(val)), f"{label}: non-finite expected value {val}"
        options = step.get("options")
        if isinstance(options, list) and options:
            opt_vals = [str(o.get("value") if isinstance(o, dict) else o) for o in options]
            assert len(opt_vals) == len(set(opt_vals)), f"{label}: duplicate dropdown options {opt_vals}"
        for comp in step.get("components") or []:
            if isinstance(comp, dict) and isinstance(comp.get("options"), list) and comp["options"]:
                c_vals = [str(o.get("value") if isinstance(o, dict) else o) for o in comp["options"]]
                assert len(c_vals) == len(set(c_vals)), f"{label}: duplicate cloze options {c_vals}"

    # Check SVG circle coordinates stay within viewBox
    for vb_match in _SVG_TAG_RE.finditer(combined):
        vb_parts = [float(x) for x in vb_match.group(1).replace(",", " ").split()]
        if len(vb_parts) != 4:
            continue
        vb_x, vb_y, vb_w, vb_h = vb_parts
        svg_inner = vb_match.group(2)
        for c_match in _CIRCLE_RE.finditer(svg_inner):
            attrs = {k: float(v) for k, v in _ATTR_RE.findall(c_match.group(1))}
            if "cx" in attrs and "cy" in attrs:
                assert vb_x - 2 <= attrs["cx"] <= vb_x + vb_w + 2, f"{label}: circle cx out of bounds: {attrs}"
                assert vb_y - 2 <= attrs["cy"] <= vb_y + vb_h + 2, f"{label}: circle cy out of bounds: {attrs}"


def test_join_english_list_helper():
    assert _join_english_list([]) == ""
    assert _join_english_list(["1,200"]) == "1,200"
    assert _join_english_list(["1,740", "1,660"]) == "1,740 and 1,660"
    assert _join_english_list(["1,000", "2,000", "3,000"]) == "1,000, 2,000, and 3,000"


def test_slope_table_vehicle_price_unit_label():
    tbl = _slope_table("vehicle mileage", "vehicle price", [10.0, 20.0], [45.0, 38.0])
    assert tbl["headers"] == ["Vehicle mileage (1,000 miles)", "Vehicle price (thousands of dollars)"]


@pytest.mark.parametrize("topic", CI_TOPICS)
@pytest.mark.parametrize("difficulty", DIFFICULTIES)
def test_confidence_intervals_realism(topic: str, difficulty: str):
    for seed in range(2000, 2008):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            prob = generate_ci_problem(topic, reading_difficulty=difficulty)
        _check_common_hygiene(prob, f"CI:{topic}:{difficulty}:{seed}")
        prompt = str(prob.get("prompt") or "")
        if topic == "prop_z_2samp":
            assert "<strong>" in prompt and "  <strong>" not in prompt and "</strong>  " not in prompt
        if topic in ("mean_t_2samp", "prop_z_2samp") and difficulty in ("advanced", "challenge"):
            if "respective source populations contain" in prompt:
                assert " and " in prompt


@pytest.mark.parametrize("topic", HT_TOPICS)
@pytest.mark.parametrize("difficulty", DIFFICULTIES)
def test_hypothesis_testing_realism(topic: str, difficulty: str):
    for seed in range(3000, 3008):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            prob = generate_ht_problem(topic, reading_difficulty=difficulty)
        _check_common_hygiene(prob, f"HT:{topic}:{difficulty}:{seed}")


@pytest.mark.parametrize("topic", CHI_TOPICS)
@pytest.mark.parametrize("difficulty", DIFFICULTIES)
def test_chi_square_realism(topic: str, difficulty: str):
    for seed in range(4000, 4008):
        with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
            prob = generate_chi_problem(topic, reading_difficulty=difficulty)
        _check_common_hygiene(prob, f"CHI:{topic}:{difficulty}:{seed}")
        prompt = str(prob.get("prompt") or "")
        if "respective group populations contain" in prompt:
            assert " and " in prompt


@pytest.mark.parametrize("difficulty", DIFFICULTIES)
def test_linear_regression_signs_and_bounds(difficulty: str):
    expected_sign_by_key = {
        "practice hours": 1,
        "study time": 1,
        "vehicle age": -1,
        "car weight": -1,
        "temperature": 1,
        "work experience": 1,
        "years of experience": 1,
    }
    for topic in REG_TOPICS:
        for seed in range(5000, 5025):
            with seeded_generation("same_prompt_same_numbers", prompt_seed=seed, number_seed=seed):
                prob = generate_regression_problem(topic, notation="ab", reading_difficulty=difficulty)
            _check_common_hygiene(prob, f"REG:{topic}:{difficulty}:{seed}")
            prompt_and_sol = f"{prob.get('prompt') or ''} {prob.get('solution') or ''}".lower()

            if topic == "reg_comp_output":
                m = re.search(r"<td>(weekly practice hours|vehicle age \(years\)|daily temperature \(°c\)|work experience \(years\))</td><td>([-+]?\d+\.\d+)</td>", prompt_and_sol)
                assert m is not None, f"Missing predictor row in {topic}:{seed}"
                pred, coef = m.group(1), float(m.group(2))
                for key, expected_sign in expected_sign_by_key.items():
                    if key in pred:
                        assert (coef > 0) == (expected_sign > 0), f"{topic}:{seed}: unrealistic slope {coef} for {pred}"

            elif topic == "reg_raw_data":
                m_slope = re.search(r"b=r\\frac\{s_y\}\{s_x\}=([-+]?\d+\.\d+)", str(prob.get("solution") or ""))
                assert m_slope is not None, f"Missing slope in raw data solution {seed}"
                slope = float(m_slope.group(1))
                for key, expected_sign in expected_sign_by_key.items():
                    if key in prompt_and_sol:
                        assert (slope > 0) == (expected_sign > 0), f"{topic}:{seed}: unrealistic slope {slope} for {key}"
                        break
                if "fuel economy (mpg)" in prompt_and_sol:
                    vals = [
                        float(v)
                        for v in re.findall(r"<tr><td>[-+]?\d+(?:\.\d+)?</td><td>([-+]?\d+(?:\.\d+)?)</td></tr>", str(prob.get("prompt") or ""))
                    ]
                    assert vals, f"Expected mpg table rows in {seed}"
                    assert all(10.0 <= v <= 55.0 for v in vals), f"Unrealistic mpg values {vals} in {seed}"

            elif topic == "reg_slope_ci":
                m_b = re.search(r"\bb=([-+]?\d+\.\d+)\b", str(prob.get("solution") or ""))
                if m_b:
                    slope = float(m_b.group(1))
                    for key, expected_sign in expected_sign_by_key.items():
                        if key in prompt_and_sol:
                            assert (slope > 0) == (expected_sign > 0), f"{topic}:{seed}: unrealistic slope CI b={slope} for {key}"
                            break


def _extract_decision(problem):
    for step in problem.get("steps", []):
        for comp in step.get("components", []):
            if comp.get("id") in ("conclusion-decision", "decision", "chi-decision"):
                return comp["expected"][0]
    return problem.get("metadata", {}).get("expected_decision")


def _extract_test_stat(problem):
    for step in problem.get("steps", []):
        if "test statistic" in (step.get("label") or "").lower():
            exp = step.get("expected")
            if isinstance(exp, list) and exp:
                return float(exp[0])
    return float(problem["metadata"]["test_statistic"])


def test_hypothesis_tests_have_balanced_decisions_and_realistic_statistics():
    state = random.getstate()
    try:
        random.seed(20261211)
        for generator in (
            generate_one_sample_prop_z_test,
            generate_one_sample_mean_t_test,
            generate_two_sample_mean_t_test,
            generate_two_sample_prop_z_test,
            generate_matched_pairs_t_test,
        ):
            rejects = 0
            trials = 100
            for _ in range(trials):
                problem = generator()
                stat = _extract_test_stat(problem)
                assert abs(stat) <= 4.5, f"{generator.__name__} produced extreme stat {stat}"
                if _extract_decision(problem) == "Reject H0":
                    rejects += 1
            assert 25 <= rejects <= 75, f"{generator.__name__} unbalanced reject count: {rejects}/{trials}"
    finally:
        random.setstate(state)


def test_one_prop_ci_bounds_stay_strictly_within_unit_interval():
    state = random.getstate()
    try:
        random.seed(20261212)
        small_count_seen = False
        for _ in range(150):
            problem = generate_proportion_z_interval()
            meta = problem["metadata"]
            assert 0.0 < meta["lower"] < meta["upper"] < 1.0, (
                f"1-prop CI out of (0, 1): ({meta['lower']}, {meta['upper']})"
            )
            n = meta["sample_sizes"][0]
            x = meta["x"]
            if min(x, n - x) < 10:
                small_count_seen = True
        assert small_count_seen, "Expected intentional small-count condition-check cases to still occur"
    finally:
        random.setstate(state)


def test_chi_square_generators_balance_reject_and_fail_to_reject():
    state = random.getstate()
    try:
        random.seed(20261213)
        for generator in (
            generate_chi_square_gof,
            generate_chi_square_independence,
            generate_chi_square_homogeneity,
        ):
            rejects = 0
            count_conditions = set()
            trials = 120
            for _ in range(trials):
                problem = generator()
                metadata = problem["metadata"]
                counts_met = metadata["minimum_expected_count"] >= 5
                assert counts_met == ("expected_counts" not in metadata["conditions_violations"])
                count_conditions.add(counts_met)
                if problem["metadata"]["expected_decision"] == "reject H0":
                    rejects += 1
            assert count_conditions == {True, False}
            assert 25 <= rejects <= 95, f"{generator.__name__} unbalanced reject count: {rejects}/{trials}"
    finally:
        random.setstate(state)


def test_linear_regression_predictions_slope_tests_and_corr_scatterplots():
    state = random.getstate()
    try:
        random.seed(20261214)

        # Prediction & residual problems never predict negative positive-only responses (e.g., negative mpg)
        for _ in range(120):
            problem = generate_prediction_residual_problem()
            pred = problem["steps"][0]["components"][2]["expected"][0]
            assert pred > 0, f"Unrealistic non-positive prediction {pred} in {problem['prompt']}"

        # LSRL equation car-weight scenario uses realistic vehicle weights (< 6 thousand lb)
        for _ in range(60):
            problem = generate_lsrl_equation_problem()
            if "car weight" in problem["prompt"]:
                m = re.search(r"\\bar\{x\}=([0-9.]+)", problem["prompt"])
                assert m and 2.0 <= float(m.group(1)) <= 5.0

        # Slope significance test has balanced decisions and realistic t-statistics
        rejects = 0
        for _ in range(100):
            problem = generate_slope_significance_test()
            t_stat = problem["metadata"]["test_statistic"]
            assert abs(t_stat) <= 4.5, f"Extreme slope test statistic {t_stat}"
            if problem["metadata"]["expected_decision"] == "reject H₀":
                rejects += 1
        assert 25 <= rejects <= 75, f"Unbalanced slope test rejects: {rejects}/100"

        # Correlation estimation covers all 6 target options and never mentions phantom P*
        seen_estimates = set()
        for _ in range(120):
            problem = generate_reg_corr_estimate_problem()
            assert "P*" not in problem["prompt"]
            seen_estimates.add(problem["steps"][0]["inputs"][0]["expected"][0])
        assert seen_estimates == {"-0.8", "-0.4", "+0.0", "+0.4", "+0.7", "+0.9"}

        # Influence scatterplot clips steep negative regression line inside plot frame
        svg = _influence_scatter_svg(
            [(2.0, 38.0), (4.0, 30.0), (6.0, 22.0), (8.0, 14.0)],
            candidate=(12.0, 4.0),
        )
        line_match = re.search(
            r'<line x1="([0-9.-]+)" y1="([0-9.-]+)" x2="([0-9.-]+)" y2="([0-9.-]+)" stroke="#94a3b8"',
            svg,
        )
        assert line_match is not None
        y1, y2 = float(line_match.group(2)), float(line_match.group(4))
        # Plot top=28, bottom edge=390-62=328
        assert 27.5 <= y1 <= 328.5 and 27.5 <= y2 <= 328.5, f"Regression line escaped axes: y1={y1}, y2={y2}"
    finally:
        random.setstate(state)
