import random
import re

from app.engine.chi_square import (
    generate_chi_square_gof,
    generate_chi_square_homogeneity,
    generate_chi_square_independence,
)
from app.engine.confidence_intervals import generate_proportion_z_interval
from app.engine.hypothesis_testing import (
    generate_matched_pairs_t_test,
    generate_one_sample_mean_t_test,
    generate_one_sample_prop_z_test,
    generate_two_sample_mean_t_test,
    generate_two_sample_prop_z_test,
)
from app.engine.linear_regression import (
    _influence_scatter_svg,
    generate_lsrl_equation_problem,
    generate_prediction_residual_problem,
    generate_reg_corr_estimate_problem,
    generate_slope_significance_test,
)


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
            small_count_seen = False
            adequate_count_seen = False
            trials = 120
            for _ in range(trials):
                problem = generator()
                metadata = problem["metadata"]
                small_count = metadata["minimum_expected_count"] < 5
                assert small_count == ("expected_counts" in metadata["conditions_violations"])
                small_count_seen |= small_count
                adequate_count_seen |= not small_count
                if problem["metadata"]["expected_decision"] == "reject H0":
                    rejects += 1
            assert small_count_seen and adequate_count_seen, f"{generator.__name__} should generate both count cases"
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
