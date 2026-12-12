import pytest
from app.error_classification import classify_error, recommendation_for


@pytest.mark.parametrize(("work", "work_type", "prompt", "expected"), [
    ("Не помню формулу дискриминанта", "steps", "Решите квадратное уравнение", "theoretical"),
    ("D = b^2 + 4ac", "steps", "Найдите корень квадратного уравнения", "conceptual"),
    ("25 - 24 = 2", "steps", "Найдите дискриминант", "computational"),
    ("for i in range(1, 5):\n    print(i)", "code", "Сколько раз выполнится for i in range(5)?", "algorithmic"),
    ("Не заметил минус в условии", "steps", "Решите уравнение", "inattention"),
    ("Не помню таблицу умножения", "steps", "Вычислите произведение", "prerequisite_gap"),
    ("Получил число 8", "steps", "Найдите корень уравнения", "undetermined"),
])
def test_error_category_requires_matching_evidence(work, work_type, prompt, expected):
    analysis = classify_error(prompt=prompt, response="wrong", expected="right", work=work, work_type=work_type)
    assert analysis.error_type == expected
    assert 0 <= analysis.confidence <= 1
    assert analysis.evidence
    assert analysis.needs_follow_up is (expected in {"undetermined", "inattention"})


def test_empty_work_is_not_treated_as_evidence():
    analysis = classify_error(prompt="Вычислите", response="0", expected="1", work="  ", work_type="steps")
    assert analysis.error_type == "undetermined"
    assert analysis.confidence == 0
    assert analysis.needs_follow_up
    assert analysis.follow_up_prompt


@pytest.mark.parametrize(("kind", "expected_phrase"), [
    ("theoretical", "Повторите формулу"),
    ("conceptual", "Разберите смысл"),
    ("computational", "вычисления по шагам"),
    ("algorithmic", "порядок команд"),
    ("inattention", "проверьте знаки"),
    ("prerequisite_gap", "базовым действиям"),
    ("undetermined", "Причина пока не установлена"),
])
def test_recommendation_matches_diagnosed_category(kind, expected_phrase):
    message = recommendation_for(kind, "Проверяемый навык", "Тема")
    assert expected_phrase.casefold() in message.casefold()
    assert "Проверяемый навык" in message
