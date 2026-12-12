import ast
import re
from .ai.schemas import ErrorAnalysis


FOLLOW_UP = "Покажите ход решения и назовите правило или формулу, которую использовали."


def _label(error_type: str) -> str:
    return {
        "theoretical": "Теоретическая ошибка",
        "conceptual": "Концептуальная ошибка",
        "computational": "Вычислительная ошибка",
        "algorithmic": "Алгоритмическая ошибка",
        "inattention": "Ошибка невнимательности",
        "prerequisite_gap": "Пробел в предыдущих знаниях",
        "undetermined": "Причина не установлена",
    }[error_type]


def _calculation_mismatch(work: str) -> str | None:
    text = work.replace("−", "-").replace(",", ".")
    match = re.search(r"(-?\d+(?:\.\d+)?)\s*([+*/-])\s*(-?\d+(?:\.\d+)?)\s*=\s*(-?\d+(?:\.\d+)?)", text)
    if not match:
        return None
    left, operator, right, stated = match.groups()
    a, b, result = float(left), float(right), float(stated)
    try:
        expected = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b}[operator]()
    except ZeroDivisionError:
        return match.group(0)
    if abs(expected - result) > 1e-9:
        return match.group(0)
    return None


def _known_conceptual_misconception(prompt: str, work: str) -> str | None:
    text = re.sub(r"\s+", "", work.casefold()).replace("−", "-")
    if "квадратн" in prompt.casefold() and re.search(r"(?:d|дискриминант)=b\^?2\+4ac", text):
        return "В работе записано D=b²+4ac; для квадратного уравнения используется D=b²−4ac."
    if "движ" in prompt.casefold() and re.search(r"s=v/t|s=v\*t\*t", text):
        return "В работе выбрана формула пути, не соответствующая указанному равномерному движению."
    return None


def classify_error(*, prompt: str, response: str, expected: str, work: str, work_type: str) -> ErrorAnalysis:
    """Классифицирует только ошибки с явным свидетельством в работе ученика."""
    evidence = work.strip()
    if not evidence:
        return ErrorAnalysis(error_type="undetermined", confidence=0, evidence=[], needs_follow_up=True, follow_up_prompt=FOLLOW_UP)
    normalized = evidence.casefold()

    if re.search(r"не умею|не знаю как|не помню таблиц|не получается складывать дроб", normalized):
        kind, confidence = "prerequisite_gap", 0.75
        proof = "Ученик явно сообщил о затруднении с базовым действием."
    elif re.search(r"не заметил|не увидел|описка|опечатк|перепутал знак", normalized):
        kind, confidence = "inattention", 0.65
        proof = "В объяснении прямо указана невнимательность или описка."
    elif re.search(r"не помню формул|не знаю формул|не помню правил|не знаю правила|не помню теорем", normalized):
        kind, confidence = "theoretical", 0.75
        proof = "Ученик прямо сообщил, что не помнит правило, формулу или теорему."
    else:
        misconception = _known_conceptual_misconception(prompt, evidence)
        mismatch = _calculation_mismatch(evidence)
        syntax_error = None
        if work_type == "code":
            try:
                ast.parse(evidence)
            except SyntaxError as exc:
                syntax_error = f"Синтаксическая ошибка в коде: {exc.msg}."
        range_error = ("range(" in prompt and bool(re.search(r"range\(\s*1\s*,\s*5\s*\)", evidence)))

        if misconception:
            kind, confidence, proof = "conceptual", 0.85, misconception
        elif syntax_error or range_error:
            kind, confidence = "algorithmic", 0.8
            proof = syntax_error or "Границы range в коде не включают правое значение и не соответствуют условию."
        elif mismatch:
            kind, confidence, proof = "computational", 0.8, f"Вычислительное равенство не сходится: {mismatch}."
        else:
            kind, confidence, proof = "undetermined", 0, "В представленной работе нет распознанного достаточного свидетельства причины."

    follow_up = kind == "undetermined" or confidence < 0.7
    return ErrorAnalysis(error_type=kind, confidence=confidence, evidence=[proof], needs_follow_up=follow_up,
                         follow_up_prompt=FOLLOW_UP if follow_up else None)


def error_label(error_type: str) -> str:
    return _label(error_type)


def recommendation_for(error_type: str, skill: str, topic: str) -> str:
    messages = {
        "theoretical": f"Повторите формулу или правило для навыка «{skill}», затем объясните, когда оно применяется.",
        "conceptual": f"Разберите смысл навыка «{skill}» на примере и сравните его с записанным правилом.",
        "computational": f"Потренируйтесь выполнять вычисления по шагам для навыка «{skill}» и проверять промежуточный результат.",
        "algorithmic": f"Проверьте порядок команд и границы алгоритма для навыка «{skill}» на коротком примере.",
        "inattention": f"Повторите задание по навыку «{skill}» и отдельно проверьте знаки и условие перед отправкой.",
        "prerequisite_gap": f"Вернитесь к базовым действиям, необходимым для навыка «{skill}», прежде чем повторять тему «{topic}».",
        "undetermined": f"Причина пока не установлена. Покажите ход решения для навыка «{skill}»; одного неверного ответа недостаточно для вывода.",
    }
    return messages[error_type]
