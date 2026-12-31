from .seeded_rng import make_module_rng
random = make_module_rng()
from scipy.stats import norm

_BETWEEN_SCENARIOS = [
    {
        "subject": "scores on a standardized exam",
        "singular": "score",
        "unit": "points",
        "sq_unit": "squared points",
        "mu_range": (60, 85),
        "sigma_range": (6, 14),
    },
    {
        "subject": "systolic blood pressure readings for healthy adults",
        "singular": "reading",
        "unit": "mmHg",
        "sq_unit": "mmHg²",
        "mu_range": (112, 128),
        "sigma_range": (8, 15),
    },
    {
        "subject": "birth weights of full-term newborns",
        "singular": "birth weight",
        "unit": "grams",
        "sq_unit": "grams²",
        "mu_range": (3150, 3550),
        "sigma_range": (350, 520),
    },
    {
        "subject": "daily step counts among office workers",
        "singular": "daily step count",
        "unit": "steps",
        "sq_unit": "steps²",
        "mu_range": (6200, 8800),
        "sigma_range": (1100, 1900),
    },
    {
        "subject": "trunk diameters of mature oak trees",
        "singular": "trunk diameter",
        "unit": "centimeters",
        "sq_unit": "cm²",
        "mu_range": (42, 68),
        "sigma_range": (5, 11),
    },
    {
        "subject": "harvest weights of gala apples",
        "singular": "apple weight",
        "unit": "grams",
        "sq_unit": "grams²",
        "mu_range": (155, 205),
        "sigma_range": (14, 28),
    },
]

_LEFT_TAIL_SCENARIOS = [
    {
        "subject": "fill weights of cereal packages",
        "singular": "package",
        "item": "a fill weight",
        "unit": "grams",
        "sq_unit": "grams²",
        "mu_range": (340, 510),
        "sigma_range": (6, 16),
    },
    {
        "subject": "lengths of machined steel bolts",
        "singular": "bolt",
        "item": "a length",
        "unit": "millimeters",
        "sq_unit": "mm²",
        "mu_range": (48, 82),
        "sigma_range": (0.8, 2.4),
    },
    {
        "subject": "volumes dispensed by an automated coffee machine",
        "singular": "cup",
        "item": "a dispensed volume",
        "unit": "mL",
        "sq_unit": "mL²",
        "mu_range": (235, 360),
        "sigma_range": (5, 14),
    },
    {
        "subject": "shipping weights of standard parcels",
        "singular": "parcel",
        "item": "a shipping weight",
        "unit": "ounces",
        "sq_unit": "oz²",
        "mu_range": (24, 58),
        "sigma_range": (3, 9),
    },
    {
        "subject": "fill volumes of milk cartons",
        "singular": "carton",
        "item": "a fill volume",
        "unit": "liters",
        "sq_unit": "liters²",
        "mu_range": (0.98, 1.04),
        "sigma_range": (0.015, 0.04),
    },
    {
        "subject": "waiting times in a clinic triage line",
        "singular": "patient visit",
        "item": "a waiting time",
        "unit": "minutes",
        "sq_unit": "minutes²",
        "mu_range": (18, 38),
        "sigma_range": (4, 9),
    },
]

_RIGHT_TAIL_SCENARIOS = [
    {
        "subject": "battery lifespans of wireless earbuds",
        "singular": "battery",
        "verb": "last longer than",
        "unit": "hours",
        "sq_unit": "hours²",
        "mu_range": (22, 36),
        "sigma_range": (2.5, 6.0),
    },
    {
        "subject": "finish times in a regional half-marathon",
        "singular": "runner",
        "verb": "finish in more than",
        "unit": "minutes",
        "sq_unit": "minutes²",
        "mu_range": (108, 136),
        "sigma_range": (11, 22),
    },
    {
        "subject": "service lifetimes of commercial LED bulbs",
        "singular": "bulb",
        "verb": "operate longer than",
        "unit": "hours",
        "sq_unit": "hours²",
        "mu_range": (14000, 22000),
        "sigma_range": (1200, 2600),
    },
    {
        "subject": "morning commute durations on an expressway",
        "singular": "commute",
        "verb": "take longer than",
        "unit": "minutes",
        "sq_unit": "minutes²",
        "mu_range": (28, 52),
        "sigma_range": (5, 11),
    },
    {
        "subject": "daily screen-on times for a tablet model",
        "singular": "tablet",
        "verb": "last more than",
        "unit": "hours",
        "sq_unit": "hours²",
        "mu_range": (9.5, 13.5),
        "sigma_range": (1.0, 2.2),
    },
    {
        "subject": "tread lifetimes of all-season passenger tires",
        "singular": "tire",
        "verb": "wear beyond",
        "unit": "thousand miles",
        "sq_unit": "(thousand miles)²",
        "mu_range": (48, 66),
        "sigma_range": (4.5, 9.5),
    },
]

