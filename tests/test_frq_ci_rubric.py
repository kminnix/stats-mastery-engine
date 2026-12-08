import re
import unittest

from app.engine.frq_inference import FRQ_TOPICS, evaluate_full_frq, generate_frq_problem

CI_TOPICS = [key for key in FRQ_TOPICS if key.startswith("frq_ci_")]
HT_ONLY = re.compile(r"\bH[₀0a]\b|H₀|Hₐ|P-value|p-value|\bα\b|alpha|reject", re.IGNORECASE)


class ConfidenceIntervalFrqRubricTests(unittest.TestCase):
    def test_full_credit_ci_submissions_pass_all_sections_without_test_language(self):
        for topic in CI_TOPICS:
            for _ in range(5):
                with self.subTest(topic=topic):
                    problem = generate_frq_problem(topic)
                    exemplar = problem["exemplar"]
                    response = "\n".join(exemplar[key] for key in ("state", "plan", "do", "conclude"))
                    self.assertIsNone(HT_ONLY.search(response), response)
                    result = evaluate_full_frq({"problem": problem, "response_text": response})
                    self.assertEqual(set(result["sections"]), {"state", "plan", "do", "conclude"})
                    for name, section in result["sections"].items():
                        self.assertEqual(section["score_code"], "E", (name, section, response))
                    self.assertTrue(result["passed"])

    def test_ci_feedback_never_asks_for_hypothesis_test_items(self):
        for topic in CI_TOPICS:
            with self.subTest(topic=topic):
                problem = generate_frq_problem(topic)
                result = evaluate_full_frq({"problem": problem, "response_text": "asdf"})
                for section in result["sections"].values():
                    self.assertIsNone(
                        re.search(r"hypothes|P-value|null|alternative", section["feedback"], re.I),
                        section["feedback"],
                    )


    def test_flexible_condition_styles_and_conclusion_phrasing(self):
        for topic in ("frq_ci_prop_1samp", "frq_ci_mean_1samp"):
            for style in ("percent", "times"):
                with self.subTest(topic=topic, style=style):
                    problem = generate_frq_problem(topic)
                    data = problem["data"]
                    exemplar = problem["exemplar"]
                    sizes = [int(n) for n in data["sample_sizes"]]
                    if style == "percent":
                        independence = "; ".join(
                            f"n = {n:,} <= 0.10({n * 20:,}) = {n * 2:,}" for n in sizes
                        )
                    else:
                        independence = "; ".join(
                            f"10 × {n} = {10 * n:,} ≤ {n * 20:,}" for n in sizes
                        )
                    plan = exemplar["plan"].split(" The samples were")[0]
                    plan = (
                        f"{plan} The samples were randomly selected. {independence}. "
                        + exemplar["plan"].split(" For independence")[-1].split(": ", 1)[-1]
                        .split(".", 1)[-1]
                    )
                    lower, upper = data["ci_lower"], data["ci_upper"]
                    conclude = (
                        f"We are {data['conf_level']:g}% confident that the interval from "
                        f"{lower:.4f} to {upper:.4f} captures p, the true "
                        f"{re.sub(r'^the true ', '', data['parameter_description'])}."
                    )
                    response = "\n".join([exemplar["state"], plan, exemplar["do"], conclude])
                    self.assertIn(independence, response)
                    self.assertIn("captures p, the true", response)
                    self.assertIn(f"from {lower:.4f} to {upper:.4f}", response)
                    result = evaluate_full_frq({"problem": problem, "response_text": response})
                    for name in ("plan", "conclude"):
                        self.assertEqual(result["sections"][name]["score_code"], "E", (name, response))

    def test_exact_exemplar_with_compact_operators_gets_full_credit(self):
        compact = {"≤": "≤", " <= ": "≤", " >= ": "≥", " ≤ ": "≤", " ≥ ": "≥"}
        for topic in ("frq_ci_prop_1samp", "frq_ci_mean_1samp"):
            for _ in range(3):
                with self.subTest(topic=topic):
                    problem = generate_frq_problem(topic)
                    exemplar = dict(problem["exemplar"])
                    for old, new in compact.items():
                        exemplar["plan"] = exemplar["plan"].replace(old, new)
                    for key in ("conclude",):
                        self.assertIn("captures the true", exemplar[key])
                        self.assertNotIn("the true the true", exemplar[key])
                    response = "\n".join(exemplar[key] for key in ("state", "plan", "do", "conclude"))
                    result = evaluate_full_frq({"problem": problem, "response_text": response})
                    for name, section in result["sections"].items():
                        self.assertEqual(section["score_code"], "E", (name, section, response))
                    sectioned = evaluate_full_frq({
                        "problem": problem, "state_text": exemplar["state"],
                        "plan_text": exemplar["plan"], "do_text": exemplar["do"],
                        "conclude_text": exemplar["conclude"],
                    })
                    for name, section in sectioned["sections"].items():
                        self.assertEqual(section["score_code"], "E", (name, section))

    def test_exemplar_conclusion_has_no_duplicated_true(self):
        for topic in CI_TOPICS:
            conclusion = generate_frq_problem(topic)["exemplar"]["conclude"]
            self.assertNotIn("the true the true", conclusion)


if __name__ == "__main__":
    unittest.main()
