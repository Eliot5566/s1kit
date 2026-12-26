"""Load a test suite: providers, questions and cases with expected answers."""

from dataclasses import dataclass, field

import yaml

from .providers import from_config


@dataclass
class Case:
    state: object
    expect: dict
    id: str = ""


@dataclass
class Suite:
    questions: dict
    cases: list
    providers: list = field(default_factory=list)


class SuiteError(ValueError):
    """The suite could not be read or contains an invalid question or case."""


def _validate_question(path, qid, question):
    where = f"{path}: question {qid!r}"
    if not isinstance(question, dict):
        raise SuiteError(f"{where}: expected a mapping")
    kind = question.get("type")
    if kind not in ("choice", "score", "noul"):
        raise SuiteError(f"{where}: unknown question type {kind!r}; use choice, score or noul")
    criteria = question.get("criteria")
    if kind == "score" and (not isinstance(criteria, list) or not criteria):
        raise SuiteError(f"{where}: score criteria must be a non-empty list")
    if kind == "choice" and (not isinstance(criteria, (dict, list)) or not criteria):
        raise SuiteError(f"{where}: choice criteria must be a non-empty mapping or list")
    if kind == "choice" and isinstance(criteria, list) and any(isinstance(o, (dict, list, set)) for o in criteria):
        raise SuiteError(f"{where}: choice criteria must contain option names")


def _validate_expected(where, qid, question, expected):
    kind = question["type"]
    if kind == "choice" and str(expected) not in map(str, question["criteria"]):
        raise SuiteError(f"{where}: invalid choice for {qid!r}; use an option in its criteria")
    if kind == "score":
        levels = question["criteria"]
        if isinstance(expected, int) and not isinstance(expected, bool):
            valid = 0 <= expected < len(levels)
        else:
            valid = str(expected) in map(str, levels)
        if not valid:
            raise SuiteError(f"{where}: invalid score for {qid!r}; use a level index or label")
    if kind == "noul" and str(expected).strip().lower() not in ("true", "false", "yes", "no", "y", "n", "1", "0"):
        raise SuiteError(f"{where}: invalid noul answer for {qid!r}; use true or false")


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
    except (OSError, UnicodeError) as error:
        raise SuiteError(f"{path}: could not read suite: {error}") from error
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f"{path}:{mark.line + 1}:{mark.column + 1}" if mark else str(path)
        raise SuiteError(f"{where}: invalid YAML") from error
    if not isinstance(raw, dict):
        raise SuiteError(f"{path}: expected a mapping with questions and cases")
    questions = raw.get("questions")
    if not isinstance(questions, dict):
        raise SuiteError(f"{path}: questions must be a mapping")
    for qid, question in questions.items():
        _validate_question(path, qid, question)

    raw_cases = raw.get("cases")
    if not isinstance(raw_cases, list):
        raise SuiteError(f"{path}: cases must be a list")
    cases = []
    for i, c in enumerate(raw_cases, 1):
        where = f"{path}: case {i}"
        if not isinstance(c, dict) or "state" not in c or not isinstance(c.get("expect"), dict):
            raise SuiteError(f"{where}: expected a state and an expect mapping")
        for qid, expected in c["expect"].items():
            if qid not in questions:
                raise SuiteError(f"{where}: expects unknown question {qid!r}")
            _validate_expected(where, qid, questions[qid], expected)
        cases.append(Case(state=c["state"], expect=c["expect"], id=str(c.get("id", i))))
    providers = [from_config(p) for p in raw.get("providers", [{"type": "keyword"}])]
    return Suite(questions=questions, cases=cases, providers=providers)
