from datetime import datetime
from pydantic import BaseModel, Field


class AnswerInput(BaseModel):
    question_id: int
    response: str = Field(max_length=2000)
    solution_text: str = Field(default="", max_length=5000)
    elapsed_seconds: int = Field(default=0, ge=0, le=86400)
    started_at: datetime | None = None


class SubmitInput(BaseModel):
    answers: list[AnswerInput]

