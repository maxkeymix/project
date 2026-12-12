"""Store worked solutions, classifier evidence and independent mastery evidence."""
import sqlalchemy as sa
from alembic import op

revision = "0002_diagnostic_evidence"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("questions", sa.Column("work_type", sa.String(20), nullable=False, server_default="steps"))
    op.add_column("learning_sessions", sa.Column("question_ids_json", sa.Text(), nullable=False, server_default="[]"))
    op.add_column("answers", sa.Column("error_confidence", sa.Float(), nullable=False, server_default="0"))
    op.add_column("answers", sa.Column("evidence_json", sa.Text(), nullable=False, server_default="[]"))
    op.add_column("answers", sa.Column("needs_follow_up", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("knowledge_states", sa.Column("raw_accuracy", sa.Float(), nullable=False, server_default="0"))
    op.add_column("knowledge_states", sa.Column("independent_evidence", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("knowledge_states", "independent_evidence")
    op.drop_column("knowledge_states", "raw_accuracy")
    op.drop_column("answers", "needs_follow_up")
    op.drop_column("answers", "evidence_json")
    op.drop_column("answers", "error_confidence")
    op.drop_column("learning_sessions", "question_ids_json")
    op.drop_column("questions", "work_type")
