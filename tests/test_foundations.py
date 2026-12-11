import math
import random
import re
import statistics
import unittest
from unittest.mock import patch

from app.engine.foundations import MEAN_GREATER, MEAN_LESS, generate_foundations_problem
from app.engine.input_types import tag_problem_input_types
from app.engine.study_design import (
    _SCENARIOS,
    generate_study_design_full,
)


class FoundationsTests(unittest.TestCase):
    def test_study_design_step_two_options_match_scenario(self):
        for scenario in _SCENARIOS:
            for difficulty in ("standard", "advanced"):
                with self.subTest(answer=scenario["safeguard"], difficulty=difficulty), \
                        patch("app.engine.study_design.random.choice", return_value=scenario):
                    step = generate_study_design_full(difficulty)["steps"][1]
                    options = {option["value"] for option in step["options"]}
                    is_bias = "bias" in scenario["safeguard"].lower()
                    self.assertEqual(len(options), 5 if is_bias else 6)
                    self.assertTrue(all(("bias" in option.lower()) == is_bias for option in options))
                    self.assertIn(scenario["safeguard"], options)
                    self.assertEqual(step["expected"], [scenario["safeguard"]])

    def test_graph_modes_and_answers_are_readable_from_the_plot(self):
        for graph_type in ("boxplot", "histogram", "dotplot", "stemplot"):
            for single in (True, False):
                for reverse in (False, True):
                    for symmetric in ((False, True) if single else (False,)):
                        def choose(options):
                            if graph_type in options:
                                return graph_type
                            if isinstance(options[0], tuple) and len(options[0]) == 8:
                                return options[2 if reverse else 0]
                            if isinstance(options[0], dict):
                                return options[1 if symmetric else 0]
                            return options[0]

                        with self.subTest(graph_type=graph_type, single=single, reverse=reverse, symmetric=symmetric), \
                                patch("app.engine.foundations.random.choice", side_effect=choose), \
                                patch("app.engine.foundations.random.random", return_value=0.9):
                            topic = "eda_graph_single" if single else "eda_graph_compare"
                            problem = generate_foundations_problem(topic, "advanced")
                            data = problem["metadata"]
                            self.assertEqual(len(data["groups"]), 1 if single else 2)
                            self.assertEqual(data["graph_type"], graph_type)
                            self.assertNotIn("Distribution summaries", problem["prompt"])
                            self.assertNotIn("skewed", problem["prompt"].lower())
                            self.assertIn("Key:" if graph_type == "stemplot" else "<svg", problem["prompt"])
                            for group in data["groups"]:
                                values = group["values"]
                                middle = len(values) // 2
                                self.assertEqual(len(values) % 2, 1)
                                self.assertEqual(group["median"], statistics.median(values))
                                self.assertEqual(
                                    group["iqr"],
                                    statistics.median(values[middle + 1:]) - statistics.median(values[:middle]),
                                )
                                self.assertEqual(group["range"], values[-1] - values[0])
                                if group["outliers"]:
                                    self.assertLess(statistics.stdev(values[:-1] if not reverse else values[1:]),
                                                    statistics.stdev(values))
                            self.assertEqual(len(problem["steps"]), 3)
                            first = data["groups"][0]
                            fields = problem["steps"][1]["inputs"]
                            if single and graph_type == "histogram":
                                self.assertEqual(
                                    [field["expected"][0] for field in fields],
                                    [len(first["values"]), first["median_bin_low"], first["max_possible_range"]],
                                )
                                self.assertIn("bin width 5", problem["prompt"])
                            elif single:
                                self.assertEqual([field["expected"][0] for field in fields],
                                                 [first["median"], first["iqr"], first["range"]])
                            elif graph_type == "histogram":
                                second = data["groups"][1]
                                self.assertEqual(
                                    [fields[0]["expected"][0], fields[1]["expected"][0]],
                                    [first["median_bin_low"], second["median_bin_low"]],
                                )
                                self.assertEqual(fields[2]["expected"], [
                                    first["name"] if first["iqr"] > second["iqr"] else second["name"]
                                ])
                            else:
                                second = data["groups"][1]
                                self.assertEqual([fields[0]["expected"][0], fields[1]["expected"][0]],
                                                 [first["median"], second["median"]])
                                self.assertEqual(fields[2]["expected"], [
                                    first["name"] if first["iqr"] > second["iqr"] else second["name"]
                                ])
                            self.assertTrue(
                                {field["id"] for field in fields}.isdisjoint(
                                    component["id"] for component in problem["steps"][2]["components"]
                                )
                            )
                            effects = {component["id"]: component["expected"][0]
                                       for component in problem["steps"][2]["components"]}
                            expected_mean = ("roughly equal to the median" if symmetric
                                             else MEAN_LESS if reverse
                                             else MEAN_GREATER)
                            self.assertEqual(effects["eda-graph-mean-effect"], expected_mean)
                            if single:
                                self.assertEqual(effects["eda-graph-sd-effect"],
                                                 "not applicable: no outlier" if symmetric else "a decrease")

    def test_realistic_eda_graph_distributions_and_formatting(self):
        from app.engine.foundations import _eda_group_valid, _generate_eda_graph_problem

        state = random.getstate()
        try:
            random.seed(2026)
            outlier_positions = set()
            for graph_type in ("dotplot", "stemplot", "boxplot", "histogram"):
                for compare in (False, True):
                    medians = set()
                    for _ in range(25):
                        problem = _generate_eda_graph_problem("advanced", compare=compare, graph_types=[graph_type])
                        groups = problem["metadata"]["groups"]
                        for group in groups:
                            min_gap = 10 if graph_type == "stemplot" else 6 if graph_type == "boxplot" else 5 if graph_type == "histogram" else 3
                            self.assertTrue(_eda_group_valid(group, min_gap=min_gap), f"{graph_type}: {group}")
                            medians.add(group["median"])
                            if graph_type == "stemplot":
                                stems = {v // 10 for v in group["values"]}
                                self.assertGreaterEqual(len(stems), 4)
                                max_leaves = max(sum(1 for v in group["values"] if v // 10 == s) for s in stems)
                                self.assertLessEqual(max_leaves, 6)
                            elif graph_type == "dotplot" and group["shape"] == "Roughly symmetric":
                                max_stack = max(group["values"].count(v) for v in set(group["values"]))
                                self.assertGreaterEqual(max_stack, 3)
                            elif graph_type == "boxplot":
                                for key in ("low", "q1", "median", "q3", "high"):
                                    self.assertEqual(group[key] % 2, 0)
                        if graph_type == "stemplot":
                            if compare:
                                self.assertIn("Left leaves are read outward from the stem.", problem["prompt"])
                            else:
                                self.assertNotIn("Left leaves are read outward from the stem.", problem["prompt"])
                                self.assertIn("text-align: left;", problem["prompt"])
                        if compare:
                            a, b = groups
                            self.assertTrue(
                                all(a[k] > b[k] for k in ("q1", "median", "q3"))
                                or all(b[k] > a[k] for k in ("q1", "median", "q3"))
                            )
                            self.assertNotEqual(a["iqr"], b["iqr"])
                            outlier_positions.add(0 if a["outliers"] else 1)
                    self.assertGreaterEqual(len(medians), 10, f"Expected varied datasets for {graph_type}")
            self.assertEqual(outlier_positions, {0, 1})
        finally:
            random.setstate(state)

    def test_graph_drills_and_legacy_alias(self):
        for topic in ("drill_graph_shape", "drill_graph_stats", "drill_graph_compare"):
            for difficulty in ("standard", "advanced"):
                with self.subTest(topic=topic, difficulty=difficulty):
                    problem = generate_foundations_problem(topic, difficulty)
                    self.assertEqual(problem["type"], topic)
                    self.assertEqual(len(problem["steps"]), 1)
                    self.assertEqual(problem["steps"][0]["step_num"], 1)
                    self.assertNotIn("Distribution summaries", problem["prompt"])
                    if topic == "drill_graph_stats":
                        self.assertNotEqual(problem["metadata"]["graph_type"], "histogram")
                        self.assertEqual(len(problem["metadata"]["groups"]), 1)
                    if topic == "drill_graph_compare":
                        self.assertEqual(len(problem["metadata"]["groups"]), 2)
        for random_value, group_count in ((0.49, 1), (0.5, 2)):
            with patch("app.engine.foundations.random.random", return_value=random_value):
                shape = generate_foundations_problem("drill_graph_shape")
                self.assertEqual(len(shape["metadata"]["groups"]), group_count)
        legacy = generate_foundations_problem("eda_graphs")
        self.assertEqual(legacy["type"], "eda_graph_compare")
        self.assertEqual(len(legacy["metadata"]["groups"]), 2)

    def test_variable_difficulty_states_or_implies_scope(self):
        for index in (0, 1):
            def choose(options):
                return options[index] if len(options) == 2 else options[0]

            with self.subTest(study=index), patch(
                "app.engine.foundations.random.choice", side_effect=choose
            ):
                guided = generate_foundations_problem("eda_variables", "standard")
                applied = generate_foundations_problem("eda_variables", "advanced")
                self.assertIn("target population", guided["prompt"])
                self.assertIn("entire population", guided["prompt"])
                self.assertNotIn("target population", applied["prompt"].lower())
                self.assertNotRegex(applied["prompt"].lower(), r"\b(?:count|measured)\b")
                self.assertEqual(
                    guided["steps"][1]["components"][0]["expected"],
                    ["Statistic" if index == 0 else "Parameter"],
                )

    def test_summary_statistics_and_outliers(self):
        state = random.getstate()
        try:
            random.seed(101)
            lengths, directions = set(), set()
            for _ in range(300):
                problem = tag_problem_input_types(generate_foundations_problem("eda_summary"))
                values = [float(value) for value in problem["prompt"].split("minutes: ")[1].split(". Find")[0].split(", ")]
                ordered = sorted(values)
                n = len(values)
                lengths.add(n)
                q1 = statistics.median(ordered[:n // 2])
                q3 = statistics.median(ordered[(n + 1) // 2:])
                iqr = q3 - q1
                lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                outliers = [x for x in ordered if x < lower or x > upper]
                self.assertTrue(outliers)
                directions.update("lower" if x < lower else "upper" for x in outliers)
                expected = [
                    [ordered[0], q1, statistics.median(ordered), q3, ordered[-1]],
                    [iqr, lower, upper],
                    [len(outliers), statistics.mean(values), statistics.stdev(values)],
                ]
                for step, answers in zip(problem["steps"], expected):
                    for field, value in zip(step["inputs"], answers):
                        self.assertAlmostEqual(field["expected"][0], value)
                self.assertTrue(all(field["input_type"] == "number" for field in problem["steps"][1]["inputs"]))
            self.assertEqual(lengths, {8, 9})
            self.assertEqual(directions, {"lower", "upper"})
        finally:
            random.setstate(state)

    def test_advanced_summary_frequency_table_statistics(self):
        state = random.getstate()
        try:
            random.seed(102)
            for _ in range(50):
                problem = generate_foundations_problem("eda_summary", "advanced")
                prompt = problem["prompt"]
                self.assertIn("<caption>Frequency Table</caption>", prompt)
                self.assertIn(">Value</th>", prompt)
                self.assertIn(">Frequency</th>", prompt)
                rows = re.findall(
                    r"<tr><td[^>]*>(\d+)</td><td[^>]*>(\d+)</td></tr>",
                    prompt,
                )
                self.assertIn(len(rows), (4, 5))
                self.assertEqual(len({value for value, _ in rows}), len(rows))
                values = [
                    int(value)
                    for value, frequency in rows
                    for _ in range(int(frequency))
                ]
                self.assertTrue(all(int(frequency) > 0 for _, frequency in rows))
                self.assertTrue(10 <= len(values) <= 14)
                ordered = sorted(values)
                n = len(values)
                q1 = statistics.median(ordered[:n // 2])
                q3 = statistics.median(ordered[(n + 1) // 2:])
                iqr = q3 - q1
                lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                expected = [
                    [ordered[0], q1, statistics.median(ordered), q3, ordered[-1]],
                    [iqr, lower, upper],
                    [sum(value < lower or value > upper for value in values),
                     statistics.mean(values), statistics.stdev(values)],
                ]
                for step, answers in zip(problem["steps"], expected):
                    for field, value in zip(step["inputs"], answers):
                        self.assertAlmostEqual(field["expected"][0], value)
        finally:
            random.setstate(state)

    def test_transformations_and_independent_combinations(self):
        state = random.getstate()
        try:
            random.seed(202)
            combinations, signs = set(), set()
            for _ in range(200):
                problem = generate_foundations_problem("rv_transform_combine")
                prompt = problem["prompt"]
                mu_x, sd_x, mu_y, sd_y = map(int, re.findall(r"\\(?:mu|sigma)_[XY]=(\d+)", prompt))
                a, b = map(int, re.search(r"W=(\d+)\+\((-?\d+)\)X", prompt).groups())
                symbol = re.search(r"[TD]=X([+-])Y", prompt).group(1)
                combinations.add(symbol)
                signs.add(b < 0)
                steps = problem["steps"]
                self.assertEqual(steps[0]["inputs"][0]["expected"], [a + b * mu_x])
                self.assertEqual(steps[0]["inputs"][1]["expected"], [abs(b) * sd_x])
                self.assertEqual(steps[0]["inputs"][1]["input_type"], "number")
                self.assertEqual(steps[1]["inputs"][0]["expected"], [mu_x + mu_y if symbol == "+" else mu_x - mu_y])
                self.assertAlmostEqual(steps[1]["inputs"][1]["expected"][0], math.hypot(sd_x, sd_y))
                self.assertEqual(steps[1]["inputs"][1]["input_type"], "number")
            self.assertEqual(combinations, {"+", "-"})
            self.assertEqual(signs, {True, False})
        finally:
            random.setstate(state)

    def test_table_probabilities_and_exact_independence(self):
        state = random.getstate()
        try:
            random.seed(303)
            outcomes, widths = set(), set()
            for _ in range(300):
                problem = generate_foundations_problem("prob_twoway")
                table = problem["table_data"]
                first, second, totals = table["rows"]
                widths.add(len(table["headers"]))
                self.assertEqual(len(first), len(table["headers"]))
                cells = [first[1:-1], second[1:-1]]
                self.assertTrue(all(value > 0 for row in cells for value in row))
                self.assertEqual(first[-1], sum(cells[0]))
                self.assertEqual(second[-1], sum(cells[1]))
                self.assertEqual(totals[1:-1], [sum(row[c] for row in cells) for c in range(len(cells[0]))])
                n = totals[-1]
                self.assertEqual(n, first[-1] + second[-1])
                steps = problem["steps"]
                self.assertAlmostEqual(steps[0]["inputs"][0]["expected"][0], first[-1] / n)
                self.assertAlmostEqual(steps[0]["inputs"][1]["expected"][0], cells[0][0] / n)
                self.assertAlmostEqual(steps[1]["inputs"][0]["expected"][0], cells[0][0] / totals[1])
                self.assertTrue(all(
                    field["input_type"] == "number"
                    for step in steps[:2] for field in step["inputs"]
                ))
                independent = cells[0][0] * n == first[-1] * totals[1]
                outcomes.add(independent)
                self.assertEqual(steps[2]["expected"][0].startswith("Independent"), independent)
            self.assertEqual(outcomes, {True, False})
            self.assertEqual(widths, {4, 5})
        finally:
            random.setstate(state)

    def test_advanced_foundation_prompts_use_context_without_formula_scaffolding(self):
        state = random.getstate()
        try:
            random.seed(404)
            standard_table = generate_foundations_problem("prob_twoway")
            random.seed(404)
            advanced_table = generate_foundations_problem("prob_twoway", "advanced")
            self.assertIn("Let A be", standard_table["prompt"])
            self.assertNotIn("Let A be", advanced_table["prompt"])
            self.assertNotIn("P(A | B)", advanced_table["prompt"])
            self.assertIn("given that", advanced_table["prompt"])
            self.assertIn("are independent", advanced_table["prompt"])
            row_name = advanced_table["table_data"]["rows"][0][0]
            column_name = advanced_table["table_data"]["headers"][1]
            self.assertEqual(
                advanced_table["steps"][1]["inputs"][0]["label"],
                f"P({row_name} | {column_name})",
            )

            random.seed(405)
            standard_rv = generate_foundations_problem("rv_transform_combine")
            random.seed(405)
            advanced_rv = generate_foundations_problem("rv_transform_combine", "advanced")
            self.assertIn("W=", standard_rv["prompt"])
            self.assertNotIn("W=", advanced_rv["prompt"])
            self.assertIn("fixed handling fee", advanced_rv["prompt"])
            self.assertIn("shipment", advanced_rv["prompt"])
        finally:
            random.setstate(state)

    def test_probability_tree_full_problem_and_focused_drills(self):
        state = random.getstate()
        try:
            random.seed(610)
            for difficulty in ("standard", "advanced"):
                problem = generate_foundations_problem("prob_tree", difficulty)
                self.assertEqual(len(problem["steps"]), 3)
                self.assertNotIn("<svg", problem["prompt"])
                self.assertIn('class="probability-tree-builder"', problem["prompt"])
                if difficulty == "standard":
                    self.assertIn("P(B | A)", problem["prompt"])
                    self.assertIn("P(B | Aᶜ)", problem["prompt"])
                else:
                    self.assertNotRegex(problem["prompt"], r"let A mean|let B mean")
                    self.assertIn("event and rate chips", problem["prompt"])
                self.assertEqual(problem["steps"][0]["diagram_builder"], "tree")
                self.assertEqual(len(problem["steps"][0]["inputs"]), 12)
                self.assertEqual(len(problem["steps"][0]["tree_branches"]), 6)
                self.assertEqual(len(problem["steps"][0]["tree_event_chips"]), 4)
                self.assertEqual(len(problem["steps"][0]["tree_probability_chips"]), 3)
                self.assertEqual(
                    sum(field["type"] == "number" for field in problem["steps"][0]["inputs"]),
                    3,
                )
                self.assertEqual(len(problem["steps"][1]["inputs"]), 4)
                for field in problem["steps"][0]["inputs"]:
                    if field["type"] == "select":
                        self.assertIn(
                            field["expected"][0],
                            [option["value"] for option in field["options"]],
                        )
                self.assertEqual(len(problem["steps"][2]["inputs"]), 2)
                if difficulty == "advanced":
                    self.assertIn("Bayes' Rule reverses the conditioning", problem["prompt"])
                for topic in ("prob_tree_joint", "prob_tree_bayes"):
                    drill = generate_foundations_problem(topic, difficulty)
                    self.assertEqual(drill["type"], topic)
                    self.assertEqual(len(drill["steps"]), 1)
                    self.assertIn("<svg", drill["prompt"])
            self.assertEqual(
                len(generate_foundations_problem("prob_tree_joint")["steps"][0]["inputs"]),
                3,
            )
        finally:
            random.setstate(state)

    def test_venn_empirical_rule_and_type_error_inputs(self):
        state = random.getstate()
        try:
            random.seed(505)
            for _ in range(40):
                venn = generate_foundations_problem("prob_venn")
                self.assertIsInstance(venn.get("venn_diagram"), dict)
                for key in ("p_a_only", "p_both", "p_b_only", "p_neither", "label_a", "label_b"):
                    self.assertIn(key, venn["venn_diagram"])
                given = re.search(
                    r"P\(A\) = ([0-9.]+), P\(B\) = ([0-9.]+), and "
                    r"(P\(A [∩∪] B\)) = ([0-9.]+)",
                    venn["prompt"],
                )
                self.assertIsNotNone(given)
                p_a, p_b, given_label, given_value = (
                    float(given.group(1)),
                    float(given.group(2)),
                    given.group(3),
                    float(given.group(4)),
                )
                if "∩" in given_label:
                    p_intersection = given_value
                    p_union = p_a + p_b - p_intersection
                else:
                    p_union = given_value
                    p_intersection = p_a + p_b - p_union
                self.assertEqual(venn["steps"][0]["diagram_builder"], "venn")
                self.assertEqual(len(venn["steps"][0]["inputs"]), 4)
                self.assertEqual(len(venn["steps"][0]["diagram_chips"]), 4)
                self.assertTrue(all(field["type"] == "select" for field in venn["steps"][0]["inputs"]))
                region_answers = {
                    field["venn_region"]: float(field["expected"][0])
                    for field in venn["steps"][0]["inputs"]
                }
                self.assertAlmostEqual(region_answers["p_both"], p_intersection)
                self.assertAlmostEqual(region_answers["p_a_only"], p_a - p_intersection)
                self.assertAlmostEqual(region_answers["p_b_only"], p_b - p_intersection)
                self.assertAlmostEqual(region_answers["p_neither"], 1 - p_union)
                self.assertAlmostEqual(
                    venn["steps"][1]["expected"][0],
                    p_union if "∩" in given_label else p_intersection,
                )
                step2_expected = [field["expected"][0] for field in venn["steps"][2]["inputs"]]
                self.assertEqual(len(step2_expected), 2)
                self.assertAlmostEqual(step2_expected[0], 1 - p_union)
                self.assertAlmostEqual(step2_expected[1], p_a - p_intersection)
                self.assertAlmostEqual(
                    venn["steps"][3]["expected"][0], p_intersection / p_b
                )
                self.assertEqual(venn["steps"][3]["input_type"], "math")
                self.assertEqual(venn["steps"][3]["math_symbols"], ["frac"])
                self.assertEqual(venn["steps"][4]["input_type"], "select")
                self.assertEqual(len(venn["steps"][4]["options"]), 4)

                empirical = generate_foundations_problem("empirical_rule")
                values = re.search(
                    r"\\mu=(\d+).*\\sigma=(\d+).*x=(\d+)",
                    empirical["prompt"],
                )
                mu, sigma, observation = map(int, values.groups())
                self.assertEqual(
                    empirical["steps"][0]["expected"][0],
                    (observation - mu) / sigma,
                )
                self.assertEqual(empirical["steps"][0]["input_type"], "math")
                self.assertEqual(empirical["steps"][0]["math_symbols"], ["frac"])
                self.assertEqual(empirical["steps"][1]["input_type"], "number")
                self.assertEqual(empirical["steps"][2]["input_type"], "select")

                type_errors = generate_foundations_problem("type_errors")
                self.assertEqual(
                    [step["input_type"] for step in type_errors["steps"]],
                    ["select", "select", "select"],
                )
                self.assertEqual(
                    [len(step["options"]) for step in type_errors["steps"]],
                    [4, 4, 4],
                )
        finally:
            random.setstate(state)

    def test_advanced_venn_prompt_uses_contextual_percentages(self):
        state = random.getstate()
        try:
            random.seed(506)
            union_phrasing_seen = False
            for _ in range(80):
                problem = generate_foundations_problem("prob_venn", "advanced")
                prompt = problem["prompt"]
                self.assertRegex(prompt, r"\d+%")
                self.assertIn("A represents", prompt)
                self.assertNotRegex(prompt, r"\bP\s*\(")
                self.assertNotIn("Given P", prompt)
                union_phrasing_seen = union_phrasing_seen or "either " in prompt
            self.assertTrue(union_phrasing_seen)
        finally:
            random.setstate(state)

    def test_unknown_topic_raises(self):
        with self.assertRaises(ValueError):
            generate_foundations_problem("unknown")


if __name__ == "__main__":
    unittest.main()
