"""Add plan audiences without changing existing subscriptions or availability."""
import sqlalchemy as sa
from alembic import op

revision = "b9d3e6a85427"
down_revision = "a8c2d5f74316"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plans", sa.Column("audience", sa.String(20), nullable=False,
                                   server_default="all"))
    op.add_column("plans", sa.Column("audience_telegram_ids", sa.JSON(), nullable=False,
                                   server_default="[]"))


def downgrade() -> None:
    op.drop_column("plans", "audience_telegram_ids")
    op.drop_column("plans", "audience")
