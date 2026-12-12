import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session, joinedload
from .database import get_db, SessionLocal
from . import models
from .seed import seed_database
from .schemas import SubmitInput
from .diagnostics import check_answer, status_for
from .error_classification import classify_error, error_label, recommendation_for

REVIEW_INTERVAL_COMPLETED_SESSIONS = max(1, int(os.getenv("REVIEW_INTERVAL_COMPLETED_SESSIONS", "4")))
MAX_QUESTIONS_PER_SESSION = 15


@asynccontextmanager
async def lifespan(_app: FastAPI):
    with SessionLocal() as db:
        seed_database(db)
    yield


app = FastAPI(title="Knowledge Gap API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/subjects")
def subjects(db: Session = Depends(get_db)):
    return [{"id": subject.id, "slug": subject.slug, "title": subject.title, "icon": subject.icon,
             "topics": [{"id": topic.id, "title": topic.title, "description": topic.description,
                         "question_count": sum(any(question.active for question in skill.questions) for skill in topic.skills),
                         "question_bank_count": sum(sum(question.active for question in skill.questions) for skill in topic.skills)}
                        for topic in subject.topics]}
            for subject in db.query(models.Subject).options(
                joinedload(models.Subject.topics).joinedload(models.Topic.skills).joinedload(models.Skill.questions)).all()]


@app.post("/api/sessions")
def create_session(topic_id: int, db: Session = Depends(get_db)):
    topic = (db.query(models.Topic).options(joinedload(models.Topic.skills).joinedload(models.Skill.questions))
             .filter_by(id=topic_id).first())
    if not topic:
        raise HTTPException(404, "Ð¢ÐµÐ¼Ð° Ð½Ðµ Ð½Ð°Ð¹Ð´ÐµÐ½Ð°")

    completed_sessions = (db.query(models.LearningSession.id)
                          .filter(models.LearningSession.user_id == 1,
                                  models.LearningSession.completed_at.is_not(None))
                          .order_by(models.LearningSession.completed_at, models.LearningSession.id).all())
    completed_position = {session_id: index + 1 for index, (session_id,) in enumerate(completed_sessions)}
    history_rows = (db.query(models.Answer, models.LearningSession)
                    .join(models.LearningSession, models.Answer.session_id == models.LearningSession.id)
                    .filter(models.LearningSession.user_id == 1,
                            models.LearningSession.completed_at.is_not(None))
                    .order_by(models.LearningSession.completed_at, models.LearningSession.id).all())
    history_by_question: dict[int, list[tuple[models.Answer, models.LearningSession]]] = {}
    for answer, answered_session in history_rows:
        history_by_question.setdefault(answer.question_id, []).append((answer, answered_session))

    candidates_by_skill: dict[int, list[models.Question]] = {}
    outcomes_by_skill: dict[int, list[bool]] = {}
    for answer, _answered_session in history_rows:
        skill_id = answer.question.skill_id
        outcomes_by_skill.setdefault(skill_id, []).append(answer.is_correct)

    for skill in sorted(topic.skills, key=lambda item: item.id):
        bank = sorted((question for question in skill.questions if question.active), key=lambda item: item.id)
        candidates: list[tuple[int, int, models.Question]] = []
        for question in bank:
            attempts = history_by_question.get(question.id, [])
            if not attempts:
                candidates.append((0, question.id, question))
                continue
            last_answer, last_session = attempts[-1]
            completed_since = len(completed_sessions) - completed_position[last_session.id]
            if last_answer.is_correct:
                if completed_since >= REVIEW_INTERVAL_COMPLETED_SESSIONS:
                    candidates.append((2, question.id, question))
            elif completed_since >= 1:
                candidates.append((1, question.id, question))
        candidates.sort(key=lambda candidate: (candidate[0], candidate[1]))
        candidates_by_skill[skill.id] = [candidate[2] for candidate in candidates]

    # Start with one task per competency, then add a short focused round for recent gaps.
    selected_by_skill: dict[int, list[models.Question]] = {}
    for skill in sorted(topic.skills, key=lambda item: item.id):
        available = candidates_by_skill.get(skill.id, [])
        selected_by_skill[skill.id] = available[:1]
        recent_outcomes = outcomes_by_skill.get(skill.id, [])[-3:]
        if recent_outcomes and not all(recent_outcomes):
            selected_by_skill[skill.id].extend(available[1:3])

    selected: list[models.Question] = []
    for offset in range(3):
        for skill in sorted(topic.skills, key=lambda item: item.id):
            tasks = selected_by_skill.get(skill.id, [])
            if offset < len(tasks) and len(selected) < MAX_QUESTIONS_PER_SESSION:
                selected.append(tasks[offset])
    if not selected:
        has_active_bank = any(question.active for skill in topic.skills for question in skill.questions)
        if has_active_bank:
            gap = "\u041f\u043e\u0432\u0442\u043e\u0440\u043d\u0430\u044f \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 \u0431\u0443\u0434\u0435\u0442 \u0434\u043e\u0441\u0442\u0443\u043f\u043d\u0430 \u043f\u043e\u0441\u043b\u0435"
            raise HTTPException(422, f"{gap} {REVIEW_INTERVAL_COMPLETED_SESSIONS} \u0434\u0440\u0443\u0433\u0438\u0445 \u0437\u0430\u0432\u0435\u0440\u0448\u0451\u043d\u043d\u044b\u0445 \u0434\u0438\u0430\u0433\u043d\u043e\u0441\u0442\u0438\u043a.")
        raise HTTPException(422, "No active questions in this topic")

    session = models.LearningSession(user_id=1, topic_id=topic_id,
                                     question_ids_json=json.dumps([question.id for question in selected]))
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"session_id": session.id, "topic": topic.title,
            "questions": [{"id": question.id, "prompt": question.prompt, "difficulty": question.difficulty,
                           "estimated_seconds": _estimated_seconds(db, session.user_id, question),
                           "answer_type": question.answer_type, "work_type": question.work_type,
                           "skill_id": question.skill_id, "skill": question.skill.title} for question in selected]}


