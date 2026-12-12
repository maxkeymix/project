import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient
import app.database as database
import app.main as main
from app import models
from app.main import app
from app.database import Base
from app.seed import CONTENT
from app.formula_content import FORMULA_CONTENT

DISCRIMINANT_SKILL = CONTENT[0][4][0][0]


@pytest.fixture
def client(tmp_path, monkeypatch):
    test_engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})
    test_sessions = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=test_engine)
    monkeypatch.setattr(main, "SessionLocal", test_sessions)
    monkeypatch.setattr(database, "SessionLocal", test_sessions)
    with TestClient(app) as test_client:
        yield test_client
    test_engine.dispose()


def bank_for(slug):
    content = next(item for item in CONTENT if item[0] == slug)
    return {question[2]: question[3] for question in content[4]}


def correct_answers(slug, questions):
    bank = {question[2]: question[3]
            for content in [*CONTENT, *FORMULA_CONTENT] if content[0] == slug
            for question in content[4]}
    return [{"question_id": question["id"],
             "response": bank[question["prompt"]],
             "solution_text": "Показал правило и промежуточные вычисления.",
             "elapsed_seconds": 20} for question in questions]


def start_topic(client, slug, topic_index=0):
    subject = next(item for item in client.get("/api/subjects").json() if item["slug"] == slug)
    return client.post(f"/api/sessions?topic_id={subject['topics'][topic_index]['id']}").json()


