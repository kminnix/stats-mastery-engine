from .seeded_rng import make_module_rng
random = make_module_rng()
from typing import Any, Dict


_SCOPE_CHOICES = [
    "Can generalize to the population (random sample), and CAN establish cause-and-effect (random assignment)",
    "Can generalize to the population (random sample), but CANNOT establish cause-and-effect (observational study)",
    "Cannot generalize to the population (non-random sample), but CAN establish cause-and-effect (random assignment)",
    "Cannot generalize to the population (non-random sample), and CANNOT establish cause-and-effect (observational study)",
]


def _select_step(
    number: int,
    label: str,
    choices: list[str],
    answer: str,
    hint: str,
) -> Dict[str, Any]:
    random.shuffle(choices)
    return {
        "step_num": number,
        "label": label,
        "input_type": "select",
        "options": [{"value": choice, "label": choice} for choice in choices],
        "expected": [answer],
        "hint": hint,
    }


_SCENARIOS = [
    {
        "method": "Simple random sample (SRS)",
        "safeguard": "Nonresponse bias",
        "random_sample": False,
        "random_assignment": False,
        "step1_question": "Which sampling method was used?",
        "step2_question": "Which potential bias is the main concern?",
        "scenario": (
            "A district research team conducts an observational survey about students' "
            "weekly study time. It uses a random-number generator to select 120 students "
            "from the complete enrollment roster. After repeated contact attempts, many "
            "selected students do not respond, and response rates differ across grade levels."
        ),
        "step2_explanation": (
            "The original selection was random, but selected students who do not respond "
            "may differ from those who do. This creates nonresponse bias."
        ),
        "scope_explanation": (
            "Although the initial selection was random, differential nonresponse may leave "
            "a respondent group that does not represent the full student population."
        ),
    },
    {
        "method": "Stratified random sample",
        "safeguard": "Ensures representation across population strata",
        "random_sample": True,
        "random_assignment": False,
        "step1_question": "Which sampling method was used?",
        "step2_question": "What is the main safeguard provided by the sampling plan?",
        "scenario": (
            "An observational survey studies commuting patterns among all students at a "
            "college. The registrar divides the complete roster by class year, then a "
            "separate simple random sample is drawn from every class-year group."
        ),
        "step2_explanation": (
            "The population is divided into strata and sampled within each one, ensuring "
            "that every class year is represented in the sample."
        ),
    },
    {
        "method": "Cluster random sample",
        "safeguard": "Randomly samples intact clusters from a complete frame",
        "random_sample": True,
        "random_assignment": False,
        "step1_question": "Which sampling method was used?",
        "step2_question": "What feature makes this cluster selection appropriate?",
        "scenario": (
            "An observational study measures after-school activity among students in a "
            "district. From a complete list of every class section, researchers randomly "
            "select six sections and survey every student in those selected sections."
        ),
        "step2_explanation": (
            "The researchers randomly select intact sections from a complete list of "
            "sections and include every student in each selected cluster."
        ),
    },
    {
        "method": "Systematic random sample",
        "safeguard": "Random start from a complete, unpatterned list",
        "random_sample": True,
        "random_assignment": False,
        "step1_question": "Which sampling method was used?",
        "step2_question": "What feature helps protect this systematic sample from selection bias?",
        "scenario": (
            "An observational study estimates the average wait time at a clinic. Starting "
            "at a randomly selected position on a complete, unpatterned patient list, the "
            "researchers include every 25th patient."
        ),
        "step2_explanation": (
            "The list covers the target population, has no relevant periodic pattern, and "
            "the first position is selected at random before taking every 25th unit."
        ),
    },
    {
        "method": "Convenience sample",
        "safeguard": "Convenience sampling bias",
        "random_sample": False,
        "random_assignment": False,
        "step1_question": "Which sampling method was used?",
        "step2_question": "What is the primary sampling concern?",
        "scenario": (
            "An observational study asks students about campus dining. A researcher "
            "interviews the first 40 students who are easy to reach near the student union "
            "during lunch."
        ),
        "step2_explanation": (
            "Students who are available at that location and time may not represent all "
            "students, so the convenience selection can introduce bias."
        ),
    },
    {
        "method": "Convenience sample",
        "safeguard": "Undercoverage bias",
        "random_sample": False,
        "random_assignment": False,
        "step1_question": "Which sampling method was used?",
        "step2_question": "Which population coverage problem is most obvious?",
        "scenario": (
            "An observational study estimates students' access to tutoring. Researchers "
            "recruit whoever is available in morning classes, leaving evening and online "
            "students out of the selection process."
        ),
        "step2_explanation": (
            "The sampling process leaves evening and online students uncovered, so the "
            "sample does not include important parts of the target population."
        ),
        "scope_explanation": (
            "Because entire groups of students are excluded from the convenience sample, "
            "the study does not support generalization to all students."
        ),
    },
    {
        "method": "Voluntary response sample",
        "safeguard": "Voluntary response bias",
        "random_sample": False,
        "random_assignment": False,
        "step1_question": "Which sampling method was used?",
        "step2_question": "What is the primary sampling concern?",
        "scenario": (
            "An observational study asks residents to rate a new transit service. The "
            "agency posts an open survey link online, and residents decide for themselves "
            "whether to submit a response."
        ),
        "step2_explanation": (
            "People with especially strong opinions may be more likely to respond, which "
            "can create voluntary response bias."
        ),
    },
    {
        "method": "Randomized block experiment",
        "safeguard": "Reduces variability via blocking",
        "random_sample": False,
        "random_assignment": True,
        "step1_question": "Which experimental design feature is used?",
        "step2_question": "What is the main purpose of forming the blocks?",
        "scenario": (
            "Volunteers in a study comparing two physical-therapy plans are first grouped "
            "into blocks by baseline injury severity. Within each block, a random process "
            "assigns participants to one of the two plans."
        ),
        "step2_explanation": (
            "Blocking groups participants with similar baseline severity before treatment "
            "assignment, which reduces variability in the comparison."
        ),
    },
    {
        "method": "Randomized block experiment",
        "safeguard": "Reduces variability via blocking",
        "random_sample": True,
        "random_assignment": True,
        "step1_question": "Which experimental design feature is used?",
        "step2_question": "What is the main purpose of forming the blocks?",
        "scenario": (
            "Researchers randomly select adults from a complete county registry for a "
            "study comparing two exercise programs. They form blocks by age group and "
            "randomly assign participants within each block to a program."
        ),
        "step2_explanation": (
            "Blocking groups participants with similar ages before treatment assignment, "
            "reducing variability. Random selection supports generalization, while random "
            "assignment supports a causal comparison."
        ),
    },
    {
        "method": "Randomized experiment with placebo control",
        "safeguard": "Controls for confounding variables via random assignment",
        "random_sample": False,
        "random_assignment": True,
        "step1_question": "Which experimental design feature is used?",
        "step2_question": "What is the main protection provided by random assignment?",
        "scenario": (
            "Patients who volunteer for a medication study are randomly assigned to receive "
            "either the medication or an identical-looking placebo. The treatment groups "
            "are compared on symptom improvement."
        ),
        "step2_explanation": (
            "Random assignment tends to balance other potential explanatory variables "
            "between treatment groups, reducing confounding in the comparison."
        ),
    },
]

