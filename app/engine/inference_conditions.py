from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterator, Optional, Sequence
import random
import re


_VIOLATIONS_ENABLED: ContextVar[bool] = ContextVar("condition_violations_enabled", default=True)
SMALL_COUNT_SAMPLE_SIZES = [20, 25, 30, 36]
SMALL_COUNT_PROBABILITY = 0.1
VIOLATION_PROBABILITY = {"proportion": 0.25, "mean": 0.33}


@contextmanager
def no_condition_violations() -> Iterator[None]:
    """FRQ exemplars assume every condition is met, so they generate clean scenarios."""
    token = _VIOLATIONS_ENABLED.set(False)
    try:
        yield
    finally:
        _VIOLATIONS_ENABLED.reset(token)


def choose_small_counts() -> bool:
    return _VIOLATIONS_ENABLED.get() and random.random() < SMALL_COUNT_PROBABILITY


NOT_MET_RANDOM = "Not met — the sample is a voluntary-response/convenience sample, not a random sample"
NOT_MET_TEN_PERCENT = "Not met — the independence condition is not met since the sample size is greater than 10% of the population"
NOT_MET_COUNTS = "Not met — Large Counts fails because a success or failure count is less than 10"
NOT_MET_NORMAL = "Not met — n < 30 and the sample shows strong skewness or outliers, so normality is not reasonable"

PROCEDURE_NAMES = {
    "prop_z": "1-Sample z-Interval for a Proportion",
    "prop_z_2samp": "2-Sample z-Interval for a Difference in Proportions",
    "mean_t": "1-Sample t-Interval for a Mean",
    "mean_t_2samp": "2-Sample t-Interval for a Difference in Means",
    "ht_prop_z": "1-Sample z-Test for a Proportion",
    "ht_prop_z_2samp": "2-Sample z-Test for a Difference in Proportions",
    "ht_mean_t": "1-Sample t-Test for a Mean",
    "ht_mean_t_2samp": "2-Sample t-Test for a Difference in Means",
    "matched_pairs_t": "Matched Pairs t-Interval for Mean Difference",
    "ht_matched_pairs_t": "Matched Pairs t-Test for Mean Difference",
    "reg_slope_ci": "Linear Regression t-Interval for Slope",
    "reg_slope_test": "Linear Regression t-Test for Slope",
}


def procedure_name_component(topic: str) -> Optional[Dict[str, Any]]:
    procedure = PROCEDURE_NAMES.get(topic)
    if not procedure:
        return None
    return {
        "id": "procedure-name",
        "type": "select",
        "options": [
            {"value": name, "label": name} for name in PROCEDURE_NAMES.values()
        ],
        "expected": [procedure],
    }


def _choose_violation(
    problem: Dict[str, Any], sample_sizes: Sequence[int],
    is_proportion: bool, minimum_count: Optional[float],
) -> Optional[str]:
    if not _VIOLATIONS_ENABLED.get():
        return None
    if is_proportion and minimum_count is not None and minimum_count < 10:
        return "counts"
    chance = VIOLATION_PROBABILITY["proportion" if is_proportion else "mean"]
    if random.random() >= chance:
        return None
    prompt = problem["prompt"]
    kinds = ["random"]
    if not re.search(r"\bpopulation\b[^.!?]*\d|sampling frame|source population", prompt, re.IGNORECASE):
        kinds.append("ten_percent")
    if (
        not is_proportion and sample_sizes and min(sample_sizes) < 30
        and not re.search(r"skew|outlier|symmetric|normal", prompt, re.IGNORECASE)
    ):
        kinds.append("normality")
    return random.choice(kinds)


def _make_nonrandom(prompt: str) -> str:
    prompt = re.sub(r"\b(?:simple )?random (samples?)\b", r"convenience \1", prompt, flags=re.IGNORECASE)
    prompt = re.sub(r"\brandomly selected\b", "selected for convenience", prompt, flags=re.IGNORECASE)
    prompt = re.sub(r"\brandomly assigned\b", "allowed to choose their own group", prompt, flags=re.IGNORECASE)
    return prompt