def test_complete_diagnostic_for_all_three_subjects(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    subjects = {item["slug"]: item for item in client.get("/api/subjects").json()}
    assert set(subjects) == {"math", "physics", "informatics"}
    for slug in subjects:
        opened = start_topic(client, slug)
        result = client.post(f"/api/sessions/{opened['session_id']}/submit",
                             json={"answers": correct_answers(slug, opened["questions"])})
        assert result.status_code == 200
        assert result.json()["correct"] == result.json()["total"] == len(opened["questions"])
        assert all(item["is_correct"] for item in result.json()["items"])


def test_progress_counts_only_successfully_completed_sessions_once(client):
    assert client.get("/api/progress").json()["completed_sessions"] == 0

    opened = start_topic(client, "math")
    assert client.get("/api/progress").json()["completed_sessions"] == 0

    response = client.post(f"/api/sessions/{opened['session_id']}/submit",
                           json={"answers": correct_answers("math", opened["questions"])})
    assert response.status_code == 200
    assert client.get("/api/progress").json()["completed_sessions"] == 1

    repeated_submit = client.post(f"/api/sessions/{opened['session_id']}/submit",
                                  json={"answers": correct_answers("math", opened["questions"])})
    assert repeated_submit.status_code == 409
    assert client.get("/api/progress").json()["completed_sessions"] == 1


def test_unfinished_sessions_do_not_increment_progress_and_seed_creates_no_sessions(client):
    assert client.get("/api/progress").json()["completed_sessions"] == 0
    start_topic(client, "math")
    start_topic(client, "physics")
    assert client.get("/api/progress").json()["completed_sessions"] == 0

    with database.SessionLocal() as db:
        main.seed_database(db)
        assert db.query(models.LearningSession).filter(models.LearningSession.completed_at.is_not(None)).count() == 0


def test_seed_preserves_existing_completed_sessions(client):
    with database.SessionLocal() as db:
        topic = db.query(models.Topic).first()
        existing = models.LearningSession(user_id=1, topic_id=topic.id,
                                         completed_at=models.now_utc(), question_ids_json="[]")
        db.add(existing)
        db.commit()
        session_id = existing.id

    assert client.get("/api/progress").json()["completed_sessions"] == 1
    with database.SessionLocal() as db:
        main.seed_database(db)
        assert db.query(models.LearningSession).filter_by(id=session_id).one().completed_at is not None
    assert client.get("/api/progress").json()["completed_sessions"] == 1


def test_task_time_is_saved_and_estimates_adapt_gradually_by_difficulty(client):
    opened = start_topic(client, "math")
    assert all(question["estimated_seconds"] == 600 for question in opened["questions"])
    started_at = datetime.now(timezone.utc) - timedelta(seconds=30)
    answers = correct_answers("math", opened["questions"])
    for answer in answers:
        answer["started_at"] = started_at.isoformat()
        answer["elapsed_seconds"] = 30
    client.post(f"/api/sessions/{opened['session_id']}/submit", json={"answers": answers}).raise_for_status()

    with database.SessionLocal() as db:
        stored = db.query(models.Answer).filter_by(session_id=opened["session_id"]).first()
        assert stored.started_at is not None
        assert stored.completed_at is not None
        assert stored.elapsed_seconds == 30
        easier = db.query(models.Question).filter(models.Question.difficulty == 1).first()
        harder = db.query(models.Question).filter(models.Question.difficulty == 3).first()
        assert main._estimated_seconds(db, 1, easier) < 600
        assert main._estimated_seconds(db, 1, harder) == 1200


def test_topic_offers_one_checked_question_per_competency(client):
    subjects = {item["slug"]: item for item in client.get("/api/subjects").json()}
    expected_skill_counts = {"math": 3, "physics": 3, "informatics": 5}
    for slug, expected in expected_skill_counts.items():
        opened = start_topic(client, slug)
        assert len(opened["questions"]) == expected
        assert len({question["skill_id"] for question in opened["questions"]}) == expected
        assert subjects[slug]["topics"][0]["question_count"] >= expected


def test_all_checked_variants_are_reachable_and_have_correct_keys(client):
    for slug in ("math", "physics", "informatics"):
        seen = set()
        for _ in range(3):
            opened = start_topic(client, slug)
            seen.update(question["prompt"] for question in opened["questions"])
            result = client.post(f"/api/sessions/{opened['session_id']}/submit",
                                 json={"answers": correct_answers(slug, opened["questions"])})
            assert result.status_code == 200
            assert result.json()["correct"] == result.json()["total"]
        assert seen == set(bank_for(slug))


def test_shortcut_formula_bank_covers_seven_independent_skills_and_levels(client):
    formulas = next(item for item in client.get("/api/subjects").json() if item["slug"] == "math")["topics"][1]
    assert formulas["title"] == "Формулы сокращённого умножения"
    with database.SessionLocal() as db:
        topic = db.query(models.Topic).filter_by(id=formulas["id"]).one()
        skills = {skill.title: skill.questions for skill in topic.skills}
    expected = {"Квадрат суммы", "Квадрат разности", "Разность квадратов", "Куб суммы",
                "Куб разности", "Сумма кубов", "Разность кубов"}
    assert set(skills) == expected
    for questions in skills.values():
        active = [question for question in questions if question.active]
        assert len(active) >= 4
        assert {question.difficulty for question in active} == {1, 2, 3}


def test_shortcut_formula_variants_have_valid_answers_and_are_reachable(client):
    expected_prompts = {question[2] for item in FORMULA_CONTENT for question in item[4]}
    seen = set()
    for _ in range(4):
        opened = start_topic(client, "math", topic_index=1)
        assert len(opened["questions"]) == 7
        seen.update(question["prompt"] for question in opened["questions"])
        response = client.post(f"/api/sessions/{opened['session_id']}/submit",
                               json={"answers": correct_answers("math", opened["questions"])})
        assert response.status_code == 200
        assert response.json()["correct"] == response.json()["total"]
    assert seen == expected_prompts


def test_recent_skill_gap_adds_targeted_questions_without_exceeding_limit(client):
    opened = start_topic(client, "math")
    answers = correct_answers("math", opened["questions"])
    discriminant = next(question for question in opened["questions"]
                        if question["skill"] == DISCRIMINANT_SKILL)
    next(answer for answer in answers if answer["question_id"] == discriminant["id"])["response"] = "wrong"
    client.post(f"/api/sessions/{opened['session_id']}/submit", json={"answers": answers}).raise_for_status()

    follow_up = start_topic(client, "math")
    focused = [question for question in follow_up["questions"] if question["skill_id"] == discriminant["skill_id"]]
    assert len(follow_up["questions"]) <= 15
    assert len(focused) > 1
    assert len({question["prompt"] for question in focused}) == len(focused)


def test_fifteen_question_cap_reports_competencies_without_enough_evidence(client):
    with database.SessionLocal() as db:
        topic = db.query(models.Topic).join(models.Subject).filter(models.Subject.slug == "math").first()
        for index in range(15):
            skill = models.Skill(topic_id=topic.id, title=f"Extra skill {index}")
            db.add(skill)
            db.flush()
            db.add(models.Question(skill_id=skill.id, prompt=f"Extra diagnostic {index}", answer="1",
                                   solution="1", explanation="Direct check.", options_json="[]",
                                   difficulty=1, answer_type="number", work_type="steps", active=True))
        db.commit()

    opened = start_topic(client, "math")
    assert len(opened["questions"]) == 15
    result = client.post(f"/api/sessions/{opened['session_id']}/submit",
                         json={"answers": [{"question_id": question["id"], "response": "1"}
                                           for question in opened["questions"]]}).json()
    assert len(result["items"]) == 15
    assert len(result["insufficient_evidence"]) == 18


def test_correct_questions_wait_for_review_interval_and_wrong_can_return_early(client):
    for _ in range(3):
        opened = start_topic(client, "math")
        client.post(f"/api/sessions/{opened['session_id']}/submit",
                    json={"answers": correct_answers("math", opened["questions"])}).raise_for_status()
    assert client.post(f"/api/sessions?topic_id={next(item for item in client.get('/api/subjects').json() if item['slug'] == 'math')['topics'][0]['id']}").status_code == 422

    formula_topic_id = next(item for item in client.get("/api/subjects").json() if item["slug"] == "math")["topics"][1]["id"]
    for _ in range(4):
        opened = client.post(f"/api/sessions?topic_id={formula_topic_id}").json()
        client.post(f"/api/sessions/{opened['session_id']}/submit",
                    json={"answers": correct_answers("math", opened["questions"])}).raise_for_status()
    reviewed = start_topic(client, "math")
    assert reviewed["questions"]


def test_submission_persists_work_and_classifies_only_supported_calculation_evidence(client):
    opened = start_topic(client, "math")
    answers = correct_answers("math", opened["questions"])
    target = next(question for question in opened["questions"] if question["skill"] == DISCRIMINANT_SKILL)
    entry = next(answer for answer in answers if answer["question_id"] == target["id"])
    entry.update(response="1", solution_text="25 - 24 = 2; D = 1")
    result = client.post(f"/api/sessions/{opened['session_id']}/submit", json={"answers": answers}).json()
    diagnosed = next(item for item in result["items"] if item["question_id"] == target["id"])
    assert diagnosed["error_type"] == "computational"
    with database.SessionLocal() as db:
        stored = db.query(models.Answer).filter_by(session_id=opened["session_id"], question_id=target["id"]).one()
    assert stored.solution_text == "25 - 24 = 2; D = 1"
    assert stored.error_confidence >= 0.7


def test_programming_code_is_sent_and_saved(client):
    opened = start_topic(client, "informatics")
    answers = correct_answers("informatics", opened["questions"])
    code_question = next(question for question in opened["questions"] if question["work_type"] == "code")
    code_answer = next(answer for answer in answers if answer["question_id"] == code_question["id"])
    code_answer["solution_text"] = "x = 3\nx = x * 2 + 1"
    client.post(f"/api/sessions/{opened['session_id']}/submit", json={"answers": answers}).raise_for_status()
    with database.SessionLocal() as db:
        stored = db.query(models.Answer).filter_by(session_id=opened["session_id"], question_id=code_question["id"]).one()
    assert stored.solution_text == "x = 3\nx = x * 2 + 1"


def test_blank_work_stays_undetermined_and_offers_an_unseen_follow_up(client):
    opened = start_topic(client, "math")
    answers = [{"question_id": question["id"], "response": "wrong", "solution_text": ""}
               for question in opened["questions"]]
    result = client.post(f"/api/sessions/{opened['session_id']}/submit", json={"answers": answers}).json()
    assert all(item["error_type"] == "undetermined" for item in result["items"])
    assert all(item["needs_follow_up"] for item in result["items"])
    assert all(item.get("additional_diagnostic") for item in result["items"])
    next_opened = start_topic(client, "math")
    next_ids = {question["id"] for question in next_opened["questions"]}
    assert all(item["additional_diagnostic"]["question_id"] in next_ids for item in result["items"])
    with database.SessionLocal() as db:
        stored = db.query(models.Answer).filter_by(session_id=opened["session_id"]).all()
        recommendations = db.query(models.Recommendation).filter_by(user_id=1).all()
    assert all(answer.error_type == "undetermined" and answer.needs_follow_up for answer in stored)
    assert len(recommendations) == len(opened["questions"])
    assert all("Причина пока не установлена" in item.message for item in recommendations)


def test_one_diagnostic_does_not_report_full_mastery(client):
    opened = start_topic(client, "math")
    result = client.post(f"/api/sessions/{opened['session_id']}/submit",
                         json={"answers": correct_answers("math", opened["questions"])}).json()
    assert result["raw_accuracy"] == 1
    assert result["mastery"] <= 1 / 3
    assert result["status"] == "recheck"
    assert all(skill["independent_evidence"] == 1 for skill in result["skills"])


def test_unique_variants_increase_evidence_but_repeats_do_not(client):
    seen_discriminant = []
    for _ in range(3):
        opened = start_topic(client, "math")
        question = next(question for question in opened["questions"]
                        if question["skill"] == DISCRIMINANT_SKILL)
        seen_discriminant.append(question["id"])
        result = client.post(f"/api/sessions/{opened['session_id']}/submit",
            json={"answers": correct_answers("math", opened["questions"])}).json()
    assert len(set(seen_discriminant)) == 3
    math = next(item for item in client.get("/api/subjects").json() if item["slug"] == "math")
    assert client.post(f"/api/sessions?topic_id={math['topics'][0]['id']}").status_code == 422
    for _ in range(4):
        opened = start_topic(client, "math", topic_index=1)
        client.post(f"/api/sessions/{opened['session_id']}/submit",
                    json={"answers": correct_answers("math", opened["questions"])}).raise_for_status()
    reviewed = start_topic(client, "math")
    reviewed_question = next(question for question in reviewed["questions"]
                             if question["skill"] == DISCRIMINANT_SKILL)
    assert reviewed_question["id"] == seen_discriminant[0]
    result = client.post(f"/api/sessions/{reviewed['session_id']}/submit",
                         json={"answers": correct_answers("math", reviewed["questions"])}).json()
    discriminant_state = next(skill for skill in result["skills"]
                              if skill["skill"] == DISCRIMINANT_SKILL)
    assert discriminant_state["independent_evidence"] == 3
    assert discriminant_state["attempts"] == 4
    assert discriminant_state["status"] == "mastered"


def test_mastery_weights_harder_independent_questions_more(client):
    for attempt in range(3):
        opened = start_topic(client, "math")
        answers = correct_answers("math", opened["questions"])
        if attempt > 0:
            target = next(question for question in opened["questions"]
                          if question["skill"] == DISCRIMINANT_SKILL)
            next(answer for answer in answers if answer["question_id"] == target["id"])["response"] = "wrong"
        result = client.post(f"/api/sessions/{opened['session_id']}/submit", json={"answers": answers}).json()
    state = next(skill for skill in result["skills"] if skill["skill"] == DISCRIMINANT_SKILL)
    # Один верный ответ веса 1 и два неверных ответа весов 1 и 2: 1 / (1+1+2).
    assert state["raw_accuracy"] == 0.25
    assert state["mastery"] == 0.25


def test_incomplete_submission_is_rejected(client):
    opened = start_topic(client, "math")
    result = client.post(f"/api/sessions/{opened['session_id']}/submit", json={"answers": []})
    assert result.status_code == 422
