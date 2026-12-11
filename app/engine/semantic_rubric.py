"""Local, conservative semantic checks for inference free responses."""

import importlib.util
import re
from functools import lru_cache

from sklearn.feature_extraction.text import TfidfVectorizer


_SYNONYMS = {
    "percentage": "proportion", "percentages": "proportion", "percent": "proportion",
    "rate": "proportion", "rates": "proportion", "proportions": "proportion",
    "average": "mean", "averages": "mean", "means": "mean",
    "differs": "difference", "differ": "difference", "different": "difference",
    "differences": "difference", "relationship": "association", "associated": "association",
    "population": "population", "true": "population", "all": "population",
}
_STOP = {
    "the", "a", "an", "of", "for", "in", "on", "is", "are", "that", "and",
    "or", "to", "with", "from", "between", "this", "those", "their", "who",
}


def _tokens(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    result = []
    for word in words:
        word = _SYNONYMS.get(word, word)
        if word.endswith("ies") and len(word) > 4:
            word = word[:-3] + "y"
        elif word.endswith("s") and len(word) > 4 and not word.endswith(("ss", "us")):
            word = word[:-1]
        if word not in _STOP:
            result.append(word)
    return result


_CONDITIONAL_ASSUMPTION = re.compile(
    r"\b(?:assuming|assume|if|given|suppose|supposing|when|under(?:\s+the\s+assumption)?)\b",
    re.IGNORECASE,
)


def has_accept_null_misconception(text: str) -> bool:
    """Return True if text claims we accept H0 or concludes H0 is true, excluding P-value assumptions like 'Assuming H0 is true'."""
    normalized = str(text or "").lower().replace("₀", "0")
    null_ref = r"(?:h\s*[_-]?\s*0|ho|the\s+null(?:\s+hypothesis)?|null(?:\s+hypothesis)?)"
    if re.search(rf"\b(?:accept|accepting|accepted)\s+{null_ref}\b", normalized):
        return True
    for match in re.finditer(rf"\b{null_ref}\s+is\s+true\b", normalized):
        clause_start = max(
            normalized.rfind(".", 0, match.start()),
            normalized.rfind(";", 0, match.start()),
            normalized.rfind("\n", 0, match.start()),
        ) + 1
        prefix = normalized[max(clause_start, match.start() - 40):match.start()]
        if _CONDITIONAL_ASSUMPTION.search(prefix):
            continue
        return True
    return False


class SemanticRubricScorer:
    def __init__(self):
        self.nlp = None
        if importlib.util.find_spec("en_core_web_sm") is not None:
            import spacy
            self.nlp = spacy.load("en_core_web_sm", disable=["ner"])

    def score_semantic_context(self, student_text: str, exemplar_text: str, keywords: list[str]) -> dict:
        student = " ".join(_tokens(student_text))
        exemplar = " ".join(_tokens(exemplar_text))
        similarity = 0.0
        if student and exemplar and len(student) >= 3 and len(exemplar) >= 3:
            scores = []
            for analyzer, ngrams in (("word", (1, 2)), ("char", (3, 5))):
                if analyzer == "word" and not re.search(r"\b\w\w+\b", student + " " + exemplar):
                    scores.append(0.0)
                    continue
                matrix = TfidfVectorizer(
                    analyzer=analyzer, ngram_range=ngrams, sublinear_tf=True
                ).fit_transform([student, exemplar])
                scores.append(float((matrix[0] @ matrix[1].T).toarray()[0, 0]))
            similarity = sum(scores) / len(scores)
        student_tokens = set(_tokens(student_text))
        keyword_tokens = {token for keyword in keywords for token in _tokens(keyword)}
        keyword_ratio = len(student_tokens & keyword_tokens) / len(keyword_tokens) if keyword_tokens else 0.0
        # Require a scenario-specific match, not only generic statistical terminology.
        generic = {"population", "proportion", "mean", "difference", "association", "parameter", "slope"}
        context_match = bool((student_tokens & keyword_tokens) - generic)
        return {
            "similarity": similarity,
            "keyword_ratio": keyword_ratio,
            "passed": context_match or (similarity >= 0.35 and bool((student_tokens & set(_tokens(exemplar_text))) - generic)),
        }

    def _clauses(self, text):
        if self.nlp is not None:
            doc = self.nlp(text)
            sentences = [sentence.text for sentence in doc.sents]
        else:
            sentences = re.split(r"(?<=[.!?;])\s+|\n+", text)
        return [
            part.strip() for sentence in sentences
            for part in re.split(r"\s*,?\s*\b(?:so|therefore|thus|but|however)\b\s*,?\s*", sentence, flags=re.I)
            if part.strip()
        ]

    def analyze_conclusion_clauses(self, student_text: str, expected_decision: str, expected_direction: str) -> dict:
        text = student_text.lower().replace("₀", "0").replace("≠", "!=")
        text = text.replace("p̂", "phat").replace("x̄", "xbar")
        clauses = self._clauses(text)
        evidence = [clause for clause in clauses if re.search(r"\bevidence\b", clause)]
        negative = re.compile(
            r"\b(?:not|no|insufficient|lack(?:s|ing)?|without|fail(?:s|ed)?|cannot|\w+n['’]t)\b"
            r"(?:\s+\w+){0,4}\s+evidence\b|\bevidence\b[^.;]{0,30}\b(?:is|are)\s+not\b"
        )
        positive = re.compile(r"\b(?:convincing|sufficient|strong|enough)\b[^.;]{0,30}\bevidence\b")
        has_negative = any(negative.search(clause) for clause in evidence)
        has_positive = any(positive.search(clause) and not negative.search(clause) for clause in evidence)
        negative_decision = r"\b(?:fail(?:ed|s)?\s+to|do(?:es)?\s+not|don't|cannot|can't)\s+reject\b"
        fail_decision = bool(re.search(negative_decision, text))
        reject_decision = bool(re.search(
            r"\breject(?:ed|s)?\b", re.sub(negative_decision, "", text)
        ))
        diagnostics = []
        if reject_decision and fail_decision:
            diagnostics.append("The conclusion gives conflicting decisions about H0.")
        if (reject_decision and has_negative) or (fail_decision and has_positive):
            diagnostics.append(
                "Your decision conflicts with your evidence wording: rejecting H0 means convincing evidence; "
                "failing to reject means not convincing evidence."
            )
        expected_reject = expected_decision == "reject"
        if expected_decision and ((expected_reject and (not reject_decision or fail_decision)) or
                                  (not expected_reject and (not fail_decision or reject_decision))):
            diagnostics.append("The decision does not agree with your P-value and significance level.")
        if expected_decision and ((expected_reject and (not has_positive or has_negative)) or
                                  (not expected_reject and (not has_negative or has_positive))):
            if not diagnostics:
                diagnostics.append("The evidence wording does not agree with the decision.")

        claim = " ".join(re.split(r"\bevidence\b", clause, maxsplit=1)[-1] for clause in evidence)
        if expected_direction in ("<", ">"):
            claim = re.sub(
                r"\b(?:not|no|isn't|aren't)\s+(?:any\s+)?"
                r"(?:less|lower|fewer|smaller|negative|greater|higher|more|larger|positive)\b",
                "", claim,
            )
        direction_patterns = {
            "<": r"\b(?:less|lower|fewer|smaller|negative)\b|(?<![<>=!])<(?![=])",
            ">": r"\b(?:greater|higher|more|larger|positive)\b|(?<![<>=!])>(?![=])",
            "!=": r"\b(?:differ\w*|not\s+equal|not\s+the\s+same)\b|!=",
        }
        direction_ok = not expected_direction or (
            expected_direction in direction_patterns and bool(re.search(direction_patterns[expected_direction], claim))
        )
        if not direction_ok:
            diagnostics.append("The contextual claim should match the direction of the alternative hypothesis.")
        fatal = []
        if re.search(r"\b(?:prove|proves|proved|proven)\b", text):
            fatal.append("A statistical test does not prove a hypothesis.")
        if has_accept_null_misconception(text):
            fatal.append("Failing to reject H0 is not the same as accepting it.")
        if re.search(r"\b\d+(?:\.\d+)?\s*%\s*(?:probability|chance)\b", text) or (
            re.search(r"\b(?:probability|chance)\b", text)
            and re.search(r"\binterval\b", text)
        ):
            fatal.append("A confidence interval does not give the probability that the fixed population parameter is in this interval.")
        if re.search(
            r"\b(?:captures?|contains?|includes?)\b[^.;]{0,100}"
            r"\b(?:sample\s+(?:proportion|percentage|rate|mean|average|statistic)|phat|xbar)\b"
            r"|\b(?:sample\s+(?:proportion|percentage|rate|mean|average|statistic)|phat|xbar)\b"
            r"[^.;]{0,50}\b(?:is|lies|falls)\s+(?:in|inside|within)\b[^.;]{0,30}\binterval\b",
            text,
        ):
            fatal.append("Confidence intervals estimate the population parameter, not the sample statistic.")
        if expected_decision and re.search(
            r"\b(?:sample\s+(?:proportion|percentage|rate|mean|average|statistic)|phat|xbar)\b",
            claim,
        ):
            fatal.append("The conclusion must address the population parameter, not the sample statistic.")
        diagnostics.extend(fatal)
        return {
            "passed": not diagnostics,
            "decision_ok": not expected_decision or (
                reject_decision and not fail_decision if expected_reject
                else fail_decision and not reject_decision
            ),
            "evidence_ok": not expected_decision or (has_positive and not has_negative if expected_reject else has_negative and not has_positive),
            "direction_ok": direction_ok,
            "fatal": bool(fatal),
            "feedback": " ".join(diagnostics),
        }

    def analyze_parameter_attachment(self, student_text: str, expected_symbol: str, parameter_description: str) -> dict:
        text = student_text.lower().replace("p̂", "phat").replace("x̄", "xbar")
        text = text.replace("μ", "mu").replace("β", "beta")
        sample_claim = bool(re.search(
            r"\b(?:sample\s+(?:proportions?|percentages?|rates?|means?|averages?|differences?|slope|statistic)"
            r"|phat|xbar)\b", text
        ))
        population_claim = bool(re.search(
            r"\b(?:true|population|long[- ]run|all)\b"
            r"(?:\s+[\w-]+){0,8}\s+(?:proportions?|percentages?|rates?|means?|averages?|differences?|slope|parameter)\b"
            r"|\b(?:proportions?|percentages?|rates?|means?|averages?|differences?|slope|parameter)\b"
            r"[^.;]{0,50}\b(?:population|all)\b",
            text,
        ))
        symbol = expected_symbol.lower().replace("μ", "mu").replace("β", "beta")
        if symbol.startswith("p"):
            quantity = r"\b(?:proportions?|percentages?|percent|rates?)\b"
        elif symbol.startswith("mu"):
            quantity = r"\b(?:means?|averages?)\b"
        elif symbol.startswith("beta"):
            quantity = r"\b(?:slope|regression\s+line)\b"
        else:
            quantity = ""
        if quantity and not re.search(quantity, text):
            population_claim = False
        if not population_claim and re.search(
            r"\b(?:proportion|percentage|rate|mean|average|difference|slope)\b"
            r"[^.;]{0,60}\b(?:this|the|our)\s+sample\b", text,
        ):
            sample_claim = True
        generic = {
            "population", "proportion", "mean", "difference", "slope", "parameter",
            "regression", "line", "paired", "group", "one", "two",
        }
        scenario = set(_tokens(parameter_description)) - generic
        context_match = not scenario or bool(scenario & set(_tokens(student_text)))
        # A sample modifier on the parameter is not repaired by a later random-sample condition.
        passed = population_claim and context_match and not sample_claim
        return {
            "passed": passed,
            "sample_claim": sample_claim,
            "population_claim": population_claim,
            "context_match": context_match,
            "feedback": "" if passed else (
                "Define the population parameter, not a sample statistic."
                if sample_claim else "Identify the quantity as a population parameter in context."
            ),
        }


@lru_cache(maxsize=1)
def get_semantic_rubric_scorer() -> SemanticRubricScorer:
    return SemanticRubricScorer()