_INVERSE_SCENARIOS = [
    {
        "subject": "commute times",
        "singular": "commute time",
        "unit": "minutes",
        "sq_unit": "minutes²",
        "mu_range": (28, 55),
        "sigma_range": (5, 12),
    },
    {
        "subject": "aptitude test scores",
        "singular": "test score",
        "unit": "points",
        "sq_unit": "squared points",
        "mu_range": (90, 115),
        "sigma_range": (10, 18),
    },
    {
        "subject": "driver braking reaction times",
        "singular": "reaction time",
        "unit": "milliseconds",
        "sq_unit": "ms²",
        "mu_range": (480, 620),
        "sigma_range": (45, 85),
    },
    {
        "subject": "vertical jump heights among collegiate athletes",
        "singular": "vertical jump",
        "unit": "inches",
        "sq_unit": "in²",
        "mu_range": (24, 34),
        "sigma_range": (2.5, 5.0),
    },
    {
        "subject": "adult resting heart rates",
        "singular": "resting heart rate",
        "unit": "bpm",
        "sq_unit": "bpm²",
        "mu_range": (64, 78),
        "sigma_range": (6, 11),
    },
    {
        "subject": "fill volumes of reusable water bottles",
        "singular": "fill volume",
        "unit": "ounces",
        "sq_unit": "oz²",
        "mu_range": (28, 42),
        "sigma_range": (2.0, 4.5),
    },
]


def _pick_mu_sigma(scenario, reading_difficulty: str, std_mu=(50, 100), std_sigma=(5, 15)):
    if reading_difficulty in ("advanced", "challenge"):
        lo_m, hi_m = scenario["mu_range"]
        lo_s, hi_s = scenario["sigma_range"]
        decimals = 2 if hi_s < 1 else 1
        mu = round(random.uniform(lo_m, hi_m), decimals)
        sigma = round(random.uniform(lo_s, hi_s), decimals)
        return mu, sigma
    mu = round(random.uniform(*std_mu), 1)
    sigma = round(random.uniform(*std_sigma), 1)
    return mu, sigma


def _cap_first(text: str) -> str:
    return text[0].upper() + text[1:] if text else text


