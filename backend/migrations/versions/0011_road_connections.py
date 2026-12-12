"""Create directed road connections for route planning."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0011_road_connections"
down_revision = "0010_segment_speed_calibration"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "road_connections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("from_segment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("to_segment_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_road_connections_from_segment_id", "road_connections", ["from_segment_id"])
    op.create_index("ix_road_connections_to_segment_id", "road_connections", ["to_segment_id"])


def downgrade():
    op.drop_index("ix_road_connections_to_segment_id", table_name="road_connections")
    op.drop_index("ix_road_connections_from_segment_id", table_name="road_connections")
    op.drop_table("road_connections")
