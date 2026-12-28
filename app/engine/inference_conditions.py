from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterator, Optional, Sequence
from .seeded_rng import make_module_rng
random = make_module_rng()
import re


_VIOLATIONS_ENABLED: ContextVar[bool] = ContextVar("condition_violations_enabled", default=True)
SMALL_COUNT_SAMPLE_SIZES = [20, 25, 30, 36]
SMALL_COUNT_PROBABILITY = 0.20
VIOLATION_PROBABILITY = {"proportion": 0.38, "mean": 0.50}
MULTI_VIOLATION_PROBABILITY = 0.16


@contextmanager
def no_condition_violations() -> Iterator[None]:
    """FRQ exemplars assume every condition is met, so they generate clean scenarios."""
    token = _VIOLATIONS_ENABLED.set(False)
    try:
        yield
    finally:
        _VIOLATIONS_ENABLED.reset(token)


def violations_enabled() -> bool:
    return _VIOLATIONS_ENABLED.get()


def choose_small_counts() -> bool:
    return _VIOLATIONS_ENABLED.get() and random.random() < SMALL_COUNT_PROBABILITY


MET_PROPORTION = "Met — all three conditions (Random, 10%, Large Counts) are satisfied"
MET_MEAN = "Met — all three conditions (Random, 10%, Normal/Large Sample) are satisfied"
NOT_MET_RANDOM = "Not met — Random condition fails (not a random sample or random assignment)"
NOT_MET_TEN_PERCENT = "Not met — 10% Independence condition fails (n > 0.10N)"
NOT_MET_COUNTS = "Not met — Large Counts condition fails (at least one success/failure count < 10)"
NOT_MET_NORMAL = "Not met — Normal/Large Sample condition fails (n < 30 with strong skewness or outliers)"
NOT_MET_MULTIPLE = "Not met — multiple conditions fail"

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


def _met_not_met_component(component_id: str, is_met: bool) -> Dict[str, Any]:
    return {
        "id": component_id,
        "type": "select",
        "options": [
            {"value": "Met", "label": "Met"},
            {"value": "Not met", "label": "Not met"},
        ],
        "expected": ["Met" if is_met else "Not met"],
    }


def _choose_violations(
    problem: Dict[str, Any], sample_sizes: Sequence[int],
    is_proportion: bool, minimum_count: Optional[float],
) -> list[str]:
    if not _VIOLATIONS_ENABLED.get():
        return []
    prompt = problem["prompt"]
    has_small_counts = bool(is_proportion and minimum_count is not None and minimum_count < 10)
    extra_kinds = ["random"]
    if not re.search(r"\bpopulation\b[^.!?]*\d|sampling frame|source population", prompt, re.IGNORECASE):
        extra_kinds.append("ten_percent")
    if (
        not is_proportion and sample_sizes and min(sample_sizes) < 30
        and not re.search(r"skew|outlier|symmetric|normal", prompt, re.IGNORECASE)
    ):
        extra_kinds.append("normality")

    violations: list[str] = []
    if has_small_counts:
        violations.append("counts")
        if extra_kinds and random.random() < MULTI_VIOLATION_PROBABILITY:
            violations.append(random.choice(extra_kinds))
        return violations

    chance = VIOLATION_PROBABILITY["proportion" if is_proportion else "mean"]
    if random.random() >= chance:
        return []
    first = random.choice(extra_kinds)
    violations.append(first)
    remaining = [kind for kind in extra_kinds if kind != first]
    if remaining and random.random() < MULTI_VIOLATION_PROBABILITY:
        violations.append(random.choice(remaining))
    return violations


def make_nonrandom(prompt: str) -> str:
    prompt = re.sub(r"\b(?:simple )?random (samples?)\b", r"convenience \1", prompt, flags=re.IGNORECASE)
    prompt = re.sub(r"\bindependent random (samples?)\b", r"self-selected \1", prompt, flags=re.IGNORECASE)
    prompt = re.sub(r"\brandomly selected\b", "selected by convenience", prompt, flags=re.IGNORECASE)
    prompt = re.sub(r"\brandomly assigned\b", "allowed to choose their own group", prompt, flags=re.IGNORECASE)
    return prompt


_make_nonrandom = make_nonrandom


def _nonrandom_design_sentence(sample_sizes: Sequence[int]) -> str:
    if len(sample_sizes) > 1:
        return random.choice((
            "Participants in each group were volunteers who opted in after seeing an open online invitation.",
            "The two groups were formed by allowing participants to choose which group they preferred rather than using random assignment.",
            "Responses were collected from convenience groups of individuals who happened to attend the first two sessions.",
        ))
    n_val = sample_sizes[0] if sample_sizes else None
    options = [
        "Participants were volunteers who chose to respond to an optional online survey link.",
        "The study used a convenience sample of volunteers who signed up after seeing a posted flyer.",
    ]
    if n_val is not None:
        options.append(
            f"The observations come from the first {n_val} individuals who arrived at the site that morning."
        )
    return random.choice(options)


def _normality_violation_sentence() -> str:
    return random.choice((
        "A dotplot of the sample data reveals strong right skewness with two high outliers.",
        "A boxplot of the recorded values shows pronounced left skewness and a low outlier.",
        "A stemplot of the observations exhibits strong skewness and an extreme outlier.",
    ))


