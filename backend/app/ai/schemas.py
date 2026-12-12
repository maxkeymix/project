from typing import Literal
from pydantic import BaseModel, Field

ErrorType = Literal[
    "theoretical", "conceptual", "computational", "algorithmic",
    "inattention", "prerequisite_gap", "undetermined",
]


class ErrorAnalysis(BaseModel):
    error_type: ErrorType
    confidence: float = Field(ge=0, le=1)
    evidence: list[str] = Field(default_factory=list)
    needs_follow_up: bool = False
    follow_up_prompt: str | None = None
