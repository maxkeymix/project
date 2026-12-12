"""Persist per-question start and completion times."""
import sqlalchemy as sa
from alembic import op

revision = "0003_question_timing"
down_revision = "0002_diagnostic_evidence"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("answers", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("answers", sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("answers", "completed_at")
    op.drop_column("answers", "started_at")