def generate_between_problem(reading_difficulty: str = "standard"):
    scenario = random.choice(_BETWEEN_SCENARIOS)
    mu, sigma = _pick_mu_sigma(scenario, reading_difficulty, std_mu=(60, 85), std_sigma=(6, 14))
    variance = round(sigma ** 2, 2)

    if reading_difficulty == "challenge":
        variant = random.choice(["outside", "symmetric_radius"])
        if variant == "symmetric_radius":
            radius_z = round(random.uniform(0.6, 2.0), 2)
            radius = round(radius_z * sigma, 1 if sigma >= 1 else 2)
            x1 = round(mu - radius, 2 if sigma < 1 else 1)
            x2 = round(mu + radius, 2 if sigma < 1 else 1)
            calc_z1 = round((x1 - mu) / sigma, 2)
            calc_z2 = round((x2 - mu) / sigma, 2)
            phi1 = round(norm.cdf(calc_z1), 4)
            phi2 = round(norm.cdf(calc_z2), 4)
            prob_table = round(phi2 - phi1, 4)
            prob_exact = round(norm.cdf((x2 - mu) / sigma) - norm.cdf((x1 - mu) / sigma), 4)
            subject_cap = _cap_first(scenario["subject"])
            prompt = (
                f"{subject_cap} are approximately Normally distributed with a mean of {mu} "
                f"{scenario['unit']} and a population variance of {variance} {scenario['sq_unit']}. "
                f"What proportion of observations fall within {radius} {scenario['unit']} of the mean? "
                "Round your answer to four decimal places."
            )
            solution_latex = (
                f"<p><strong>Step 1: Convert Variance to Standard Deviation</strong></p>"
                f"$$\\mu = {mu},\\quad \\sigma = \\sqrt{{{variance}}} \\approx {sigma}$$"
                f"<p><strong>Step 2: Build the Symmetric Interval Around the Mean</strong></p>"
                f"$$x_1 = {mu} - {radius} = {x1},\\quad x_2 = {mu} + {radius} = {x2}$$"
                f"<p><strong>Step 3: Standardize Boundaries &amp; Find Area</strong></p>"
                f"$$z_1 = {calc_z1},\\quad z_2 = {calc_z2}$$"
                f"$$P({x1} < X < {x2}) = {phi2} - {phi1} = \\mathbf{{{prob_table}}}$$"
                f"<p><em>(Calculator exact via normalcdf: {prob_exact})</em></p>"
            )
            plot_data = {"type": "between", "mu": mu, "sigma": sigma, "z1": calc_z1, "z2": calc_z2, "x1": x1, "x2": x2}
        else:
            z1 = round(random.uniform(-2.2, -0.5), 2)
            z2 = round(random.uniform(0.5, 2.2), 2)
            x1 = round(mu + z1 * sigma, 2 if sigma < 1 else 1)
            x2 = round(mu + z2 * sigma, 2 if sigma < 1 else 1)
            calc_z1 = round((x1 - mu) / sigma, 2)
            calc_z2 = round((x2 - mu) / sigma, 2)
            phi1 = round(norm.cdf(calc_z1), 4)
            phi2 = round(norm.cdf(calc_z2), 4)
            prob_table = round(1.0 - (phi2 - phi1), 4)
            prob_exact = round(1.0 - (norm.cdf((x2 - mu) / sigma) - norm.cdf((x1 - mu) / sigma)), 4)
            subject_cap = _cap_first(scenario["subject"])
            prompt = (
                f"{subject_cap} are approximately Normally distributed with a mean of {mu} "
                f"{scenario['unit']} and a population variance of {variance} {scenario['sq_unit']}. "
                f"What proportion of observations fall outside the interval from {x1} to {x2} "
                f"{scenario['unit']} (either below {x1} or above {x2})? Round your answer to four decimal places."
            )
            solution_latex = (
                f"<p><strong>Step 1: Convert Variance to Standard Deviation</strong></p>"
                f"$$\\mu = {mu},\\quad \\sigma = \\sqrt{{{variance}}} \\approx {sigma}$$"
                f"<p><strong>Step 2: Standardize Both Boundaries</strong></p>"
                f"$$z_1 = \\frac{{{x1} - {mu}}}{{{sigma}}} \\approx {calc_z1},\\quad "
                f"z_2 = \\frac{{{x2} - {mu}}}{{{sigma}}} \\approx {calc_z2}$$"
                f"<p><strong>Step 3: Apply the Complement Rule</strong></p>"
                f"$$P(X < {x1}\\text{{ or }}X > {x2}) = 1 - ({phi2} - {phi1}) = \\mathbf{{{prob_table}}}$$"
                f"<p><em>(Calculator exact: {prob_exact})</em></p>"
            )
            plot_data = {"type": "between", "mu": mu, "sigma": sigma, "z1": calc_z1, "z2": calc_z2, "x1": x1, "x2": x2}

        return {
            "type": "between",
            "input_type": "number",
            "input_label": "Probability:",
            "placeholder": "e.g. 0.4532",
            "prompt": prompt,
            "expected_answers": [prob_table, prob_exact],
            "tolerance": 0.005,
            "solution": solution_latex,
            "plot_data": plot_data,
        }

    z1 = round(random.uniform(-2.2, -0.3), 2)
    z2 = round(random.uniform(0.3, 2.2), 2)

    x1 = round(mu + z1 * sigma, 1)
    x2 = round(mu + z2 * sigma, 1)

    calc_z1 = round((x1 - mu) / sigma, 2)
    calc_z2 = round((x2 - mu) / sigma, 2)

    phi1 = round(norm.cdf(calc_z1), 4)
    phi2 = round(norm.cdf(calc_z2), 4)
    prob_table = round(phi2 - phi1, 4)
    prob_exact = round(norm.cdf((x2 - mu) / sigma) - norm.cdf((x1 - mu) / sigma), 4)

    diff1 = round(x1 - mu, 1)
    diff2 = round(x2 - mu, 1)

    solution_latex = (
        f"<p><strong>Step 1: Identify Parameters</strong></p>"
        f"$$\\mu = {mu},\\quad \\sigma = {sigma}$$"
        f"<p><strong>Step 2: Convert Boundaries to z-scores</strong></p>"
        f"$$z_1 = \\frac{{{x1} - {mu}}}{{{sigma}}} = \\frac{{{diff1}}}{{{sigma}}} \\approx {calc_z1}$$"
        f"$$z_2 = \\frac{{{x2} - {mu}}}{{{sigma}}} = \\frac{{{diff2}}}{{{sigma}}} \\approx {calc_z2}$$"
        f"<p><strong>Step 3: Determine Cumulative Probabilities (Phi)</strong></p>"
        f"$$P(Z < {calc_z1}) \\approx {phi1},\\quad P(Z < {calc_z2}) \\approx {phi2}$$"
        f"<p><strong>Step 4: Subtract Cumulative Areas</strong></p>"
        f"$$P({x1} < X < {x2}) = P({calc_z1} < Z < {calc_z2}) = {phi2} - {phi1} = \\mathbf{{{prob_table}}}$$"
        f"<p><em>(Calculator exact via normalcdf: {prob_exact})</em></p>"
    )

    if reading_difficulty == "advanced":
        prompt = (
            f"{_cap_first(scenario['subject'])} are approximately Normally distributed "
            f"with a mean of {mu} {scenario['unit']} and a standard deviation of {sigma} {scenario['unit']}. "
            f"What proportion of randomly selected observations are between {x1} and {x2} "
            f"{scenario['unit']}? Round your answer to four decimal places."
        )
    else:
        prompt = (
            f"A continuous random variable \\(X\\) is normally distributed with mean \\(\\mu = {mu}\\) "
            f"and standard deviation \\(\\sigma = {sigma}\\). Find \\(P({x1} < X < {x2})\\). "
            "Round your answer to four decimal places."
        )
    return {
        "type": "between",
        "input_type": "number",
        "input_label": "Probability:",
        "placeholder": "e.g. 0.4532",
        "prompt": prompt,
        "expected_answers": [prob_table, prob_exact],
        "tolerance": 0.005,
        "solution": solution_latex,
        "plot_data": {
            "type": "between",
            "mu": mu,
            "sigma": sigma,
            "z1": calc_z1,
            "z2": calc_z2,
            "x1": x1,
            "x2": x2,
        },
    }


