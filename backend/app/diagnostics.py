import re
from decimal import Decimal, InvalidOperation


def normalize_answer(value: str) -> str:
    return re.sub(r"\s+", "", value.strip().replace("−", "-").replace(",", ".")).casefold()


def check_answer(response: str, expected: str) -> bool:
    actual, target = normalize_answer(response), normalize_answer(expected)
    try:
        return Decimal(actual) == Decimal(target)
    except InvalidOperation:
        return actual == target


def status_for(mastery: float, independent_evidence: int) -> str:
    if independent_evidence == 0:
        return "unchecked"
    if independent_evidence < 3:
        return "recheck"
    if mastery >= 0.8:
        return "mastered"
    if mastery >= 0.4:
        return "partial"
    return "not_mastered"
