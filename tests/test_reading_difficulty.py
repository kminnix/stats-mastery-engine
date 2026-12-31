import random
import re
import unittest
from decimal import Decimal
from math import sqrt
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from app.engine.chi_square import generate_chi_problem
from app.engine.confidence_intervals import generate_ci_problem
from app.engine.frq_inference import FRQ_TOPICS, evaluate_full_frq, generate_frq_problem
from app.engine.hypothesis_testing import generate_ht_problem
from app.engine.linear_regression import generate_regression_problem
from app.engine.probability_sampling import generate_prob_sampling_problem
from app.engine.reading_difficulty import apply_reading_difficulty


class ReadingDifficultyTests(unittest.TestCase):
    def test_advanced_changes_only_the_prompt(self):
        cases = [
            (generate_ci_problem, topic)
            for topic in ("prop_z", "prop_z_2samp", "mean_t", "mean_t_2samp", "matched_pairs_t")
        ] + [
            (generate_ht_problem, topic)
            for topic in (
                "ht_prop_z", "ht_prop_z_2samp", "ht_mean_t",
                "ht_mean_t_2samp", "ht_matched_pairs_t",
            )
        ] + [
            (generate_chi_problem, topic)
            for topic in ("chi_gof", "chi_independence", "chi_homogeneity", "chi_two_way")
        ] + [
            (generate_regression_problem, topic)
            for topic in (
                "reg_lsrl", "reg_pred_res", "reg_comp_output", "reg_raw_data",
            )
        ] + [
            (generate_frq_problem, topic)
            for topic in FRQ_TOPICS
            if topic not in ("frq_ci_slope", "frq_ht_slope")
        ]
        for generator, topic in cases:
            with self.subTest(topic=topic):
                random.seed(47)
                standard = generator(topic)
                random.seed(47)
                advanced = generator(topic, reading_difficulty="advanced")
                standard_prompt = standard.pop("prompt")
                advanced_prompt = advanced.pop("prompt")
                self.assertEqual(standard, advanced)
                self.assertIsInstance(standard_prompt, str)
                self.assertIsInstance(advanced_prompt, str)

    def test_advanced_background_is_optional(self):
        problem = {"type": "other", "prompt": "The study reports a result."}
        with patch("app.engine.reading_difficulty.random.random", return_value=0.39), patch(
            "app.engine.reading_difficulty.random.choice",
            return_value="A prior-quarter pilot involved a separate group of observations.",
        ):
            with_background = apply_reading_difficulty(
                dict(problem), "advanced"
            )["prompt"]
        self.assertTrue(with_background.startswith("A prior-quarter pilot"))

        with patch("app.engine.reading_difficulty.random.random", return_value=0.4):
            without_background = apply_reading_difficulty(
                dict(problem), "advanced"
            )["prompt"]
        self.assertEqual(without_background, problem["prompt"])

    def test_mean_variance_challenge_keeps_values_but_removes_symbol_labels(self):
        cases = [
            (generate_ci_problem, "mean_t", ("s",)),
            (generate_ci_problem, "mean_t_2samp", ("s_1", "s_2")),
            (generate_ci_problem, "matched_pairs_t", ("s_d",)),
            (generate_ht_problem, "ht_mean_t", ("s",)),
            (generate_ht_problem, "ht_mean_t_2samp", ("s_1", "s_2")),
            (generate_ht_problem, "ht_matched_pairs_t", ("s_d",)),
        ]
        for generator, topic, symbols in cases:
            with self.subTest(topic=topic):
                random.seed(21)
                standard = generator(topic)["prompt"]
                random.seed(21)
                advanced = generator(topic, reading_difficulty="advanced")["prompt"]
                for symbol in symbols:
                    original = re.search(
                        rf"(?<!\w){symbol}\s*=\s*(\d+(?:\.\d+)?)", standard
                    )
                    squared = Decimal(original.group(1)) ** 2 if original else None
                    self.assertIsNotNone(original)
                    self.assertRegex(
                        advanced,
                        rf"sample variance (?:of|is) {re.escape(str(squared))}",
                    )
                    self.assertNotRegex(advanced, rf"(?<!\w){symbol}\^2\s*=\s*\d")
                self.assertIn("variances", advanced)

    def test_variance_units_and_small_sample_sizes(self):
        problem = {
            "type": "mean_t",
            "prompt": r"A random sample of 16 observations has sample standard deviation \(s = 1.2\) mg/L.",
        }
        prompt = apply_reading_difficulty(problem, "advanced")["prompt"]
        self.assertIn("sample of sixteen", prompt)
        self.assertIn("sample variance of 1.44 (mg/L)<sup>2</sup>", prompt)

    def test_advanced_scrubs_measurement_labels_and_preserves_standard_and_metadata(self):
        problem = {
            "type": "other",
            "prompt": (
                r"Mean of \(\bar{x} = 42.5\), standard deviation \(s = 6.2\); "
                r"\(n = 500\), \(x = 323\), \(H_0:p=.6\), and \(\alpha=.05\). "
                r"The first group had \(x_1=207\) of \(n_1=250\). "
                r"The population mean is \(\mu = 50\) and its size is \(N = 4,560\)."
            ),
            "metadata": {"n": 500, "x": 323, "xbar": 42.5, "s": 6.2},
        }
        original_prompt = problem["prompt"]
        original_metadata = dict(problem["metadata"])
        self.assertIs(apply_reading_difficulty(problem, "standard"), problem)
        self.assertEqual(problem["prompt"], original_prompt)

        advanced = apply_reading_difficulty(
            {"type": problem["type"], "prompt": original_prompt, "metadata": original_metadata},
            "advanced",
        )
        self.assertIn("Mean of 42.5", advanced["prompt"])
        self.assertIn("standard deviation of 6.2", advanced["prompt"])
        self.assertIn("207 out of 250", advanced["prompt"])
        self.assertIn(r"\(H_0:p=.6\)", advanced["prompt"])
        self.assertIn("a 5% significance level", advanced["prompt"])
        self.assertIn("population mean is 50", advanced["prompt"])
        self.assertIn("size is 4,560", advanced["prompt"])
        self.assertNotRegex(advanced["prompt"], r"(?:\bn|\bx)\s*=\s*\d")
        self.assertEqual(advanced["metadata"], original_metadata)

    def test_advanced_conditions_boilerplate_is_removed(self):
        text = (
            "A sample is described."
            "<p>Assume the samples or pairs were randomly selected or randomly assigned, "
            "the groups are independent when applicable, and each sampled population "
            "is at least ten times the corresponding sample size. "
            "Assume each relevant population is approximately normal.</p>"
        )
        problem = {
            "type": "mean_t",
            "prompt": text,
            "metadata": {"sample_sizes": [16]},
        }
        advanced = apply_reading_difficulty(dict(problem), "advanced")["prompt"]
        self.assertNotIn("Assume the samples or pairs", advanced)
        self.assertNotIn("Assume each relevant population", advanced)
        self.assertIn("sampling frame contains 320 eligible units", advanced)
        self.assertIn("roughly symmetric", advanced)
        self.assertEqual(apply_reading_difficulty(dict(problem), "standard")["prompt"], text)

    def test_advanced_sampling_distribution_does_not_prescribe_normal_model(self):
        state = random.getstate()
        try:
            random.seed(406)
            for _ in range(12):
                problem = generate_prob_sampling_problem("sampling_dist", "advanced")
                self.assertNotIn("using a normal model", problem["prompt"].lower())
        finally:
            random.setstate(state)

    def test_advanced_slope_inference_uses_raw_data_table(self):
        for topic in ("reg_slope_ci", "reg_slope_test"):
            with self.subTest(topic=topic):
                problem = generate_regression_problem(
                    topic, reading_difficulty="advanced"
                )
                table = problem["table_data"]
                pairs = [(float(x), float(y)) for x, y in table["rows"]]
                self.assertEqual(len(table["headers"]), 2)
                self.assertNotIn("(x, y)", problem["prompt"])
                self.assertIn(len(pairs), (6, 7, 8))
                data = problem["metadata"]
                x_values, y_values = zip(*pairs)
                x_mean = sum(x_values) / len(pairs)
                y_mean = sum(y_values) / len(pairs)
                x_ss = sum((x - x_mean) ** 2 for x in x_values)
                slope = sum(
                    (x - x_mean) * (y - y_mean)
                    for x, y in pairs
                ) / x_ss
                intercept = y_mean - slope * x_mean
                residual_ss = sum(
                    (y - intercept - slope * x) ** 2
                    for x, y in pairs
                )
                standard_error = sqrt(
                    (residual_ss / (len(pairs) - 2)) / x_ss
                )
                self.assertAlmostEqual(data["slope"], slope)
                self.assertAlmostEqual(data["standard_error"], standard_error)
                if topic == "reg_slope_test":
                    self.assertAlmostEqual(data["stat"], slope / standard_error)

        for topic in ("frq_ci_slope", "frq_ht_slope"):
            with self.subTest(topic=topic):
                problem = generate_frq_problem(topic, reading_difficulty="advanced")
                self.assertIn(len(problem["table_data"]["rows"]), (6, 7, 8))

    def test_advanced_gof_describes_historical_distribution(self):
        random.seed(301)
        standard = generate_chi_problem("chi_gof")
        random.seed(301)
        advanced = generate_chi_problem("chi_gof", reading_difficulty="advanced")
        self.assertIn("Under the null hypothesis", standard["prompt"])
        self.assertNotIn("Under the null hypothesis", advanced["prompt"])
        self.assertIn("Historically,", advanced["prompt"])
        self.assertNotRegex(advanced["prompt"], r"\b[nN]\s*=\s*\d")
        self.assertEqual(standard["metadata"], advanced["metadata"])

    def test_eda_has_no_advanced_background(self):
        with patch("app.engine.reading_difficulty.random.random", return_value=0):
            problem = apply_reading_difficulty(
                {"type": "eda_summary", "prompt": "The data are 1, 2, 3."},
                "advanced",
            )
        self.assertEqual(problem["prompt"], "The data are 1, 2, 3.")

    def test_regression_predictor_value_is_described_in_words(self):
        problem = {
            "type": "reg_raw_data",
            "prompt": r"A sample has \(n=20\). Predict at \(x=3.5\).",
        }
        prompt = apply_reading_difficulty(problem, "advanced")["prompt"]
        self.assertIn("A sample has 20.", prompt)
        self.assertIn("a predictor value of 3.5", prompt)

    def test_advanced_scrubs_unicode_labels_and_preserves_values(self):
        prompt = (
            "The first group had x₁ = 1,138 of n₁ = 2,400. "
            "The sample mean was x̄₁ = 42.5 and s₁ = 6.2. "
            "Use p₀ = .3, μ₀ = 10, r = -.75, and α = .025."
        )
        with patch("app.engine.reading_difficulty.random.random", return_value=1):
            advanced = apply_reading_difficulty({"type": "other", "prompt": prompt}, "advanced")["prompt"]
        for expected in (
            "1,138 out of 2,400", "sample mean was 42.5", "sample standard deviation of 6.2",
            "population proportion of .3", "population mean of 10",
            "correlation of -.75", "2.5% significance level",
        ):
            self.assertIn(expected, advanced)
        self.assertEqual(apply_reading_difficulty({"type": "other", "prompt": prompt}, "standard")["prompt"], prompt)

    def test_existing_narrative_descriptions_do_not_duplicate_labels(self):
        prompt = (
            r"The claimed proportion is \(p_0=.3\). "
            r"The significance level is \(\alpha=.05\)."
        )
        with patch("app.engine.reading_difficulty.random.random", return_value=1):
            advanced = apply_reading_difficulty({"type": "other", "prompt": prompt}, "advanced")["prompt"]
        self.assertEqual(advanced, "The claimed proportion is .3. The significance level is 5%.")

    def test_advanced_inference_and_regression_prompts_have_no_given_symbol_assignments(self):
        cases = [
            (generate_ci_problem, topic)
            for topic in ("prop_z", "prop_z_2samp", "mean_t", "mean_t_2samp", "matched_pairs_t")
        ] + [
            (generate_ht_problem, topic)
            for topic in ("ht_prop_z", "ht_prop_z_2samp", "ht_mean_t", "ht_mean_t_2samp", "ht_matched_pairs_t")
        ] + [
            (generate_chi_problem, topic)
            for topic in ("chi_gof", "chi_independence", "chi_homogeneity", "chi_two_way")
        ] + [
            (generate_regression_problem, topic)
            for topic in ("reg_lsrl", "reg_pred_res", "reg_comp_output", "reg_raw_data", "reg_slope_ci", "reg_slope_test")
        ]
        assignment = re.compile(
            r"(?<![A-Za-z0-9_:])(?:\\bar\{[xyd]\}|[xyd]̄|n|x|s|p|\\mu|μ|r|\\alpha|α)"
            r"(?:_(?:\{[12dxy0]\}|[12dxy0])|[₀₁₂])?\s*=\s*[-+]?(?:\d|\.\d)"
        )
        for generator, topic in cases:
            for seed in range(10):
                with self.subTest(topic=topic, seed=seed):
                    random.seed(seed)
                    prompt = generator(topic, reading_difficulty="advanced")["prompt"]
                    narrative = re.sub(r"\\\(H_0:.*?\\\)", "", prompt)
                    self.assertNotRegex(narrative, assignment)
                    if topic == "ht_mean_t_2samp":
                        self.assertIn("observations with a mean", prompt)
                        self.assertNotIn(r"\(n_1=", prompt)

    def test_frq_background_does_not_change_context_grading(self):
        random.seed(47)
        standard = generate_frq_problem("frq_chi_gof")
        random.seed(47)
        advanced = generate_frq_problem("frq_chi_gof", reading_difficulty="advanced")
        response = "H0: the proportions match the distribution. Ha: at least one differs. Background."
        standard_result = evaluate_full_frq({"problem": standard, "response_text": response})
        advanced_result = evaluate_full_frq({"problem": advanced, "response_text": response})
        self.assertEqual(standard_result, advanced_result)

    def test_problem_endpoints_receive_difficulty(self):
        client = TestClient(main.app)
        cases = [
            ("normal", "between"),
            ("ci", "mean_t"),
            ("ht", "ht_mean_t"),
            ("chi", "chi_gof"),
            ("regression", "reg_slope_ci"),
            ("targeted-step", "step__ci_mean_t__1"),
            ("foundations", "eda_summary"),
            ("prob_sampling", "prob_binom_geom"),
            ("prob_sampling", "sampling_dist"),
            ("drill", "drill_se_mean"),
            ("frq", "frq_chi_gof"),
        ]
        for endpoint, topic in cases:
            for diff in ("advanced", "challenge"):
                with self.subTest(endpoint=endpoint, difficulty=diff):
                    response = client.get(
                        f"/api/problem/{endpoint}",
                        params={"topic": topic, "reading_difficulty": diff},
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertIn("prompt", response.json())
        response = client.get(
            "/api/problem/ci",
            params={"topic": "mean_t", "reading_difficulty": "unknown"},
        )
        self.assertEqual(response.status_code, 422)

    def test_challenge_mean_uses_exact_raw_mini_dataset(self):
        random.seed(101)
        for generator, topic in (
            (generate_ci_problem, "mean_t"),
            (generate_ht_problem, "ht_mean_t"),
        ):
            with self.subTest(topic=topic):
                problem = generator(topic, reading_difficulty="challenge")
                raw = problem["metadata"].get("raw_data")
                self.assertIsInstance(raw, list)
                self.assertIn(len(raw), (8, 10, 12))
                self.assertIn("raw-data-box", problem["prompt"])
                mean_calc = sum(raw) / len(raw)
                sd_calc = sqrt(sum((v - mean_calc) ** 2 for v in raw) / (len(raw) - 1))
                self.assertAlmostEqual(problem["metadata"]["xbar"], mean_calc, places=3)
                self.assertAlmostEqual(problem["metadata"]["s"], sd_calc, places=3)

    def test_challenge_proportion_uses_complement_phrasing(self):
        random.seed(102)
        for generator, topic in (
            (generate_ci_problem, "prop_z"),
            (generate_ht_problem, "ht_prop_z"),
        ):
            with self.subTest(topic=topic):
                problem = generator(topic, reading_difficulty="challenge")
                self.assertTrue(problem["metadata"].get("complement_phrasing"))
                self.assertIn("did NOT", problem["prompt"])
                n = problem["metadata"]["sample_sizes"][0]
                x = problem["metadata"]["x"]
                self.assertIn(str(n - x), problem["prompt"])

    def test_challenge_ci_condenses_steps_and_strips_df_giveaways(self):
        random.seed(103)
        for topic in ("prop_z", "mean_t", "mean_t_2samp", "matched_pairs_t"):
            with self.subTest(topic=topic):
                problem = generate_ci_problem(topic, reading_difficulty="challenge")
                labels = [step["label"] for step in problem["steps"]]
                self.assertEqual(
                    [step["step_num"] for step in problem["steps"]],
                    list(range(1, len(problem["steps"]) + 1)),
                )
                self.assertFalse(any(label.startswith("Point Estimate") for label in labels))
                self.assertFalse(any("(df =" in label for label in labels))
                self.assertIn("Confidence Interval (L, U):", labels)
                ci_step = next(s for s in problem["steps"] if s["label"] == "Confidence Interval (L, U):")
                self.assertEqual(ci_step["input_type"], "compound")
                self.assertEqual([inp["id"] for inp in ci_step["inputs"]], ["ci-lower", "ci-upper"])

    def test_chi_square_and_liner_conditions_vary_and_hide_giveaways(self):
        random.seed(202)
        for topic in ("chi_gof", "chi_independence", "chi_homogeneity"):
            problems = [generate_chi_problem(topic) for _ in range(150)]
            share = sum(1 for p in problems if p["metadata"].get("conditions_violation")) / 150
            with self.subTest(topic=topic):
                self.assertGreater(share, 0.30)
                self.assertLess(share, 0.70)
                first_cond = problems[0]["steps"][1]
                comp_ids = {c["id"] for c in first_cond["components"]}
                self.assertTrue(
                    {"chi-cond-random", "chi-cond-ten-percent", "chi-cond-counts", "chi-min-expected", "chi-conditions"}
                    <= comp_ids
                )
                # Ensure overall verdict choices are shuffled (not always Met at index 0)
                first_options = {
                    p["steps"][1]["components"][-1]["options"][0]["value"]
                    for p in problems[:30]
                }
                self.assertGreater(len(first_options), 1)

        liner_problems = [generate_regression_problem("reg_slope_test") for _ in range(150)]
        liner_share = sum(1 for p in liner_problems if p["metadata"].get("conditions_violation")) / 150
        self.assertGreater(liner_share, 0.30)
        self.assertLess(liner_share, 0.70)
        liner_step = liner_problems[0]["steps"][2]
        self.assertFalse(any("0.10N=" in row["label"] for row in liner_step["rows"]))

        # FRQs must still suppress condition violations cleanly
        for frq_topic in ("frq_chi_gof", "frq_chi_independence", "frq_ht_slope"):
            for _ in range(15):
                frq = generate_frq_problem(frq_topic)
                self.assertFalse(frq["data"].get("conditions_violation"))

    def test_eda_summary_challenge_removes_spoilers_and_contradictory_prompt(self):
        random.seed(303)
        step3_challenge = main.generate_single_step("step__eda_summary__3", reading_difficulty="challenge")
        self.assertNotIn("Find the five-number summary", step3_challenge["prompt"])
        self.assertNotIn("Min, Q1, Median", step3_challenge["prompt"])
        self.assertNotIn("Given:", step3_challenge["prompt"])
        self.assertIn("Determine the number of outliers", step3_challenge["prompt"])

        step3_standard = main.generate_single_step("step__eda_summary__3", reading_difficulty="standard")
        self.assertNotIn("Find the five-number summary", step3_standard["prompt"])
        self.assertNotIn("Iqr", step3_standard["prompt"])
        self.assertIn("IQR", step3_standard["prompt"])

        five_num_challenge = main.generate_single_step("eda_five_num", reading_difficulty="challenge")
        self.assertNotIn("Min, Q1, Median", five_num_challenge["prompt"])

        iqr_challenge = main.generate_single_step("eda_iqr_fences", reading_difficulty="challenge")
        self.assertNotIn("Use Q1 =", iqr_challenge["prompt"])

    def test_frq_challenge_modes_and_catalog_title_cleanup(self):
        random.seed(404)
        eda_frq = generate_frq_problem("frq_eda_graphs", reading_difficulty="challenge")
        self.assertNotIn("Mention outliers and any visible gaps", eda_frq["prompt"])
        self.assertIn("comparing the two distributions", eda_frq["prompt"])

        mean_frq = generate_frq_problem("frq_ci_mean_1samp", reading_difficulty="challenge")
        self.assertIn("raw-data-box", mean_frq["prompt"])

        prop_frq = generate_frq_problem("frq_ht_prop_1samp", reading_difficulty="challenge")
        self.assertIn("did NOT", prop_frq["prompt"])

        # Verify no formula/definition giveaways in five-num / IQR titles and (Full) stripped in JS step titles
        from app.engine.catalog import TOPIC_TITLE_BY_ID
        self.assertEqual(TOPIC_TITLE_BY_ID["eda_five_num"], "Five-Number Summary")
        self.assertEqual(TOPIC_TITLE_BY_ID["eda_iqr_fences"], "IQR & Outlier Boundaries")
        for path in ("app/static/app.js", "app/static/create_assessment.js", "app/static/teacher.js"):
            src = open(path, encoding="utf-8").read()
            self.assertIn("parent.title.replace(/\\s*\\(Full\\)\\s*$/i, '')", src, path)
            self.assertIn("Step ${index + 1}: ${label}", src, path)

    def test_two_sample_ht_advanced_always_states_random_when_met(self):
        from app.engine.hypothesis_testing import generate_ht_problem

        random.seed(2026)
        for topic in ("ht_prop_z_2samp", "ht_mean_t_2samp"):
            for _ in range(30):
                prob = generate_ht_problem(topic, "advanced")
                cond_step = next(s for s in prob["steps"] if "Condition" in s.get("label", ""))
                random_inp = next(
                    (i for i in cond_step.get("inputs", []) if "random" in (i.get("id", "") + i.get("label", "")).lower()),
                    None,
                )
                if random_inp is not None and random_inp.get("expected") == ["Met"]:
                    self.assertRegex(prob["prompt"], r"(?i)\brandom(?:ly)?\b")


if __name__ == "__main__":
    unittest.main()
