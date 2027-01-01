import json
from pathlib import Path

from app.engine.frq_inference import FRQ_TOPICS, _alternative_direction_ok, evaluate_full_frq
from app.engine.semantic_rubric import SemanticRubricScorer


CASES = json.loads(
    (Path(__file__).parent / "frq_calibration_cases.json").read_text(encoding="utf-8")
)
SECTIONS = ("state", "plan", "do", "conclude")


def test_golden_calibration(capsys):
    assert len(CASES) == 38
    assert {case["topic"] for case in CASES} == set(FRQ_TOPICS) - {
        "frq_eda_graphs",
        "frq_study_design",
        "frq_probability",
    }
    correct = {section: 0 for section in SECTIONS}
    failures = []
    perfect = 0
    for case in CASES:
        result = evaluate_full_frq({
            "problem": case["problem"],
            "sections": case["sections"],
        })
        mismatches = []
        for section in SECTIONS:
            actual = result["sections"][section]["score_code"]
            expected = case["expected"][section]
            if actual == expected:
                correct[section] += 1
            else:
                mismatches.append(f"{section}: expected {expected}, got {actual}")
        if mismatches:
            failures.append(f"{case['id']}: " + "; ".join(mismatches))
        else:
            perfect += 1
    with capsys.disabled():
        print("\nCalibration accuracy")
        print("Section    Correct  Total  Accuracy")
        for section in SECTIONS:
            count = correct[section]
            print(f"{section:10} {count:7} {len(CASES):6} {count / len(CASES):9.1%}")
        print(f"{'all four':10} {perfect:7} {len(CASES):6} {perfect / len(CASES):9.1%}")
    assert not failures, "\n" + "\n".join(failures)


def test_regex_fallback_handles_clause_negation_and_direction():
    scorer = SemanticRubricScorer()
    scorer.nlp = None
    for text, decision in (
        ("P < alpha, so we reject H0, but there is not convincing evidence the mean is higher.", "reject"),
        ("We fail to reject H0, so there is convincing evidence the mean is higher.", "fail"),
    ):
        result = scorer.analyze_conclusion_clauses(text, decision, ">")
        assert not result["passed"]
        assert "conflicts" in result["feedback"]
    assert scorer.analyze_conclusion_clauses(
        "We fail to reject H0, so there is not convincing evidence that the mean is higher.",
        "fail", ">",
    )["passed"]
    assert scorer.analyze_conclusion_clauses(
        "We fail to reject H0, so there isn't convincing evidence that the mean is higher.",
        "fail", ">",
    )["passed"]
    assert not scorer.analyze_conclusion_clauses(
        "We reject H0, so there is convincing evidence the mean is not higher.",
        "reject", ">",
    )["direction_ok"]
    assert not scorer.analyze_conclusion_clauses(
        "We reject H0, but we fail to reject H0, so there is not convincing evidence the mean is higher.",
        "fail", ">",
    )["passed"]
    for text in (
        "There is a 95% chance the true mean is between 5 and 10.",
        "The sample mean lies within the interval from 5 to 10.",
    ):
        assert scorer.analyze_conclusion_clauses(text, "", "")["fatal"]


def test_semantic_synonyms_and_population_attachment():
    scorer = SemanticRubricScorer()
    result = scorer.score_semantic_context(
        "the population percentage of commuters who cycle",
        "the true proportion of commuters who cycle",
        ["commuters", "proportion", "cycle"],
    )
    assert result["passed"]
    assert 0 < result["similarity"] <= 1
    assert result["keyword_ratio"] == 1
    assert scorer.analyze_parameter_attachment(
        "the population percentage of commuters who cycle", "p",
        "the true proportion of commuters who cycle",
    )["passed"]
    for definition in (
        "the true sample proportion of commuters who cycle",
        "the proportion of commuters in this sample of 100",
    ):
        assert not scorer.analyze_parameter_attachment(
            definition, "p", "the true proportion of commuters who cycle",
        )["passed"]
    assert not scorer.analyze_parameter_attachment(
        "the population mean for commuters who cycle", "p",
        "the true proportion of commuters who cycle",
    )["passed"]


def test_alternative_direction_is_strict():
    assert _alternative_direction_ok("p < 0.4", "<")
    assert not _alternative_direction_ok("p <= 0.4", "<")
    assert not _alternative_direction_ok("p is not higher than 0.4", ">")
    assert _alternative_direction_ok("p differs from 0.4", "!=")
    assert not _alternative_direction_ok("p is not different from 0.4", "!=")
