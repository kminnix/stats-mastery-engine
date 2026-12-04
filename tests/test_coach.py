import os
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

import main


class CoachTests(unittest.TestCase):
    def setUp(self):
        self.problem = {
            "type": "frq_ht_prop_1samp",
            "title": "Proportion test",
            "prompt": "<p>A random sample of patients is observed.</p>",
            "answer": "secret-answer",
            "data": {
                "p_val": "secret-pvalue", "stat": "secret-stat",
                "ci_lower": "secret-lower", "ci_upper": "secret-upper",
            },
            "solution": "secret-solution",
            "exemplar": {"conclude": "secret-exemplar"},
            "steps": [{
                "label": "Check conditions",
                "expected": ["secret-expected"],
                "hint": "secret-hint",
            }],
        }

    def test_eda_hints_follow_the_active_step(self):
        labels = {
            "eda_graphs": [
                "Identify Shape and Choose Summary Measures:",
                "Compare the Two Distributions:",
                "Summarize the Comparison in Context:",
            ],
            "eda_graph_single": [
                "Shape, Outliers and Summary Choice:",
                "Read Center and Spread from the Plot:",
                "Interpret Shape and Resistance in Context:",
            ],
            "eda_graph_compare": [
                "Shape, Outliers and Summary Choice:",
                "Read and Compare Center and Spread:",
                "Context and Outlier Effect:",
            ],
            "drill_graph_shape": ["Shape, Outliers and Summary Choice:"],
            "drill_graph_stats": ["Read Center and Spread from the Plot:"],
            "drill_graph_compare": ["Context and Outlier Effect:"],
            "eda_variables": [
                "Identify the Individuals and Classify the Variables:",
                "Distinguish a Parameter from a Statistic and Choose Its Symbol:",
                "Interpret the Summary in Context:",
            ],
        }
        expected = {
            "eda_graphs": ("tail", "Q1", "outlier"),
            "eda_graph_single": ("tail", "Q1", "outlier"),
            "eda_graph_compare": ("tail", "Q1", "outlier"),
            "drill_graph_shape": ("tail",),
            "drill_graph_stats": ("Q1",),
            "drill_graph_compare": ("outlier",),
            "eda_variables": ("Each row", "every individual", "exact group"),
        }
        with TestClient(main.app) as client:
            for topic, steps in labels.items():
                problem = {"type": topic, "prompt": "Study the data.", "steps": [
                    {"label": label} for label in steps
                ]}
                for index, phrase in enumerate(expected[topic]):
                    with self.subTest(topic=topic, step=index):
                        response = client.post("/api/coach/ask", json={
                            "message": "Hint for this step", "problem": problem,
                            "current_step": index, "student_inputs": {}, "history": [],
                        })
                        self.assertEqual(response.status_code, 200)
                        self.assertIn(phrase, response.json()["reply"])

    def test_context_allowlists_fields_and_keeps_student_work(self):
        context = main._build_coach_context(self.problem, 0, {"condition": "I used p-hat"})
        self.assertIn("patients", context["scenario"])
        self.assertEqual(context["goal"], "Check conditions")
        self.assertEqual(context["student_entries"]["condition"], "I used p-hat")
        self.assertIn("p₀", context["formula_reminder"])
        self.assertNotIn("secret-", str(context))

    def test_local_hints_distinguish_one_and_two_sample_conditions(self):
        context = main._build_coach_context(self.problem, 0, {})
        self.assertIn("null proportion", main._local_coach_reply("Hint", context))
        problem = dict(self.problem, type="frq_ht_prop_2samp", title="Two-sample proportion test")
        context = main._build_coach_context(problem, 0, {})
        self.assertIn("pooled", main._local_coach_reply("Hint", context))

    def test_interval_standard_error_uses_sample_proportion(self):
        self.assertIn("p̂", main._coach_formula("prop_z", "Standard error"))
        self.assertNotIn("p₀", main._coach_formula("prop_z", "Standard error"))
        self.assertIn("p₀", main._coach_formula("ht_prop_z", "Standard error"))
        self.assertIn("p₀", main._coach_formula(
            "cond_check_proportion", "Large Counts Condition",
            "Check the conditions for a one-sample proportion test.",
        ))
        self.assertIn("random", main._coach_formula(
            "cond_check_proportion", "Random Sample Condition",
            "Check the conditions for a one-sample proportion test.",
        ))

    def test_local_hint_identifies_proof_misconception(self):
        context = main._build_coach_context(self.problem, 0, {"conclusion": "This proves H0"})
        reply = main._local_coach_reply("Check my setup", context)
        self.assertIn("not proof", reply)
        self.assertTrue(reply.endswith("?"))

    def test_endpoint_works_without_provider_and_rejects_bad_step(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": ""}):
            with TestClient(main.app) as client:
                body = {
                    "message": "Hint for this step", "problem": self.problem,
                    "current_step": 0, "student_inputs": {}, "history": [],
                }
                response = client.post("/api/coach/ask", json=body)
                self.assertEqual(response.status_code, 200)
                self.assertIn("p₀", response.json()["reply"])
                body["current_step"] = 1
                self.assertEqual(client.post("/api/coach/ask", json=body).status_code, 422)

    def test_numeric_leak_guard_rounding_and_nested_answers(self):
        problem = {
            "prompt": "The sample size is 50.",
            "data": {"p_val": 0.123456, "stat": -1.23456},
            "steps": [{"components": [{"expected": [0.87654]}]}],
        }
        for value in ("0.12", "0.123", "0.1235", "0.123456", "12.35%",
                      "-1.23", "-1.235", "-1.2346", "− 1.2346", "0.8765"):
            with self.subTest(value=value):
                self.assertTrue(main._coach_reply_reveals_answer(problem, f"Consider {value}. What do you notice?"))
        for value in ("0.123499", "1.2346", "50", r"H_{0}", r"x^{2}"):
            with self.subTest(value=value):
                self.assertFalse(main._coach_reply_reveals_answer(problem, f"Consider {value}. What do you notice?"))

    def test_coach_blocks_exact_dropdown_labels_and_numeric_choices(self):
        problem = {
            "prompt": "The setup includes a rate of 0.20.",
            "steps": [{
                "inputs": [{
                    "type": "select",
                    "options": [
                        {"value": "High-leverage influential point", "label": "High-leverage influential point"},
                        {"value": "0.20", "label": "0.20"},
                    ],
                    "expected": ["High-leverage influential point"],
                }],
            }],
        }
        self.assertTrue(main._coach_reply_reveals_answer(
            problem, "This is a High-leverage influential point. What do you notice?"
        ))
        self.assertTrue(main._coach_reply_reveals_answer(
            problem, "The branch receives 0.20. What does that rate describe?"
        ))
        self.assertFalse(main._coach_reply_reveals_answer(
            problem, "How far is the point from x̄ horizontally and from the line vertically?"
        ))

    def test_given_prompt_and_table_numbers_are_excluded(self):
        problem = {
            "prompt": r"Use \(n=100\), \(x=20\), \(p_0=0.4\), and α = 5%.",
            "table_data": {"headers": ["Group", "Count"], "rows": [["A", 30]]},
            "data": {"answer": 100, "stat": 20, "p_val": 0.05, "ci_lower": 0.4, "ci_upper": 30},
        }
        for value in ("100", "20", "0.05", "5%", "0.4", "30"):
            with self.subTest(value=value):
                self.assertFalse(main._coach_reply_reveals_answer(problem, f"What does {value} represent?"))

    def test_subscripts_in_prompt_are_not_given_values(self):
        problem = {"prompt": r"Test \(H_{0}\) against \(H_{1}\).", "answer": 0}
        self.assertTrue(main._coach_reply_reveals_answer(problem, "The result is 0. What next?"))
        self.assertFalse(main._coach_reply_reveals_answer(problem, r"What does \(H_{0}\) mean?"))

    def test_endpoint_replaces_leak_but_keeps_given_number(self):
        problem = {
            "type": "ht_prop_z", "prompt": "A sample has n = 50 and α = 0.05.",
            "data": {"p_val": 0.123456}, "steps": [{"label": "P-value"}],
        }
        body = {"message": "Hint", "problem": problem, "current_step": 0,
                "student_inputs": {}, "history": []}
        with TestClient(main.app) as client:
            with patch.object(main, "_generate_socratic_reply", AsyncMock(
                return_value="The result is 0.1235. What does it mean?"
            )):
                response = client.post("/api/coach/ask", json=body)
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("0.1235", response.json()["reply"])
            self.assertIn("P-value", response.json()["reply"])
            with patch.object(main, "_generate_socratic_reply", AsyncMock(
                return_value="The sample has 50 observations. What is the next step?"
            )):
                response = client.post("/api/coach/ask", json=body)
            self.assertEqual(response.json()["reply"], "The sample has 50 observations. What is the next step?")

    def test_fallback_does_not_repeat_an_answer_in_its_formula(self):
        problem = {
            "type": "ht_prop_z", "prompt": "Consider the sampling design.",
            "answer": 10, "steps": [{"label": "10% Condition (Independence)"}],
        }
        body = {"message": "Hint", "problem": problem, "current_step": 0,
                "student_inputs": {}, "history": []}
        with TestClient(main.app) as client, patch.object(
            main, "_generate_socratic_reply", AsyncMock(return_value="Try 10. What do you think?")
        ):
            reply = client.post("/api/coach/ask", json=body).json()["reply"]
        self.assertFalse(main._coach_reply_reveals_answer(problem, reply))
        self.assertIn("condition", reply)

    def test_topic_and_step_specific_hints(self):
        cases = [
            ("prob_twoway", "Marginal and Joint Probabilities", "", "grand total"),
            ("prob_conditional", "Conditional Probability", "", "total for B"),
            ("prob_twoway", "Independence", "", "P(A | B) = P(A)"),
            ("prob_venn_label", "Label the Venn Diagram Regions", "", "four disjoint pieces"),
            ("prob_venn", "Complement / Neither Probability", "", "outside both circles"),
            ("prob_venn_cond", "Conditional Probability", "", "which event restricts"),
            ("prob_tree", "Build and Label the Probability Tree", "", "overall base-rate group"),
            ("prob_tree", "Joint Paths, Total Probability & Bayes' Rule", "", "joint paths"),
            ("prob_discrete_rv", "Missing probability", "", "sum to 1"),
            ("prob_discrete_rv", "Expected value E(X)", "", "ΣxᵢP(xᵢ)"),
            ("prob_discrete_rv", "Standard deviation", "", "square each deviation"),
            ("rv_transform_combine", "Linear Transformation W", "", "|b|σX"),
            ("rv_transform_combine", "Combination D", "", "variances always add"),
            ("prob_binom_geom", "Mean and standard deviation", "A fixed number of trials.", "μ = np"),
            ("prob_binom_geom", "Probability", "Trials continue until finding the first success.", "(k − 1)"),
            ("between", "Probability", "", "two areas"),
            ("right_tail", "Probability", "", "left-tail area from 1"),
            ("inverse", "Value", "", "x = μ + z*σ"),
            ("empirical_rule", "Empirical Rule Proportion", "", "68–95–99.7"),
            ("eda_summary", "Five-Number Summary", "", "Sort the data"),
            ("eda_iqr_fences", "IQR and Outlier Fences", "", "1.5(IQR)"),
            ("study_scope", "Scope of Inference", "", "random assignment"),
            ("sampling_dist", "Large Counts Condition", "The population proportion is p.", "np ≥ 10"),
            ("sampling_dist", "Mean and standard error", r"The sample mean is \(\bar{x}\).", "σ/√n"),
            ("ht_prop_z", "Hypotheses", "", "population parameter"),
            ("ht_prop_z", "Check Conditions", "", "null proportion p₀"),
            ("ht_prop_z", "P-value", "", "direction of Hₐ"),
            ("ht_mean_t", "Conclusion", "", "fail to reject"),
            ("ci_mean_t", "Margin of Error", "", "critical value"),
            ("chi_gof", "Check Conditions", "", "expected count Eᵢ ≥ 5"),
            ("chi_gof", "Test Statistic & P-value", "", "Σ(O − E)²/E"),
            ("reg_lsrl", "Regression equation", "", "ŷ = a + bx"),
            ("reg_pred_res", "Residual", "", "observed y − predicted ŷ"),
            ("reg_slope_ci", "Interval bounds", "", "estimated slope ± t*"),
            ("reg_correlation_influence", "Measure Horizontal Leverage & Vertical Residual", "", "Read the sign"),
            ("reg_correlation_influence", "Classify P* & Track Changes", "", "geometry you identified"),
            ("reg_correlation_influence", "Contextual Synthesis", "", "real-world x-measurement"),
            ("reg_influence_line", "Outlier Impact on Slope", "", "steepness by |b|"),
            ("reg_influence_fit", "Outlier Impact on Correlation", "", "magnitude of r"),
        ]
        for topic, label, prompt, expected in cases:
            with self.subTest(topic=topic, label=label):
                context = main._build_coach_context({
                    "topic_id": topic, "prompt": prompt, "steps": [{"label": label}],
                }, 0, {})
                reply = main._topic_socratic_reply("Hint for this step", context)
                self.assertIsNotNone(reply)
                self.assertIn(expected, reply)
                self.assertEqual(reply.count("?"), 1)

    def test_quick_actions_use_active_step_and_student_entries(self):
        context = main._build_coach_context({
            "topic_id": "rv_transform_combine",
            "steps": [{"label": "Linear Transformation"}, {"label": "Combination"}],
        }, 1, {"spread": "add the standard deviations"})
        setup = main._topic_socratic_reply("Check my setup", context)
        misconception = main._topic_socratic_reply("Check for misconceptions", context)
        formula = main._topic_socratic_reply("Which formula applies?", context)
        self.assertIn("your setup", setup)
        self.assertIn("not add the standard deviations", misconception)
        self.assertIn("variances always add", formula)

    def test_unknown_topic_uses_neutral_active_step_fallback(self):
        context = main._build_coach_context({
            "topic_id": "unknown_skill",
            "steps": [{"label": "Find the interval"}],
        }, 0, {})
        reply = main._local_coach_reply("Hint for this step", context)
        self.assertIn("Find the interval", reply)
        self.assertNotIn("confidence", reply.lower())


class CoachProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemini_receives_only_serialized_context(self):
        context = main._build_coach_context(
            {"prompt": "A sample is measured.",
             "answer": "secret-answer", "solution": "secret-solution"},
            0, {},
        )
        response = MagicMock()
        response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Think about the sample. What is the parameter?"}]}}]
        }
        client = MagicMock()
        client.post = AsyncMock(return_value=response)
        manager = MagicMock()
        manager.__aenter__ = AsyncMock(return_value=client)
        manager.__aexit__ = AsyncMock(return_value=None)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key", "OPENAI_API_KEY": ""}), \
                patch.object(main.httpx, "AsyncClient", return_value=manager):
            reply = await main._generate_socratic_reply("Help", context, [])
        self.assertTrue(reply.endswith("?"))
        sent = client.post.await_args.kwargs["json"]
        self.assertIn("A sample is measured", str(sent))
        self.assertNotIn("secret-answer", str(sent))
        self.assertNotIn("secret-solution", str(sent))

    async def test_openai_receives_allowlisted_context_and_history(self):
        context = main._build_coach_context(
            {"prompt": "A sample is measured.",
             "answer": "secret-answer", "solution": "secret-solution"},
            0, {"entry": "s"},
        )
        response = MagicMock()
        response.json.return_value = {"choices": [{"message": {"content": "Think about the sample. What does \\(H_0\\) describe?"}}]}
        client = MagicMock()
        client.post = AsyncMock(return_value=response)
        manager = MagicMock()
        manager.__aenter__ = AsyncMock(return_value=client)
        manager.__aexit__ = AsyncMock(return_value=None)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "test-key"}), \
                patch.object(main.httpx, "AsyncClient", return_value=manager):
            reply = await main._generate_socratic_reply(
                "Help", context, [{"role": "user", "content": "Earlier question"}]
            )
        self.assertTrue(reply.endswith("?"))
        sent = client.post.await_args.kwargs["json"]
        self.assertIn("Earlier question", str(sent))
        self.assertNotIn("secret-answer", str(sent))
        self.assertNotIn("secret-solution", str(sent))

    async def test_provider_numeric_reply_is_checked_by_endpoint(self):
        response = MagicMock()
        response.json.return_value = {"choices": [{"message": {"content": "The answer is 0.42. What next?"}}]}
        client = MagicMock()
        client.post = AsyncMock(return_value=response)
        manager = MagicMock()
        manager.__aenter__ = AsyncMock(return_value=client)
        manager.__aexit__ = AsyncMock(return_value=None)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "OPENAI_API_KEY": "test-key"}), \
                patch.object(main.httpx, "AsyncClient", return_value=manager):
            reply = await main._generate_socratic_reply("Help", {}, [])
            result = await main.ask_coach(main.CoachRequest(
                message="Help", problem={
                    "type": "ht_prop_z", "prompt": "The sample size is 80.",
                    "answer": 0.42, "steps": [{"label": "P-value"}],
                }, current_step=0, student_inputs={}, history=[],
            ))
        self.assertEqual(reply, "The answer is 0.42. What next?")
        self.assertNotIn("0.42", result["reply"])
        self.assertIn("P-value", result["reply"])
