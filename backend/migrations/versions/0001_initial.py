"""Initial Knowledge Gap schema (frozen before subsequent migrations)."""
import sqlalchemy as sa
from alembic import context, op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def _create_table_if_missing(name, *columns):
    if context.is_offline_mode() or not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns)

def upgrade():
    _create_table_if_missing("users",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("grade", sa.Integer(), nullable=False))
    _create_table_if_missing("subjects",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("slug", sa.String(40), nullable=False, unique=True),
        sa.Column("title", sa.String(100), nullable=False), sa.Column("icon", sa.String(8), nullable=False))
    _create_table_if_missing("topics",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("subject_id", sa.Integer(), sa.ForeignKey("subjects.id"), nullable=False),
        sa.Column("title", sa.String(160), nullable=False), sa.Column("description", sa.Text(), nullable=False))
    _create_table_if_missing("skills",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("topic_id", sa.Integer(), sa.ForeignKey("topics.id"), nullable=False),
        sa.Column("title", sa.String(160), nullable=False))
    _create_table_if_missing("questions",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("skill_id", sa.Integer(), sa.ForeignKey("skills.id"), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False), sa.Column("answer", sa.String(500), nullable=False),
        sa.Column("solution", sa.Text(), nullable=False), sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("options_json", sa.Text(), nullable=False), sa.Column("difficulty", sa.Integer(), nullable=False),
        sa.Column("answer_type", sa.String(20), nullable=False), sa.Column("active", sa.Boolean(), nullable=False))
    _create_table_if_missing("learning_sessions",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("topic_id", sa.Integer(), sa.ForeignKey("topics.id"), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False), sa.Column("completed_at", sa.DateTime(timezone=True)))
    _create_table_if_missing("answers",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("session_id", sa.Integer(), sa.ForeignKey("learning_sessions.id"), nullable=False),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("questions.id"), nullable=False), sa.Column("response", sa.Text(), nullable=False),
        sa.Column("solution_text", sa.Text(), nullable=False), sa.Column("is_correct", sa.Boolean(), nullable=False),
        sa.Column("elapsed_seconds", sa.Integer(), nullable=False), sa.Column("error_type", sa.String(40)),
        sa.UniqueConstraint("session_id", "question_id"))
    _create_table_if_missing("knowledge_states",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("skill_id", sa.Integer(), sa.ForeignKey("skills.id"), nullable=False), sa.Column("mastery", sa.Float(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False), sa.Column("evidence_weight", sa.Float(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False), sa.UniqueConstraint("user_id", "skill_id"))
    _create_table_if_missing("recommendations",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("skill_id", sa.Integer(), sa.ForeignKey("skills.id"), nullable=False), sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))

def downgrade():
    for table in ("recommendations", "knowledge_states", "answers", "learning_sessions", "questions", "skills", "topics", "subjects", "users"):
        op.drop_table(table)