def _estimated_seconds(db: Session, user_id: int, question: models.Question) -> int:
    """Use ten minutes as the starting point, scaled by difficulty and gently personalized."""
    baseline = 600 * (1 + max(0, question.difficulty - 1) * 0.5)
    recent = (db.query(models.Answer.elapsed_seconds)
              .join(models.LearningSession, models.Answer.session_id == models.LearningSession.id)
              .join(models.Question, models.Answer.question_id == models.Question.id)
              .filter(models.LearningSession.user_id == user_id,
                      models.LearningSession.completed_at.is_not(None),
                      models.Question.difficulty == question.difficulty,
                      models.Answer.elapsed_seconds > 0)
              .order_by(models.LearningSession.completed_at.desc(), models.Answer.id.desc())
              .limit(20).all())
    if not recent:
        return int(baseline)
    observed_average = sum(seconds for (seconds,) in recent) / len(recent)
    return int(max(120, min(3600, baseline * 0.8 + observed_average * 0.2)))


def _assessment_for_skill(db: Session, user_id: int, skill_id: int) -> models.KnowledgeState:
    records = (db.query(models.Answer, models.Question).join(models.Question, models.Answer.question_id == models.Question.id)
               .join(models.LearningSession, models.Answer.session_id == models.LearningSession.id)
               .filter(models.LearningSession.user_id == user_id, models.Question.skill_id == skill_id,
                       models.Question.active.is_(True)).all())
    by_question: dict[int, list[tuple[bool, int]]] = {}
    for answer, question in records:
        by_question.setdefault(question.id, []).append((answer.is_correct, question.difficulty))
    denominator = sum(weight for evidence in by_question.values() for _, weight in evidence[:1])
    numerator = sum(weight * (sum(correct for correct, _ in evidence) / len(evidence))
                    for evidence in by_question.values() for _, weight in evidence[:1])
    independent = len(by_question)
    raw_accuracy = numerator / denominator if denominator else 0.0
    calibrated_mastery = raw_accuracy * min(independent / 3, 1.0)
    state = db.query(models.KnowledgeState).filter_by(user_id=user_id, skill_id=skill_id).first()
    if state is None:
        state = models.KnowledgeState(user_id=user_id, skill_id=skill_id)
        db.add(state)
    state.raw_accuracy = raw_accuracy
    state.independent_evidence = independent
    state.evidence_weight = float(denominator)
    state.attempts = len(records)
    state.mastery = calibrated_mastery
    state.status = status_for(calibrated_mastery, independent)
    return state


