import json
from pathlib import Path
import random
import re
import statistics
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from app.engine.catalog import TOPIC_CATALOG
from app.engine.confidence_intervals import generate_ci_problem
from app.engine.hypothesis_testing import generate_ht_problem
from app.engine.inference_drills import generate_condition_check, generate_conclusion_drill
from app.engine.linear_regression import (
    generate_lsrl_equation_problem,
    generate_computer_output_problem,
    generate_regression_problem,
    generate_slope_significance_test,
    _influence_case,
)
from app.engine.probability_sampling import (
    generate_binomial_geom_problem,
    generate_discrete_rv_problem,
    generate_sampling_dist_problem,
)


class SingleStepDrillTests(unittest.TestCase):
    def test_tree_and_regression_skills_route_for_both_reading_levels(self):
        client = TestClient(main.app)
        endpoint_topics = {
            "foundations": ("prob_tree", "prob_tree_joint", "prob_tree_bayes"),
            "regression": (
                "reg_correlation_influence", "reg_corr_estimate",
                "reg_influence_line", "reg_influence_fit",
            ),
        }
        expected_steps = {
            "prob_tree": 3,
            "reg_correlation_influence": 3,
        }
        for endpoint, topics in endpoint_topics.items():
            for topic in topics:
                for difficulty in ("standard", "advanced"):
                    with self.subTest(topic=topic, difficulty=difficulty):
                        response = client.get(
                            f"/api/problem/{endpoint}",
                            params={
                                "topic": topic,
                                "reading_difficulty": difficulty,
                                "notation": "ab",
                            },
                        )
                        self.assertEqual(response.status_code, 200, response.text)
                        problem = response.json()
                        self.assertEqual(problem["type"], topic)
                        if topic == "prob_tree":
                            self.assertIn("probability-tree-builder", problem["prompt"])
                            self.assertNotIn("<svg", problem["prompt"])
                        else:
                            self.assertIn("<svg", problem["prompt"])
                        self.assertEqual(
                            len(problem["steps"]),
                            expected_steps.get(topic, 1),
                        )

    def test_influence_cases_have_distinct_geometric_effects(self):
        state = random.getstate()
        try:
            random.seed(610)
            observed = set()
            observed_directions = set()
            for _ in range(80):
                case = _influence_case("standard")
                observed.add(case["case"])
                observed_directions.add(case["negative_slope"])
                self.assertEqual(
                    case["direction"],
                    "Negative linear trend (b < 0)"
                    if case["negative_slope"]
                    else "Positive linear trend (b > 0)",
                )
                if case["case"] == "influential":
                    self.assertEqual(case["candidate"][0], 15.0)
                    self.assertGreater(abs(case["base"]["correlation"]), 0.9)
                    self.assertEqual(case["effects"]["correlation"], "decreases")
                    self.assertIn(
                        case["effects"]["slope"],
                        {"becomes steeper", "becomes flatter"},
                    )
                elif case["case"] == "vertical":
                    self.assertAlmostEqual(case["candidate"][0], case["base"]["x_mean"])
                    self.assertEqual(case["effects"]["correlation"], "decreases")
                    self.assertEqual(case["effects"]["slope"], "is nearly unchanged")
                    self.assertNotEqual(case["effects"]["intercept"], "is nearly unchanged")
                else:
                    self.assertEqual(case["candidate"][0], 14.0)
                    self.assertGreater(abs(case["base"]["correlation"]), 0.5)
                    self.assertEqual(case["effects"]["correlation"], "increases")
                    self.assertEqual(case["effects"]["slope"], "is nearly unchanged")
                    self.assertEqual(case["effects"]["intercept"], "is nearly unchanged")
            self.assertEqual(observed, {"influential", "vertical", "non_influential"})
            self.assertEqual(observed_directions, {False, True})
        finally:
            random.setstate(state)

    def test_influence_workflow_starts_with_geometry(self):
        state = random.getstate()
        try:
            random.seed(612)
            for topic in (
                "reg_correlation_influence",
                "reg_influence_line",
                "reg_influence_fit",
            ):
                for _ in range(40):
                    problem = generate_regression_problem(topic)
                    self.assertIn(
                        problem["metadata"]["slope_direction"],
                        {
                            "Positive linear trend (b > 0)",
                            "Negative linear trend (b < 0)",
                        },
                    )
                    if topic == "reg_correlation_influence":
                        self.assertIn("Measure Horizontal", problem["steps"][0]["label"])
                        self.assertIn("Classify P*", problem["steps"][1]["label"])
                        self.assertEqual(len(problem["steps"][0]["inputs"]), 3)
                        self.assertEqual(len(problem["steps"][1]["inputs"]), 4)
                        self.assertEqual(len(problem["steps"][2]["inputs"]), 2)
        finally:
            random.setstate(state)

    def test_advanced_influence_cases_describe_addition_or_removal(self):
        state = random.getstate()
        try:
            random.seed(611)
            for _ in range(40):
                case = _influence_case("advanced")
                if case["case"] == "non_influential":
                    self.assertEqual(case["change_action"], "added")
                    self.assertIn("is added", case["frame"])
                else:
                    self.assertEqual(case["change_action"], "removed")
                    self.assertIn("is removed", case["frame"])
        finally:
            random.setstate(state)

    def test_graph_drills_route_through_foundations(self):
        client = TestClient(main.app)
        for topic in ("drill_graph_shape", "drill_graph_stats", "drill_graph_compare"):
            for endpoint in ("foundations", "drill"):
                with self.subTest(topic=topic, endpoint=endpoint):
                    response = client.get(
                        f"/api/problem/{endpoint}",
                        params={"topic": topic, "reading_difficulty": "advanced"},
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    problem = response.json()
                    self.assertEqual(problem["type"], topic)
                    self.assertEqual(len(problem["steps"]), 1)
                    self.assertNotIn("Distribution summaries", problem["prompt"])

    def test_venn_applied_narrative_survives_step_slicing(self):
        problem = main.generate_foundations_problem("prob_venn", "advanced")
        for selector in ("venn_label", "venn_union", "venn_cond"):
            with self.subTest(selector=selector):
                sliced = main.slice_problem_to_step(problem, selector)
                self.assertTrue(sliced["prompt"].startswith(problem["prompt"]))
                self.assertEqual(sliced["venn_diagram"], problem["venn_diagram"])

    def test_numeric_fields_have_explicit_metadata(self):
        problems = [
            generate_condition_check("proportion"),
            generate_conclusion_drill(),
            generate_ci_problem("prop_z"),
            generate_ht_problem("ht_prop_z"),
            generate_lsrl_equation_problem(),
            generate_computer_output_problem(),
            generate_slope_significance_test(),
        ]
        for problem in problems:
            for step in problem["steps"]:
                fields = step.get("inputs") or step.get("components") or [step]
                for field in fields:
                    if field.get("type") == "number":
                        with self.subTest(problem=problem["type"], field=field["id"]):
                            self.assertIn(field.get("input_type"), {"number", "math"})

    def test_probability_and_sampling_input_types(self):
        discrete = generate_discrete_rv_problem()["steps"]
        self.assertEqual([step["input_type"] for step in discrete], ["number", "number", "math"])
        self.assertEqual(discrete[2]["math_symbols"], ["sqrt", "pow", "parens"])

        distribution = generate_binomial_geom_problem()["steps"]
        self.assertEqual([field["input_type"] for field in distribution[0]["inputs"]], ["number", "math"])
        self.assertEqual(distribution[0]["inputs"][1]["math_symbols"], ["sqrt", "parens"])
        self.assertEqual(distribution[1]["input_type"], "math")
        self.assertEqual(distribution[1]["math_symbols"], ["frac", "pow", "parens"])

        sampling = generate_sampling_dist_problem()["steps"]
        self.assertEqual([field["input_type"] for field in sampling[1]["inputs"]], ["number", "math"])
        self.assertEqual(sampling[1]["inputs"][1]["math_symbols"], ["sqrt", "frac", "parens"])
        self.assertEqual(sampling[2]["input_type"], "number")

    def test_regression_readings_and_calculations(self):
        lsrl = generate_lsrl_equation_problem()["steps"]
        self.assertEqual([step["input_type"] for step in lsrl[:2]], ["math", "math"])
        self.assertEqual(
            [field["input_type"] for field in lsrl[2]["components"] if field["type"] == "number"],
            ["number", "number"],
        )
        output = generate_computer_output_problem()["steps"]
        self.assertTrue(all(field["input_type"] == "number" for field in output[0]["components"]))
        self.assertEqual(output[2]["input_type"], "math")

    def test_all_topics_route_to_single_step(self):
        client = TestClient(main.app)
        for topic, (engine, _, _) in main.SINGLE_STEP_TOPICS.items():
            with self.subTest(topic=topic):
                response = client.get(f"/api/problem/{engine}", params={"topic": topic})
                self.assertEqual(response.status_code, 200, response.text)
                problem = response.json()
                self.assertEqual(len(problem["steps"]), 1)
                step = problem["steps"][0]
                self.assertEqual(step["step_num"], 1)
                fields = step.get("inputs") or step.get("components") or [step]
                self.assertTrue(all(field.get("expected") for field in fields))
                if step["input_type"] == "cloze":
                    ids = {field["id"] for field in step["components"]}
                    self.assertTrue(all(part["component"] in ids for part in step["parts"] if isinstance(part, dict)))

    def test_conditions_appear_in_all_inference_procedures(self):
        ci_topics = ["prop_z", "prop_z_2samp", "mean_t", "mean_t_2samp", "matched_pairs_t"]
        ht_topics = ["ht_prop_z", "ht_prop_z_2samp", "ht_mean_t", "ht_mean_t_2samp", "ht_matched_pairs_t"]
        for topic in ci_topics + ht_topics:
            for _ in range(20):
                with self.subTest(topic=topic):
                    is_test = topic.startswith("ht_")
                    problem = generate_ht_problem(topic) if is_test else generate_ci_problem(topic)
                    steps = problem["steps"]
                    self.assertEqual([step["step_num"] for step in steps], list(range(1, len(steps) + 1)))
                    condition = steps[2 if is_test else 0]
                    self.assertEqual(condition["label"], "Check Conditions:")
                    components = {component["id"]: component for component in condition["components"]}
                    violation = problem["metadata"].get("conditions_violation")
                    violations = problem["metadata"].get("conditions_violations") or []
                    expected = components["inference-conditions"]["expected"][0]
                    self.assertEqual(expected.startswith("Met"), violation is None)
                    if violation is None:
                        self.assertIn("ten times", problem["prompt"])
                    self.assertIn("procedure-name", components)
                    self.assertIn("cond-random", components)
                    self.assertIn("cond-ten-percent", components)
                    self.assertIn("cond-model", components)
                    self.assertIn("inference-conditions", components)
                    self.assertEqual(
                        components["cond-random"]["expected"][0],
                        "Not met" if "random" in violations else "Met",
                    )
                    self.assertEqual(
                        components["cond-ten-percent"]["expected"][0],
                        "Not met" if "ten_percent" in violations else "Met",
                    )
                    if "prop" in topic:
                        self.assertEqual(len(components), 6)
                        self.assertEqual(
                            components["cond-model"]["expected"][0],
                            "Not met" if "counts" in violations else "Met",
                        )
                        if violation is None:
                            self.assertGreaterEqual(components["inference-min-count"]["expected"][0], 10)
                        if "counts" in violations:
                            self.assertLess(components["inference-min-count"]["expected"][0], 10)
                    else:
                        self.assertEqual(len(components), 5)
                        self.assertEqual(
                            components["cond-model"]["expected"][0],
                            "Not met" if "normality" in violations else "Met",
                        )
                        if violation is None:
                            self.assertIn("approximately normal", problem["prompt"])

    def test_condition_checks_mix_in_not_met_scenarios(self):
        topics = ["prop_z", "prop_z_2samp", "mean_t", "mean_t_2samp", "ht_prop_z", "ht_mean_t"]
        for topic in topics:
            problems = [
                generate_ht_problem(topic) if topic.startswith("ht_") else generate_ci_problem(topic)
                for _ in range(300)
            ]
            share = sum(1 for item in problems if item["metadata"].get("conditions_violation")) / 300
            with self.subTest(topic=topic):
                self.assertGreater(share, 0.35)
                self.assertLess(share, 0.65)

    def test_specific_combined_drills(self):
        conditional = main.generate_single_step("prob_conditional")["steps"][0]
        self.assertEqual(len(conditional["inputs"]), 2)
        self.assertEqual(conditional["inputs"][1]["type"], "select")
        for topic, expected_fields in (("prob_venn_union", 3), ("prob_venn_cond", 2)):
            problem = main.generate_single_step(topic)
            self.assertEqual(len(problem["steps"]), 1)
            self.assertEqual(len(problem["steps"][0]["inputs"]), expected_fields)
            self.assertTrue(all(field.get("expected") for field in problem["steps"][0]["inputs"]))
        venn_label = main.generate_single_step("prob_venn_label")
        label_step = venn_label["steps"][0]
        self.assertTrue(label_step["venn_regions"])
        self.assertEqual(
            {field["venn_region"] for field in label_step["inputs"]},
            {"p_a_only", "p_both", "p_b_only", "p_neither"},
        )
        self.assertEqual(
            {field["id"] for field in label_step["inputs"]},
            {"venn-a-only", "venn-both", "venn-b-only", "venn-neither"},
        )
        self.assertEqual(
            set(venn_label["venn_diagram"]),
            {"p_a_only", "p_both", "p_b_only", "p_neither", "label_a", "label_b"},
        )
        for topic in ("study_sampling", "study_scope"):
            problem = main.generate_single_step(topic)
            self.assertEqual(len(problem["steps"]), 1)
            self.assertNotIn("Given:", problem["prompt"])
            self.assertTrue(problem["steps"][0]["expected"])
        for topic in ("ci_prop_bounds", "ci_mean_bounds"):
            problem = main.generate_single_step(topic)
            self.assertEqual(len(problem["steps"][0]["inputs"]), 3)
            self.assertIn("critical value", problem["prompt"])
        seen = set()
        for _ in range(100):
            regression = main.generate_single_step("reg_step_slope_conc")
            kind = regression["type"]
            seen.add(kind)
            ids = {component["id"] for component in regression["steps"][0]["components"]}
            if kind == "reg_slope_ci":
                self.assertTrue({"slope-ci-lower", "slope-ci-upper", "slope-ci-interpretation"} <= ids)
                self.assertNotIn("conclusion-decision", ids)
                self.assertIn("Use t* =", regression["prompt"])
            else:
                self.assertIn("conclusion-decision", ids)
                self.assertNotIn("slope-ci-lower", ids)
                self.assertIn("Use P-value =", regression["prompt"])
                self.assertNotIn("The estimated slope", regression["prompt"])
            self.assertNotIn("Separately", regression["prompt"])
        self.assertEqual(seen, {"reg_slope_ci", "reg_slope_test"})

    def test_advanced_mean_sd_drill_uses_frequency_table(self):
        problem = main.generate_single_step("eda_mean_sd", reading_difficulty="advanced")
        rows = re.findall(
            r"<tr><td[^>]*>(\d+)</td><td[^>]*>(\d+)</td></tr>",
            problem["prompt"],
        )
        self.assertIn(len(rows), (4, 5))
        values = [
            int(value)
            for value, frequency in rows
            for _ in range(int(frequency))
        ]
        self.assertTrue(10 <= len(values) <= 14)
        self.assertIn("Calculate the sample mean", problem["prompt"])
        fields = problem["steps"][0]["inputs"]
        self.assertEqual(len(fields), 2)
        self.assertAlmostEqual(fields[0]["expected"][0], statistics.mean(values))
        self.assertAlmostEqual(fields[1]["expected"][0], statistics.stdev(values))

    def test_targeted_prompts_across_parent_families(self):
        endings = {
            "eda_five_num": "Find the five-number summary (Min, Q1, Median, Q3, Max).",
            "eda_iqr_fences": "Calculate the interquartile range (IQR) and the lower and upper outlier fences.",
            "eda_mean_sd": "Calculate the sample mean (x̄) and sample standard deviation (s_x).",
            "rv_transform": "Find the mean and standard deviation of W.",
            "rv_combine": "Find the mean and standard deviation of the combined variable.",
            "prob_marginal_joint": "Find P(A) and P(A and B).",
            "prob_conditional": "Find P(A | B) and determine whether A and B are independent.",
        }
        for prefix in ("ci_prop", "ci_mean", "ht_prop", "ht_mean"):
            endings[prefix + "_cond"] = "Verify whether the conditions for inference are met."
        for prefix in ("ci_prop", "ci_mean"):
            endings[prefix + "_crit_se"] = "Find the critical value and standard error."
            endings[prefix + "_bounds"] = "Calculate the margin of error and confidence interval bounds."
            endings[prefix + "_interp"] = "Interpret the confidence interval in context."
        for prefix in ("ht_prop", "ht_mean"):
            endings[prefix + "_hypo"] = "State the null and alternative hypotheses."
            endings[prefix + "_stat"] = "Calculate the standard error and test statistic."
            endings[prefix + "_pval"] = "Find the P-value and interpret it in context."
            endings[prefix + "_conc"] = "State your statistical decision and conclusion in context."
        for topic in main.SINGLE_STEP_TOPICS:
            for _ in range(15):
                with self.subTest(topic=topic):
                    problem = main.generate_single_step(topic)
                    self.assertEqual(problem["topic_id"], topic)
                    prompt = problem["prompt"]
                    if topic.startswith("step__"):
                        self.assertIn("Solve only this step:", prompt)
                        self.assertEqual(len(problem["steps"]), 1)
                        continue
                    self.assertNotIn("For this drill", prompt)
                    self.assertNotIn("Construct a", prompt)
                    self.assertNotIn("Find their means and standard deviations", prompt)
                    self.assertNotIn("then determine whether the model", prompt)
                    if topic in endings:
                        self.assertTrue(prompt.endswith(endings[topic] + "</div>"), prompt)
                    if topic == "rv_transform":
                        self.assertNotIn(r"\mu_Y", prompt)
                        self.assertNotIn(r"\sigma_Y", prompt)
                        self.assertNotIn(" and Y ", prompt)
                    if topic == "rv_combine":
                        self.assertNotIn(r"\(W=", prompt)
                    if topic == "prob_conditional":
                        self.assertIn("table_data", problem)
                    if topic == "chi_step_conc":
                        self.assertIn("Use χ² =", prompt)
                        self.assertIn("Use P-value =", prompt)
                    if topic.endswith("_interp"):
                        self.assertIn("confidence interval is (", prompt)

    def test_sliced_context_rounds_values_and_uses_clear_labels(self):
        problem = {
            "type": "eda_summary",
            "prompt": "Data.",
            "steps": [
                {"label": "Missing probability \\(P(X=2)\\):", "expected": [0.26]},
                {"label": "Boundaries:", "inputs": [
                    {"label": "Lower fence", "expected": [27.200000000000003]},
                    {"label": "Upper fence", "expected": [3.599999999999998]},
                ]},
                {"label": "Next:", "expected": [1]},
            ],
        }
        prompt = main.slice_problem_to_step(problem, 3)["prompt"]
        self.assertIn(r"Given: \(P(X=2) = 0.26\).", prompt)
        self.assertIn(
            r"Given: \(\text{Lower outlier boundary} = 27.2,\; \text{Upper outlier boundary} = 3.6\).",
            prompt,
        )
        self.assertNotIn("Missing probability", prompt)
        self.assertIn('class="problem-step-context"', prompt)

    def test_sliced_context_formats_hypotheses_and_statistics_as_math(self):
        problem = {
            "type": "ht_prop_z",
            "prompt": "Study.",
            "steps": [
                {
                    "label": "Hypotheses:",
                    "input_type": "hypotheses",
                    "components": [
                        {"id": "h0-symbol", "expected": ["p"]},
                        {"id": "ha-symbol", "expected": ["p"]},
                        {"id": "ha-direction", "expected": [">"]},
                        {"id": "h0-value", "expected": [0.5]},
                        {"id": "ha-value", "expected": [0.5]},
                    ],
                    "rows": [
                        {"label": "H₀:", "symbol": "h0-symbol", "operator": "=", "value": "h0-value"},
                        {
                            "label": "Hₐ:",
                            "symbol": "ha-symbol",
                            "operator_component": "ha-direction",
                            "value": "ha-value",
                        },
                    ],
                },
                {
                    "label": "Sample Statistic & Standard Error:",
                    "input_type": "statistic_se",
                    "components": [
                        {"id": "sample-statistic-symbol", "expected": ["p̂"]},
                        {"id": "sample-statistic-value", "expected": [0.3875]},
                        {"id": "standard-error", "expected": [0.0559]},
                    ],
                },
                {"label": "Next:", "expected": [1]},
            ],
        }
        prompt = main.slice_problem_to_step(problem, 3)["prompt"]
        self.assertIn(r"Given: \(H_0: p = 0.5,\; H_a: p > 0.5\).", prompt)
        self.assertIn(r"Given: \(\hat{p} = 0.3875,\;SE_0 = 0.0559\).", prompt)
        self.assertNotIn("h0-value", prompt)

    def test_distribution_prompts_are_contextual_in_advanced_mode(self):
        for distribution in ("binomial", "geometric"):
            with self.subTest(distribution=distribution):
                with patch("app.engine.probability_sampling.random.choice", side_effect=lambda values: (
                    distribution if values == ["binomial", "geometric"] else values[0]
                )):
                    standard = generate_binomial_geom_problem()
                    advanced = generate_binomial_geom_problem("advanced")
                self.assertIn("Let X be the number", standard["prompt"])
                self.assertIn("inspector", advanced["prompt"])
                self.assertNotIn(r"\operatorname", advanced["prompt"])
                self.assertEqual(advanced["title"], "Probability Distribution")

    def test_targeted_distribution_endpoint_keeps_advanced_scenario(self):
        response = TestClient(main.app).get(
            "/api/problem/prob_sampling",
            params={"topic": "step__prob_binom_geom__2", "reading_difficulty": "advanced"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        problem = response.json()
        self.assertIn("inspector", problem["prompt"])
        self.assertIn("Solve only this step:", problem["prompt"])
        self.assertEqual(len(problem["steps"]), 1)

    def test_proportion_large_count_calculations(self):
        def minimum_count(problem, step_index):
            return next(component["expected"][0] for component in problem["steps"][step_index]["components"]
                        if component["id"] == "inference-min-count")

        for _ in range(50):
            ci = generate_ci_problem("prop_z")
            n = int(re.search(r"n = (\d+)", ci["prompt"]).group(1))
            x = int(re.search(r"x = (\d+)", ci["prompt"]).group(1))
            self.assertAlmostEqual(minimum_count(ci, 0), min(x, n - x))
            ci = generate_ci_problem("prop_z_2samp")
            x1, n1, x2, n2 = map(int, re.search(
                r"samples, (\d+) of (\d+) from .*? and (\d+) of (\d+) from ", ci["prompt"]
            ).groups())
            self.assertAlmostEqual(minimum_count(ci, 0), min(x1, n1 - x1, x2, n2 - x2))
            test = generate_ht_problem("ht_prop_z")
            p0 = float(re.search(r"p=([\d.]+)", test["prompt"]).group(1))
            n = int(re.search(r"n=(\d+)", test["prompt"]).group(1))
            self.assertAlmostEqual(minimum_count(test, 2), min(n * p0, n * (1 - p0)))
            test = generate_ht_problem("ht_prop_z_2samp")
            x1, n1, x2, n2 = map(int, re.search(
                r"x_1=(\d+).*?n_1=(\d+).*?x_2=(\d+).*?n_2=(\d+)", test["prompt"]
            ).groups())
            pooled = (x1 + x2) / (n1 + n2)
            self.assertAlmostEqual(minimum_count(test, 2),
                                   min(n1 * pooled, n1 * (1 - pooled), n2 * pooled, n2 * (1 - pooled)))

    def test_catalogs_match_routing(self):
        catalog_ids = [item["id"] for item in TOPIC_CATALOG]
        self.assertEqual(len(catalog_ids), len(set(catalog_ids)), "Duplicate topic IDs in TOPIC_CATALOG")
        catalog_id_set = set(catalog_ids)

        legacy_routing_aliases = {
            "prob_venn_label",
            "prob_venn_union",
            "study_sampling",
            "study_scope",
            "ht_prop_hypo",
            "ht_mean_hypo",
        }
        for topic in main.SINGLE_STEP_TOPICS:
            if topic.startswith("step__") or topic in legacy_routing_aliases:
                continue
            self.assertIn(topic, catalog_id_set, topic)
        for parent in main.TARGETED_STEP_LABELS:
            self.assertIn(parent, catalog_id_set, parent)
        for item in TOPIC_CATALOG:
            self.assertNotIn("Step Drill:", item["title"])

        for path in ("app/static/app.js", "app/static/create_assessment.js", "app/static/teacher.js"):
            with open(path, encoding="utf-8") as file:
                source = file.read()
            self.assertIn("window.TOPIC_CATALOG", source, path)
            self.assertIn("Object.entries(window.TARGETED_STEP_LABELS || {})", source, path)
            self.assertIn("id: `step__${parentId}__${index + 1}`", source, path)
            self.assertNotIn("{ id: 'z_score'", source, f"Duplicated hardcoded catalog found in {path}")

        client = TestClient(main.app)
        expected_scripts = {
            "/teacher": f'/static/teacher.js?v={main.STATIC_VERSION}',
            "/teacher/assignments/new": f'/static/create_assessment.js?v={main.STATIC_VERSION}',
        }
        for route in ("/practice", "/teacher", "/teacher/assignments/new"):
            resp = client.get(route)
            self.assertEqual(resp.status_code, 200, route)
            html = resp.text
            self.assertIn(f"window.STATIC_VERSION = {json.dumps(main.STATIC_VERSION)};", html, route)
            if route in expected_scripts:
                self.assertIn(expected_scripts[route], html, route)
            match = re.search(r"window\.TOPIC_CATALOG = (\[.*?\]);", html)
            self.assertIsNotNone(match, f"Missing window.TOPIC_CATALOG injection in {route}")
            injected = json.loads(match.group(1))
            self.assertEqual([item["id"] for item in injected], catalog_ids, route)
            self.assertIn("window.TARGETED_STEP_LABELS =", html, route)

    def test_compute_static_version_hashes_static_files(self):
        self.assertTrue(main.STATIC_VERSION.startswith(f"{main.STATIC_VERSION_BASE}-"))
        self.assertLessEqual(len(main.STATIC_VERSION), 20)
        self.assertEqual(main.STATIC_VERSION, main.compute_static_version())

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "a.js").write_text("console.log('v1');", encoding="utf-8")
            v1 = main.compute_static_version(str(root), base="999")
            v1_repeat = main.compute_static_version(str(root), base="999")
            self.assertEqual(v1, v1_repeat)
            self.assertTrue(v1.startswith("999-"))
            self.assertLessEqual(len(v1), 20)

            (root / "a.js").write_text("console.log('v2');", encoding="utf-8")
            v2 = main.compute_static_version(str(root), base="999")
            self.assertNotEqual(v1, v2)

            (root / "a.js").rename(root / "b.js")
            v3 = main.compute_static_version(str(root), base="999")
            self.assertNotEqual(v2, v3)

            missing = main.compute_static_version(str(root / "does-not-exist"), base="999")
            self.assertEqual(missing, "999")

    def test_no_utf8_boms_in_source_files(self):
        checked_exts = {".py", ".js", ".html", ".css", ".sql", ".txt"}
        extra_files = {".python-version"}
        offenders = []
        for path in sorted(Path(".").rglob("*")):
            if not path.is_file() or any(p in {".git", "venv", "__pycache__"} for p in path.parts):
                continue
            if path.suffix in checked_exts or path.name in extra_files:
                if path.read_bytes().startswith(b"\xef\xbb\xbf"):
                    offenders.append(str(path))
        self.assertEqual(offenders, [], f"UTF-8 BOM found in: {offenders}")