def add_inference_conditions(
    problem: Dict[str, Any],
    sample_sizes: Sequence[int],
    minimum_count: Optional[float] = None,
    count_formula: str = "",
    after_hypotheses: bool = False,
) -> Dict[str, Any]:
    is_proportion = minimum_count is not None
    violations = _choose_violations(problem, sample_sizes, is_proportion, minimum_count)
    violation = violations[0] if violations else None

    failed_random = "random" in violations
    failed_ten_percent = "ten_percent" in violations
    failed_normality = "normality" in violations
    failed_counts = "counts" in violations

    design_parts: list[str] = []
    if failed_random:
        problem["prompt"] = make_nonrandom(problem["prompt"])
        design_parts.append(_nonrandom_design_sentence(sample_sizes))
        if not failed_ten_percent:
            design_parts.append(
                "Assume the groups are independent when applicable and each sampled population "
                "is at least ten times the corresponding sample size."
            )
    elif failed_ten_percent:
        design_parts.append(
            "Assume the samples or pairs were randomly selected or randomly assigned, "
            "and the groups are independent when applicable."
        )
    else:
        design_parts.append(
            "Assume the samples or pairs were randomly selected or randomly assigned, "
            "the groups are independent when applicable, and each sampled population "
            "is at least ten times the corresponding sample size."
        )

    if failed_ten_percent:
        populations = [
            max(int(size) + 2, int(size * random.uniform(2.5, 7.5)))
            for size in sample_sizes
        ]
        if len(populations) == 1:
            design_parts.append(
                f"The sampling frame contains {populations[0]:,} eligible units."
            )
        else:
            design_parts.append(
                "The respective source populations contain "
                f"{' and '.join(f'{size:,}' for size in populations)} eligible units."
            )

    if not is_proportion:
        if failed_normality:
            design_parts.append(_normality_violation_sentence())
        else:
            design_parts.append(
                "Assume each relevant population, or the population of paired differences, "
                "is approximately normal."
            )

    design = " ".join(design_parts) + " "
    problem["prompt"] += f"<p>{design.strip()}</p>"

    met_label = MET_PROPORTION if is_proportion else MET_MEAN
    choices = (
        [met_label, NOT_MET_RANDOM, NOT_MET_TEN_PERCENT, NOT_MET_COUNTS, NOT_MET_MULTIPLE]
        if is_proportion else
        [met_label, NOT_MET_RANDOM, NOT_MET_TEN_PERCENT, NOT_MET_NORMAL, NOT_MET_MULTIPLE]
    )
    if len(violations) >= 2:
        correct = NOT_MET_MULTIPLE
    elif violation:
        correct = {
            "random": NOT_MET_RANDOM,
            "ten_percent": NOT_MET_TEN_PERCENT,
            "counts": NOT_MET_COUNTS,
            "normality": NOT_MET_NORMAL,
        }[violation]
    else:
        correct = met_label

    shuffled_choices = list(choices)
    random.shuffle(shuffled_choices)

    components: list[Dict[str, Any]] = []
    parts: list[Any] = []
    procedure_component = procedure_name_component(problem.get("type", ""))
    if procedure_component:
        components.append(procedure_component)
        parts.extend(["Procedure: ", {"component": "procedure-name"}, "<br>"])

    components.extend([
        _met_not_met_component("cond-random", not failed_random),
        _met_not_met_component("cond-ten-percent", not failed_ten_percent),
        _met_not_met_component("cond-model", not (failed_counts if is_proportion else failed_normality)),
    ])
    model_label = "Large Counts (≥ 10)" if is_proportion else "Normal / Large Sample"
    parts.extend([
        "Random: ", {"component": "cond-random"},
        " · 10% Rule: ", {"component": "cond-ten-percent"},
        f" · {model_label}: ", {"component": "cond-model"}, "<br>",
    ])

    if is_proportion:
        components.append({
            "id": "inference-min-count", "type": "number", "input_type": "number",
            "placeholder": "Smallest count",
            "expected": [minimum_count], "tolerance": 0.05,
        })
        parts.extend(["Smallest success/failure count: ", {"component": "inference-min-count"}, "<br>"])

    components.append({
        "id": "inference-conditions", "type": "select",
        "options": [{"value": choice, "label": choice} for choice in shuffled_choices],
        "expected": [correct],
    })
    parts.extend(["Overall Verdict: ", {"component": "inference-conditions"}])

    step = {
        "step_num": 1, "label": "Check Conditions:", "input_type": "cloze",
        "components": components, "parts": parts,
        "hint": (
            r"Evaluate each condition individually: Random selection/assignment, "
            r"10% Independence (\(n \leq 0.10N\)), and "
            + (count_formula if is_proportion else
               "Normal/Large Sample (n ≥ 30 by CLT or no strong skew/outliers in the sample).")
        ),
    }
    position = 2 if after_hypotheses else 0
    problem["steps"].insert(position, step)
    for index, item in enumerate(problem["steps"], 1):
        item["step_num"] = index

    metadata = problem.setdefault("metadata", {})
    metadata["conditions_violations"] = list(violations)
    if violation:
        metadata["conditions_violation"] = violation
        reason_text = (
            "Multiple conditions fail (" + ", ".join(violations) + ")."
            if len(violations) >= 2 else f"{correct}."
        )
        explanation = (
            f"<p><strong>Conditions:</strong> {reason_text} "
            "The remaining steps show the calculations, but the inference procedure is not valid for these data.</p>"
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