def add_inference_conditions(
    problem: Dict[str, Any],
    sample_sizes: Sequence[int],
    minimum_count: Optional[float] = None,
    count_formula: str = "",
    after_hypotheses: bool = False,
) -> Dict[str, Any]:
    is_proportion = minimum_count is not None
    violation = _choose_violation(problem, sample_sizes, is_proportion, minimum_count)
    design = (
        "Assume the samples or pairs were randomly selected or randomly assigned, "
        "the groups are independent when applicable, and each sampled population "
        "is at least ten times the corresponding sample size. "
    )
    if not is_proportion:
        design += "Assume each relevant population, or the population of paired differences, is approximately normal. "
    if violation == "random":
        problem["prompt"] = _make_nonrandom(problem["prompt"])
        design = (
            "The participants were volunteers who chose to respond or take part; no random "
            "selection or random assignment was used. Assume the groups are independent when "
            "applicable and each sampled population is at least ten times the corresponding sample size. "
        )
        if not is_proportion:
            design += "Assume each relevant population, or the population of paired differences, is approximately normal. "
    elif violation == "ten_percent":
        populations = [max(int(size) + 1, int(size * random.uniform(3, 8))) for size in sample_sizes]
        design = (
            "Assume the samples or pairs were randomly selected or randomly assigned, and the groups "
            "are independent when applicable. "
            + (
                f"The sampling frame contains only {populations[0]:,} eligible units. "
                if len(populations) == 1 else
                "The respective source populations contain "
                f"{' and '.join(f'{size:,}' for size in populations)} eligible units. "
            )
        )
        if not is_proportion:
            design += "Assume each relevant population, or the population of paired differences, is approximately normal. "
    elif violation == "normality":
        design = (
            "Assume the samples or pairs were randomly selected or randomly assigned, the groups are "
            "independent when applicable, and each sampled population is at least ten times the "
            "corresponding sample size. A dotplot of the sample data shows strong skewness and a high outlier. "
        )
    elif violation == "counts":
        design = (
            "Assume the samples or pairs were randomly selected or randomly assigned, the groups are "
            "independent when applicable, and each sampled population is at least ten times the "
            "corresponding sample size. "
        )
    problem["prompt"] += f"<p>{design}</p>"
    met_proportion = "Met — random sample/assignment and all expected/observed success & failure counts ≥ 10"
    met_mean = "Met — random sample/assignment and n ≥ 30 (CLT) or normal population"
    if violation:
        correct = {
            "random": NOT_MET_RANDOM, "ten_percent": NOT_MET_TEN_PERCENT,
            "counts": NOT_MET_COUNTS, "normality": NOT_MET_NORMAL,
        }[violation]
        choices = (
            [met_proportion, NOT_MET_RANDOM, NOT_MET_TEN_PERCENT, NOT_MET_COUNTS]
            if is_proportion else
            [met_mean, NOT_MET_RANDOM, NOT_MET_TEN_PERCENT, NOT_MET_NORMAL]
        )
    elif is_proportion:
        correct = met_proportion
        choices = [
            correct,
            "Not met — sample size must be n ≥ 30",
            "Not met — expected counts only need to be ≥ 5",
            "Not met — independence requires sampling more than 10% of the population",
        ]
    else:
        correct = met_mean
        choices = [
            correct,
            "Not met — sample proportion must satisfy np ≥ 10",
            "Not met — sample size must be n ≥ 50",
            "Not met — independence requires sampling more than 10% of the population",
        ]
    components = [{
        "id": "inference-conditions", "type": "select",
        "options": [{"value": choice, "label": choice} for choice in choices],
        "expected": [correct],
    }]
    parts = ["Conditions: ", {"component": "inference-conditions"}]
    procedure_component = procedure_name_component(problem.get("type", ""))
    if procedure_component:
        components.insert(0, procedure_component)
        parts = ["Procedure: ", {"component": "procedure-name"}, ". ", *parts]
    if is_proportion:
        components.append({
            "id": "inference-min-count", "type": "number", "input_type": "number",
            "placeholder": "Smallest success/failure count",
            "expected": [minimum_count], "tolerance": 0.05,
        })
        parts.extend([". Smallest success/failure count: ", {"component": "inference-min-count"}])
    step = {
        "step_num": 1, "label": "Check Conditions:", "input_type": "cloze",
        "components": components, "parts": parts,
        "hint": (
            r"Check randomization and \(n\leq 0.10N\) for each sample. "
            + (count_formula if is_proportion else
               "For each mean, use a large sample or an approximately normal population; "
               "for paired data, check the differences.")
        ),
    }
    position = 2 if after_hypotheses else 0
    problem["steps"].insert(position, step)
    for index, item in enumerate(problem["steps"], 1):
        item["step_num"] = index
    if violation:
        problem.setdefault("metadata", {})["conditions_violation"] = violation
        explanation = (
            f"<p><strong>Conditions:</strong> {correct}. "
            "The remaining steps show the calculations, but the procedure is not valid for these data.</p>"
        )
    else:
        explanation = (
            f"<p><strong>Conditions:</strong> {design}"
            + (f"The smallest success/failure count is {minimum_count:.4f}, at least 10." if is_proportion else "")
            + "</p>"
        )
    def renumber(match: re.Match[str]) -> str:
        number = int(match.group(1))
        return f"Step {number + (not after_hypotheses or number > 2)}"
    problem["solution"] = explanation + re.sub(r"Step (\d+)", renumber, problem["solution"])
    return problem
