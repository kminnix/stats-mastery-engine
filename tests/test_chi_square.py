import random
import re
import unittest
from unittest.mock import patch

from scipy.stats import chi2

from app.engine.chi_square import (
    _conditions_step,
    generate_chi_problem,
    generate_chi_square_homogeneity,
    generate_chi_square_independence,
    generate_chi_square_two_way,
)


class ChiSquareTwoWayTests(unittest.TestCase):
    def assert_conditions_and_df(self, problem):
        conditions, df = problem["steps"][1:3]
        components = {component["id"]: component for component in conditions["components"]}
        violations = problem["metadata"]["conditions_violations"]
        for component_id, violation in (
            ("chi-cond-random", "random"),
            ("chi-cond-ten-percent", "ten_percent"),
            ("chi-cond-counts", "expected_counts"),
        ):
            component = components[component_id]
            self.assertEqual([option["label"] for option in component["options"]], ["Met", "Not met"])
            self.assertEqual(component["expected"], ["Not met" if violation in violations else "Met"])
        verdict = components["chi-conditions"]
        labels = {option["label"] for option in verdict["options"]}
        expected_labels = {
            "Met — all three conditions (Random, 10%, all expected counts E ≥ 5) are satisfied",
            "Not met — Random condition fails (not a random sample or random assignment)",
            "Not met — 10% Independence condition fails (n > 0.10N)",
            "Not met — Large Counts fails (at least one expected count E < 5)",
            "Not met — multiple conditions fail",
        }
        self.assertEqual(labels, expected_labels)
        expected_verdict = {
            (): "Met — all three conditions (Random, 10%, all expected counts E ≥ 5) are satisfied",
            ("random",): "Not met — Random condition fails (not a random sample or random assignment)",
            ("ten_percent",): "Not met — 10% Independence condition fails (n > 0.10N)",
            ("expected_counts",): "Not met — Large Counts fails (at least one expected count E < 5)",
        }.get(tuple(violations), "Not met — multiple conditions fail")
        self.assertEqual(verdict["expected"], [expected_verdict])
        self.assertEqual(components["chi-min-expected"]["tolerance"], 0.05)
        self.assertEqual(components["chi-min-expected"]["input_type"], "number")
        self.assertEqual(df["input_type"], "number")
        self.assertEqual(df["label"], "Degrees of Freedom (df):")
        self.assertNotIn("inputs", df)
        self.assertNotIn("requested cell", problem["prompt"])
        self.assertNotIn("requested cell", problem["solution"])

    def test_distinct_hypotheses_and_numerical_results(self):
        state = random.getstate()
        try:
            random.seed(418)
            for topic, sampling, null_word, alternative_word in (
                ("chi_independence", "single random sample", "independent", "associated"),
                ("chi_homogeneity", "Independent random samples", "same", "differs"),
            ):
                for _ in range(50):
                    with self.subTest(topic=topic):
                        problem = generate_chi_problem(topic)
                        self.assert_conditions_and_df(problem)
                        self.assertEqual(problem["type"], topic)
                        self.assertEqual(problem["topic"], topic)
                        if "random" not in problem["metadata"]["conditions_violations"]:
                            self.assertIn(sampling, problem["prompt"])
                        hypotheses, conditions, calculations, statistic, decision = problem["steps"]
                        self.assertEqual([step["step_num"] for step in problem["steps"]], [1, 2, 3, 4, 5])
                        minimum = next(c for c in conditions["components"] if c["id"] == "chi-min-expected")
                        self.assertEqual(minimum["expected"][0] < 5, "expected_counts" in problem["metadata"]["conditions_violations"])
                        self.assertEqual(minimum["tolerance"], 0.05)
                        rows = re.findall(r"\\text\{([^{}]+)\} & ((?:\d+(?: & )?)+)", problem["prompt"])
                        observed = [[int(value) for value in counts.split(" & ")] for _, counts in rows]
                        self.assertGreaterEqual(len(observed), 2)
                        row_totals = [sum(row) for row in observed]
                        column_totals = [sum(row[c] for row in observed) for c in range(len(observed[0]))]
                        expected_minimum = min(
                            row * col / sum(row_totals) for row in row_totals for col in column_totals
                        )
                        self.assertAlmostEqual(minimum["expected"][0], expected_minimum)
                        self.assertIn(null_word, hypotheses["components"][0]["expected"][0])
                        alternative = hypotheses["components"][1]["expected"][0]
                        self.assertIn(alternative_word, alternative)
                        context = next(item for item in decision["components"] if item["id"] == "chi-conclusion-context")
                        self.assertEqual(context["expected"], [alternative])
                        self.assertAlmostEqual(
                            decision["components"][0]["expected"][0],
                            chi2.sf(statistic["inputs"][0]["expected"][0], calculations["expected"][0]),
                        )
                        self.assertEqual(statistic["inputs"][1]["expected"], decision["components"][0]["expected"])
                        self.assertEqual(statistic["inputs"][0]["input_type"], "math")
                        self.assertEqual(statistic["inputs"][0]["math_symbols"], ["sqrt", "frac", "parens"])
                        self.assertEqual(statistic["inputs"][1]["input_type"], "number")
                        self.assertEqual(decision["components"][0]["input_type"], "number")
        finally:
            random.setstate(state)

    def test_legacy_dispatch_preserves_type_and_can_choose_either_procedure(self):
        for generator in (generate_chi_square_independence, generate_chi_square_homogeneity):
            with self.subTest(generator=generator.__name__):
                real_choice = random.choice

                def choose_legacy(options):
                    if options == [generate_chi_square_independence, generate_chi_square_homogeneity]:
                        return generator
                    return real_choice(options)

                with patch("app.engine.chi_square.random.choice", side_effect=choose_legacy):
                    problem = generate_chi_square_two_way()
                self.assertEqual(problem["type"], "chi_two_way")
                self.assertEqual(problem["topic"], "chi_two_way")
                self.assertEqual(problem["title"], "Chi-Square Test for " + (
                    "Independence" if generator is generate_chi_square_independence else "Homogeneity"
                ))

    def test_gof_dispatch_is_unchanged(self):
        self.assertEqual(generate_chi_problem("chi_gof")["type"], "chi_gof")

    def test_gof_stages_and_conditional_follow_up(self):
        state = random.getstate()
        try:
            random.seed(911)
            outcomes = set()
            for _ in range(500):
                problem = generate_chi_problem("chi_gof")
                self.assert_conditions_and_df(problem)
                steps = problem["steps"]
                conditions, calculations, statistic, decision = steps[1:5]
                minimum = next(c for c in conditions["components"] if c["id"] == "chi-min-expected")
                self.assertEqual(minimum["expected"][0] < 5, "expected_counts" in problem["metadata"]["conditions_violations"])
                proportions = [float(value) for value in re.findall(
                    r": (0\.\d+)", problem["prompt"]
                )]
                n = int(re.search(r"n=(\d+)", problem["prompt"]).group(1))
                self.assertAlmostEqual(minimum["expected"][0], n * min(proportions))
                self.assertEqual(steps[0]["label"], "State Hypotheses:")
                self.assertEqual(
                    statistic["inputs"][1]["expected"][0],
                    decision["components"][0]["expected"][0],
                )
                self.assertAlmostEqual(
                    statistic["inputs"][1]["expected"][0],
                    chi2.sf(statistic["inputs"][0]["expected"][0], calculations["expected"][0]),
                )
                rejected = decision["components"][3]["expected"][0] == "reject"
                outcomes.add(rejected)
                self.assertEqual(len(steps), 6 if rejected else 5)
                if rejected:
                    self.assertEqual(steps[5]["step_num"], 6)
            self.assertEqual(outcomes, {True, False})
        finally:
            random.setstate(state)

    def test_expected_count_boundary_and_multiple_failures(self):
        for minimum, violations, counts, verdict in (
            (5, (), "Met", "Met — all three conditions"),
            (4.99, (), "Not met", "Not met — Large Counts"),
            (4.99, ("random",), "Not met", "Not met — multiple conditions fail"),
        ):
            with self.subTest(minimum=minimum, violations=violations):
                components = {c["id"]: c for c in _conditions_step(minimum, "E", violations)["components"]}
                self.assertEqual(components["chi-cond-counts"]["expected"], [counts])
                self.assertTrue(components["chi-conditions"]["expected"][0].startswith(verdict))


if __name__ == "__main__":
    unittest.main()
