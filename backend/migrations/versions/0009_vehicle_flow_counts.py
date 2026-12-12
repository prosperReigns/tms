"""Persist directional camera flow aggregates."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0009_vehicle_flow_counts"
down_revision = "0008_directional_counting"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vehicle_flow_counts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("device_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("segment_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("direction", sa.String(length=80), nullable=False),
        sa.Column("vehicle_count", sa.Integer(), nullable=False),
        sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_vehicle_flow_counts_device_id", "vehicle_flow_counts", ["device_id"])
    op.create_index("ix_vehicle_flow_counts_segment_id", "vehicle_flow_counts", ["segment_id"])
    op.create_index("ix_vehicle_flow_counts_counted_at", "vehicle_flow_counts", ["counted_at"])


def downgrade():
    op.drop_index("ix_vehicle_flow_counts_counted_at", table_name="vehicle_flow_counts")
    op.drop_index("ix_vehicle_flow_counts_segment_id", table_name="vehicle_flow_counts")
    op.drop_index("ix_vehicle_flow_counts_device_id", table_name="vehicle_flow_counts")
    op.drop_table("vehicle_flow_counts")