def generate_left_tail_problem(reading_difficulty: str = "standard"):
    scenario = random.choice(_LEFT_TAIL_SCENARIOS)
    mu, sigma = _pick_mu_sigma(scenario, reading_difficulty, std_mu=(50, 100), std_sigma=(5, 15))
    decimals = 3 if sigma < 0.2 else (2 if sigma < 2 else 1)

    z = round(random.uniform(-2.3, 1.8), 2)
    x = round(mu + z * sigma, decimals)
    calc_z = round((x - mu) / sigma, 2)

    prob_table = round(norm.cdf(calc_z), 4)
    prob_exact = round(norm.cdf((x - mu) / sigma), 4)
    diff = round(x - mu, decimals)
    variance = round(sigma ** 2, 4 if sigma < 1 else 2)

    if reading_difficulty == "challenge":
        solution_latex = (
            f"<p><strong>Step 1: Convert Variance to Standard Deviation</strong></p>"
            f"$$\\mu = {mu},\\quad \\sigma = \\sqrt{{{variance}}} \\approx {sigma}$$"
            f"<p><strong>Step 2: Standardize to a z-score</strong></p>"
            f"$$z = \\frac{{{x} - {mu}}}{{{sigma}}} = \\frac{{{diff}}}{{{sigma}}} \\approx {calc_z}$$"
            f"<p><strong>Step 3: Cumulative Probability</strong></p>"
            f"$$P(X < {x}) = P(Z < {calc_z}) = \\Phi({calc_z}) = \\mathbf{{{prob_table}}}$$"
            f"<p><em>(Calculator exact via normalcdf: {prob_exact})</em></p>"
        )
        prompt = (
            f"{_cap_first(scenario['subject'])} follow an approximately Normal model with mean "
            f"{mu} {scenario['unit']} and population variance {variance} {scenario['sq_unit']}. "
            f"Quality specifications reject any {scenario['singular']} with {scenario['item']} "
            f"strictly below {x} {scenario['unit']}. What proportion fail this specification? "
            "Round your answer to four decimal places."
        )
    else:
        solution_latex = (
            f"<p><strong>Step 1: Identify Parameters</strong></p>"
            f"$$\\mu = {mu},\\quad \\sigma = {sigma}$$"
            f"<p><strong>Step 2: Standardize to a z-score</strong></p>"
            f"$$z = \\frac{{{x} - {mu}}}{{{sigma}}} = \\frac{{{diff}}}{{{sigma}}} \\approx {calc_z}$$"
            f"<p><strong>Step 3: Cumulative Probability</strong></p>"
            f"$$P(X < {x}) = P(Z < {calc_z}) = \\Phi({calc_z}) = \\mathbf{{{prob_table}}}$$"
            f"<p><em>(Calculator exact via normalcdf: {prob_exact})</em></p>"
        )
        if reading_difficulty == "advanced":
            prompt = (
                f"{_cap_first(scenario['subject'])} are approximately Normally distributed "
                f"with a mean of {mu} {scenario['unit']} and a standard deviation of {sigma} {scenario['unit']}. "
                f"What proportion of observations have {scenario['item']} below {x} {scenario['unit']}? "
                "Round your answer to four decimal places."
            )
        else:
            prompt = (
                f"A continuous random variable \\(X\\) is normally distributed with mean \\(\\mu = {mu}\\) "
                f"and standard deviation \\(\\sigma = {sigma}\\). Find \\(P(X < {x})\\). "
                "Round your answer to four decimal places."
            )
    return {
        "type": "left_tail",
        "input_type": "number",
        "input_label": "Probability:",
        "placeholder": "e.g. 0.1587",
        "prompt": prompt,
        "expected_answers": [prob_table, prob_exact],
        "tolerance": 0.005,
        "solution": solution_latex,
        "plot_data": {
            "type": "left_tail",
            "mu": mu,
            "sigma": sigma,
            "z": calc_z,
            "x": x,
        },
    }