def _next_question_for_skill(db: Session, user_id: int, skill_id: int) -> models.Question | None:
    answered_ids = (db.query(models.Answer.question_id).join(models.LearningSession)
                    .filter(models.LearningSession.user_id == user_id).distinct())
    return (db.query(models.Question).filter(models.Question.skill_id == skill_id, models.Question.active.is_(True),
                                              ~models.Question.id.in_(answered_ids))
            .order_by(models.Question.id).first())


@app.post("/api/sessions/{session_id}/submit")
def submit_session(session_id: int, payload: SubmitInput, db: Session = Depends(get_db)):
    session = db.query(models.LearningSession).filter_by(id=session_id).first()
    if not session or session.completed_at:
        raise HTTPException(404 if not session else 409, "Ð¡ÐµÑÑÐ¸Ñ Ð½Ðµ Ð½Ð°Ð¹Ð´ÐµÐ½Ð° Ð¸Ð»Ð¸ ÑƒÐ¶Ðµ Ð·Ð°Ð²ÐµÑ€ÑˆÐµÐ½Ð°")
    question_ids = json.loads(session.question_ids_json or "[]")
    if not question_ids:
        raise HTTPException(409, "Ð¡ÐµÑÑÐ¸Ñ ÑÐ¾Ð·Ð´Ð°Ð½Ð° Ð´Ð¾ Ð¾Ð±Ð½Ð¾Ð²Ð»ÐµÐ½Ð¸Ñ Ð´Ð¸Ð°Ð³Ð½Ð¾ÑÑ‚Ð¸ÐºÐ¸. ÐÐ°Ñ‡Ð½Ð¸Ñ‚Ðµ Ð½Ð¾Ð²Ñ‹Ð¹ Ñ‚ÐµÑÑ‚.")
    topic = db.query(models.Topic).filter_by(id=session.topic_id).first()
    questions = {question.id: question for question in db.query(models.Question).filter(
        models.Question.id.in_(question_ids), models.Question.active.is_(True)).all()}
    if len(payload.answers) != len(questions) or {answer.question_id for answer in payload.answers} != set(questions):
        raise HTTPException(422, "ÐÑƒÐ¶Ð½Ð¾ Ð¾Ñ‚Ð¿Ñ€Ð°Ð²Ð¸Ñ‚ÑŒ Ð¾Ñ‚Ð²ÐµÑ‚ Ð½Ð° ÐºÐ°Ð¶Ð´Ð¾Ðµ Ð·Ð°Ð´Ð°Ð½Ð¸Ðµ ÑÐµÑÑÐ¸Ð¸ Ñ€Ð¾Ð²Ð½Ð¾ Ð¾Ð´Ð¸Ð½ Ñ€Ð°Ð·")

    result_items = []
    for item in payload.answers:
        question = questions[item.question_id]
        correct = check_answer(item.response, question.answer)
        analysis = None if correct else classify_error(prompt=question.prompt, response=item.response,
            expected=question.answer, work=item.solution_text, work_type=question.work_type)
        finished_at = datetime.now(timezone.utc)
        db.add(models.Answer(session_id=session.id, question_id=question.id, response=item.response,
            solution_text=item.solution_text, is_correct=correct, elapsed_seconds=item.elapsed_seconds,
            started_at=item.started_at or session.started_at, completed_at=finished_at,
            error_type=analysis.error_type if analysis else None,
            error_confidence=analysis.confidence if analysis else 0,
            evidence_json=json.dumps(analysis.evidence, ensure_ascii=False) if analysis else "[]",
            needs_follow_up=analysis.needs_follow_up if analysis else False))
        result_items.append({"question_id": question.id, "prompt": question.prompt, "response": item.response,
            "is_correct": correct, "solution": question.solution, "explanation": question.explanation,
            "skill_id": question.skill_id, "skill": question.skill.title,
            "error_type": analysis.error_type if analysis else None,
            "error_label": error_label(analysis.error_type) if analysis else None,
            "error_confidence": analysis.confidence if analysis else None,
            "evidence": analysis.evidence if analysis else [],
            "needs_follow_up": analysis.needs_follow_up if analysis else False})

    session.completed_at = datetime.now(timezone.utc)
    db.flush()
    skill_ids = {questions[item["question_id"]].skill_id for item in result_items}
    states = {skill_id: _assessment_for_skill(db, session.user_id, skill_id) for skill_id in skill_ids}
    recommendations = []
    recommended_skill_ids = set()
    for item in result_items:
        if item["is_correct"]:
            continue
        question = questions[item["question_id"]]
        message = recommendation_for(item["error_type"], question.skill.title, topic.title)
        if item["needs_follow_up"]:
            next_question = _next_question_for_skill(db, session.user_id, question.skill_id)
            if next_question:
                item["additional_diagnostic"] = {"question_id": next_question.id, "prompt": next_question.prompt}
                message += f" Ð”Ð¾Ð¿Ð¾Ð»Ð½Ð¸Ñ‚ÐµÐ»ÑŒÐ½Ð¾Ðµ Ð·Ð°Ð´Ð°Ð½Ð¸Ðµ: {next_question.prompt}"
            else:
                message += " Ð’ Ð±Ð°Ð½ÐºÐµ Ð¿Ð¾ÐºÐ° Ð½ÐµÑ‚ Ð´Ñ€ÑƒÐ³Ð¾Ð³Ð¾ Ð½ÐµÐ¿Ñ€Ð¾Ð²ÐµÑ€ÐµÐ½Ð½Ð¾Ð³Ð¾ Ð·Ð°Ð´Ð°Ð½Ð¸Ñ ÑÑ‚Ð¾Ð³Ð¾ Ð½Ð°Ð²Ñ‹ÐºÐ°."
        db.add(models.Recommendation(user_id=session.user_id, skill_id=question.skill_id, message=message))
        recommendations.append(message)
        recommended_skill_ids.add(question.skill_id)
    additional_diagnostics = []
    for skill_id, state in states.items():
        if state.independent_evidence >= 3:
            continue
        next_question = _next_question_for_skill(db, session.user_id, skill_id)
        if not next_question:
            continue
        skill = db.get(models.Skill, skill_id)
        additional_diagnostics.append({"skill_id": skill_id, "skill": skill.title,
                                       "question_id": next_question.id, "prompt": next_question.prompt})
        if skill_id not in recommended_skill_ids:
            message = (f"Ð”Ð»Ñ Ð¿Ð¾Ð´Ñ‚Ð²ÐµÑ€Ð¶Ð´ÐµÐ½Ð¸Ñ Ð½Ð°Ð²Ñ‹ÐºÐ° Â«{skill.title}Â» Ð½ÑƒÐ¶Ð½Ð¾ ÐµÑ‰Ñ‘ Ð½ÐµÐ·Ð°Ð²Ð¸ÑÐ¸Ð¼Ð¾Ðµ Ð·Ð°Ð´Ð°Ð½Ð¸Ðµ. "
                       f"Ð¡Ð»ÐµÐ´ÑƒÑŽÑ‰ÐµÐµ Ð·Ð°Ð´Ð°Ð½Ð¸Ðµ: {next_question.prompt}")
            db.add(models.Recommendation(user_id=session.user_id, skill_id=skill_id, message=message))
            recommendations.append(message)
    db.commit()

    if not recommendations:
        recommendations = ["ÐžÑ‚Ð²ÐµÑ‚Ñ‹ Ð¿Ñ€Ð¾Ð²ÐµÑ€ÐµÐ½Ñ‹. ÐŸÑ€Ð¾Ð´Ð¾Ð»Ð¶Ð°Ð¹Ñ‚Ðµ Ð´Ð¸Ð°Ð³Ð½Ð¾ÑÑ‚Ð¸ÐºÑƒ Ð¿Ð¾ Ð½Ð¾Ð²Ñ‹Ð¼ Ð·Ð°Ð´Ð°Ð½Ð¸ÑÐ¼, Ñ‡Ñ‚Ð¾Ð±Ñ‹ ÑÐ¾Ð±Ñ€Ð°Ñ‚ÑŒ Ð½ÐµÐ·Ð°Ð²Ð¸ÑÐ¸Ð¼Ñ‹Ðµ ÑÐ²Ð¸Ð´ÐµÑ‚ÐµÐ»ÑŒÑÑ‚Ð²Ð°."]
    skill_results = []
    for skill_id, state in states.items():
        skill = db.get(models.Skill, skill_id)
        skill_results.append({"skill_id": skill_id, "skill": skill.title, "raw_accuracy": round(state.raw_accuracy, 3),
            "mastery": round(state.mastery, 3), "independent_evidence": state.independent_evidence,
            "attempts": state.attempts, "status": state.status})
    overall_mastery = sum(item["mastery"] for item in skill_results) / len(skill_results) if skill_results else 0
    if skill_results and all(item["status"] == "mastered" for item in skill_results):
        overall_status = "mastered"
    elif any(item["status"] == "recheck" for item in skill_results):
        overall_status = "recheck"
    elif any(item["status"] == "not_mastered" for item in skill_results):
        overall_status = "not_mastered"
    else:
        overall_status = "partial"
    insufficient_evidence = ([{"skill_id": skill.id, "skill": skill.title}
                              for skill in topic.skills
                              if skill.id not in states or states[skill.id].independent_evidence < 3]
                             if len(question_ids) >= MAX_QUESTIONS_PER_SESSION else [])
    return {"session_id": session.id, "correct": sum(item["is_correct"] for item in result_items),
        "total": len(result_items), "raw_accuracy": round(sum(item["is_correct"] for item in result_items) / len(result_items), 3),
        "mastery": round(overall_mastery, 3), "status": overall_status,
        "skills": skill_results, "items": result_items, "additional_diagnostics": additional_diagnostics,
        "recommendations": recommendations, "insufficient_evidence": insufficient_evidence}


@app.get("/api/progress")
def progress(db: Session = Depends(get_db)):
    rows = (db.query(models.KnowledgeState, models.Skill, models.Topic, models.Subject)
            .join(models.Skill, models.KnowledgeState.skill_id == models.Skill.id)
            .join(models.Topic, models.Skill.topic_id == models.Topic.id)
            .join(models.Subject, models.Topic.subject_id == models.Subject.id)
            .filter(models.KnowledgeState.user_id == 1, models.Skill.questions.any(models.Question.active.is_(True))).all())
    completed = db.query(models.LearningSession).filter(models.LearningSession.user_id == 1,
        models.LearningSession.completed_at.is_not(None)).count()
    return {"completed_sessions": completed, "skills": [{"subject": subject.title, "topic": topic.title,
        "skill": skill.title, "mastery": round(state.mastery, 3), "raw_accuracy": round(state.raw_accuracy, 3),
        "independent_evidence": state.independent_evidence, "attempts": state.attempts, "status": state.status}
        for state, skill, topic, subject in rows]}