_STEP1_CHOICES = [
    "Stratified random sample",
    "Cluster random sample",
    "Simple random sample (SRS)",
    "Systematic random sample",
    "Convenience sample",
    "Voluntary response sample",
    "Randomized block experiment",
    "Randomized experiment with placebo control",
]

_STEP2_BIAS_CHOICES = [
    "Undercoverage bias",
    "Nonresponse bias",
    "Voluntary response bias",
    "Convenience sampling bias",
    "Systematic sampling bias from a periodic list",
]

_STEP2_SAFEGUARD_CHOICES = [
    "Ensures representation across population strata",
    "Randomly samples intact clusters from a complete frame",
    "Random start from a complete, unpatterned list",
    "Reduces variability via blocking",
    "Controls for confounding variables via random assignment",
    "Placebo control reduces expectation effects",
]


def generate_study_design_full(reading_difficulty: str = "standard") -> Dict[str, Any]:
    scenario = random.choice(_SCENARIOS)
    scope_index = (
        0 if scenario["random_sample"] and scenario["random_assignment"]
        else 1 if scenario["random_sample"]
        else 2 if scenario["random_assignment"]
        else 3
    )
    scope_answer = _SCOPE_CHOICES[scope_index]
    scope_explanation = scenario.get(
        "scope_explanation",
        "Random selection supports generalization to the population."
        if scenario["random_sample"]
        else "The participants were not selected through a representative random sample.",
    )
    assignment_explanation = (
        "Random assignment supports a cause-and-effect conclusion."
        if scenario["random_assignment"]
        else "Because no treatments were randomly assigned, cause-and-effect cannot be established."
    )
    prompt = (
        f"{scenario['scenario']} "
        "Use the described selection and assignment procedures to identify the design, "
        "a relevant bias or safeguard, and the justified scope of inference."
    )
    if reading_difficulty == "advanced":
        prompt = (
            "A research team is evaluating how its design supports conclusions about a "
            "larger population and possible treatment effects. "
            + prompt
        )

    choices = list(_STEP1_CHOICES)
    choices.extend([scenario["method"]])
    step1_choices = list(dict.fromkeys(choices))
    if scenario["safeguard"] in _STEP2_BIAS_CHOICES:
        step2_choices = list(_STEP2_BIAS_CHOICES)
    elif scenario["safeguard"] in _STEP2_SAFEGUARD_CHOICES:
        step2_choices = list(_STEP2_SAFEGUARD_CHOICES)
    else:
        raise ValueError(f"Unknown study-design step 2 answer: {scenario['safeguard']}")

    return {
        "type": "study_design",
        "title": "Sampling Methods, Bias & Experimental Design",
        "prompt": prompt,
        "steps": [
            _select_step(
                1,
                f"Sampling / Design Identification: {scenario['step1_question']}",
                step1_choices,
                scenario["method"],
                "For an observational study, identify how units were selected. For an experiment, identify its treatment-assignment design.",
            ),
            _select_step(
                2,
                f"Bias or Design Safeguard: {scenario['step2_question']}",
                step2_choices,
                scenario["safeguard"],
                "Distinguish a source of selection bias from a feature that improves representation or the treatment comparison.",
            ),
            _select_step(
                3,
                "Scope of Inference:",
                list(_SCOPE_CHOICES),
                scope_answer,
                "Random selection supports population generalization; random assignment supports cause-and-effect conclusions.",
            ),
        ],
        "solution": (
            f"<p><strong>Step 1 — Sampling or design:</strong> "
            f"{scenario['method']}. {scenario['scenario']}</p>"
            f"<p><strong>Step 2 — Bias or safeguard:</strong> "
            f"{scenario['safeguard']}. {scenario['step2_explanation']}</p>"
            f"<p><strong>Step 3 — Scope:</strong> {scope_answer}. "
            f"{scope_explanation} {assignment_explanation} "
            "These are separate design features; one does not imply the other.</p>"
            r"<p>Inference rule: \(\text{random sample}\Rightarrow\text{generalization}; "
            r"\text{random assignment}\Rightarrow\text{causation}\).</p>"
        ),
    }


def generate_study_design_problem(
    topic: str,
    reading_difficulty: str = "standard",
) -> Dict[str, Any]:
    if topic != "study_design":
        raise ValueError(f"Unknown study-design topic: {topic}")
    base_difficulty = "advanced" if reading_difficulty == "challenge" else reading_difficulty
    return generate_study_design_full(base_difficulty)
