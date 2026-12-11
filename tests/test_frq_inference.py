import copy
import unittest
from unittest.mock import patch

from app.engine.frq_inference import (
    _ALTERNATIVE_LABEL,
    _NULL_LABEL,
    _clean,
    _extended_do_results,
    _extract_hypothesis_text,
    _extract_labeled_number,
    _matches_context,
    _mentions_parameter,
    _normalize_do_text,
    _parse_interval_bounds,
    evaluate_full_frq,
    generate_frq_problem,
)


class FullFrqInferenceTests(unittest.TestCase):
    def setUp(self):
        self.problem = generate_frq_problem("frq_ci_prop_1samp")

    def test_eda_frq_scores_soc_in_context_and_reveals_exemplar(self):
        for single in (True, False):
            with self.subTest(single=single), patch(
                "app.engine.frq_inference.random.random", return_value=0.39 if single else 0.4
            ), patch("app.engine.foundations.random.choice", side_effect=lambda values: values[0]):
                problem = generate_frq_problem("frq_eda_graphs", "advanced")
                response = problem["exemplar"]["response"]
                data = problem["data"]
                self.assertEqual(len(data["groups"]), 1 if single else 2)
                self.assertNotIn("Distribution summaries", problem["prompt"])
                result = evaluate_full_frq({"problem": problem, "response_text": response})
                self.assertTrue(result["passed"])
                self.assertEqual(set(result["sections"]), {"shape", "center", "spread", "context"})
                self.assertEqual(result["exemplar"]["response"], response)
                blank = evaluate_full_frq({"problem": problem, "response_text": "asdf"})
                self.assertEqual({item["score_code"] for item in blank["sections"].values()}, {"I"})

                group = data["groups"][0]
                wrong = response.replace(
                    f"median of {group['median']:g}", "median of 999", 1
                )
                result = evaluate_full_frq({"problem": problem, "response_text": wrong})
                self.assertNotEqual(result["sections"]["center"]["score_code"], "E")
                self.assertEqual(result["exemplar"], {})
                self.assertIn("response", evaluate_full_frq({
                    "problem": problem, "response_text": wrong, "attempt": 2,
                })["exemplar"])

                if not single:
                    wrong = response.replace("higher median", "lower median", 1)
                    result = evaluate_full_frq({"problem": problem, "response_text": wrong})
                    self.assertNotEqual(result["sections"]["center"]["score_code"], "E")

    def test_eda_frq_rejects_missing_shape_and_context(self):
        with patch("app.engine.frq_inference.random.random", return_value=1), patch(
            "app.engine.foundations.random.choice", side_effect=lambda values: values[0]
        ):
            problem = generate_frq_problem("frq_eda_graphs")
        result = evaluate_full_frq({"problem": problem, "response_text": "The data look good."})
        self.assertEqual(result["sections"]["shape"]["score_code"], "I")
        self.assertNotEqual(result["sections"]["context"]["score_code"], "E")

    def evaluate(self, data, exemplar, **changes):
        sections = {
            "state_text": exemplar["state"],
            "plan_text": exemplar["plan"],
            "do_text": exemplar["do"],
            "conclude_text": exemplar["conclude"],
        }
        sections.update(changes)
        return evaluate_full_frq({"problem": {"data": data}, "sections": sections})

    def test_gibberish_submission_needs_revision_in_every_frq_section(self):
        for topic in (
            "frq_ci_prop_1samp",
            "frq_ht_mean_1samp",
            "frq_chi_gof",
            "frq_ht_slope",
        ):
            problem = generate_frq_problem(topic)
            result = evaluate_full_frq({
                "problem": {"data": problem["data"]},
                "response_text": "asdf",
            })
            with self.subTest(topic=topic):
                self.assertEqual(
                    {section["score_code"] for section in result["sections"].values()},
                    {"I"},
                )
                self.assertTrue(all(
                    section["score_label"] == "Needs Revision"
                    for section in result["sections"].values()
                ))

    def test_chi_square_hypothesis_aliases_are_graded_without_scalar_parameters(self):
        for topic in (
            "frq_chi_gof",
            "frq_chi_independence",
            "frq_chi_homogeneity",
        ):
            problem = generate_frq_problem(topic)
            data = problem["data"]
            for null_label, alternative_label in (
                ("Null", "Alt"),
                ("Ho", "Ha"),
                ("H₀", "Hₐ"),
                ("h0", "ha"),
                ("null hypothesis", "alternative hypothesis"),
            ):
                with self.subTest(
                    topic=topic,
                    null_label=null_label,
                    alternative_label=alternative_label,
                ):
                    sections = {
                        "state_text": (
                            f"{null_label}: {data['null_statement']}. "
                            f"{alternative_label}: {data['alternative_statement']}."
                        ),
                        "plan_text": problem["exemplar"]["plan"],
                        "do_text": problem["exemplar"]["do"],
                        "conclude_text": problem["exemplar"]["conclude"],
                    }
                    result = evaluate_full_frq({
                        "problem": {"data": data},
                        "sections": sections,
                    })
                    self.assertEqual(result["sections"]["state"]["score_code"], "E")

    def test_chi_square_inline_statistic_and_df_use_final_evaluated_values(self):
        result = _extended_do_results(
            "chi_gof",
            {"stat": 0.4783, "p_val": 0.9929, "df": 5},
            "χ^2 = (37-34.58)^2/34.58 = 0.4783\n"
            "p = 0.9929\ndf = 6 - 1 = 5",
            {},
        )
        self.assertAlmostEqual(result["stat"], 0.4783)
        self.assertAlmostEqual(result["p_value"], 0.9929)
        self.assertAlmostEqual(result["df"], 5)

    def test_multiline_hypotheses_stop_at_labels_blank_lines_and_plan(self):
        text = (
            "H₀: the category proportions\n"
            "match the claimed distribution\n"
            "Hₐ: at least one category proportion\n"
            "differs from the claimed distribution\n"
            "Plan: chi-square goodness of fit\n"
            "random sample"
        )
        self.assertIn(
            "match the claimed distribution",
            _extract_hypothesis_text(text, _NULL_LABEL, _ALTERNATIVE_LABEL),
        )
        alternative = _extract_hypothesis_text(text, _ALTERNATIVE_LABEL)
        self.assertIn("differs from the claimed distribution", alternative)
        self.assertNotIn("Plan:", alternative)
        self.assertEqual(
            _extract_hypothesis_text("Null: first line\nsecond line\n\nHa: other", _NULL_LABEL, _ALTERNATIVE_LABEL),
            "first line\nsecond line",
        )
        self.assertEqual(
            _extract_hypothesis_text("Ha: no claim. Plan: at least one differs", _ALTERNATIVE_LABEL),
            "no claim.",
        )

    def test_chi_gof_accepts_multiline_explicit_null_proportions(self):
        problem = generate_frq_problem("frq_chi_gof")
        data = copy.deepcopy(problem["data"])
        data["null_proportions"] = [0.16, 0.18]
        for proportions in (
            "p_monday = 0.16,\np_tuesday = 0.18",
            "p1 = 0.16,\np2 = 0.18",
            "category proportions = 0.16 and\n0.18",
        ):
            with self.subTest(proportions=proportions):
                state = (
                    f"H₀: category {proportions}\n"
                    "Hₐ: at least one category proportion\n"
                    "differs from the claimed distribution."
                )
                result = self.evaluate(data, problem["exemplar"], state_text=state)
                self.assertEqual(result["sections"]["state"]["score_code"], "E")

    def test_chi_gof_does_not_take_alternative_from_plan(self):
        problem = generate_frq_problem("frq_chi_gof")
        response = (
            f"H0: {problem['data']['null_statement']}\n"
            "Ha: no claim here.\n"
            "Plan: at least one category proportion differs."
        )
        result = evaluate_full_frq({
            "problem": {"data": problem["data"]},
            "response_text": response,
        })
        self.assertNotEqual(result["sections"]["state"]["score_code"], "E")

    def test_chi_hypothesis_semantics_accept_wrapped_phrases(self):
        problem = generate_frq_problem("frq_chi_independence")
        result = self.evaluate(
            problem["data"],
            problem["exemplar"],
            state_text=(
                f"H0: There is no\nassociation between the variables for "
                f"{problem['data']['context_keywords'][0]}.\n"
                "Ha: The variables are\nassociated."
            ),
        )
        self.assertEqual(result["sections"]["state"]["score_code"], "E")

    def test_multiline_do_results_ignore_exponents_and_percentages(self):
        for label in ("χ²", "χ^2"):
            text = (
                f"{label} = (28-28.32)^2/28.32 +\n"
                "(32-30)²/30\n= 1.4964\n"
                "P-value 0.4738\ndf = 6 - 1 = 5"
            )
            result = _extended_do_results("chi_gof", {}, text, {})
            with self.subTest(label=label):
                self.assertAlmostEqual(result["stat"], 1.4964)
                self.assertAlmostEqual(result["p_value"], 0.4738)
                self.assertAlmostEqual(result["df"], 5)
        normalized = _normalize_do_text("χ² = 2.5^2 + 95%\n\np = 0.1")
        self.assertEqual(_extract_labeled_number(normalized, "chi2", "p"), 2.5)

    def test_multiline_do_results_are_used_by_full_frq_evaluation(self):
        problem = generate_frq_problem("frq_chi_gof")
        data = problem["data"]
        response = (
            f"{problem['exemplar']['state']}\n\n{problem['exemplar']['plan']}\n\n"
            f"χ² = (28-28.32)^2/28.32 +\n= {data['stat']:.4f}\n"
            f"p-value {data['p_val']:.5f}\ndf = {data['df']}\n\n"
            f"{problem['exemplar']['conclude']}"
        )
        result = evaluate_full_frq({"problem": {"data": data}, "response_text": response})
        self.assertEqual(result["sections"]["do"]["score_code"], "E")

    def test_extended_tests_accept_p_value_and_parameter_variants(self):
        for label in ("χ²", "χ^2", "chi-square", "chi squared", "chi2"):
            for kind in ("chi_gof", "chi_independence", "chi_homogeneity"):
                result = _extended_do_results(
                    kind,
                    {"stat": 0.4783, "p_val": 0.9929, "df": 5},
                    f"{label} = (37-34.58)^2/34.58 = 0.4783\n"
                    "P-value = 0.9929\ndf = 5",
                    {},
                )
                with self.subTest(kind=kind, label=label):
                    self.assertAlmostEqual(result["stat"], 0.4783)
                    self.assertAlmostEqual(result["p_value"], 0.9929)
        for kind in ("matched_ht", "slope_ht"):
            result = _extended_do_results(
                kind,
                {"stat": 2.4, "p_val": 0.015, "df": 16},
                "t = 2.4\np = 0.015\ndf = 18 - 2 = 16",
                {},
            )
            with self.subTest(kind=kind):
                self.assertAlmostEqual(result["p_value"], 0.015)
                self.assertAlmostEqual(result["df"], 16)

        self.assertTrue(_mentions_parameter(_clean("μ_diff"), "mu_diff"))
        self.assertTrue(_mentions_parameter(_clean("μd"), "mu_diff"))
        self.assertTrue(_mentions_parameter(_clean("mu_d"), "mu_diff"))
        self.assertTrue(_mentions_parameter(
            _clean("the true mean paired difference in test scores"),
            "mu_diff",
        ))
        self.assertTrue(_mentions_parameter(_clean("β₁"), "beta1"))
        self.assertTrue(_mentions_parameter(_clean("β"), "beta1"))
        self.assertTrue(_mentions_parameter(_clean("beta1"), "beta1"))
        self.assertTrue(_mentions_parameter(_clean("beta"), "beta1"))
        self.assertTrue(_mentions_parameter(
            _clean("the true slope of the population regression line"),
            "beta1",
        ))

    def test_chi_square_conclusion_context_handles_ampersands_and_evidence_wording(self):
        problem = generate_frq_problem("frq_chi_gof")
        data = problem["data"]
        data["context_keywords"] = ["M&M's", "colors", "category", "distribution"]
        self.assertTrue(_matches_context("The M&M's colors follow this distribution.", data["context_keywords"]))
        p_value, alpha = data["p_val"], data["alpha"]
        reject = p_value <= alpha
        comparison = "less than or equal to" if reject else "greater than"
        decision = "reject" if reject else "fail to reject"
        evidence = "convincing" if reject else "not convincing"
        conclusion = (
            f"Since the P-value {p_value:.5f} is {comparison} alpha = {alpha:g}, "
            f"we {decision} H0. There is {evidence} evidence that the category "
            "distribution for M&M's differs from the claimed distribution."
        )
        result = self.evaluate(
            data,
            problem["exemplar"],
            state_text=(
                f"Null: {data['null_statement']}. "
                f"Alt: {data['alternative_statement']}."
            ),
            conclude_text=conclusion,
        )
        self.assertEqual(result["sections"]["conclude"]["score_code"], "E")

    def test_interval_bounds_accept_common_student_formats(self):
        cases = {
            "(0.5493, 0.7041)": (0.5493, 0.7041),
            "[0.5493, 0.7041]": (0.5493, 0.7041),
            "0.5493 < p < 0.7041": (0.5493, 0.7041),
            "0.5493 ≤ μ ≤ 0.7041": (0.5493, 0.7041),
            "from 0.5493 to 0.7041": (0.5493, 0.7041),
            "between 0.5493 and 0.7041": (0.5493, 0.7041),
            "0.6267 ± 0.0774": (0.5493, 0.7041),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                bounds = _parse_interval_bounds(text)
                self.assertAlmostEqual(bounds[0], expected[0])
                self.assertAlmostEqual(bounds[1], expected[1])

    def test_implicit_population_parameter_definition_is_accepted(self):
        data = copy.deepcopy(self.problem["data"])
        state = (
            f"{data['parameter_description'].capitalize()}. "
            f"The confidence level is {data['conf_level']}%."
        )
        result = self.evaluate(data, self.problem["exemplar"], state_text=state)
        self.assertEqual(result["sections"]["state"]["score_code"], "E")

    def test_thousands_separator_in_population_count_is_normalized(self):
        data = copy.deepcopy(generate_frq_problem("frq_ht_prop_1samp")["data"])
        data.update(n=150, sample_sizes=[150], p0=0.627)
        keyword = data["context_keywords"][0]
        plan = (
            f"{data['procedure_name']}. Random sample of {keyword}, n = 150. "
            "For independence, n is at most 10% of the population; at least "
            "1,500 produce samples. Large counts: 94 and 56 are at least 10."
        )
        exemplar = generate_frq_problem("frq_ht_prop_1samp")["exemplar"]
        result = self.evaluate(data, exemplar, plan_text=plan)
        self.assertEqual(result["sections"]["plan"]["score_code"], "E")

    def test_hypothesis_test_large_counts_use_null_proportion(self):
        problem = generate_frq_problem("frq_ht_prop_1samp")
        data = copy.deepcopy(problem["data"])
        data.update(n=200, sample_sizes=[200], p0=0.3)
        keyword = data["context_keywords"][0]
        plan = (
            f"{data['procedure_name']}. Random sample of {keyword}, n = 200. "
            "For independence, n is at most 10% of the population. "
            "Large counts from the sample proportion are 160 and 40, each at least 10."
        )
        result = self.evaluate(data, problem["exemplar"], plan_text=plan)
        self.assertNotEqual(result["sections"]["plan"]["score_code"], "E")

    def test_rounded_null_expected_counts_are_accepted(self):
        problem = generate_frq_problem("frq_ht_prop_1samp")
        data = copy.deepcopy(problem["data"])
        data.update(n=150, sample_sizes=[150], p0=0.627)
        keyword = data["context_keywords"][0]
        plan = (
            f"{data['procedure_name']}. Random sample of {keyword}, n = 150. "
            "For independence, n is at most 10% of the population. "
            "Large counts: 94 and 56 are each at least 10."
        )
        result = self.evaluate(data, problem["exemplar"], plan_text=plan)
        self.assertEqual(result["sections"]["plan"]["score_code"], "E")

    def test_sample_statistic_conclusion_gets_targeted_partial_credit(self):
        data = copy.deepcopy(self.problem["data"])
        keyword = data["context_keywords"][0]
        conclusion = (
            f"We are {data['conf_level']}% confident that the interval from "
            f"{data['ci_lower']:.4f} to {data['ci_upper']:.4f} captures the true "
            f"sample proportion of {keyword}."
        )
        result = self.evaluate(data, self.problem["exemplar"], conclude_text=conclusion)
        section = result["sections"]["conclude"]
        self.assertEqual(section["score_code"], "P")
        self.assertIn("not the sample statistic", section["feedback"])

    def test_probability_claim_about_interval_gets_targeted_partial_credit(self):
        data = copy.deepcopy(self.problem["data"])
        keyword = data["context_keywords"][0]
        conclusion = (
            f"There is a {data['conf_level']}% chance that the interval from "
            f"{data['ci_lower']:.4f} to {data['ci_upper']:.4f} captures the true "
            f"population parameter for {keyword}."
        )
        result = self.evaluate(data, self.problem["exemplar"], conclude_text=conclusion)
        section = result["sections"]["conclude"]
        self.assertEqual(section["score_code"], "P")
        self.assertIn("does not give the probability", section["feedback"])
    def _grade_plan(self, topic, plan_override=None):
        problem = generate_frq_problem(topic)
        exemplar = dict(problem["exemplar"])
        if plan_override is not None:
            exemplar["plan"] = plan_override(problem["data"], exemplar["plan"])
        response = "\n".join(exemplar[key] for key in ("state", "plan", "do", "conclude"))
        result = evaluate_full_frq({"problem": problem, "response_text": response})
        return problem, result["sections"]["plan"]

    def test_ci_condition_grading_awards_full_credit_for_every_interval_topic(self):
        topics = (
            "frq_ci_prop_1samp", "frq_ci_prop_2samp", "frq_ci_mean_1samp",
            "frq_ci_mean_2samp", "frq_ci_matched_pairs", "frq_ci_slope",
        )
        for topic in topics:
            for _ in range(3):
                with self.subTest(topic=topic):
                    _, plan = self._grade_plan(topic)
                    self.assertEqual(plan["score_code"], "E", plan)

    def test_ci_conditions_accept_compact_ten_percent_forms(self):
        def compact(data, plan):
            head = plan.split(" For independence")[0]
            tail = plan.split("; each is at least 10.")[0].split("checks are ")[-1]
            checks = "; ".join(f"10*{int(n)}={int(10 * n)}≤{int(n) * 20}" for n in data["sample_sizes"])
            suffix = (
                f" Counts: {tail}; each ≥ 10." if "prop" in data["topic"]
                else " The population is approximately normal."
            )
            return f"{head} The sample is random. {checks}.{suffix}"

        for topic in ("frq_ci_prop_1samp", "frq_ci_prop_2samp", "frq_ci_mean_1samp", "frq_ci_mean_2samp"):
            with self.subTest(topic=topic):
                _, plan = self._grade_plan(topic, compact)
                self.assertEqual(plan["score_code"], "E", plan)

    def test_generic_condition_claims_get_specific_feedback_for_each_interval_topic(self):
        topics = (
            "frq_ci_prop_1samp", "frq_ci_prop_2samp", "frq_ci_mean_1samp",
            "frq_ci_mean_2samp", "frq_ci_matched_pairs",
        )
        for topic in topics:
            with self.subTest(topic=topic):
                problem, plan = self._grade_plan(
                    topic, lambda data, _plan: f"{data['procedure_name']}. All conditions are met."
                )
                self.assertNotEqual(plan["score_code"], "E")
                self.assertIn("Missing or incomplete", plan["feedback"])
                self.assertIn("Random", plan["feedback"])

    def test_written_out_one_sample_procedure_name_earns_full_credit(self):
        def spelled_out(data, plan):
            return plan.replace(data["procedure_name"], "One-sample z-interval for a proportion")

        problem, plan = self._grade_plan("frq_ci_prop_1samp", spelled_out)
        self.assertIn("1-Sample z-Interval for a Proportion", problem["data"]["procedure_name"])
        self.assertEqual(plan["score_code"], "E", plan)

    def test_ci_mean_t_procedure_name_accepts_contextual_mean_description(self):
        def contextual_mean(data, plan):
            return plan.replace(
                data["procedure_name"],
                "1-sample t-interval for mean of assessment scores",
            )

        _, plan = self._grade_plan("frq_ci_mean_1samp", contextual_mean)
        self.assertEqual(plan["score_code"], "E", plan)

    def test_ci_mean_t_accepts_reasonable_population_assumption_when_n_is_omitted(self):
        def omitted_population(data, plan):
            data.pop("population_size", None)
            sample_size = int(data["sample_sizes"][0])
            ten_times_sample = sample_size * 10
            return plan.replace(
                "For independence, each sample is at most 10% of its population: "
                f"10 × {sample_size} = {ten_times_sample}.",
                f"For independence, n = {sample_size}; it is safe to assume the "
                f"population contains at least {ten_times_sample} units.",
            )

        _, plan = self._grade_plan("frq_ci_mean_1samp", omitted_population)
        self.assertEqual(plan["score_code"], "E", plan)

    def test_missing_model_condition_is_named_in_feedback(self):
        def drop_model(data, plan):
            return plan.split(" The success/failure")[0].split(" The population is assumed")[0]

        _, prop_plan = self._grade_plan("frq_ci_prop_1samp", drop_model)
        self.assertIn("Large Counts", prop_plan["feedback"])
        _, mean_plan = self._grade_plan("frq_ci_mean_1samp", drop_model)
        self.assertIn("Normality", mean_plan["feedback"])

    def test_two_sample_t_frq_symbol_procedure_df_before_pval_and_assuming_h0_true(self):
        """Regression test matching real student 2-sample t-test FRQ submission."""
        data = {
            "topic": "ht_mean_t_2samp",
            "procedure_name": "2-Sample t-Test for a Difference in Means",
            "parameter_symbol": "μ₁ - μ₂",
            "parameter_description": "the true difference in mean crop yield between crops treated with Fertilizer A and crops treated with Fertilizer B",
            "context_keywords": ["crop", "yield", "fertilizer"],
            "n1": 16, "n2": 36, "sample_sizes": [16, 36],
            "xbar1": 22.8, "xbar2": 21.6, "s1": 3.1, "s2": 7.7,
            "null_value": 0, "direction": "!=", "alpha": 0.02,
            "stat_name": "t", "stat": 0.8004, "df": 15, "p_val": 0.4360,
        }
        response = (
            "Parameter: Difference in means of crop yields for two fertilizers α=.02\n"
            "H₀: μ₁ - μ₂ = 0\n"
            "H₁: μ₁ - μ₂ ≠ 0\n\n"
            "2-sample t-test for μ₁ - μ₂\n\n"
            "Random samples of 16 and 36 crop yields\n"
            "16<1/10* 320= 16<32\n"
            "36<1/10* 720= 36<72\n"
            "Normal populations\n\n"
            "t= ((1.2) / (√(3.1² / 16 + 7.7² / 36)))\n"
            "t= .8004, DF=15, P-value=.436\n\n"
            "Assuming the H₀ is true, there is a .436 probability of getting 0 or more extreme by chance. "
            "Since .436>.02 we fail to reject the H₀, and we do not have convincing evidence that there is a "
            "difference in mean crop yields for the two fertilizers"
        )
        res = evaluate_full_frq({"problem": {"data": data}, "response_text": response})
        for sec in ("state", "plan", "do", "conclude"):
            self.assertEqual(res["sections"][sec]["score_code"], "E", f"{sec}: {res['sections'][sec]}")
        self.assertEqual(res["score_code"], "E")

        # Also verify Welch-Satterthwaite df + Welch P-value and μ₁ = μ₂ / μ₁ ≠ μ₂ notation earn full credit
        welch_response = (
            response.replace("μ₁ - μ₂ = 0", "μ₁ = μ₂")
            .replace("μ₁ - μ₂ ≠ 0", "μ₁ ≠ μ₂")
            .replace("DF=15, P-value=.436", "df=49.45, P-value=0.4273")
            .replace(".436>.02", "0.4273>.02")
            .replace("a .436 probability", "a 0.4273 probability")
        )
        res_welch = evaluate_full_frq({"problem": {"data": data}, "response_text": welch_response})
        for sec in ("state", "plan", "do", "conclude"):
            self.assertEqual(res_welch["sections"][sec]["score_code"], "E", f"welch {sec}: {res_welch['sections'][sec]}")

        # True misconception ('we conclude H0 is true' / 'accept H0') is STILL flagged as fatal
        bad_conclude = response.replace(
            "Assuming the H₀ is true, there is a .436 probability of getting 0 or more extreme by chance. ",
            "",
        ) + " Therefore H₀ is true."
        res_bad = evaluate_full_frq({"problem": {"data": data}, "response_text": bad_conclude})
        self.assertNotEqual(res_bad["sections"]["conclude"]["score_code"], "E")
        self.assertIn("accepting", res_bad["sections"]["conclude"]["feedback"].lower())

    def test_one_sample_t_frq_parses_test_statistic_label(self):
        """Regression test matching real student 1-sample t-test FRQ using 'test statistic='."""
        data = {
            "topic": "ht_mean_t",
            "procedure_name": "1-Sample t-Test for a Mean",
            "parameter_symbol": "μ",
            "parameter_description": "the true mean score on a student exam",
            "context_keywords": ["score", "student", "exam"],
            "n": 25, "sample_sizes": [25],
            "mu0": 100, "null_value": 100, "xbar": 100.7, "s": 8.7,
            "direction": "!=", "alpha": 0.02,
            "stat_name": "t", "stat": 0.40229885, "df": 24, "p_val": 0.69102475,
        }
        response = (
            "Parameter: true average score for a student exam. α=.02\n"
            "H₀= 100\n"
            "Hₐ≠100\n\n"
            "1-sample t-test for a Mean.\n\n"
            "Random sample of 25\n"
            "25<1/10*260= 25<26\n"
            "Not Normal\n\n"
            "((100.7 - 100) / (((8.7) / (√(25)))))\n\n"
            "test statistic= 0.4022988506\n\n"
            "P-value= 0.691024745\n\n"
            "Assuming the H₀ is true, there is a 0.691024745 probability of getting 100.7 or more extreme purely by chance. "
            "Since 0.691024745>.02 we fail to reject the H₀, and we do not have convincing evidence that the true mean test score is different from 100 points"
        )
        res = evaluate_full_frq({"problem": {"data": data}, "response_text": response})
        for sec in ("state", "plan", "do", "conclude"):
            self.assertEqual(res["sections"][sec]["score_code"], "E", f"{sec}: {res['sections'][sec]}")
        self.assertEqual(res["score_code"], "E")

    def test_frq_shorthand_does_not_mangle_english_words_and_teacher_reports_render_katex(self):
        import shutil
        import subprocess

        with open("app/templates/teacher.html", encoding="utf-8-sig") as fh:
            teacher_html = fh.read()
        reports_idx = teacher_html.index("async function loadStudentReports()")
        reports_end = teacher_html.index("async function showReportScreenshot(", reports_idx)
        reports_fn = teacher_html[reports_idx:reports_end]
        self.assertIn("window.renderMathInElement(list,", reports_fn)
        self.assertIn("'pre'", reports_fn)

        node = shutil.which("node")
        if not node:
            return
        with open("app/static/app.js", encoding="utf-8-sig") as fh:
            app_js = fh.read()
        script = r"""
const assert = require('assert');
const fs = require('fs');
const src = fs.readFileSync(0, 'utf8');
const start = src.indexOf('function replaceFrqShorthand(');
const end = src.indexOf('function insertFrqSymbol(', start);
const fnCode = src.slice(start, end);
const replaceFrqShorthand = new Function(
    'getRegressionNotationSymbols',
    `${fnCode}\nreturn replaceFrqShorthand;`
)(() => ({ populationIntercept: 'β₀', populationSlope: 'β₁' }));

function typeText(text) {
    const input = { value: '', selectionStart: 0, setSelectionRange(s) { this.selectionStart = s; } };
    for (const ch of text) {
        input.value += ch;
        input.selectionStart = input.value.length;
        replaceFrqShorthand(input);
    }
    return input.value;
}

assert.equal(typeText('we do not have convincing evidence'), 'we do not have convincing evidence');
assert.equal(typeText('how much must we check'), 'how much must we check');
assert.equal(typeText('h0: mu1 - mu2 = 0'), 'H₀: μ1 - μ2 = 0');
assert.equal(typeText('ha: mu1 != mu2'), 'Hₐ: μ1 ≠ μ2');
assert.equal(typeText('ho: p = 0.5'), 'H₀: p = 0.5');
assert.equal(typeText('alpha = 0.05'), 'α = 0.05');
"""
        proc = subprocess.run([node, "-e", script], input=app_js, capture_output=True, text=True, check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()