def generate_right_tail_problem(reading_difficulty: str = "standard"):
    scenario = random.choice(_RIGHT_TAIL_SCENARIOS)
    mu, sigma = _pick_mu_sigma(scenario, reading_difficulty, std_mu=(50, 100), std_sigma=(5, 15))

    z = round(random.uniform(-1.8, 2.3), 2)
    x = round(mu + z * sigma, 1)
    calc_z = round((x - mu) / sigma, 2)

    phi = round(norm.cdf(calc_z), 4)
    prob_table = round(1.0 - phi, 4)
    prob_exact = round(1.0 - norm.cdf((x - mu) / sigma), 4)
    diff = round(x - mu, 1)
    variance = round(sigma ** 2, 2)

    if reading_difficulty == "challenge":
        solution_latex = (
            f"<p><strong>Step 1: Convert Variance to Standard Deviation</strong></p>"
            f"$$\\mu = {mu},\\quad \\sigma = \\sqrt{{{variance}}} \\approx {sigma}$$"
            f"<p><strong>Step 2: Standardize to a z-score</strong></p>"
            f"$$z = \\frac{{{x} - {mu}}}{{{sigma}}} = \\frac{{{diff}}}{{{sigma}}} \\approx {calc_z}$$"
            f"<p><strong>Step 3: Apply the Complement Rule</strong></p>"
            f"$$P(X > {x}) = P(Z > {calc_z}) = 1 - P(Z < {calc_z})$$"
            f"$$= 1 - {phi} = \\mathbf{{{prob_table}}}$$"
            f"<p><em>(Calculator exact via normalcdf: {prob_exact})</em></p>"
        )
        prompt = (
            f"{_cap_first(scenario['subject'])} are approximately Normally distributed with mean "
            f"{mu} {scenario['unit']} and population variance {variance} {scenario['sq_unit']}. "
            f"An item meets the upper specification threshold only if it exceeds {x} {scenario['unit']}. "
            f"What proportion exceed that threshold? Round your answer to four decimal places."
        )
    else:
        solution_latex = (
            f"<p><strong>Step 1: Identify Parameters</strong></p>"
            f"$$\\mu = {mu},\\quad \\sigma = {sigma}$$"
            f"<p><strong>Step 2: Standardize to a z-score</strong></p>"
            f"$$z = \\frac{{{x} - {mu}}}{{{sigma}}} = \\frac{{{diff}}}{{{sigma}}} \\approx {calc_z}$$"
            f"<p><strong>Step 3: Apply the Complement Rule</strong></p>"
            f"$$P(X > {x}) = P(Z > {calc_z}) = 1 - P(Z < {calc_z})$$"
            f"$$= 1 - {phi} = \\mathbf{{{prob_table}}}$$"
            f"<p><em>(Calculator exact via normalcdf: {prob_exact})</em></p>"
        )
        if reading_difficulty == "advanced":
            prompt = (
                f"{_cap_first(scenario['subject'])} are approximately Normally distributed with a mean "
                f"of {mu} {scenario['unit']} and a standard deviation of {sigma} {scenario['unit']}. "
                f"What proportion {scenario['verb']} {x} {scenario['unit']}? "
                "Round your answer to four decimal places."
            )
        else:
            prompt = (
                f"A continuous random variable \\(X\\) is normally distributed with mean \\(\\mu = {mu}\\) "
                f"and standard deviation \\(\\sigma = {sigma}\\). Find \\(P(X > {x})\\). "
                "Round your answer to four decimal places."
            )
    return {
        "type": "right_tail",
        "input_type": "number",
        "input_label": "Probability:",
        "placeholder": "e.g. 0.2119",
        "prompt": prompt,
        "expected_answers": [prob_table, prob_exact],
        "tolerance": 0.005,
        "solution": solution_latex,
        "plot_data": {
            "type": "right_tail",
            "mu": mu,
            "sigma": sigma,
            "z": calc_z,
            "x": x,
        },
    }


