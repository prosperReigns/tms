"""Add operator-managed junction turn restrictions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0013_turn_restrictions"
down_revision = "0012_road_centerlines"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "turn_restrictions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("incoming_connection_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("road_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("outgoing_connection_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("road_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("restriction_type", sa.String(length=20), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("restriction_type IN ('prohibited', 'only')", name="ck_turn_restrictions_type"),
        sa.CheckConstraint("incoming_connection_id <> outgoing_connection_id", name="ck_turn_restrictions_distinct_edges"),
    )
    op.create_index("ix_turn_restrictions_incoming_connection_id", "turn_restrictions", ["incoming_connection_id"])
    op.create_index("ix_turn_restrictions_outgoing_connection_id", "turn_restrictions", ["outgoing_connection_id"])
    op.create_index(
        "uq_active_turn_restriction_movement", "turn_restrictions",
        ["incoming_connection_id", "outgoing_connection_id"],
        unique=True, postgresql_where=sa.text("is_active = true"),
    )


def downgrade():
    op.drop_index("uq_active_turn_restriction_movement", table_name="turn_restrictions")
    op.drop_index("ix_turn_restrictions_outgoing_connection_id", table_name="turn_restrictions")
    op.drop_index("ix_turn_restrictions_incoming_connection_id", table_name="turn_restrictions")
    op.drop_table("turn_restrictions")
