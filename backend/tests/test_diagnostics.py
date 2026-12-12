from app.diagnostics import check_answer, status_for


def test_numeric_answers_allow_decimal_comma_and_minus_variants():
    assert check_answer(" 2,0 ", "2")
    assert check_answer("−2", "-2.0")


def test_text_answers_are_trimmed_and_case_insensitive():
    assert check_answer("  RANGE ", "range")
    assert not check_answer("4", "5")


def test_mastery_needs_multiple_attempts_to_become_mastered():
    assert status_for(1.0, 1) == "recheck"
    assert status_for(0.8, 3) == "mastered"
    assert status_for(0.5, 3) == "partial"
    assert status_for(0.2, 3) == "not_mastered"