def generate_inverse_problem(reading_difficulty: str = "standard"):
    scenario = random.choice(_INVERSE_SCENARIOS)
    mu, sigma = _pick_mu_sigma(scenario, reading_difficulty, std_mu=(60, 120), std_sigma=(6, 20))

    is_top = random.choice([True, False])
    if reading_difficulty == "challenge":
        percent = random.choice([5, 8, 10, 12, 15, 20, 25, 30])
        solve_for = random.choice(["mean", "sigma"])
    else:
        percent = random.choice([5, 8, 10, 12, 15, 20, 25, 30, 35, 40])
        solve_for = "cutoff"

    if is_top:
        cumulative_area = 1.0 - (percent / 100.0)
        direction_text = f"top {percent}%"
    else:
        cumulative_area = percent / 100.0
        direction_text = f"bottom {percent}%"

    z_exact = norm.ppf(cumulative_area)
    z_rounded = round(z_exact, 2)

    if reading_difficulty == "challenge":
        x_cutoff = round(mu + z_exact * sigma, 1)
        if solve_for == "mean":
            ans_exact = round(x_cutoff - z_exact * sigma, 2)
            ans_table = round(x_cutoff - z_rounded * sigma, 2)
            input_label = "Population Mean (μ):"
            placeholder = "e.g. 42.5"
            prompt = (
                f"{_cap_first(scenario['subject'])} are approximately Normally distributed with "
                f"standard deviation {sigma} {scenario['unit']} and an unknown population mean \\(\\mu\\). "
                f"If a {scenario['singular']} of {x_cutoff} {scenario['unit']} marks the cutoff for the "
                f"{direction_text}, find the population mean \\(\\mu\\). Round to one or two decimal places."
            )
            solution_latex = (
                f"<p><strong>Step 1: Find the Critical z-score</strong></p>"
                f"$$\\text{{Area to left}} = {cumulative_area:.4f} \\implies z \\approx {z_rounded}$$"
                f"<p><strong>Step 2: Solve the z-score Equation for μ</strong></p>"
                f"$$z = \\frac{{x - \\mu}}{{\\sigma}} \\implies \\mu = x - z\\sigma$$"
                f"$$\\mu = {x_cutoff} - ({z_rounded})({sigma}) = \\mathbf{{{ans_table}}}$$"
                f"<p><em>(Calculator exact via invNorm: {ans_exact})</em></p>"
            )
        else:
            ans_exact = round((x_cutoff - mu) / z_exact, 2)
            ans_table = round((x_cutoff - mu) / z_rounded, 2)
            input_label = "Standard Deviation (σ):"
            placeholder = "e.g. 8.4"
            prompt = (
                f"{_cap_first(scenario['subject'])} are approximately Normally distributed with "
                f"mean {mu} {scenario['unit']} and an unknown standard deviation \\(\\sigma\\). "
                f"If a {scenario['singular']} of {x_cutoff} {scenario['unit']} marks the cutoff for the "
                f"{direction_text}, find the standard deviation \\(\\sigma\\). Round to one or two decimal places."
            )
            solution_latex = (
                f"<p><strong>Step 1: Find the Critical z-score</strong></p>"
                f"$$\\text{{Area to left}} = {cumulative_area:.4f} \\implies z \\approx {z_rounded}$$"
                f"<p><strong>Step 2: Solve the z-score Equation for σ</strong></p>"
                f"$$z = \\frac{{x - \\mu}}{{\\sigma}} \\implies \\sigma = \\frac{{x - \\mu}}{{z}}$$"
                f"$$\\sigma = \\frac{{{x_cutoff} - {mu}}}{{{z_rounded}}} = \\mathbf{{{ans_table}}}$$"
                f"<p><em>(Calculator exact via invNorm: {ans_exact})</em></p>"
            )
        tolerance = max(0.35, round(abs(ans_exact - ans_table) + 0.2, 2))
        return {
            "type": "inverse",
            "input_type": "number",
            "input_label": input_label,
            "placeholder": placeholder,
            "prompt": prompt,
            "expected_answers": [ans_table, ans_exact],
            "tolerance": tolerance,
            "solution": solution_latex,
            "plot_data": {
                "type": "inverse",
                "is_top": is_top,
                "mu": mu,
                "sigma": sigma,
                "z": z_rounded,
                "x": x_cutoff,
            },
        }

    x_exact = round(mu + z_exact * sigma, 2)
    x_table = round(mu + z_rounded * sigma, 2)

    solution_latex = (
        f"<p><strong>Step 1: Identify Parameters & Cumulative Probability Area</strong></p>"
        f"$$\\mu = {mu},\\quad \\sigma = {sigma}$$"
        f"<p>For the {direction_text}, the cumulative area to the left is:</p>"
        f"$$\\text{{Area to left}} = {cumulative_area:.4f}$$"
        f"<p><strong>Step 2: Find the Corresponding Critical z-score</strong></p>"
        f"$$z \\approx {z_rounded}\\quad (\\text{{via standard z-table or invNorm}})$$ "
        f"<p><strong>Step 3: Un-standardize to find the Cutoff Value x</strong></p>"
        f"$$x = \\mu + z \\cdot \\sigma = {mu} + ({z_rounded})({sigma}) = \\mathbf{{{x_table}}}$$"
        f"<p><em>(Calculator exact via invNorm: {x_exact})</em></p>"
    )

    if reading_difficulty == "advanced":
        prompt = (
            f"{_cap_first(scenario['subject'])} are approximately Normally distributed with a mean of "
            f"{mu} {scenario['unit']} and a standard deviation of {sigma} {scenario['unit']}. Find the "
            f"{scenario['singular']} cutoff that separates the {direction_text} of {scenario['subject']}. "
            "Round your answer to one or two decimal places."
        )
    else:
        prompt = (
            f"A continuous random variable \\(X\\) is normally distributed with mean \\(\\mu = {mu}\\) "
            f"and standard deviation \\(\\sigma = {sigma}\\). Find the cutoff score \\(x\\) that separates "
            f"the <strong>{direction_text}</strong> of values. Round your answer to one or two decimal places."
        )
    return {
        "type": "inverse",
        "input_type": "number",
        "input_label": "Cutoff Value (x):",
        "placeholder": "e.g. 78.4",
        "prompt": prompt,
        "expected_answers": [x_table, x_exact],
        "tolerance": 0.35,  # Allows slight table vs invNorm decimal rounding
        "solution": solution_latex,
        "plot_data": {
            "type": "inverse",
            "is_top": is_top,
            "mu": mu,
            "sigma": sigma,
            "z": z_rounded,
            "x": x_table,
        },
    }


def generate_normal_problem(
    topic: str = "random", reading_difficulty: str = "standard"
):
    generators = {
        "between": lambda: generate_between_problem(reading_difficulty),
        "left_tail": lambda: generate_left_tail_problem(reading_difficulty),
        "right_tail": lambda: generate_right_tail_problem(reading_difficulty),
        "inverse": lambda: generate_inverse_problem(reading_difficulty),
    }
    if topic in generators:
        return generators[topic]()
    return random.choice(list(generators.values()))()


def verify_normal_answer(user_val: float, expected_answers: list[float], tolerance: float) -> bool:
    return any(abs(user_val - target) <= tolerance for target in expected_answers)
